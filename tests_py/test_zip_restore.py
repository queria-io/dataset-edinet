import hashlib
import io
import zipfile
from datetime import datetime, timedelta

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
        def get_document_xbrl(self, doc_id):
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


def test_document_api_error_is_not_a_missing_zip(monkeypatch):
    client = main.EdinetClient("test")
    monkeypatch.setattr(client, "_request_bytes", lambda *_: b'{"metadata":{"status":"404"}}')
    assert client.get_document_xbrl("S1") is None
    monkeypatch.setattr(client, "_request_bytes", lambda *_: b'{"metadata":{"status":"429"}}')
    with pytest.raises(RuntimeError, match="429"):
        client.get_document_xbrl("S1")
    monkeypatch.setattr(client, "_request_bytes", lambda *_: b"<html>")
    with pytest.raises(ValueError):
        client.get_document_xbrl("S1")
