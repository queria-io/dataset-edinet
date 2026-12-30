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

import hashlib
import json
import logging
import os
import sys
import tempfile
import time
import zipfile
from collections.abc import Generator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import edinet_client
import pyarrow as pa
from dbt.cli.main import dbtRunner
from fdl.stores import StoreError, open_store


sys.path.append(str(Path(__file__).parent / "shared" / "scripts"))
import fdl_read  # noqa: E402  (shared/scripts/fdl_read.py)

from edinet import affiliates, recovery, text_tables
from edinet.html_table import clean_html
from edinet.zip_restore import original_zip

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
logger.addHandler(logging.StreamHandler())

USER_AGENT = "queria-dataset-edinet/1.0"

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
# 保存済みの結果を作った読み取りの番号（name ごとに 1 行）
PARSER_VERSIONS_TABLE = "edinet._source.parser_versions"
TEXT_TABLES_TABLE = "edinet._source.text_block_tables"
XBRL_FILES_TABLE = "edinet._source.xbrl_files"
XBRL_ASSETS_TABLE = "edinet._source.xbrl_assets"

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
    [(f, pa.string()) for f in edinet_client.COMPANY_FIELDS] + [("_fetched_at", pa.timestamp("us"))]
)

_FUNDS_ARROW_SCHEMA = pa.schema(
    [(f, pa.string()) for f in edinet_client.FUND_FIELDS] + [("_fetched_at", pa.timestamp("us"))]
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

_XBRL_FILES_ARROW_SCHEMA = pa.schema(
    [("doc_id", pa.string()), ("sha256", pa.string()), ("bytes", pa.int64()), ("fetched_at", pa.timestamp("us"))]
)

_AFFILIATES_ARROW_SCHEMA = pa.schema(
    [("doc_id", pa.string()), ("context_id", pa.string()), ("row_seq", pa.int32())]
    + [(f, pa.string()) for f in affiliates.FIELDS if f != "row_seq"]
)

_TEXT_TABLES_ARROW_SCHEMA = pa.schema(
    [
        ("doc_id", pa.string()),
        ("element_id", pa.string()),
        ("context_id", pa.string()),
        ("table_seq", pa.int32()),
        ("row_seq", pa.int32()),
        ("section", pa.string()),
        ("unit", pa.string()),
        ("headers", pa.string()),
        ("cells", pa.string()),
    ]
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

    取り込みとビルドを別々に公開できるようにする。ビルドやテストが落ちても、
    取り込みだけを先に公開しておけば、同じ書類を取り直さずに済む。
    """
    unknown = [a for a in argv if a not in STEPS]
    if unknown:
        raise SystemExit(f"unknown step: {' '.join(unknown)} (choose from {', '.join(STEPS)})")
    return [s for s in STEPS if s in argv] if argv else list(STEPS)


def api_client() -> edinet_client.Client:
    return edinet_client.Client(
        os.environ["EDINET_API_KEY"],
        interval=float(os.environ.get("EDINET_RATE_LIMIT_SECONDS", "4")),
        user_agent=USER_AGENT,
    )


def main() -> None:
    target = os.environ.get("DBT_TARGET", "default")
    if sys.argv[1:] == ["restore-zips"]:
        folder = xbrl_dir()
        if folder is None:
            raise SystemExit("set EDINET_XBRL_DIR")
        client = api_client()
        with _ducklake_connect() as conn:
            _ensure_xbrl_tables(conn)
            drop_pushed_zips(conn, folder)
            restore_zips(
                conn, client, folder,
                int(os.environ.get("EDINET_RESTORE_ZIPS", "10")),
                os.environ.get("EDINET_RESTORE_AFTER", ""),
            )
        run_dbt(ZIP_BUILD, target)
        link_assets(folder)
        return
    chosen = steps(sys.argv[1:])
    if "ingest" in chosen:
        ingest()
    # 取り込みだけでも ZIP の参照を更新し、全モデルの SQL をコンパイルする。fdl commit に渡す
    # 記述のテーブルの SQL は target/manifest.json の compiled_code から足す
    # (shared/scripts/dbt_lineage.py) ので、無いとそのバージョンから SQL と依存先が消える
    if "build" not in chosen:
        run_dbt(ZIP_BUILD, target)
    if "build" in chosen:
        # ビルドだけを流すときも、新しく公表されたタクソノミは先に入れる。
        # 入れないと xbrl_namespaces_have_taxonomy が落ち続け、取り込みの側で入れるまで直らない
        if "ingest" not in chosen:
            refresh_taxonomy()
        run_dbt(DBT_BUILD, target)
    link_assets(xbrl_dir())


def refresh_taxonomy() -> None:
    with _ducklake_connect() as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS edinet._source")
        _ensure_xbrl_tables(conn)
        ingest_taxonomy(conn)


def ingest() -> None:
    client = api_client()
    start = date.fromisoformat(
        os.environ.get("EDINET_BACKFILL_START", DEFAULT_BACKFILL_START)
    )
    end = date.today()

    with _ducklake_connect() as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS edinet._source")
        _ensure_tables(conn)
        _ensure_xbrl_tables(conn)
        targets = _dates_to_fetch(conn, start, end)
        logger.info("fetch %d dates (%s 〜 %s)", len(targets), start, end)
        ingest_documents(conn, client, targets)
        fdl_read.refresh(conn)
        ingest_companies(conn)
        ingest_funds(conn)
        folder = xbrl_dir()
        if folder is not None:
            drop_pushed_zips(conn, folder)
            recover_zips(conn, client, folder)
        # 表を足したばかりで空なら、取得済みの書類の HTML から作る（新しく取る書類が入る前に見る）
        backfill_text_tables = _is_empty(conn, TEXT_TABLES_TABLE)
        xbrl_doc_ids, zip_only = _xbrl_docs_to_fetch(conn, keep_zips=folder is not None)
        logger.info("fetch XBRL for %d docs", len(xbrl_doc_ids))
        ingest_xbrl(conn, client, xbrl_doc_ids, folder, zip_only)
        fdl_read.refresh(conn)
        ingest_taxonomy(conn)
        # 取得済みの書類の読み直し（EDINET には取りに行かない）。メモリを多く使うので、指定したビルドだけで行う
        if os.environ.get("EDINET_REPARSE_AFFILIATES") == "1":
            reparse_affiliates(conn)
            _set_parser_version(conn, "affiliated_entities", affiliates.PARSER_VERSION)
        if os.environ.get("EDINET_REPARSE_TEXT_TABLES") == "1" or backfill_text_tables:
            reparse_text_tables(conn)


ZIP_BUILD = (
    ("run", "--select", "raw_xbrl_files"),
    ("test", "--select", "raw_xbrl_files_is_table"),
    ("compile",),
)

DBT_BUILD: tuple[tuple[str, ...], ...] = (
    ("seed",),
    ("run",),
    # 取り込みの抜け（タクソノミの新しい公表・相対年度の命名・項目名）を見つけるテスト。
    # 落ちたら公開しない
    (
        "test",
        "--select",
        "raw_xbrl_files_is_table",
        "xbrl_namespaces_have_taxonomy",
        "stg_financial_facts_labels_present",
        "stg_financial_facts_relative_year_known",
        # 財務の値の回帰テスト。対応表やモデルの誤りで値が崩れたら公開しない
        "mart_company_financials_balance_sheet_balances",
        "mart_company_financials_matches_summary",
        "mart_company_financials_matches_next_year",
        # 有価証券報告書の公表値との照合。値が変わったら公開しない
        "published_values_match",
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
    client: edinet_client.Client,
    targets: list[date],
) -> None:
    """対象日ごとに書類一覧を取得し、日単位で upsert + 進捗永続化する。"""
    total = len(targets)
    for i, d in enumerate(targets, 1):
        # 1 時間を超える取り込みでも読み取りのトークンが切れないよう、トランザクションの外で張り直す
        fdl_read.refresh(conn)
        results = client.filings(d)
        _write_date(conn, d, results)
        if i % 50 == 0 or i == total:
            n = conn.execute(f"SELECT count(*) FROM {DOCUMENTS_TABLE}").fetchone()[0]
            logger.info("  %d/%d dates (last=%s, total rows=%d)", i, total, d, n)


def ingest_companies(conn: duckdb.DuckDBPyConnection) -> None:
    """EDINETコードリスト（提出者マスタ）を全件スナップショットで置き換える。"""
    rows = edinet_client.companies(user_agent=USER_AGENT)
    _replace_snapshot(conn, COMPANIES_TABLE, rows, _COMPANIES_ARROW_SCHEMA)
    logger.info("companies snapshot: %d rows", len(rows))


def ingest_funds(conn: duckdb.DuckDBPyConnection) -> None:
    """ファンドコードリスト（ファンドマスタ）を全件スナップショットで置き換える。"""
    rows = edinet_client.funds(user_agent=USER_AGENT)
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


def _text_table_rows(doc_id: str, facts: list[dict]) -> list[dict]:
    """主要な設備・主要な顧客のテキストブロックの表を、見出しの付いた行に分ける。"""
    return [
        {"doc_id": doc_id, "element_id": f["element_id"], "context_id": f["context_id"], **row}
        for f in facts
        if f["element_id"] in text_tables.ELEMENTS and f["value"]
        for row in text_tables.parse_tables(f["value"], text_tables.ELEMENTS[f["element_id"]])
    ]


def _read_xbrl(doc_id: str, raw: bytes | None, now: datetime) -> dict[str, list[dict]]:
    """type=1 の ZIP を、値・context・会社のラベル・関係会社の行に分ける。"""
    filing = edinet_client.read_filing(raw) if raw else None
    if filing is None:
        return {"facts": [], "contexts": [], "labels": [], "namespaces": [], "affiliates": [], "text_tables": []}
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
            "value": clean_html(f.value) if f.value and f.element_id.endswith("TextBlock") else f.value,
            "_fetched_at": now,
        }
        for seq, f in enumerate(filing.facts)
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
            for cid, c in filing.contexts.items()
        ],
        "labels": [
            {"doc_id": doc_id, "element_id": e, "role": r, "lang": lang, "label": text}
            for e, r, lang, text in filing.labels
        ],
        "namespaces": [{"doc_id": doc_id, "prefix": p, "uri": u} for p, u in filing.namespaces.items()],
        "affiliates": _affiliate_rows(doc_id, fact_rows),
        "text_tables": _text_table_rows(doc_id, fact_rows),
    }


_XBRL_TABLES = (
    ("facts", XBRL_FACTS_TABLE, _XBRL_FACTS_ARROW_SCHEMA),
    ("contexts", XBRL_CONTEXTS_TABLE, _XBRL_CONTEXTS_ARROW_SCHEMA),
    ("labels", XBRL_LABELS_TABLE, _XBRL_LABELS_ARROW_SCHEMA),
    ("namespaces", XBRL_NAMESPACES_TABLE, _XBRL_NAMESPACES_ARROW_SCHEMA),
    ("affiliates", AFFILIATES_TABLE, _AFFILIATES_ARROW_SCHEMA),
    ("text_tables", TEXT_TABLES_TABLE, _TEXT_TABLES_ARROW_SCHEMA),
    ("files", XBRL_FILES_TABLE, _XBRL_FILES_ARROW_SCHEMA),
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


def zip_store():
    """公開ビルドでは FDL と同じ認証・保存先を使う。ローカルビルドはファイルを残す。"""
    if os.environ.get("EDINET_UPLOAD_ZIPS") != "1":
        return None
    remote = os.environ["FDL_REMOTE"]
    if not remote or not os.environ.get("FDL_WORKING"):
        raise RuntimeError("Missing FDL build configuration")
    if not remote.startswith(("https://", "s3://")):
        if "://" not in remote or remote.startswith("file://"):
            return None
        raise RuntimeError("Unsupported ZIP destination")
    store = open_store(remote)
    if remote.startswith("https://") and not store.token:
        raise RuntimeError("Authenticated ZIP upload required")
    return store


class TransferFailed(RuntimeError):
    """転送または読み戻しを 3 回試しても確認できなかった。"""


def upload_zip(store, path: Path, digest: str) -> None:
    """同じキーへの再送は上書きせず、既存の場合も本体を照合する。"""
    key = f"assets/{digest}"
    for attempt in range(3):
        try:
            try:
                store.put_file(key, path, content_type="application/zip", if_none_match="*")
            except StoreError as error:
                if error.status != 412:
                    raise
            if hashlib.sha256(store.get(key)).hexdigest() != digest:
                raise ValueError("remote SHA-256 mismatch")
            break
        except Exception as error:
            logger.warning("ZIP %s attempt %d failed (%s)", path.name, attempt + 1, type(error).__name__)
            if attempt == 2:
                raise TransferFailed(f"ZIP upload not verified: {path.name} ({digest})") from error
            time.sleep(2 ** attempt)
    if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise RuntimeError(f"ZIP changed during upload: {path.name}")
    # fdl commit がアセットの大きさと種類を読むので、公開が終わるまで手元に残す。次の取り込みが
    # drop_pushed_zips で消す


def keep_zip(folder: Path | None, doc_id: str, raw: bytes | None, now: datetime, *, store=None) -> list[dict]:
    """原本を保存し、公開ビルドでは読み戻しが済んでから取得記録を返す。"""
    if folder is None or raw is None:
        return []
    digest = hashlib.sha256(raw).hexdigest()
    path = folder / f"{doc_id}.zip"
    # 再取得で ZIP の日時だけが変わることもある。未照合の原本は上書きしない。
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        path = folder / f"{doc_id}.{digest}.zip"
    if path.exists():
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"ZIP already exists with different contents: {path.name}")
    else:
        # 書き込み途中の ZIP を次の実行で再利用しない。同時作成でも既存ファイルを守る。
        with tempfile.NamedTemporaryFile(dir=folder) as tmp:
            tmp.write(raw)
            tmp.flush()
            os.link(tmp.name, path)
    if store is not None:
        # 転送後、配布表の公開前に停止しても書類番号から保存先を追えるようにする。
        logger.info("ZIP doc_id=%s sha256=%s fetched_at=%s bytes=%d", doc_id, digest, now.isoformat(), len(raw))
        upload_zip(store, path, digest)
    return [{"doc_id": doc_id, "sha256": digest, "bytes": len(raw), "fetched_at": now}]


def public_zips(conn, ids: list[str]) -> set[str]:
    # R2 障害中に書類一覧を読み直さずに済むよう、転送前に配布表と同じ条件で確認する。
    if not ids or not os.environ.get("EDINET_RECOVERY_DIR"):
        return set()
    rows = conn.execute(
        f"""SELECT "docID" FROM {DOCUMENTS_TABLE} WHERE "docID" IN (SELECT unnest(?))
            AND "withdrawalStatus" = '0' AND "disclosureStatus" = '0'
            AND "legalStatus" IN ('1', '2') AND "xbrlFlag" = '1'""", [ids]
    ).fetchall()
    return {row[0] for row in rows}


def save_zip(folder, doc_id, raw, now, store, kind, eligible):
    try:
        return keep_zip(folder, doc_id, raw, now, store=store)
    except TransferFailed:
        if doc_id in eligible:
            recovery.stage(Path(os.environ["EDINET_RECOVERY_DIR"]), doc_id, raw, now, kind)
        raise


def recover_zips(conn, client, folder: Path) -> None:
    directory = os.environ.get("EDINET_RECOVERY_DIR")
    if not directory:
        return
    for source in sorted(Path(directory).glob("[0-9]*"), key=lambda p: int(p.name)):
        record = json.loads((source / "record.json").read_text())
        doc_id = record["doc_id"]
        digest = record["sha256"]
        fdl_read.refresh(conn)
        if doc_id not in public_zips(conn, [doc_id]):
            logger.warning("Skipping non-public or unknown ZIP: %s", doc_id)
            continue
        saved = conn.execute(f"SELECT sha256 FROM {XBRL_ASSETS_TABLE} WHERE doc_id = ?", [doc_id]).fetchone()
        if saved:
            if saved[0] != digest:
                logger.warning("Keeping existing ZIP with different digest: %s", doc_id)
            continue
        previous = conn.execute(
            f"SELECT sha256, fetched_at FROM {XBRL_FILES_TABLE} WHERE doc_id = ?", [doc_id]
        ).fetchone()
        raw = (source / "original.zip").read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"Changed recovery ZIP: {doc_id}")
        now = datetime.fromisoformat(record["fetched_at"])
        kind = record["kind"]
        if kind == "restore":
            if previous != (digest, now):
                raise ValueError(f"Recovery conflicts with ZIP history: {doc_id}")
            keep_zip(folder, doc_id, raw, now, store=zip_store())
            conn.execute(f"INSERT INTO {XBRL_ASSETS_TABLE} SELECT * FROM {XBRL_FILES_TABLE} WHERE doc_id = ?", [doc_id])
        elif previous:
            raise ValueError(f"Unexpected ZIP history: {doc_id}")
        else:
            docs, supplements = ([doc_id], []) if kind == "new" else ([], [doc_id])
            ingest_xbrl(conn, client, docs, folder, supplements, recovered=(raw, now))
        logger.info("Recovered ZIP %s from artifact %s", doc_id, source.name)


def drop_pushed_zips(conn: duckdb.DuckDBPyConnection, folder: Path) -> None:
    """配布表、ローカル、配布先から読み戻した ZIP の SHA-256 が一致したときだけ消す。"""
    remote = os.environ.get("FDL_REMOTE", "")
    if not remote.startswith(("https://", "s3://")) or not os.environ.get("FDL_WORKING"):
        return
    if not conn.execute(
        """SELECT 1 FROM information_schema.tables WHERE table_catalog = 'edinet'
           AND table_schema = 'filings' AND table_name = 'raw_xbrl_files'
           AND table_type = 'BASE TABLE'"""
    ).fetchone():
        return
    pushed = dict(
        conn.execute("SELECT document_id, sha256 FROM edinet.filings.raw_xbrl_files").fetchall()
    )
    store = None
    for path in folder.glob("*.zip"):
        doc_id, _, suffix = path.stem.partition(".")
        digest = pushed.get(doc_id)
        if not digest or (suffix and suffix != digest) or path.is_symlink():
            continue
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            continue
        try:
            if store is None:
                store = open_store(remote)
                # メンバー認証のない公開 URL は配信キャッシュから返る場合がある。
                if remote.startswith("https://") and not store.token:
                    logger.warning("Keeping local ZIPs: no authenticated asset reader")
                    return
            body = store.get(f"assets/{digest}")
        except Exception as error:
            # 認証・通信エラーを含め、読み戻せなければ次回のビルドで再照合する。
            logger.warning("Keeping %s: asset read failed (%s)", path.name, type(error).__name__)
            continue
        if hashlib.sha256(body).hexdigest() != digest:
            logger.warning("Keeping %s: remote SHA-256 mismatch", path.name)
            continue
        # 通信中にファイルが差し替わっていないことを確認する。
        if not path.is_symlink() and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            path.unlink()


def restore_zips(
    conn: duckdb.DuckDBPyConnection, client: edinet_client.Client, folder: Path, limit: int, after: str = ""
) -> None:
    """未保存の ZIP を書類管理番号順に再取得する。初回の取得記録と財務データは残す。"""
    if not 1 <= limit <= 1000:
        raise ValueError("EDINET_RESTORE_ZIPS must be between 1 and 1000")
    candidates = conn.execute(
        f"""
        SELECT DISTINCT f.doc_id, f.sha256, f.bytes, f.fetched_at
        FROM {XBRL_FILES_TABLE} f
        JOIN {DOCUMENTS_TABLE} d ON d."docID" = f.doc_id
        ANTI JOIN {XBRL_ASSETS_TABLE} a ON a.doc_id = f.doc_id
        WHERE f.doc_id > ? AND d."withdrawalStatus" = '0' AND d."disclosureStatus" = '0'
          AND d."xbrlFlag" = '1' AND d."legalStatus" IN ('1', '2')
        ORDER BY f.doc_id LIMIT ?
        """, [after, limit]
    ).fetchall()
    rows = []
    store = zip_store() if candidates else None
    eligible = public_zips(conn, [row[0] for row in candidates])
    for doc_id, digest, size, fetched_at in candidates:
        for path in (folder / f"{doc_id}.zip", folder / f"{doc_id}.{digest}.zip"):
            if path.is_file():
                raw = path.read_bytes()
                if hashlib.sha256(raw).hexdigest() == digest:
                    break
        else:
            raw = client.download(doc_id)
        if not raw:
            logger.warning("ZIP unavailable: %s", doc_id)
            continue
        original = original_zip(raw, fetched_at, digest) if len(raw) == size else None
        if original is None:
            logger.warning("ZIP differs from initial download: %s", doc_id)
            continue
        rows.extend(save_zip(folder, doc_id, original, fetched_at, store, "restore", eligible))
    if rows:
        fdl_read.refresh(conn)
        conn.register("_restored", pa.Table.from_pylist(rows, schema=_XBRL_FILES_ARROW_SCHEMA))
        conn.execute(f"INSERT INTO {XBRL_ASSETS_TABLE} SELECT * FROM _restored")
        conn.unregister("_restored")
    if candidates:
        logger.info("restored %d/%d ZIPs, last doc_id=%s", len(rows), len(candidates), candidates[-1][0])


def xbrl_dir() -> Path | None:
    """ZIP を置くフォルダ (EDINET_XBRL_DIR)。無ければ作る。未設定なら置かない。"""
    value = os.environ.get("EDINET_XBRL_DIR")
    if not value:
        return None
    folder = Path(value)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def link_assets(folder: Path | None) -> None:
    """FDL_ASSETS に、手元の ZIP へのリンクを <SHA-256>.zip の名前で置く。fdl はこの名前でアセットを探す。"""
    target = os.environ.get("FDL_ASSETS")
    if folder is None or not target:
        return
    links = Path(target)
    links.mkdir(parents=True, exist_ok=True)
    for old in links.glob("*.zip"):
        if old.is_symlink():
            old.unlink()
    for path in folder.glob("*.zip"):
        link = links / f"{hashlib.sha256(path.read_bytes()).hexdigest()}.zip"
        # 同じ内容の ZIP が 2 つあれば、どちらを指しても同じ
        if not link.is_symlink():
            link.symlink_to(path.resolve())


def ingest_xbrl(
    conn: duckdb.DuckDBPyConnection,
    client: edinet_client.Client,
    doc_ids: list[str],
    folder: Path | None = None,
    zip_only: list[str] | None = None,
    *,
    recovered: tuple[bytes, datetime] | None = None,
) -> None:
    """XBRL 本体 (type=1) を取り、値・context・会社のラベルと関係会社の表を入れる。

    ``folder`` を渡すと、ZIP をそこに置いて xbrl_files に記録する（``keep_zip``）。

    値はインスタンスに書かれたまま入れ、項目名や相対年度は dbt で付ける。
    テキストブロックの HTML も値として残すので、関係会社の読み方を直したときは
    取り直さずに ``reparse_affiliates`` で作り直せる。

    ``XBRL_BATCH_SIZE`` 書類ごとに 1 トランザクションでまとめて DELETE→INSERT する
    （1 書類ごとの COMMIT を避け DuckLake のスナップショット/ファイル数を抑える）。
    """
    targets = doc_ids + (zip_only or [])
    total = len(targets)
    if recovered and total != 1:
        raise ValueError("Expected one document per recovery ZIP")
    store = zip_store() if targets and folder is not None else None
    eligible = set() if recovered else public_zips(conn, targets)
    batch: dict[str, list[dict]] = {key: [] for key, _, _ in _XBRL_TABLES}
    docs: list[str] = []

    def flush() -> None:
        if not docs and not batch["files"]:
            return
        ph = ", ".join("?" for _ in docs)
        fdl_read.refresh(conn)
        conn.execute("BEGIN")
        for key, table, schema in _XBRL_TABLES:
            if key == "files":
                # ZIP が取れなかった書類の取得記録は残す。
                if not batch[key]:
                    continue
                ids = [row["doc_id"] for row in batch[key]]
                for destination in (XBRL_FILES_TABLE, XBRL_ASSETS_TABLE):
                    conn.execute(f"DELETE FROM {destination} WHERE doc_id IN (SELECT unnest(?))", [ids])
            elif docs:
                conn.execute(f"DELETE FROM {table} WHERE doc_id IN ({ph})", docs)
            if batch[key]:
                conn.register("_batch", pa.Table.from_pylist(batch[key], schema=schema))
                conn.execute(f"INSERT INTO {table} SELECT * FROM _batch")
                if key == "files":
                    conn.execute(f"INSERT INTO {XBRL_ASSETS_TABLE} SELECT * FROM _batch")
                conn.unregister("_batch")
        conn.execute("COMMIT")
        for rows in batch.values():
            rows.clear()
        docs.clear()

    until = fetch_deadline(os.environ.get("EDINET_FETCH_UNTIL"), datetime.now())
    for i, doc_id in enumerate(targets, 1):
        if until is not None and datetime.now() >= until:
            logger.info("  stop at %s (EDINET_FETCH_UNTIL), %d/%d docs", until, i - 1, total)
            break
        if recovered:
            raw, now = recovered
        else:
            now = datetime.now()
            raw = client.download(doc_id)
        # 取得済み書類の ZIP を補うときは財務データと進捗に触れない。
        if i > len(doc_ids):
            if raw and edinet_client.read_filing(raw) is not None:
                batch["files"].extend(save_zip(
                    folder, doc_id, raw, now, store, "supplement", eligible
                ))
            if len(batch["files"]) >= XBRL_BATCH_SIZE:
                flush()
            continue
        files = save_zip(folder, doc_id, raw, now, store, "new", eligible)
        read = _read_xbrl(doc_id, raw, now)
        read["files"] = files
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
    rows: list[dict] = []
    found = 0
    for start in range(0, len(doc_ids), REPARSE_BATCH_DOCS):
        # 値の表を全件読むので 1 時間を超えることがある。束ごとにトランザクションの外で張り直す
        fdl_read.refresh(conn)
        conn.register("_docs", pa.table({"doc_id": doc_ids[start : start + REPARSE_BATCH_DOCS]}))
        batch = conn.execute(
            f"SELECT f.doc_id, f.element_id, f.context_id, f.value FROM {XBRL_FACTS_TABLE} AS f "
            "JOIN _docs USING (doc_id) WHERE f.element_id = ?",
            [AFFILIATES_ELEMENT],
        ).fetchall()
        conn.unregister("_docs")
        # HTML は束ごとに読んで捨てる（全書類分を持つとメモリが足りなくなる）
        rows += [
            row
            for doc_id, element_id, context_id, value in batch
            for row in _affiliate_rows(doc_id, [{"element_id": element_id, "context_id": context_id, "value": value}])
        ]
        found += len(batch)
        logger.info("  reparse %d/%d docs", min(start + REPARSE_BATCH_DOCS, len(doc_ids)), len(doc_ids))
    conn.execute("BEGIN")
    conn.execute(f"DELETE FROM {AFFILIATES_TABLE}")
    if rows:
        conn.register("_batch", pa.Table.from_pylist(rows, schema=_AFFILIATES_ARROW_SCHEMA))
        conn.execute(f"INSERT INTO {AFFILIATES_TABLE} SELECT * FROM _batch")
        conn.unregister("_batch")
    conn.execute("COMMIT")
    logger.info("reparsed affiliated entities: %d rows from %d docs", len(rows), found)


def _set_parser_version(conn: duckdb.DuckDBPyConnection, name: str, version: int) -> None:
    conn.execute(f"CREATE TABLE IF NOT EXISTS {PARSER_VERSIONS_TABLE} (name VARCHAR, version INTEGER)")
    conn.execute("BEGIN")
    conn.execute(f"DELETE FROM {PARSER_VERSIONS_TABLE} WHERE name = ?", [name])
    conn.execute(f"INSERT INTO {PARSER_VERSIONS_TABLE} VALUES (?, ?)", [name, version])
    conn.execute("COMMIT")


def _is_empty(conn: duckdb.DuckDBPyConnection, table: str) -> bool:
    return conn.execute(f"SELECT count(*) FROM (SELECT 1 FROM {table} LIMIT 1)").fetchone()[0] == 0


def reparse_text_tables(conn: duckdb.DuckDBPyConnection) -> None:
    """保存済みの HTML から、主要な設備・主要な顧客の表を全件作り直す（表を足したとき・読み方を直したとき用）。

    ``reparse_affiliates`` と同じく値の表を書類の束ごとに読み、束ごとに入れてコミットする
    （全件を 1 度にメモリに持たない）。途中で止まったときは ``EDINET_REPARSE_TEXT_TABLES=1`` で流し直す。
    """
    doc_ids = _fetched_doc_ids(conn, "xbrl_fetch_progress")["doc_id"].to_pylist()
    elements = list(text_tables.ELEMENTS)
    ph = ", ".join("?" for _ in elements)
    conn.execute("BEGIN")
    conn.execute(f"DELETE FROM {TEXT_TABLES_TABLE}")
    conn.execute("COMMIT")
    total = 0
    for start in range(0, len(doc_ids), REPARSE_BATCH_DOCS):
        # 値の表を全件読むので 1 時間を超えることがある。束ごとにトランザクションの外で張り直す
        fdl_read.refresh(conn)
        conn.register("_docs", pa.table({"doc_id": doc_ids[start : start + REPARSE_BATCH_DOCS]}))
        found = conn.execute(
            f"SELECT f.doc_id, f.element_id, f.context_id, f.value FROM {XBRL_FACTS_TABLE} AS f "
            f"JOIN _docs USING (doc_id) WHERE f.element_id IN ({ph})",
            elements,
        ).fetchall()
        conn.unregister("_docs")
        rows = [
            row
            for doc_id, element_id, context_id, value in found
            for row in _text_table_rows(doc_id, [{"element_id": element_id, "context_id": context_id, "value": value}])
        ]
        if rows:
            conn.execute("BEGIN")
            conn.register("_batch", pa.Table.from_pylist(rows, schema=_TEXT_TABLES_ARROW_SCHEMA))
            conn.execute(f"INSERT INTO {TEXT_TABLES_TABLE} SELECT * FROM _batch")
            conn.unregister("_batch")
            conn.execute("COMMIT")
        total += len(rows)
        logger.info("  text block tables: %d/%d docs, %d rows", min(start + REPARSE_BATCH_DOCS, len(doc_ids)), len(doc_ids), total)


def ingest_taxonomy(conn: duckdb.DuckDBPyConnection) -> None:
    """金融庁が公表したタクソノミのうち、まだ入れていない年版のラベルを入れる。

    公表ページや ZIP を読めないときはその年版を飛ばし、次の実行で取り直す
    （ラベルの抜けは dbt のテストが見つける）。
    """
    have = {r[0] for r in conn.execute(f"SELECT DISTINCT release FROM {TAXONOMY_LABELS_TABLE}").fetchall()}
    try:
        releases = edinet_client.taxonomies(skip=have, user_agent=USER_AGENT)
    except OSError as e:
        logger.warning("taxonomy: release list unavailable (%s)", e)
        return
    for taxonomy in releases:
        release, url = taxonomy
        try:
            labels = edinet_client.taxonomy_labels(taxonomy.download(user_agent=USER_AGENT))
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


def _xbrl_docs_to_fetch(
    conn: duckdb.DuckDBPyConnection, keep_zips: bool = False
) -> tuple[list[str], list[str]]:
    """未取得の書類と ZIP だけを補う書類を分けて返す。

    ``keep_zips`` のときは、未取得の書類が上限に届かなければ、取得済みで ZIP を
    残していない書類（xbrl_files に行が無いもの）を新しい順に足す。ZIP を残す前に
    取った書類の ZIP を、未取得の書類を取り終えてから取り直すため。
    """
    doc_types = [
        t.strip()
        for t in os.environ.get("EDINET_XBRL_DOC_TYPES", DEFAULT_XBRL_DOC_TYPES).split(",")
        if t.strip()
    ]
    if not doc_types:
        return [], []
    cap = int(
        os.environ.get("EDINET_MAX_XBRL_DOCS_PER_RUN", str(DEFAULT_MAX_XBRL_DOCS_PER_RUN))
    )
    ph = ", ".join("?" for _ in doc_types)
    conn.register("_fetched", _fetched_doc_ids(conn, "xbrl_fetch_progress"))
    rows = conn.execute(
        f"""
        SELECT d."docID"
        FROM {DOCUMENTS_TABLE} AS d
        LEFT JOIN _fetched AS p ON d."docID" = p.doc_id
        WHERE d."docTypeCode" IN ({ph})
          AND d."xbrlFlag" = '1'
          AND d."withdrawalStatus" = '0'
          AND p.doc_id IS NULL
        GROUP BY d."docID"
        ORDER BY max(d."submitDateTime") DESC
        LIMIT {cap}
        """,
        doc_types,
    ).fetchall()
    conn.unregister("_fetched")
    docs = [r[0] for r in rows]
    if not keep_zips or len(docs) >= cap:
        return docs, []
    conn.register("_done", _fetched_doc_ids(conn, "xbrl_fetch_progress", "status = 'done'"))
    again = conn.execute(
        f"""
        SELECT d."docID"
        FROM {DOCUMENTS_TABLE} AS d
        JOIN _done AS p ON d."docID" = p.doc_id
        LEFT JOIN {XBRL_FILES_TABLE} AS f ON d."docID" = f.doc_id
        WHERE f.doc_id IS NULL AND d."withdrawalStatus" = '0'
          AND d."disclosureStatus" = '0' AND d."legalStatus" IN ('1', '2')
          AND d."xbrlFlag" = '1'
        GROUP BY d."docID"
        ORDER BY max(d."submitDateTime") DESC
        LIMIT {cap - len(docs)}
        """
    ).fetchall()
    conn.unregister("_done")
    return docs, [r[0] for r in again]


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
    company_cols = ", ".join(f'"{f}" VARCHAR' for f in edinet_client.COMPANY_FIELDS)
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {COMPANIES_TABLE} "
        f"({company_cols}, _fetched_at TIMESTAMP)"
    )
    fund_cols = ", ".join(f'"{f}" VARCHAR' for f in edinet_client.FUND_FIELDS)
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
    # 旧版では取得記録があっても ZIP を配布していない。空の表から始める。
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {XBRL_ASSETS_TABLE} "
        "(doc_id VARCHAR, sha256 VARCHAR, bytes BIGINT, fetched_at TIMESTAMP)"
    )
    cols = ", ".join(f"{f} VARCHAR" for f in affiliates.FIELDS if f != "row_seq")
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {AFFILIATES_TABLE} "
        f"(doc_id VARCHAR, context_id VARCHAR, row_seq INTEGER, {cols})"
    )
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {TEXT_TABLES_TABLE} "
        "(doc_id VARCHAR, element_id VARCHAR, context_id VARCHAR, table_seq INTEGER, row_seq INTEGER, "
        "section VARCHAR, unit VARCHAR, headers VARCHAR, cells VARCHAR)"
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
