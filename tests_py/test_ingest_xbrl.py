import io
import zipfile
from html import escape

import duckdb
import pytest

import main
from tests_py.test_affiliates import INLINE

NS = "http://disclosure.edinet-fsa.go.jp/taxonomy/jpcrp/2025-11-01/jpcrp_cor"


LABELS = (
    '<link:linkbase xmlns:link="http://www.xbrl.org/2003/linkbase" xmlns:xlink="http://www.w3.org/1999/xlink">'
    '<link:labelLink><link:loc xlink:href="x.xsd#jpcrp030000-asr_E00000-000_FooSegmentMember" xlink:label="foo"/>'
    '<link:label xlink:label="label_foo" xlink:role="http://www.xbrl.org/2003/role/label" xml:lang="ja">フー事業</link:label>'
    '<link:labelArc xlink:from="foo" xlink:to="label_foo"/></link:labelLink></link:linkbase>'
)


def _zip(html: str) -> bytes:
    instance = (
        f'<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:jpcrp_cor="{NS}">'
        f'<jpcrp_cor:OverviewOfAffiliatedEntitiesTextBlock contextRef="FilingDateInstant">'
        f'{escape(html)}</jpcrp_cor:OverviewOfAffiliatedEntitiesTextBlock>'
        f'<jpcrp_cor:NumberOfEmployees contextRef="CurrentYearInstant" unitRef="pure" decimals="0">10</jpcrp_cor:NumberOfEmployees>'
        '<xbrli:context id="CurrentYearInstant"><xbrli:period><xbrli:instant>2026-03-31</xbrli:instant></xbrli:period></xbrli:context>'
        "</xbrli:xbrl>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("XBRL/PublicDoc/jpcrp030000-asr-001_E00000-000_2026-03-31_01_2026-06-26.xbrl", instance)
        zf.writestr("XBRL/PublicDoc/jpcrp030000-asr-001_E00000-000_2026-03-31_01_2026-06-26_lab.xml", LABELS)
    return buf.getvalue()


class FakeClient:
    def get_document_xbrl(self, doc_id: str) -> bytes | None:
        return _zip(INLINE.replace("<td>", '<td style="x">')) if doc_id == "S1" else None


def test_ingest_xbrl_and_reparse(monkeypatch):
    conn = duckdb.connect()
    conn.execute("ATTACH ':memory:' AS edinet")
    conn.execute("CREATE SCHEMA edinet._source")
    main._ensure_xbrl_tables(conn)
    main.ingest_xbrl(conn, FakeClient(), ["S1", "S2"])

    facts = conn.execute(
        f"SELECT doc_id, seq, element_id, unit_id, decimals, value FROM {main.XBRL_FACTS_TABLE} ORDER BY seq"
    ).fetchall()
    assert [(d, q, e) for d, q, e, *_ in facts] == [
        ("S1", 0, "jpcrp_cor:OverviewOfAffiliatedEntitiesTextBlock"),
        ("S1", 1, "jpcrp_cor:NumberOfEmployees"),
    ]
    assert "style=" not in facts[0][5]
    assert facts[1][3:] == ("pure", "0", "10")
    assert conn.execute(f"SELECT context_id, instant FROM {main.XBRL_CONTEXTS_TABLE}").fetchall() == [
        ("CurrentYearInstant", "2026-03-31")
    ]
    assert conn.execute(f"SELECT element_id, lang, label FROM {main.XBRL_LABELS_TABLE}").fetchall() == [
        ("jpcrp030000-asr_E00000-000:FooSegmentMember", "ja", "フー事業")
    ]
    status = conn.execute(f"SELECT doc_id, status FROM {main.XBRL_PROGRESS_TABLE} ORDER BY 1").fetchall()
    assert status == [("S1", "done"), ("S2", "empty")]

    names = f"SELECT name, category FROM {main.AFFILIATES_TABLE} ORDER BY row_seq"
    expected = [("㈱エー（注）３", "連結子会社"), ("㈱ビー", "持分法適用関連会社"), ("㈱シー", "持分法適用関連会社")]
    assert conn.execute(names).fetchall() == expected
    # DuckLake のファイル一覧の代わりに進捗表をそのまま読む
    monkeypatch.setattr(
        main, "_fetched_doc_ids", lambda conn, table: conn.execute(f"SELECT doc_id FROM edinet._source.{table}").fetch_arrow_table()
    )
    assert conn.execute(f"SELECT count(*) FROM {main.XBRL_FILES_TABLE}").fetchone() == (0,)
    main.reparse_affiliates(conn)
    assert conn.execute(names).fetchall() == expected


def test_fetch_deadline():
    from datetime import datetime

    start = datetime(2026, 11, 8, 20, 0)
    assert main.fetch_deadline("05:00", start) == datetime(2026, 11, 9, 5, 0)
    assert main.fetch_deadline("23:30", start) == datetime(2026, 11, 8, 23, 30)
    assert main.fetch_deadline(None, start) is None


def test_steps():
    assert main.steps([]) == ["ingest", "build"]
    assert main.steps(["build"]) == ["build"]
    assert main.steps(["build", "ingest"]) == ["ingest", "build"]
    with pytest.raises(SystemExit):
        main.steps(["default"])


def test_build_only_refreshes_taxonomy_first(monkeypatch):
    calls = []
    monkeypatch.setattr(main, "ingest", lambda: calls.append("ingest"))
    monkeypatch.setattr(main, "refresh_taxonomy", lambda: calls.append("taxonomy"))
    monkeypatch.setattr(main, "run_dbt", lambda *_: calls.append("dbt"))
    for argv, expected in ((["build"], ["taxonomy", "dbt"]), (["ingest"], ["ingest", "dbt"]), ([], ["ingest", "dbt"])):
        calls.clear()
        monkeypatch.setattr(main.sys, "argv", ["main.py", *argv])
        main.main()
        assert calls == expected


def test_fetch_only_currently_available_documents(monkeypatch):
    conn = duckdb.connect()
    conn.execute("ATTACH ':memory:' AS edinet")
    conn.execute("CREATE SCHEMA edinet._source")
    main._ensure_xbrl_tables(conn)
    conn.execute(
        f'CREATE TABLE {main.DOCUMENTS_TABLE} ("docID" VARCHAR, "docTypeCode" VARCHAR, '
        '"xbrlFlag" VARCHAR, "withdrawalStatus" VARCHAR, "submitDateTime" VARCHAR, '
        '"parentDocID" VARCHAR, "disclosureStatus" VARCHAR)'
    )
    conn.execute(
        f"INSERT INTO {main.DOCUMENTS_TABLE} VALUES "
        "('NEW', '120', '1', '0', '2026-11-10', NULL, '0'), ('OLD', '120', '1', '0', '2026-11-01', NULL, '0'), "
        "('CORRECTED', '130', '1', '0', '2026-11-09', 'OLD', '0'), "
        "('NO_XBRL', '130', '0', '0', '2026-11-08', 'OLD', '0'), "
        "('NO_PARENT', '130', '1', '0', '2026-11-08', NULL, '0'), "
        "('WITHDRAWN', '130', '1', '0', '2026-11-08', 'OLD', '0'), "
        "('WITHDRAWN', NULL, '0', '2', NULL, NULL, '0'), "
        "('HIDDEN', '130', '1', '0', '2026-11-08', 'OLD', '2'), "
        "('KEPT', '120', '1', '0', '2026-11-05', NULL, '0'), ('EMPTY', '120', '1', '0', '2026-11-06', NULL, '0')"
    )
    conn.execute(f'ALTER TABLE {main.DOCUMENTS_TABLE} ADD COLUMN "opeDateTime" VARCHAR')
    conn.execute(f"""
        INSERT INTO {main.DOCUMENTS_TABLE} VALUES
          ('RELEASED', '130', '1', '0', '2026-11-07', 'OLD', '0', NULL),
          ('RELEASED', '130', '0', '0', '2026-11-07', 'OLD', '1', '2026-11-08 09:00'),
          ('RELEASED', '130', '1', '0', '2026-11-07', 'OLD', '3', '2026-11-09 09:00'),
          ('AMBIGUOUS', '130', '1', '0', '2026-11-07', 'OLD', '2', NULL),
          ('AMBIGUOUS', '130', '1', '0', '2026-11-07', 'OLD', '3', '2026-11-09 09:00')
    """)
    conn.execute(
        f"INSERT INTO {main.XBRL_PROGRESS_TABLE} VALUES "
        "('OLD', now(), 1, 'done'), ('KEPT', now(), 1, 'done'), ('EMPTY', now(), 0, 'empty')"
    )
    conn.execute(f"INSERT INTO {main.XBRL_FILES_TABLE} VALUES ('KEPT', 'x', 1, now())")
    monkeypatch.setattr(
        main,
        "_fetched_doc_ids",
        lambda conn, table, where="true": conn.execute(
            f"SELECT doc_id FROM edinet._source.{table} WHERE {where}"
        ).to_arrow_table(),
    )
    main._prepare_unavailable_documents(conn)
    monkeypatch.delenv("EDINET_XBRL_DOC_TYPES", raising=False)
    assert main._xbrl_docs_to_fetch(conn) == ["NEW", "CORRECTED", "RELEASED"]
    monkeypatch.setenv("EDINET_XBRL_DOC_TYPES", "120")
    assert main._xbrl_docs_to_fetch(conn) == ["NEW"]
    monkeypatch.setenv("EDINET_MAX_XBRL_DOCS_PER_RUN", "1")
    assert main._xbrl_docs_to_fetch(conn) == ["NEW"]


def test_withdrawal_rewrites_the_shared_parquet(tmp_path):
    with duckdb.connect() as conn:
        conn.execute("LOAD ducklake")
        conn.execute(f"ATTACH 'ducklake:{tmp_path / 'catalog.ducklake'}' AS edinet "
                     f"(DATA_PATH '{tmp_path / 'data'}', DATA_INLINING_ROW_LIMIT 0)")
        conn.execute("CREATE SCHEMA edinet._source")
        main._ensure_tables(conn)
        main._ensure_xbrl_tables(conn)
        conn.execute(f"CREATE TABLE {main.CSV_FACTS_TABLE} (doc_id VARCHAR)")
        conn.execute(f"""
            INSERT INTO {main.DOCUMENTS_TABLE} ("docID", "parentDocID", "withdrawalStatus", "disclosureStatus")
            VALUES ('ORIGINAL', NULL, '0', '0'), ('CHILD', 'ORIGINAL', '0', '0'),
                ('NOTICE', 'ORIGINAL', '1', '0'), ('PUBLIC', NULL, '0', '0'),
                ('S1', NULL, '0', '3')
        """)
        conn.execute(f"""
            UPDATE {main.DOCUMENTS_TABLE} SET "opeDateTime" = '2026-11-09 09:00' WHERE "docID" = 'S1'
        """)
        for table in (main.CSV_FACTS_TABLE, main.XBRL_FILES_TABLE, *(table for _, table, _ in main._XBRL_TABLES)):
            conn.execute(f"INSERT INTO {table} (doc_id) VALUES ('ORIGINAL'), ('CHILD'), ('PUBLIC'), ('S1')")
        before = conn.execute("""
            SELECT data_file FROM ducklake_list_files('edinet', 'xbrl_facts', schema => '_source')
        """).fetchone()[0]

        main._prepare_unavailable_documents(conn)
        assert conn.execute("SELECT doc_id FROM _unavailable_edinet_docs ORDER BY doc_id").fetchall() == [
            ("CHILD",), ("ORIGINAL",),
        ]
        main.purge_unavailable_contents(conn)
        after = conn.execute("""
            SELECT data_file, delete_file
            FROM ducklake_list_files('edinet', 'xbrl_facts', schema => '_source')
        """).fetchall()
        assert len(after) == 1
        assert after[0][0] != before and after[0][1] is None
        assert conn.execute("SELECT doc_id FROM read_parquet(?)", [after[0][0]]).fetchall() == [("PUBLIC",)]
        assert conn.execute(f"SELECT doc_id FROM {main.XBRL_FILES_TABLE}").fetchall() == [("PUBLIC",)]
        assert main._fetched_doc_ids(conn, "xbrl_fetch_progress").column("doc_id").to_pylist() == ["PUBLIC"]

        reopens = dict(conn.execute("SELECT doc_id, reopened_at FROM _edinet_reopens_to_check").fetchall())
        assert reopens == {"S1": "2026-11-09 09:00"}
        main.ingest_xbrl(conn, FakeClient(), ["S1"], reopens=reopens)
        main._prepare_unavailable_documents(conn)
        assert conn.execute("SELECT doc_id FROM _edinet_reopens_to_check").fetchall() == []
        assert main._fetched_doc_ids(conn, "xbrl_fetch_progress").column("doc_id").to_pylist() == ["PUBLIC", "S1"]
