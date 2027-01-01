import hashlib
import io
import zipfile
from datetime import datetime, timedelta
from unittest.mock import Mock

import duckdb
import pytest

import main
from edinet.zip_restore import original_zip


def archive(dt, value=b"data"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name in ("XBRL/PublicDoc/sample.xbrl", "XBRL/AuditDoc/a.xml"):
            info = zipfile.ZipInfo(name, dt.timetuple()[:6])
            info.comment = b"comment"
            z.writestr(info, value)
    return buf.getvalue()


FETCHED = datetime(2026, 1, 31, 15, 0, 1)
ORIGINAL = archive(FETCHED + timedelta(hours=9, seconds=5))
SHA = hashlib.sha256(ORIGINAL).hexdigest()


def test_restore_requires_exact_bytes():
    assert original_zip(ORIGINAL, FETCHED, SHA) == ORIGINAL
    assert original_zip(archive(FETCHED), FETCHED, SHA) == ORIGINAL
    assert original_zip(archive(FETCHED), FETCHED + timedelta(hours=9), SHA) == ORIGINAL
    assert original_zip(archive(FETCHED, b"diff"), FETCHED, SHA) is None
    assert original_zip(b"PK-invalid", FETCHED, SHA) is None


def test_restore_zips(tmp_path):
    conn = duckdb.connect()
    conn.execute("ATTACH ':memory:' AS edinet")
    conn.execute("CREATE SCHEMA edinet._source")
    main._ensure_tables(conn)
    main._ensure_xbrl_tables(conn)
    for doc in ("A", "B", "C", "D", "E", "F"):
        conn.execute(
            f"""INSERT INTO {main.DOCUMENTS_TABLE}
                ("docID", "withdrawalStatus", "disclosureStatus", "xbrlFlag", "legalStatus")
                VALUES (?, ?, '0', '1', '1')""", [doc, "1" if doc == "E" else "0"]
        )
        conn.execute(
            f"INSERT INTO {main.XBRL_FILES_TABLE} VALUES (?, ?, ?, ?)",
            [doc, SHA, len(ORIGINAL), FETCHED],
        )
    (tmp_path / "F.zip").write_bytes(ORIGINAL)
    calls = []

    class Client:
        def download(self, doc_id):
            calls.append(doc_id)
            return {"B": None, "C": archive(FETCHED, b"diff"), "D": archive(FETCHED)}[doc_id]

    with pytest.raises(ValueError):
        main.restore_zips(conn, Client(), tmp_path, 1001)
    main.restore_zips(conn, Client(), tmp_path, 2, "A")
    assert calls == ["B", "C"]
    assert conn.execute(f"SELECT count(*) FROM {main.XBRL_ASSETS_TABLE}").fetchone() == (0,)
    main.restore_zips(conn, Client(), tmp_path, 10, "C")
    main.restore_zips(conn, Client(), tmp_path, 10, "C")
    assert calls == ["B", "C", "D"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["D.zip", "F.zip"]
    assert (tmp_path / "D.zip").read_bytes() == ORIGINAL
    assert conn.execute(f"SELECT count(*) FROM {main.XBRL_FILES_TABLE}").fetchone() == (6,)
    assert conn.execute(
        f"SELECT doc_id, sha256, fetched_at FROM {main.XBRL_ASSETS_TABLE} ORDER BY doc_id"
    ).fetchall() == [("D", SHA, FETCHED), ("F", SHA, FETCHED)]


@pytest.fixture
def pending_zip(tmp_path, monkeypatch):
    monkeypatch.setenv("FDL_WORKING", "work.sqlite")
    monkeypatch.setenv("FDL_REMOTE", "https://example.invalid/edinet/")
    store = Mock(token="test")
    monkeypatch.setattr(main, "open_store", lambda remote: store)
    main.keep_zip(tmp_path, "S1", ORIGINAL, FETCHED)
    with duckdb.connect() as conn:
        conn.execute("ATTACH ':memory:' AS edinet")
        conn.execute("CREATE SCHEMA edinet.filings")
        conn.execute("CREATE TABLE edinet.filings.raw_xbrl_files AS SELECT 'S1' AS document_id, ? AS sha256", [SHA])
        yield conn, store, tmp_path / "S1.zip"


@pytest.mark.parametrize("failed", [FileNotFoundError(), TimeoutError(), PermissionError(), ORIGINAL[:-1], archive(FETCHED)])
def test_keep_until_readback_matches(pending_zip, failed):
    conn, store, path = pending_zip
    store.get.side_effect = [failed, ORIGINAL]
    main.drop_pushed_zips(conn, path.parent)
    assert path.read_bytes() == ORIGINAL
    store.get.assert_called_once_with(f"assets/{SHA}")
    main.drop_pushed_zips(conn, path.parent)
    assert not path.exists()


def test_keep_without_authenticated_remote(pending_zip, monkeypatch):
    conn, store, path = pending_zip
    store.get.return_value = ORIGINAL
    monkeypatch.setattr(main, "open_store", Mock(side_effect=PermissionError))
    main.drop_pushed_zips(conn, path.parent)
    monkeypatch.delenv("FDL_REMOTE")
    main.drop_pushed_zips(conn, path.parent)
    store.get.assert_not_called()
    assert path.read_bytes() == ORIGINAL


def test_keep_if_replaced_during_readback(pending_zip):
    conn, store, path = pending_zip
    replacement = archive(FETCHED)

    def get(key):
        path.write_bytes(replacement)
        return ORIGINAL

    store.get.side_effect = get
    main.drop_pushed_zips(conn, path.parent)
    assert path.read_bytes() == replacement


def test_retry_does_not_overwrite_unverified_original(pending_zip):
    conn, store, path = pending_zip
    other = archive(FETCHED)
    (row,) = main.keep_zip(path.parent, "S1", other, FETCHED)
    extra = path.with_name(f"S1.{row['sha256']}.zip")
    assert extra.read_bytes() == other
    assert path.read_bytes() == ORIGINAL
    conn.execute("UPDATE edinet.filings.raw_xbrl_files SET sha256 = ?", [row["sha256"]])
    store.get.return_value = other
    main.drop_pushed_zips(conn, path.parent)
    assert path.read_bytes() == ORIGINAL
    assert not extra.exists()


def test_r2_readback_after_failed_transfer(pending_zip, monkeypatch):
    conn, store, path = pending_zip
    monkeypatch.setenv("FDL_REMOTE", "s3://bucket/edinet/")
    remote = {}
    store.get.side_effect = remote.__getitem__
    # 配布表は作成済みでも、転送に失敗して R2 に原本がない。
    main.drop_pushed_zips(conn, path.parent)
    assert path.read_bytes() == ORIGINAL
    remote[f"assets/{SHA}"] = ORIGINAL
    main.drop_pushed_zips(conn, path.parent)
    assert not path.exists()


def test_link_assets_names_zips_by_digest(tmp_path, monkeypatch):
    folder, links = tmp_path / "zips", tmp_path / "assets"
    folder.mkdir()
    (folder / "S1.zip").write_bytes(ORIGINAL)
    (folder / "S2.zip").write_bytes(ORIGINAL)
    links.mkdir()
    (links / "old.zip").symlink_to(folder / "gone.zip")
    monkeypatch.setenv("FDL_ASSETS", str(links))
    main.link_assets(folder)
    assert [p.name for p in links.iterdir()] == [hashlib.sha256(ORIGINAL).hexdigest() + ".zip"]
    assert next(links.iterdir()).read_bytes() == ORIGINAL
