"""EDINET 書類一覧 API 取得 + dbt build パイプライン。

書類一覧 API (documents.json) を日付単位で走査し、提出書類のメタデータを
fdl checkout の作業場の DuckLake カタログ (FDL_WORKING) の ``_source.documents`` に
書き込んでから dbt で変換する。公開は fdl commit / fdl push が担う (scripts/build.sh)。

差分更新:
- 未取得日のみ取得する（進捗を ``_source.fetch_progress`` に日単位で永続化し、
  CI が途中で切れても次回続きから再開する）。
- 直近ウィンドウ (RECENT_REFETCH_DAYS) は毎回再取得し、書類情報修正・取下げを
  取り込む。
"""

from __future__ import annotations

import json
import logging
import os
import sys
import zipfile
from collections.abc import Generator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import pyarrow as pa
from dbt.cli.main import dbtRunner


sys.path.append(str(Path(__file__).parent / "shared" / "scripts"))
import fdl_read  # noqa: E402  (shared/scripts/fdl_read.py)

from edinet import affiliates, taxonomy, xbrl
from edinet.xbrl_facts import parse_instance, parse_labels
from edinet.client import EdinetClient
from edinet.codelist import (
    COMPANY_FIELDS,
    FUND_FIELDS,
    fetch_company_master,
    fetch_fund_master,
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
logger.addHandler(logging.StreamHandler())

DOCUMENTS_TABLE = "edinet._source.documents"
PROGRESS_TABLE = "edinet._source.fetch_progress"
COMPANIES_TABLE = "edinet._source.companies"
FUNDS_TABLE = "edinet._source.funds"
XBRL_FACTS_TABLE = "edinet._source.xbrl_facts"
XBRL_CONTEXTS_TABLE = "edinet._source.xbrl_contexts"
XBRL_LABELS_TABLE = "edinet._source.xbrl_labels"
XBRL_NAMESPACES_TABLE = "edinet._source.xbrl_namespaces"
TAXONOMY_LABELS_TABLE = "edinet._source.taxonomy_labels"
XBRL_PROGRESS_TABLE = "edinet._source.xbrl_fetch_progress"
AFFILIATES_TABLE = "edinet._source.affiliated_entities"
CSV_FACTS_TABLE = "edinet._source.financial_facts"
XBRL_REOPENS_TABLE = "edinet._source.xbrl_confirmed_reopens"
XBRL_FILES_TABLE = "edinet._source.xbrl_files"

# 書類一覧 API results の項目（出力順）。_source には VARCHAR でそのまま保持し、
# 型付け・リネームは stg 層で行う（reinfolib と同じ方針）。
API_FIELDS = [
    "seqNumber",
    "docID",
    "edinetCode",
    "secCode",
    "JCN",
    "filerName",
    "fundCode",
    "ordinanceCode",
    "formCode",
    "docTypeCode",
    "periodStart",
    "periodEnd",
    "submitDateTime",
    "docDescription",
    "issuerEdinetCode",
    "subjectEdinetCode",
    "subsidiaryEdinetCode",
    "currentReportReason",
    "parentDocID",
    "opeDateTime",
    "withdrawalStatus",
    "docInfoEditStatus",
    "disclosureStatus",
    "xbrlFlag",
    "pdfFlag",
    "attachDocFlag",
    "englishDocFlag",
    "csvFlag",
    "legalStatus",
]

_ARROW_SCHEMA = pa.schema(
    [(f, pa.string()) for f in API_FIELDS] + [("_fetch_date", pa.date32())]
)

_COMPANIES_ARROW_SCHEMA = pa.schema(
    [(f, pa.string()) for f in COMPANY_FIELDS] + [("_fetched_at", pa.timestamp("us"))]
)

_FUNDS_ARROW_SCHEMA = pa.schema(
    [(f, pa.string()) for f in FUND_FIELDS] + [("_fetched_at", pa.timestamp("us"))]
)

_XBRL_PROGRESS_ARROW_SCHEMA = pa.schema(
    [
        ("doc_id", pa.string()),
        ("fetched_at", pa.timestamp("us")),
        ("row_count", pa.int32()),
        ("status", pa.string()),
    ]
)

_XBRL_FACTS_ARROW_SCHEMA = pa.schema(
    [
        ("doc_id", pa.string()),
        ("seq", pa.int32()),
        ("element_id", pa.string()),
        ("context_id", pa.string()),
        ("unit_id", pa.string()),
        ("decimals", pa.string()),
        ("is_nil", pa.bool_()),
        ("value", pa.string()),
        ("_fetched_at", pa.timestamp("us")),
    ]
)

_XBRL_CONTEXTS_ARROW_SCHEMA = pa.schema(
    [("doc_id", pa.string()), ("context_id", pa.string())]
    + [(f, pa.string()) for f in ("period_start", "period_end", "instant", "members")]
)

_LABEL_FIELDS = [("element_id", pa.string()), ("role", pa.string()), ("lang", pa.string()), ("label", pa.string())]
_XBRL_LABELS_ARROW_SCHEMA = pa.schema([("doc_id", pa.string()), *_LABEL_FIELDS])
_TAXONOMY_LABELS_ARROW_SCHEMA = pa.schema(
    [("release", pa.string()), ("namespace", pa.string()), ("file", pa.string()), *_LABEL_FIELDS]
)
_XBRL_NAMESPACES_ARROW_SCHEMA = pa.schema(
    [("doc_id", pa.string()), ("prefix", pa.string()), ("uri", pa.string())]
)

_AFFILIATES_ARROW_SCHEMA = pa.schema(
    [("doc_id", pa.string()), ("context_id", pa.string()), ("row_seq", pa.int32())]
    + [(f, pa.string()) for f in affiliates.FIELDS if f != "row_seq"]
)

# 閲覧可能期間は書類種別ごとに最長 10 年（縦覧 + 延長）。これより古い日付は
# 原則 0 件で返るため、既定の遡及開始日は約 10 年前に置く。環境変数で上書き可。
DEFAULT_BACKFILL_START = "2016-01-01"
RECENT_REFETCH_DAYS = 7

# 1 回の実行で取得する日数の上限。全期間バックフィル（約 3,800 日）を 1 回で
# 走らせると CI のジョブ上限を超え、push 前に打ち切られて永続化できない。
# 1 回あたりを上限内に収め、毎回 build + push まで完走させる。進捗は
# fetch_progress に永続化され、次回の fdl checkout で取り込まれるため、日次 cron で
# 数日かけて履歴が埋まる。未取得分は新しい日付から順に取得する。
DEFAULT_MAX_DATES_PER_RUN = 1000

# XBRL 本体 (type=1) を取る書類種別と 1 回の上限。ZIP は 1 件 0.6〜3MB で、4 秒間隔で
# 1000 件 = 約 1.5 時間。過去分（約 10 万件）は日次の実行で新しい順に埋まる
DEFAULT_XBRL_DOC_TYPES = "120,130,160"
DEFAULT_MAX_XBRL_DOCS_PER_RUN = 1000
# 何書類分をまとめて 1 トランザクションでコミットするか。1 書類ごとの COMMIT を
# 避け DuckLake のスナップショット/Parquet ファイル数を抑える。
XBRL_BATCH_SIZE = 50
# 進捗表を読むときに 1 文で読むデータファイルの本数
PROGRESS_READ_BATCH_FILES = 500
# 関係会社を作り直すときに 1 文で読む書類の数
REPARSE_BATCH_DOCS = 5000


@contextmanager
def _ducklake_connect() -> Generator[duckdb.DuckDBPyConnection]:
    """fdl checkout の作業場の DuckLake をアタッチした新規 DuckDB セッションを開く。

    shared/scripts/build-fdl.sh が渡す環境変数（作業場のカタログ ``FDL_WORKING`` と
    新しいデータファイルの置き場 ``FDL_DATA_PATH``）を使う。置き場が公開ストレージの
    ``data/`` のときは、build-fdl.sh が鍵を取り直す DuckDB の永続 secret を作っているので、
    この接続でも期限が切れるたびに取り直される。
    """
    catalog_path = os.environ["FDL_WORKING"]
    data_url = os.environ["FDL_DATA_PATH"]
    # ビルドが公開ストレージを読むときの名乗り。build-fdl.sh が queria-build として
    # 渡す。profiles.yml の config_options と同じ値を、こちらのセッションにも通す。
    # このデータセットは取り込みを dbt ではなくこの接続で行うので、ここが抜けると
    # 読み書きの大半が匿名のまま出ていき、data.queria.io の利用統計に自分のビルドが
    # 利用者として混ざる。接続を開くときにしか決められない設定なので config= で渡す
    conn = duckdb.connect(
        ":memory:",
        config={"custom_user_agent": os.environ.get("QUERIA_USER_AGENT", "")},
    )
    try:
        conn.execute("INSTALL ducklake; LOAD ducklake;")
        conn.execute("INSTALL sqlite; LOAD sqlite;")
        conn.execute("INSTALL httpfs; LOAD httpfs;")
        # 永続 secret の credential_chain はこの拡張にある
        conn.execute("INSTALL aws; LOAD aws;")
        # profiles.yml と同じ。既定の 30 秒だと、大きなテーブルの読み込みが途中で切れる
        conn.execute("SET http_timeout = 300; SET http_retries = 5;")
        # 公開中のデータファイルをリポジトリのトークン付きで読む。main にまだ入って
        # いない apply のバージョンのファイルは、トークンが無いと 404 になる
        fdl_read.refresh(conn)
        conn.execute(
            f"ATTACH 'ducklake:{catalog_path}' AS edinet "
            f"(DATA_PATH '{data_url}', OVERRIDE_DATA_PATH true, "
            f"DATA_INLINING_ROW_LIMIT 0, META_TYPE 'sqlite', "
            f"META_JOURNAL_MODE 'WAL', BUSY_TIMEOUT 5000)"
        )
        yield conn
    finally:
        conn.close()


STEPS = ("ingest", "build")


def steps(argv: list[str]) -> list[str]:
    """``python main.py [ingest] [build]``。省くと両方を順に流す。

    取得後は書類の公開状況を反映したモデルまで作り直す。
    """
    unknown = [a for a in argv if a not in STEPS]
    if unknown:
        raise SystemExit(f"unknown step: {' '.join(unknown)} (choose from {', '.join(STEPS)})")
    return [s for s in STEPS if s in argv] if argv else list(STEPS)


def main() -> None:
    target = os.environ.get("DBT_TARGET", "default")
    chosen = steps(sys.argv[1:])
    if "ingest" in chosen:
        ingest()
    else:
        refresh_taxonomy()
    # 書類の公開状態と、materialized table の内容を同じバージョンで更新する。
    run_dbt(DBT_BUILD, target)


def refresh_taxonomy() -> None:
    with _ducklake_connect() as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS edinet._source")
        _ensure_xbrl_tables(conn)
        _prepare_unavailable_documents(conn)
        purge_unavailable_contents(conn)
        ingest_taxonomy(conn)


def ingest() -> None:
    api_key = os.environ["EDINET_API_KEY"]
    rate = float(os.environ.get("EDINET_RATE_LIMIT_SECONDS", "4"))
    start = date.fromisoformat(
        os.environ.get("EDINET_BACKFILL_START", DEFAULT_BACKFILL_START)
    )
    end = date.today()

    client = EdinetClient(api_key, rate_limit_seconds=rate)
    with _ducklake_connect() as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS edinet._source")
        _ensure_tables(conn)
        _ensure_xbrl_tables(conn)
        targets = _dates_to_fetch(conn, start, end)
        logger.info("fetch %d dates (%s 〜 %s)", len(targets), start, end)
        ingest_documents(conn, client, targets)
        fdl_read.refresh(conn)
        _prepare_unavailable_documents(conn)
        purge_unavailable_contents(conn)
        ingest_companies(conn)
        ingest_funds(conn)
        xbrl_doc_ids = _xbrl_docs_to_fetch(conn)
        logger.info("fetch XBRL for %d docs", len(xbrl_doc_ids))
        reopens = dict(conn.execute("SELECT doc_id, reopened_at FROM _edinet_reopens_to_check").fetchall())
        ingest_xbrl(conn, client, xbrl_doc_ids, reopens=reopens)
        fdl_read.refresh(conn)
        ingest_taxonomy(conn)
        if os.environ.get("EDINET_REPARSE_AFFILIATES") == "1":
            reparse_affiliates(conn)


DBT_BUILD: tuple[tuple[str, ...], ...] = (
    ("seed",),
    ("run",),
    # 取り込みの抜け（タクソノミの新しい公表・相対年度の命名・項目名）を見つけるテスト。
    # 落ちたら公開しない
    (
        "test",
        "--select",
        "xbrl_namespaces_have_taxonomy",
        "stg_financial_facts_labels_present",
        "stg_financial_facts_relative_year_known",
        "mart_company_financial_history_unique_document",
    ),
    ("docs", "generate"),
)


def run_dbt(commands: tuple[tuple[str, ...], ...], target: str) -> None:
    """``dbt deps`` のあとに、``commands`` を ``--target`` 付きで順に流す。"""
    dbt = dbtRunner()
    for args in (["deps"], *([*cmd, "--target", target] for cmd in commands)):
        if not dbt.invoke(args).success:
            raise SystemExit(f"dbt {' '.join(args)} failed")


def ingest_documents(
    conn: duckdb.DuckDBPyConnection,
    client: EdinetClient,
    targets: list[date],
) -> None:
    """対象日ごとに書類一覧を取得し、日単位で upsert + 進捗永続化する。"""
    total = len(targets)
    for i, d in enumerate(targets, 1):
        # 1 時間を超える取り込みでも読み取りのトークンが切れないよう、トランザクションの外で張り直す
        fdl_read.refresh(conn)
        results = client.get_documents(d.isoformat())
        _write_date(conn, d, results)
        if i % 50 == 0 or i == total:
            n = conn.execute(f"SELECT count(*) FROM {DOCUMENTS_TABLE}").fetchone()[0]
            logger.info("  %d/%d dates (last=%s, total rows=%d)", i, total, d, n)


def ingest_companies(conn: duckdb.DuckDBPyConnection) -> None:
    """EDINETコードリスト（提出者マスタ）を全件スナップショットで置き換える。"""
    rows = fetch_company_master()
    _replace_snapshot(conn, COMPANIES_TABLE, rows, _COMPANIES_ARROW_SCHEMA)
    logger.info("companies snapshot: %d rows", len(rows))


def ingest_funds(conn: duckdb.DuckDBPyConnection) -> None:
    """ファンドコードリスト（ファンドマスタ）を全件スナップショットで置き換える。"""
    rows = fetch_fund_master()
    _replace_snapshot(conn, FUNDS_TABLE, rows, _FUNDS_ARROW_SCHEMA)
    logger.info("funds snapshot: %d rows", len(rows))


AFFILIATES_ELEMENT = "jpcrp_cor:OverviewOfAffiliatedEntitiesTextBlock"


def _affiliate_rows(doc_id: str, facts: list[dict]) -> list[dict]:
    """関係会社の状況のテキストブロックを 1 社 1 行に分ける。"""
    return [
        {"doc_id": doc_id, "context_id": f["context_id"], **row}
        for f in facts
        if f["element_id"] == AFFILIATES_ELEMENT and f["value"]
        for row in affiliates.parse_affiliated_entities(f["value"])
    ]


def _read_xbrl(doc_id: str, raw: bytes | None, now: datetime) -> dict[str, list[dict]]:
    """type=1 の ZIP を、値・context・会社のラベル・関係会社の行に分ける。"""
    instance = xbrl.instance_from_zip(raw) if raw else None
    if instance is None:
        return {"facts": [], "contexts": [], "labels": [], "namespaces": [], "affiliates": []}
    namespaces, contexts, facts = parse_instance(instance)
    fact_rows = [
        {
            "doc_id": doc_id,
            "seq": seq,
            "element_id": f.element_id,
            "context_id": f.context_id,
            "unit_id": f.unit_id,
            "decimals": f.decimals,
            "is_nil": f.is_nil,
            # テキストブロックの HTML は表の構造に要らない属性を外して持つ
            "value": xbrl.clean_html(f.value) if f.value and f.element_id.endswith("TextBlock") else f.value,
            "_fetched_at": now,
        }
        for seq, f in enumerate(facts)
    ]
    return {
        "facts": fact_rows,
        "contexts": [
            {
                "doc_id": doc_id,
                "context_id": cid,
                "period_start": c.start,
                "period_end": c.end,
                "instant": c.instant,
                "members": json.dumps([list(m) for m in c.members]) if c.members else None,
            }
            for cid, c in contexts.items()
        ],
        "labels": [
            {"doc_id": doc_id, "element_id": e, "role": r, "lang": lang, "label": text}
            for lab in xbrl.label_files_from_zip(raw)
            for e, r, lang, text in parse_labels(lab)
        ],
        "namespaces": [{"doc_id": doc_id, "prefix": p, "uri": u} for p, u in namespaces.items()],
        "affiliates": _affiliate_rows(doc_id, fact_rows),
    }


_XBRL_TABLES = (
    ("facts", XBRL_FACTS_TABLE, _XBRL_FACTS_ARROW_SCHEMA),
    ("contexts", XBRL_CONTEXTS_TABLE, _XBRL_CONTEXTS_ARROW_SCHEMA),
    ("labels", XBRL_LABELS_TABLE, _XBRL_LABELS_ARROW_SCHEMA),
    ("namespaces", XBRL_NAMESPACES_TABLE, _XBRL_NAMESPACES_ARROW_SCHEMA),
    ("affiliates", AFFILIATES_TABLE, _AFFILIATES_ARROW_SCHEMA),
    ("progress", XBRL_PROGRESS_TABLE, _XBRL_PROGRESS_ARROW_SCHEMA),
)


def fetch_deadline(until: str | None, start: datetime) -> datetime | None:
    """``HH:MM`` を、``start`` の後で最初に来るその時刻にする。

    夜間だけ取得するとき（20 時に始めて 5 時に取得をやめる）に使う。取得をやめたあとに
    dbt と公開が走るので、その時間を見込んだ時刻を渡す。
    """
    if not until:
        return None
    t = datetime.combine(start.date(), datetime.strptime(until, "%H:%M").time())
    return t if t > start else t + timedelta(days=1)


def ingest_xbrl(
    conn: duckdb.DuckDBPyConnection,
    client: EdinetClient,
    doc_ids: list[str],
    *,
    reopens: dict[str, str] | None = None,
) -> None:
    """XBRL 本体 (type=1) を取り、値・context・会社のラベルと関係会社の表を入れる。

    ZIP 本体はメモリで読み、ファイルやアセットとして保存しない。

    値はインスタンスに書かれたまま入れ、項目名や相対年度は dbt で付ける。
    テキストブロックの HTML も値として残すので、関係会社の読み方を直したときは
    取り直さずに ``reparse_affiliates`` で作り直せる。

    ``XBRL_BATCH_SIZE`` 書類ごとに 1 トランザクションでまとめて DELETE→INSERT する
    （1 書類ごとの COMMIT を避け DuckLake のスナップショット/ファイル数を抑える）。
    """
    total = len(doc_ids)
    batch: dict[str, list[dict]] = {key: [] for key, _, _ in _XBRL_TABLES}
    docs: list[str] = []

    def flush() -> None:
        if not docs:
            return
        ph = ", ".join("?" for _ in docs)
        fdl_read.refresh(conn)
        conn.execute("BEGIN")
        for key, table, schema in _XBRL_TABLES:
            conn.execute(f"DELETE FROM {table} WHERE doc_id IN ({ph})", docs)
            if batch[key]:
                conn.register("_batch", pa.Table.from_pylist(batch[key], schema=schema))
                conn.execute(f"INSERT INTO {table} SELECT * FROM _batch")
                conn.unregister("_batch")
        confirmed = [
            (row["doc_id"], reopens[row["doc_id"]])
            for row in batch["progress"]
            if reopens and row["row_count"] and row["doc_id"] in reopens
        ]
        if confirmed:
            conn.execute(
                f"DELETE FROM {XBRL_REOPENS_TABLE} WHERE doc_id IN (SELECT unnest(?))",
                [[doc_id for doc_id, _ in confirmed]],
            )
            conn.executemany(f"INSERT INTO {XBRL_REOPENS_TABLE} VALUES (?, ?)", confirmed)
        conn.execute("COMMIT")
        for rows in batch.values():
            rows.clear()
        docs.clear()

    until = fetch_deadline(os.environ.get("EDINET_FETCH_UNTIL"), datetime.now())
    for i, doc_id in enumerate(doc_ids, 1):
        if until is not None and datetime.now() >= until:
            logger.info("  stop at %s (EDINET_FETCH_UNTIL), %d/%d docs", until, i - 1, total)
            break
        now = datetime.now()
        raw = client.get_document_xbrl(doc_id)
        read = _read_xbrl(doc_id, raw, now)
        for key, rows in read.items():
            batch[key].extend(rows)
        n = len(read["facts"])
        batch["progress"].append(
            {"doc_id": doc_id, "fetched_at": now, "row_count": n, "status": "done" if n else "empty"}
        )
        docs.append(doc_id)
        if len(docs) >= XBRL_BATCH_SIZE:
            flush()
            logger.info("  %d/%d docs (XBRL)", i, total)
    flush()


def reparse_affiliates(conn: duckdb.DuckDBPyConnection) -> None:
    """保存済みの HTML から関係会社の表を全件作り直す（読み方を直したとき用）。

    値の表は大きいので、書類を束ごとに読む。
    """
    doc_ids = _fetched_doc_ids(conn, "xbrl_fetch_progress")["doc_id"].to_pylist()
    found: list[tuple] = []
    for start in range(0, len(doc_ids), REPARSE_BATCH_DOCS):
        # 値の表を全件読むので 1 時間を超えることがある。束ごとにトランザクションの外で張り直す
        fdl_read.refresh(conn)
        conn.register("_docs", pa.table({"doc_id": doc_ids[start : start + REPARSE_BATCH_DOCS]}))
        found += conn.execute(
            f"SELECT f.doc_id, f.element_id, f.context_id, f.value FROM {XBRL_FACTS_TABLE} AS f "
            "JOIN _docs USING (doc_id) WHERE f.element_id = ?",
            [AFFILIATES_ELEMENT],
        ).fetchall()
        conn.unregister("_docs")
    rows = [
        row
        for doc_id, element_id, context_id, value in found
        for row in _affiliate_rows(doc_id, [{"element_id": element_id, "context_id": context_id, "value": value}])
    ]
    conn.execute("BEGIN")
    conn.execute(f"DELETE FROM {AFFILIATES_TABLE}")
    if rows:
        conn.register("_batch", pa.Table.from_pylist(rows, schema=_AFFILIATES_ARROW_SCHEMA))
        conn.execute(f"INSERT INTO {AFFILIATES_TABLE} SELECT * FROM _batch")
        conn.unregister("_batch")
    conn.execute("COMMIT")
    logger.info("reparsed affiliated entities: %d rows from %d docs", len(rows), len(found))


def ingest_taxonomy(conn: duckdb.DuckDBPyConnection) -> None:
    """金融庁が公表したタクソノミのうち、まだ入れていない年版のラベルを入れる。

    公表ページや ZIP を読めないときはその年版を飛ばし、次の実行で取り直す
    （ラベルの抜けは dbt のテストが見つける）。
    """
    have = {r[0] for r in conn.execute(f"SELECT DISTINCT release FROM {TAXONOMY_LABELS_TABLE}").fetchall()}
    try:
        releases = taxonomy.list_releases(skip=have)
    except OSError as e:
        logger.warning("taxonomy: release list unavailable (%s)", e)
        return
    for release, url in releases:
        try:
            labels = taxonomy.release_labels(taxonomy.fetch(url))
        except (OSError, zipfile.BadZipFile) as e:
            logger.warning("taxonomy %s: unavailable (%s)", release, e)
            continue
        rows = [
            {"release": release, "namespace": ns, "file": f, "element_id": e, "role": r, "lang": lang, "label": text}
            for ns, f, e, r, lang, text in labels
        ]
        if not rows:
            logger.warning("taxonomy %s: no labels found in %s", release, url)
        conn.execute("BEGIN")
        conn.register("_batch", pa.Table.from_pylist(rows, schema=_TAXONOMY_LABELS_ARROW_SCHEMA))
        conn.execute(f"INSERT INTO {TAXONOMY_LABELS_TABLE} SELECT * FROM _batch")
        conn.unregister("_batch")
        conn.execute("COMMIT")
        logger.info("taxonomy %s: %d labels", release, len(rows))


def _prepare_unavailable_documents(conn: duckdb.DuckDBPyConnection) -> None:
    """現在の一覧に取下げ・不開示の通知がある文書と子書類を集める。"""
    conn.execute(f"""
        CREATE OR REPLACE TEMP TABLE _unavailable_edinet_docs AS
        WITH RECURSIVE documents AS (SELECT * FROM {DOCUMENTS_TABLE}),
        affected(doc_id) AS (
            SELECT doc_id
            FROM (
                SELECT "docID" AS doc_id FROM documents
                WHERE "withdrawalStatus" = '2' OR "disclosureStatus" = '2'
                UNION
                SELECT "parentDocID" FROM documents WHERE "withdrawalStatus" = '1'
                UNION
                SELECT "docID" FROM documents
                WHERE "disclosureStatus" IN ('1', '3')
                GROUP BY "docID"
                HAVING coalesce(
                    max("opeDateTime") FILTER (WHERE "disclosureStatus" = '1') >
                    max("opeDateTime") FILTER (WHERE "disclosureStatus" = '3'),
                    count(*) FILTER (WHERE "disclosureStatus" = '1') > 0
                      AND count(*) FILTER (WHERE "disclosureStatus" = '3') = 0
                )
            ) WHERE doc_id IS NOT NULL
            UNION
            SELECT d."docID" FROM documents AS d
            JOIN affected AS a ON a.doc_id = d."parentDocID"
            WHERE d."docID" IS NOT NULL AND d."withdrawalStatus" <> '1'
        )
        SELECT doc_id FROM affected
    """)
    # 開始と解除を同時に知った場合も、解除前に取得した本文を使い続けない。
    conn.execute(f"""
        CREATE OR REPLACE TEMP TABLE _edinet_reopens_to_check AS
        WITH RECURSIVE documents AS (SELECT * FROM {DOCUMENTS_TABLE}),
        restored(doc_id, reopened_at) AS (
            SELECT "docID", "opeDateTime" FROM documents
            WHERE "disclosureStatus" = '3' AND "opeDateTime" IS NOT NULL AND "docID" IS NOT NULL
            UNION
            SELECT d."docID", r.reopened_at FROM documents AS d
            JOIN restored AS r ON r.doc_id = d."parentDocID"
            WHERE d."docID" IS NOT NULL AND d."withdrawalStatus" <> '1'
        ),
        latest AS (SELECT doc_id, max(reopened_at) AS reopened_at FROM restored GROUP BY doc_id)
        SELECT l.doc_id, l.reopened_at FROM latest AS l
        WHERE NOT EXISTS (
            SELECT 1 FROM {XBRL_REOPENS_TABLE} AS c
            WHERE c.doc_id = l.doc_id AND c.reopened_at = l.reopened_at
        )
    """)


def purge_unavailable_contents(conn: duckdb.DuckDBPyConnection) -> None:
    """新版のデータファイルから文書由来の内容を取り除く。旧版は FDL で別途撤回する。"""
    to_remove = "SELECT doc_id FROM _unavailable_edinet_docs UNION SELECT doc_id FROM _edinet_reopens_to_check"
    if not conn.execute(f"SELECT count(*) FROM ({to_remove})").fetchone()[0]:
        return
    tables = (CSV_FACTS_TABLE, XBRL_FILES_TABLE, *(table for _, table, _ in _XBRL_TABLES))
    fdl_read.refresh(conn)
    conn.execute("BEGIN")
    try:
        for table in tables:
            logger.info("checking document rows in %s", table)
            deleted = conn.execute(f"""
                DELETE FROM {table}
                WHERE doc_id IN ({to_remove})
            """).fetchone()[0]
            if deleted:
                logger.info("removed %d rows from %s", deleted, table)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise

    # Rewrite sees committed delete vectors. Recheck all affected tables so a retry
    # also finishes a rewrite interrupted after the transaction committed.
    for table in tables:
        table_name = table.rsplit(".", 1)[1]
        deleted_files = f"""
            SELECT count(*) FROM ducklake_list_files('edinet', '{table_name}', schema => '_source')
            WHERE delete_file IS NOT NULL
        """
        if conn.execute(deleted_files).fetchone()[0]:
            fdl_read.refresh(conn)
            conn.execute(f"""
                CALL ducklake_rewrite_data_files(
                    'edinet', '{table_name}', schema => '_source', delete_threshold => 0.0
                )
            """).fetchall()
            if conn.execute(deleted_files).fetchone()[0]:
                raise RuntimeError(f"unrewritten delete files remain in {table}")


def _xbrl_docs_to_fetch(conn: duckdb.DuckDBPyConnection) -> list[str]:
    """現在公開されている未取得の XBRL を、提出日時の新しい順に返す。"""
    doc_types = [
        t.strip()
        for t in os.environ.get("EDINET_XBRL_DOC_TYPES", DEFAULT_XBRL_DOC_TYPES).split(",")
        if t.strip()
    ]
    if not doc_types:
        return []
    cap = int(
        os.environ.get("EDINET_MAX_XBRL_DOCS_PER_RUN", str(DEFAULT_MAX_XBRL_DOCS_PER_RUN))
    )
    ph = ", ".join("?" for _ in doc_types)
    conn.register("_fetched", _fetched_doc_ids(conn, "xbrl_fetch_progress"))
    try:
        rows = conn.execute(
            f"""
            SELECT d."docID"
            FROM {DOCUMENTS_TABLE} AS d
            LEFT JOIN _fetched AS p ON d."docID" = p.doc_id
            WHERE d."docTypeCode" IN ({ph})
              AND d."xbrlFlag" = '1'
              AND d."withdrawalStatus" = '0'
              AND (d."docTypeCode" <> '130' OR d."parentDocID" IS NOT NULL)
              AND NOT EXISTS (
                  SELECT 1 FROM _unavailable_edinet_docs AS u WHERE u.doc_id = d."docID"
              )
              AND p.doc_id IS NULL
            GROUP BY d."docID"
            ORDER BY max(d."submitDateTime") DESC, d."docID"
            LIMIT ?
            """,
            [*doc_types, cap],
        ).fetchall()
    finally:
        conn.unregister("_fetched")
    return [row[0] for row in rows]


def _fetched_doc_ids(
    conn: duckdb.DuckDBPyConnection,
    table: str,
    where: str = "true",
) -> pa.Table:
    """進捗表に登録済みの doc_id を、データファイルを束ごとに読んで返す。

    進捗表は小さなファイルが数万本に分かれていて、1 本のクエリで全件読むと
    1 時間を超えるので、束ごとに読む。

    削除ファイルは見ない。この表の DELETE は同じトランザクションで同じ doc_id を
    入れ直すときだけなので、データファイルの doc_id の和集合が表の doc_id と一致する。
    """
    files = [
        r[0]
        for r in conn.execute(
            "SELECT data_file FROM ducklake_list_files("
            f"'edinet', '{table}', schema => '_source')"
        ).fetchall()
    ]
    logger.info("%s: %d files", table, len(files))
    seen: set[str] = set()
    for start in range(0, len(files), PROGRESS_READ_BATCH_FILES):
        batch = files[start : start + PROGRESS_READ_BATCH_FILES]
        rows = conn.execute(
            f"SELECT DISTINCT doc_id FROM read_parquet(?) WHERE {where}", [batch]
        ).fetchall()
        seen.update(r[0] for r in rows)
    return pa.table({"doc_id": pa.array(sorted(seen), pa.string())})


def _replace_snapshot(
    conn: duckdb.DuckDBPyConnection,
    table: str,
    rows: list[dict],
    schema: pa.Schema,
) -> None:
    """小さな全件 CSV を 1 トランザクションで全件 DELETE → INSERT する。

    日付単位の差分は持たず、毎回最新スナップショットに置き換える。
    """
    fetched_at = datetime.now()
    for r in rows:
        r["_fetched_at"] = fetched_at
    conn.execute("BEGIN")
    conn.execute(f"DELETE FROM {table}")
    if rows:
        conn.register("_snapshot", pa.Table.from_pylist(rows, schema=schema))
        conn.execute(f"INSERT INTO {table} SELECT * FROM _snapshot")
        conn.unregister("_snapshot")
    conn.execute("COMMIT")


def _ensure_tables(conn: duckdb.DuckDBPyConnection) -> None:
    cols = ", ".join(f'"{f}" VARCHAR' for f in API_FIELDS)
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {DOCUMENTS_TABLE} ({cols}, _fetch_date DATE)"
    )
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {PROGRESS_TABLE} "
        "(fetch_date DATE, fetched_at TIMESTAMP, doc_count INTEGER)"
    )
    company_cols = ", ".join(f'"{f}" VARCHAR' for f in COMPANY_FIELDS)
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {COMPANIES_TABLE} "
        f"({company_cols}, _fetched_at TIMESTAMP)"
    )
    fund_cols = ", ".join(f'"{f}" VARCHAR' for f in FUND_FIELDS)
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {FUNDS_TABLE} ({fund_cols}, _fetched_at TIMESTAMP)"
    )


def _ensure_xbrl_tables(conn: duckdb.DuckDBPyConnection) -> None:
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {XBRL_FACTS_TABLE} "
        "(doc_id VARCHAR, seq INTEGER, element_id VARCHAR, context_id VARCHAR, unit_id VARCHAR, "
        "decimals VARCHAR, is_nil BOOLEAN, value VARCHAR, _fetched_at TIMESTAMP)"
    )
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {XBRL_CONTEXTS_TABLE} "
        "(doc_id VARCHAR, context_id VARCHAR, period_start VARCHAR, period_end VARCHAR, "
        "instant VARCHAR, members VARCHAR)"
    )
    labels = "element_id VARCHAR, role VARCHAR, lang VARCHAR, label VARCHAR"
    conn.execute(f"CREATE TABLE IF NOT EXISTS {XBRL_LABELS_TABLE} (doc_id VARCHAR, {labels})")
    conn.execute(f"CREATE TABLE IF NOT EXISTS {TAXONOMY_LABELS_TABLE} (release VARCHAR, namespace VARCHAR, file VARCHAR, {labels})")
    conn.execute(f"CREATE TABLE IF NOT EXISTS {XBRL_NAMESPACES_TABLE} (doc_id VARCHAR, prefix VARCHAR, uri VARCHAR)")
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {XBRL_PROGRESS_TABLE} "
        "(doc_id VARCHAR, fetched_at TIMESTAMP, row_count INTEGER, status VARCHAR)"
    )
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {XBRL_FILES_TABLE} "
        "(doc_id VARCHAR, sha256 VARCHAR, bytes BIGINT, fetched_at TIMESTAMP)"
    )
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {XBRL_REOPENS_TABLE} (doc_id VARCHAR, reopened_at VARCHAR)"
    )
    cols = ", ".join(f"{f} VARCHAR" for f in affiliates.FIELDS if f != "row_seq")
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {AFFILIATES_TABLE} "
        f"(doc_id VARCHAR, context_id VARCHAR, row_seq INTEGER, {cols})"
    )


def _dates_to_fetch(
    conn: duckdb.DuckDBPyConnection, start: date, end: date
) -> list[date]:
    """直近ウィンドウ（毎回再取得）+ 未取得のバックログ（新しい日付優先、上限あり）を昇順で返す。

    1 回の実行を ``EDINET_MAX_DATES_PER_RUN`` 日以内に収め、毎回 build + push まで
    完走させる。直近ウィンドウは書類情報修正・取下げの取り込みのため常に再取得し、
    残り枠で未取得のバックログを新しい日付から埋める。
    """
    done = _fetched_dates(conn)
    cap = int(os.environ.get("EDINET_MAX_DATES_PER_RUN", str(DEFAULT_MAX_DATES_PER_RUN)))
    recent_floor = max(start, end - timedelta(days=RECENT_REFETCH_DAYS - 1))

    recent: list[date] = []
    d = recent_floor
    while d <= end:
        recent.append(d)
        d += timedelta(days=1)

    backlog: list[date] = []  # 新しい日付から順に未取得日を集める
    d = recent_floor - timedelta(days=1)
    while d >= start:
        if d not in done:
            backlog.append(d)
        d -= timedelta(days=1)

    remaining = max(0, cap - len(recent))
    return sorted(set(recent + backlog[:remaining]))


def _fetched_dates(conn: duckdb.DuckDBPyConnection) -> set[date]:
    try:
        return {
            row[0]
            for row in conn.execute(
                f"SELECT fetch_date FROM {PROGRESS_TABLE}"
            ).fetchall()
        }
    except duckdb.CatalogException:
        return set()


def _write_date(
    conn: duckdb.DuckDBPyConnection, d: date, results: list[dict]
) -> None:
    """1 日分の書類一覧を 1 トランザクションで置き換え、進捗を記録する。"""
    rows = [_normalize(r, d) for r in results]
    conn.execute("BEGIN")
    conn.execute(f"DELETE FROM {DOCUMENTS_TABLE} WHERE _fetch_date = ?", [d])
    if rows:
        conn.register("_batch", pa.Table.from_pylist(rows, schema=_ARROW_SCHEMA))
        conn.execute(f"INSERT INTO {DOCUMENTS_TABLE} SELECT * FROM _batch")
        conn.unregister("_batch")
    conn.execute(f"DELETE FROM {PROGRESS_TABLE} WHERE fetch_date = ?", [d])
    conn.execute(
        f"INSERT INTO {PROGRESS_TABLE} VALUES (?, ?, ?)",
        [d, datetime.now(), len(rows)],
    )
    conn.execute("COMMIT")


def _normalize(row: dict, d: date) -> dict:
    """API の 1 件を _source.documents の行 dict に変換する（全項目 VARCHAR）。"""
    out: dict[str, object] = {
        f: (None if row.get(f) is None else str(row.get(f))) for f in API_FIELDS
    }
    out["_fetch_date"] = d
    return out


if __name__ == "__main__":
    main()
