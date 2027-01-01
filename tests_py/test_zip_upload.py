"""公開ビルドの ZIP 転送をローカルのファイルで検証する。"""

import hashlib
import json
import shutil
from pathlib import Path
from unittest.mock import Mock

import duckdb
import pytest
from botocore.exceptions import ClientError
from edinet.zip_store import ZipStore

import main
from tests_py.test_ingest_xbrl import FakeClient
from tests_py.test_zip_restore import FETCHED, ORIGINAL, SHA


class LocalBucket:
    def __init__(self, root):
        self.root = root

    def put_object(self, *, Bucket, Key, Body, ContentType, IfNoneMatch):
        assert IfNoneMatch == "*" and ContentType == "application/zip"
        target = self.root / Key
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with target.open("xb") as stream:
                shutil.copyfileobj(Body, stream)
        except FileExistsError:
            raise ClientError({"ResponseMetadata": {"HTTPStatusCode": 412}}, "PutObject")

    def get_object(self, *, Bucket, Key):
        return {"Body": (self.root / Key).open("rb")}


@pytest.fixture
def build(tmp_path, monkeypatch):
    remote = tmp_path / "remote"
    remote.mkdir()
    store = Mock(wraps=ZipStore(lambda: (LocalBucket(remote), "test", "")))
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
        assert (tmp_path / "S1.zip").read_bytes() == raw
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
    raw = FakeClient().download("S1")
    client = Mock()
    client.download.return_value = raw
    with pytest.raises(RuntimeError, match="ZIP upload not verified"):
        main.ingest_xbrl(conn, client, ["S1", "S2"], tmp_path)
    assert store.put_file.call_count == 3
    client.download.assert_called_once_with("S1")
    assert (tmp_path / "S1.zip").read_bytes() == raw
    for table in (main.XBRL_FILES_TABLE, main.XBRL_ASSETS_TABLE, main.XBRL_PROGRESS_TABLE):
        assert not conn.execute(f"SELECT * FROM {table}").fetchall()


def test_retry_existing_zip_without_overwrite(build, tmp_path):
    conn, store = build
    raw = FakeClient().download("S1")
    key = "assets/" + hashlib.sha256(raw).hexdigest()
    store.get.side_effect = [TimeoutError(), raw]
    client = Mock()
    client.download.return_value = raw
    main.ingest_xbrl(conn, client, [], tmp_path, ["S1"])
    assert store.put_file.call_count == store.get.call_count == 2
    for call in store.put_file.call_args_list:
        assert call.args[0] == key and call.kwargs["if_none_match"] == "*"
    assert (tmp_path / "S1.zip").read_bytes() == raw
    assert (tmp_path / "remote" / key).read_bytes() == raw


def test_restore_checks_existing_object(build, tmp_path):
    conn, store = build
    main._ensure_tables(conn)
    conn.execute(f"""INSERT INTO {main.DOCUMENTS_TABLE}
        ("docID", "withdrawalStatus", "disclosureStatus", "xbrlFlag", "legalStatus")
        VALUES ('S1', '0', '0', '1', '1')""")
    conn.execute(f"INSERT INTO {main.XBRL_FILES_TABLE} VALUES ('S1', ?, ?, ?)", [SHA, len(ORIGINAL), FETCHED])
    key = f"assets/{SHA}"
    (tmp_path / "remote/assets").mkdir()
    (tmp_path / "remote" / key).write_bytes(b"wrong")
    client = Mock()
    client.download.return_value = ORIGINAL
    with pytest.raises(RuntimeError, match="ZIP upload not verified"):
        main.restore_zips(conn, client, tmp_path, 1)
    assert (tmp_path / "S1.zip").read_bytes() == ORIGINAL
    assert (tmp_path / "remote" / key).read_bytes() == b"wrong"
    assert not conn.execute(f"SELECT * FROM {main.XBRL_ASSETS_TABLE}").fetchall()
    (tmp_path / "remote" / key).write_bytes(ORIGINAL)
    main.restore_zips(conn, client, tmp_path, 1)
    client.download.assert_called_once_with("S1")
    assert (tmp_path / "S1.zip").read_bytes() == ORIGINAL


@pytest.fixture
def recovery_dir(build, tmp_path, monkeypatch):
    conn, _ = build
    main._ensure_tables(conn)
    conn.execute(f"""INSERT INTO {main.DOCUMENTS_TABLE}
        ("docID", "withdrawalStatus", "disclosureStatus", "xbrlFlag", "legalStatus")
        VALUES ('S1000001', '0', '0', '1', '1')""")
    directory = tmp_path / "recovery"
    directory.mkdir()
    monkeypatch.setenv("EDINET_RECOVERY_DIR", str(directory))
    monkeypatch.setenv("GITHUB_ENV", str(tmp_path / "env"))
    return directory


@pytest.mark.parametrize("kind", ["new", "supplement", "restore"])
def test_artifact_replay_after_runner_loss(build, recovery_dir, tmp_path, monkeypatch, kind):

    conn, store = build
    doc = "S1000001"
    raw = FakeClient().download("S1")
    digest = hashlib.sha256(raw).hexdigest()
    if kind == "restore":
        conn.execute(f"INSERT INTO {main.XBRL_FILES_TABLE} VALUES (?, ?, ?, ?)", [doc, digest, len(raw), FETCHED])
    store.put_file.side_effect = TimeoutError()
    with pytest.raises(main.TransferFailed):
        main.save_zip(tmp_path, doc, raw, FETCHED, store, kind, main.public_zips(conn, [doc]))
    assert store.put_file.call_count == 3
    assert (tmp_path / "env").read_text() == "EDINET_ZIP_PENDING=1\n"
    artifact = shutil.make_archive(str(tmp_path / "bundle"), "zip", recovery_dir / "outgoing")
    data = Path(artifact).read_bytes()
    (tmp_path / f"{doc}.zip").unlink()
    directory = tmp_path / "next-job"
    monkeypatch.setenv("EDINET_RECOVERY_DIR", str(directory))
    monkeypatch.setenv("GITHUB_REPOSITORY", "queria-io/dataset-edinet")
    monkeypatch.setenv("GITHUB_REPOSITORY_ID", "123")
    source = dict(id=1, head_branch="main", head_repository_id=123)
    item = dict(name="edinet-zip-v1-1-1", id=2, workflow_run=source, digest="sha256:" + hashlib.sha256(data).hexdigest())
    info = dict(path=".github/workflows/sync.yml", event="schedule")
    gh = Mock(side_effect=[json.dumps(item).encode(), json.dumps(info).encode(), data])
    monkeypatch.setattr(main.recovery.subprocess, "check_output", gh)
    main.recovery.fetch(directory)
    client = Mock()
    with pytest.raises(main.TransferFailed):
        main.recover_zips(conn, client, tmp_path)
    assert not (directory / "outgoing").exists()
    store.put_file.side_effect = None
    main.recover_zips(conn, client, tmp_path)
    main.recover_zips(conn, client, tmp_path)
    client.download.assert_not_called()
    assert store.put_file.call_count == 7
    assert (tmp_path / "remote/assets" / digest).read_bytes() == raw
    for table in (main.XBRL_FILES_TABLE, main.XBRL_ASSETS_TABLE):
        assert conn.execute(f"SELECT doc_id, sha256, fetched_at FROM {table}").fetchall() == [(doc, digest, FETCHED)]
    assert conn.execute(f"SELECT count(*) FROM {main.XBRL_PROGRESS_TABLE}").fetchone()[0] == int(kind == "new")


def test_withdrawn_zip_never_staged(build, recovery_dir, tmp_path):
    conn, store = build
    conn.execute(f"""UPDATE {main.DOCUMENTS_TABLE} SET "withdrawalStatus" = '1'""")
    store.get.side_effect = TimeoutError()
    with pytest.raises(main.TransferFailed):
        main.save_zip(tmp_path, "S1000001", ORIGINAL, FETCHED, store, "new", main.public_zips(conn, ["S1000001"]))
    assert not (recovery_dir / "outgoing").exists()
    assert not (tmp_path / "env").exists()


def test_other_workflows_and_forks_ignored(tmp_path, monkeypatch):

    monkeypatch.setenv("GITHUB_REPOSITORY", "queria-io/dataset-edinet")
    monkeypatch.setenv("GITHUB_REPOSITORY_ID", "123")
    items = [dict(name="edinet-zip-v1-1-1", workflow_run=dict(id=1, head_branch="main", head_repository_id=repo))
             for repo in (456, 123)]
    gh = Mock(side_effect=["\n".join(map(json.dumps, items)).encode(), b'{"path":"other.yml"}'])
    monkeypatch.setattr(main.recovery.subprocess, "check_output", gh)
    main.recovery.fetch(tmp_path / "incoming")
    assert gh.call_count == 2
    assert not list((tmp_path / "incoming").iterdir())


def test_recheck_publication_on_replay(build, recovery_dir, tmp_path):
    conn, store = build
    main.recovery.stage(recovery_dir, "S1000001", ORIGINAL, FETCHED, "new")
    (recovery_dir / "outgoing").rename(recovery_dir / "1")
    conn.execute(f"""UPDATE {main.DOCUMENTS_TABLE} SET "disclosureStatus" = '1'""")
    main.recover_zips(conn, Mock(), tmp_path)
    store.put_file.assert_not_called()


def test_invalid_archive_not_published(recovery_dir):
    with pytest.raises(ValueError, match="Not a ZIP"):
        main.recovery.stage(recovery_dir, "S1000001", b"not a zip", FETCHED, "new")
    assert not (recovery_dir / "outgoing").exists()


def test_reject_corrupt_zip(recovery_dir, tmp_path):
    main.recovery.stage(recovery_dir, "S1000001", ORIGINAL, FETCHED, "new")
    (recovery_dir / "outgoing/original.zip").write_bytes(ORIGINAL[:-1])
    data = Path(shutil.make_archive(str(tmp_path / "bad"), "zip", recovery_dir / "outgoing")).read_bytes()
    with pytest.raises(ValueError, match="digest mismatch"):
        main.recovery.unpack(data, recovery_dir / "2")
    assert not (recovery_dir / "2").exists()


def test_scoped_zip_store_refreshes_credentials(tmp_path, monkeypatch):
    import publish_v2
    from edinet import zip_store

    auth = Mock(side_effect=["first", "renewed"])
    bucket = LocalBucket(tmp_path)
    connect = Mock(return_value=(bucket, "test", "edinet/"))
    monkeypatch.setattr(publish_v2, "credentials", auth)
    monkeypatch.setattr(publish_v2, "client", connect)
    store = zip_store.open_store("https://data.queria.io/datasets/queria/edinet/")
    src = tmp_path / "original.zip"
    src.write_bytes(ORIGINAL)
    main.upload_zip(store, src, SHA)
    assert (tmp_path / "edinet/assets" / SHA).read_bytes() == ORIGINAL
    auth.assert_called_once_with("queria/edinet")
    store.refresh_at = 0
    assert store.get("assets/" + SHA) == ORIGINAL
    connect.assert_called_with("renewed")
    with pytest.raises(ValueError):
        zip_store.open_store("https://example.invalid/datasets/queria/edinet/")
