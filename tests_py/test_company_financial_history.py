import json
from pathlib import Path

import duckdb
from jinja2 import Environment, StrictUndefined


PROJECT = Path(__file__).resolve().parents[1]


def create_model(conn, model, layer):
    sql = (PROJECT / f"models/main/{layer}/{model}.sql").read_text(encoding="utf-8")
    template = Environment(undefined=StrictUndefined).from_string(sql)
    query = template.render(config=lambda **_: "", ref=lambda name: name)
    conn.execute(f"create or replace table {model} as {query}")


def financial_fixture():
    conn = duckdb.connect()
    conn.execute("""
        create table stg_documents (
            doc_id varchar, doc_type_code varchar, edinet_code varchar, corporate_number varchar,
            parent_doc_id varchar, period_start date, period_end date,
            submit_datetime timestamp, ope_datetime timestamp,
            withdrawal_status varchar, disclosure_status varchar,
            fund_code varchar, sec_code varchar, filer_name varchar
        )
    """)
    # 当初と最初の訂正の ID・決算期・値は EDINET の実例。提出時刻と残りの書類はテスト用。
    # https://disclosure2dl.edinet-fsa.go.jp/searchdocument/pdf/S100OBG1.pdf
    # https://disclosure2dl.edinet-fsa.go.jp/searchdocument/pdf/S100Z566.pdf
    conn.execute("""
        insert into stg_documents values
          ('S100OBG1', '120', 'E02009', '1020001053696', null, '2021-04-01', '2022-03-31',
           '2022-06-22 09:00:00', null, '0', '0', null, '69080', 'イリソ電子工業'),
          ('S100Z566', '130', 'E02009', '1020001053696', 'S100OBG1', null, null,
           '2026-09-30 09:00:00', null, '0', '0', null, null, null),
          ('S100Z566', '130', 'E02009', '1020001053696', 'S100OBG1', null, null,
           '2026-09-30 09:00:00', '2026-09-30 10:00:00', '0', '0', null, null, null),
          ('ATTACHMENT', '130', 'E02009', null, 'S100Z566', null, null,
           '2026-10-01 09:00:00', null, '0', '0', null, null, null),
          ('REVISED_AGAIN', '130', 'E02009', null, 'ATTACHMENT', null, null,
           '2026-10-02 09:00:00', null, '0', '0', null, null, null),
          ('WRONG_COMPANY', '130', 'E99999', null, 'S100OBG1', null, null,
           '2026-10-03 09:00:00', null, '0', '0', null, null, null),
          ('WRONG_PERIOD', '130', 'E02009', null, 'S100OBG1', null, '2023-03-31',
           '2026-10-03 09:00:00', null, '0', '0', null, null, null),
          ('MISSING_PARENT', '130', 'E02009', null, 'UNAVAILABLE', null, null,
           '2026-10-03 09:00:00', null, '0', '0', null, null, null),
          ('WITHDRAWN', '130', 'E02009', null, 'S100OBG1', null, null,
           '2026-10-04 09:00:00', null, '0', '0', null, null, null),
          ('WITHDRAWN', null, null, null, null, null, null,
           null, null, '2', '0', null, null, null),
          ('HIDDEN', '130', 'E02009', null, 'S100OBG1', null, null,
           '2026-10-04 09:00:00', null, '0', '2', null, null, null),
          ('WITHDRAWAL_NOTICE', null, null, null, 'WITHDRAWN', null, null,
           '2026-10-06 09:00:00', null, '1', '0', null, null, null),
          ('S100Z566', null, null, null, null, null, null,
           null, '2026-10-07 09:00:00', '0', '1', null, null, null),
          ('S100Z566', null, null, null, null, null, null,
           null, '2026-10-08 09:00:00', '0', '3', null, null, null)
    """)
    conn.execute("alter table stg_documents add column submit_date date")
    conn.execute("update stg_documents set submit_date = submit_datetime::date")
    conn.execute("create table stg_xbrl_facts (doc_id varchar, element_id varchar, value varchar)")
    conn.execute("insert into stg_xbrl_facts values ('S100OBG1', 'jpdei_cor:AccountingStandardsDEI', 'Japan GAAP')")
    conn.execute("create table raw_xbrl_files (doc_id varchar, sha256 varchar, fetched_at timestamp)")
    conn.execute("""
        insert into raw_xbrl_files values ('S100Z566', repeat('a', 64), '2026-10-01 04:00:00')
    """)
    conn.execute("create table financial_items as select * from read_csv(?)", [str(PROJECT / "seeds/financial_items.csv")])
    conn.execute("""
        create table stg_financial_facts_by_document as
        with statements(doc_id, doc_type_code, income) as (
            values ('S100OBG1', '120', 4838000000), ('S100Z566', '130', 4653000000),
                   ('REVISED_AGAIN', '130', 4654000000), ('WRONG_COMPANY', '130', 9000000000),
                   ('WRONG_PERIOD', '130', 9000000000), ('MISSING_PARENT', '130', 9000000000),
                   ('WITHDRAWN', '130', 9000000000), ('HIDDEN', '130', 9000000000)
        )
        select s.doc_id, s.doc_type_code, item.element_id, item.context_id, 'JPY' as unit_id,
               item.numeric_value::decimal(38, 4) as numeric_value
        from statements as s,
        lateral (values
            ('jppfs_cor:OrdinaryIncome', 'CurrentYearDuration', s.income),
            ('jppfs_cor:Assets', 'CurrentYearInstant', 72000000000)
        ) as item(element_id, context_id, numeric_value)
    """)
    create_model(conn, "stg_unavailable_financial_documents", "stg")
    create_model(conn, "stg_annual_financials_by_document", "stg")
    create_model(conn, "mart_company_financial_history", "mart")
    create_model(conn, "mart_company_financials", "mart")

    # 訂正有報は総資産を再掲せず、経常利益だけを訂正した。
    conn.execute("delete from stg_financial_facts_by_document where doc_id='S100Z566' and element_id='jppfs_cor:Assets'")
    create_model(conn, "stg_annual_financials_by_document", "stg")
    create_model(conn, "mart_company_financial_history", "mart")
    create_model(conn, "mart_company_financials", "mart")
    return conn


def test_annual_financial_history_uses_the_filing_available_by_the_cutoff():
    with financial_fixture() as conn:
        rows = conn.execute("""
            select doc_id, original_doc_id, parent_doc_id, ordinary_income, currently_available
            from mart_company_financial_history
            order by submit_datetime, doc_id
        """).fetchall()
        assert rows == [
            ("S100OBG1", "S100OBG1", None, 4838000000, True),
            ("S100Z566", "S100OBG1", "S100OBG1", 4653000000, True),
            ("ATTACHMENT", "S100OBG1", "S100Z566", None, True),
            ("REVISED_AGAIN", "S100OBG1", "ATTACHMENT", 4654000000, True),
            ("HIDDEN", "S100OBG1", "S100OBG1", None, False),
            ("WITHDRAWN", "S100OBG1", "S100OBG1", None, False),
        ]
        for cutoff, expected in [
            ("2022-06-21 23:59:00", None),
            ("2026-09-30 08:59:00", (4838000000, "S100OBG1")),
            ("2026-09-30 09:00:00", (4653000000, "S100Z566")),
            ("2026-10-06 09:00:00", (4654000000, "REVISED_AGAIN")),
            ("2026-10-07 09:00:00", (4838000000, "S100OBG1")),
            ("2026-10-08 09:00:00", (4654000000, "REVISED_AGAIN")),
        ]:
            assert conn.execute("""
                with cutoff as (select ?::timestamp as cutoff_time)
                select ordinary_income, doc_id
                from mart_company_financial_history, cutoff
                where corporate_number = '1020001053696' and period_end = date '2022-03-31'
                  and submit_datetime <= cutoff_time and ordinary_income is not null
                  and coalesce(len(list_filter(unavailable_periods, p ->
                    (p.starts_at is null or p.starts_at <= cutoff_time)
                    and (p.ends_at is null or cutoff_time < p.ends_at)
                  )), 0) = 0
                order by submit_datetime desc, doc_id desc limit 1
            """, [cutoff]).fetchone() == expected

        assert conn.execute("""
            select source_url, xbrl_sha256, xbrl_fetched_at::varchar, total_assets, accounting_standard
            from mart_company_financial_history where doc_id = 'S100Z566'
        """).fetchone() == (
            "https://disclosure2.edinet-fsa.go.jp/WZEK0040.aspx?S100Z566", "a" * 64,
            "2026-10-01 04:00:00", None, "Japan GAAP",
        )
        assert conn.execute("""
            select struct_extract(unavailable_periods[1], 'starts_at')::varchar, source_url
            from mart_company_financial_history where doc_id = 'WITHDRAWN'
        """).fetchone() == ("2026-10-06 09:00:00", None)
        assert conn.execute("""
            select doc_id, ordinary_income from mart_company_financials
        """).fetchall() == [("S100OBG1", 4838000000)]


def test_watchlist_keeps_input_order_and_compares_only_reported_values():
    with financial_fixture() as conn:
        conn.execute("attach ':memory:' as edinet")
        conn.execute("""
            create table edinet.main.mart_company_financial_history as select * from mart_company_financial_history;
            create table edinet.main.mart_companies(sec_code varchar, edinet_code varchar);
            insert into edinet.main.mart_companies values ('69080', 'E02009'), ('130A0', 'E12345');
        """)
        sql = (PROJECT / "examples/financial_watchlist.sql").read_text(encoding="utf-8")
        sql = sql.replace("(1, '7203'), (2, '130A0')",
                          "(1, '6908'), (2, '130a0'), (3, '??'), (4, '9999'), (5, '69080')")
        sql = sql.replace("timezone('Asia/Tokyo', current_timestamp)", "timestamp '2026-10-07 10:00:00'")
        rows = conn.execute(sql).fetchall()
        assert [row[:5] for row in rows] == [
            (1, "6908", "69080", "found", "E02009"),
            (2, "130a0", "130A0", "no_financials", "E12345"),
            (3, "??", None, "invalid_code", None),
            (4, "9999", "99990", "unknown_code", None),
            (5, "69080", "69080", "found", "E02009"),
        ]
        financials = json.loads(rows[0][5])
        assert financials[0]["doc_id"] == "S100OBG1"
        corrections = {item["doc_id"]: item for item in json.loads(rows[0][6])}
        assert not corrections["S100Z566"]["available_at_cutoff"]
        assert not corrections["REVISED_AGAIN"]["available_at_cutoff"]
        assert corrections["WITHDRAWN"]["source_url"] is None
        assert corrections["S100Z566"]["ordinary_income_delta"] is None

        before_nondisclosure = sql.replace("2026-10-07 10:00:00", "2026-10-05 10:00:00")
        corrections = {
            item["doc_id"]: item for item in json.loads(conn.execute(before_nondisclosure).fetchone()[6])
        }
        assert corrections["S100Z566"]["ordinary_income_delta"] == -185000000
        assert corrections["S100Z566"]["total_assets_delta"] is None
        assert corrections["REVISED_AGAIN"]["ordinary_income_delta"] is None


def test_toyota_revenue_uses_consolidated_yen_not_segment_or_other_currency():
    with financial_fixture() as conn:
        conn.execute("""
            insert into stg_documents values
              ('S100Y8NY', '120', 'E02144', '1180301018771', null, '2025-04-01', '2026-03-31',
               '2026-06-10 09:00:00', null, '0', '0', null, '72030', 'トヨタ自動車', '2026-06-10');
            insert into stg_xbrl_facts values ('S100Y8NY', 'jpdei_cor:AccountingStandardsDEI', 'IFRS');
            insert into stg_financial_facts_by_document values
              ('S100Y8NY', '120', 'jpcrp030000-asr_E02144-000:TotalNetRevenuesIFRS', 'CurrentYearDuration', 'JPY', 50684952000000),
              ('S100Y8NY', '120', 'jpcrp030000-asr_E02144-000:TotalNetRevenuesIFRS', 'Prior1YearDuration', 'JPY', 48036704000000),
              ('S100Y8NY', '120', 'jpcrp030000-asr_E02144-000:TotalNetRevenuesIFRS', 'CurrentYearDuration_TestSegmentMember', 'JPY', 45865949000000),
              ('S100Y8NY', '120', 'jpcrp030000-asr_E02144-000:TotalNetRevenuesIFRS', 'CurrentYearDuration', 'USD', 1),
              ('S100Y8NY', '120', 'jpigp_cor:AssetsIFRS', 'CurrentYearInstant', 'JPY', 105522331000000);
        """)
        create_model(conn, "stg_annual_financials_by_document", "stg")
        create_model(conn, "mart_company_financials", "mart")
        assert conn.execute("""
            select revenue, revenue_growth from mart_company_financials where doc_id = 'S100Y8NY'
        """).fetchone() == (50684952000000, 0.0551)

        conn.execute("""
            insert into stg_financial_facts_by_document values
              ('S100Y8NY', '120', 'jpigp_cor:RevenueIFRS', 'CurrentYearDuration', 'JPY', 123);
        """)
        create_model(conn, "stg_annual_financials_by_document", "stg")
        assert conn.execute("""
            select revenue from stg_annual_financials_by_document where doc_id = 'S100Y8NY'
        """).fetchone() == (123,)
