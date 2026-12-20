"""公開ビルドの ZIP 転送を実際の FDL ローカルストアで検証する。"""

import hashlib
from unittest.mock import Mock

import duckdb
import pytest
from fdl.stores import open_store

import main
from tests_py.test_ingest_xbrl import FakeClient
from tests_py.test_zip_restore import FETCHED, ORIGINAL, SHA


@pytest.fixture
def build(tmp_path, monkeypatch):
    remote = tmp_path / "remote"
    remote.mkdir()
    store = Mock(wraps=open_store(str(remote)), token="test")
    monkeypatch.setenv("EDINET_UPLOAD_ZIPS", "1")
    monkeypatch.setenv("FDL_REMOTE", "https://example.invalid/edinet/")
    monkeypatch.setenv("FDL_WORKING", "work.sqlite")
    monkeypatch.setattr(main, "open_store", lambda url: store)
    monkeypatch.setattr(main.fdl_read, "refresh", lambda conn: None)
    monkeypatch.setattr(main.time, "sleep", lambda seconds: None)
    monkeypatch.delenv("EDINET_FETCH_UNTIL", raising=False)
    with duckdb.connect() as conn:
        conn.execute("ATTACH ':memory:' AS edinet")
        conn.execute("CREATE SCHEMA edinet._source")
        main._ensure_xbrl_tables(conn)
        yield conn, store


def test_verify_before_parse_and_progress(build, tmp_path, monkeypatch):
    conn, store = build
    parse = main._read_xbrl

    def check(doc_id, raw, now):
        key = "assets/" + hashlib.sha256(raw).hexdigest()
        store.get.assert_called_once_with(key)
        assert (tmp_path / "remote" / key).read_bytes() == raw
        assert not (tmp_path / "S1.zip").exists()
        assert not conn.execute(f"SELECT * FROM {main.XBRL_PROGRESS_TABLE}").fetchall()
        return parse(doc_id, raw, now)

    monkeypatch.setattr(main, "_read_xbrl", check)
    main.ingest_xbrl(conn, FakeClient(), ["S1"], tmp_path)
    assert conn.execute(f"SELECT doc_id FROM {main.XBRL_ASSETS_TABLE}").fetchall() == [("S1",)]


@pytest.mark.parametrize("failure", ["put", "get", "corrupt"])
def test_failed_transfer_stops_before_recording(build, tmp_path, failure):
    conn, store = build
    if failure == "put":
        store.put_file.side_effect = TimeoutError()
    elif failure == "get":
        store.get.side_effect = FileNotFoundError()
    else:
        store.get.return_value = b"truncated"
    raw = FakeClient().get_document_xbrl("S1")
    client = Mock()
    client.get_document_xbrl.return_value = raw
    with pytest.raises(RuntimeError, match="ZIP upload not verified"):
        main.ingest_xbrl(conn, client, ["S1", "S2"], tmp_path)
    assert store.put_file.call_count == 3
    client.get_document_xbrl.assert_called_once_with("S1")
    assert (tmp_path / "S1.zip").read_bytes() == raw
    for table in (main.XBRL_FILES_TABLE, main.XBRL_ASSETS_TABLE, main.XBRL_PROGRESS_TABLE):
        assert not conn.execute(f"SELECT * FROM {table}").fetchall()


def test_retry_existing_zip_without_overwrite(build, tmp_path):
    conn, store = build
    raw = FakeClient().get_document_xbrl("S1")
    key = "assets/" + hashlib.sha256(raw).hexdigest()
    store.get.side_effect = [TimeoutError(), raw]
    client = Mock()
    client.get_document_xbrl.return_value = raw
    main.ingest_xbrl(conn, client, [], tmp_path, ["S1"])
    assert store.put_file.call_count == store.get.call_count == 2
    for call in store.put_file.call_args_list:
        assert call.args[0] == key and call.kwargs["if_none_match"] == "*"
    assert not (tmp_path / "S1.zip").exists()
    assert (tmp_path / "remote" / key).read_bytes() == raw


def test_restore_checks_existing_object(build, tmp_path):
    conn, store = build
    main._ensure_tables(conn)
    conn.execute(f"""INSERT INTO {main.DOCUMENTS_TABLE}
        ("docID", "withdrawalStatus", "disclosureStatus", "xbrlFlag", "legalStatus")
        VALUES ('S1', '0', '0', '1', '1')""")
    conn.execute(f"INSERT INTO {main.XBRL_FILES_TABLE} VALUES ('S1', ?, ?, ?)", [SHA, len(ORIGINAL), FETCHED])
    key = f"assets/{SHA}"
    store.put(key, b"wrong")
    client = Mock()
    client.get_document_xbrl.return_value = ORIGINAL
    with pytest.raises(RuntimeError, match="ZIP upload not verified"):
        main.restore_zips(conn, client, tmp_path, 1)
    assert (tmp_path / "S1.zip").read_bytes() == ORIGINAL
    assert (tmp_path / "remote" / key).read_bytes() == b"wrong"
    assert not conn.execute(f"SELECT * FROM {main.XBRL_ASSETS_TABLE}").fetchall()
    store.put(key, ORIGINAL)
    main.restore_zips(conn, client, tmp_path, 1)
    client.get_document_xbrl.assert_called_once_with("S1")
    assert not (tmp_path / "S1.zip").exists()
