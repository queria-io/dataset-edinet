# ビルドと更新

データセットの概要は [README.md](README.md) にあります。ここにはこのリポジトリでデータセットをビルド・更新する手順を書きます。

## 更新

毎日 EDINET の書類一覧 API を日付単位で取得します。未取得の日だけを取得し（進捗は `_source.fetch_progress` に記録）、書類情報の修正・取下げを取り込むため直近 7 日分は毎回取得し直します。

1 回の実行で取得する日数には上限（`EDINET_MAX_DATES_PER_RUN`、既定 1000）があります。全期間を 1 回で取得すると CI のジョブの時間制限を超えるため、毎回ビルドと公開まで完了させ、進捗を `fetch_progress` に残します。次回の実行がその進捗を引き継ぐので、日次の実行で数日かけて履歴（新しい日付から順）が埋まります。遡って取得する開始日は環境変数 `EDINET_BACKFILL_START`（既定 `2016-01-01`）で変えられます。

財務データは、書類一覧で xbrlFlag=1 の有価証券報告書・訂正有価証券報告書・半期報告書を、書類取得 API（type=1 の XBRL）から書類ごとに取得します。インスタンスの値・context と、会社独自の項目の名前（ZIP 内の `_lab.xml`）を書かれたまま入れ、相対年度・連結/個別・項目名は dbt で付けます。取得済みの書類は `_source.xbrl_fetch_progress` に記録します。1 回の実行の書類数の上限は `EDINET_MAX_XBRL_DOCS_PER_RUN`（既定 1000）、取得をやめる時刻は `EDINET_FETCH_UNTIL`（`05:00` の形。夜間だけ取得するとき）、対象の書類の種類は `EDINET_XBRL_DOC_TYPES`（既定 `120,130,160`）で変えられます。EDINET が XBRL を配らなくなった過去の書類（2021 年の特定有価証券の有価証券報告書など約 1,600 件）だけは、以前に取った type=5 の CSV の行を使います（`stg_financial_facts.source` が `csv`）。CSV はもう取得していません。

取得した ZIP はメモリ上で解析します。新規の ZIP アセットは作成しません。旧版で公開した ZIP の索引は `main.raw_xbrl_files` に残ります。取下げ・不開示通知に該当する書類とその子書類については、バージョンを作る前に原本索引と書類由来のファクトを作業カタログから除去し、削除を含む Parquet を新しいファイルに書き換えます。書類一覧のメタデータは訂正関係と取下げ・不開示の時刻を判定するために保持します。非開示が解除された書類は、一覧で XBRL を取得できる状態に戻っていれば改めて取得します。

旧版の公開停止は、クリーンなバージョンへ各ブランチを進めた後、[FDL の撤回手順](https://fdl.queria.io/ja/reference/cli/#fdl-withdraw)に従います。対象のファイルや ZIP を読む旧版を計画に含め、残る共有ファイルと停止後の配信を確認します。新版の作成だけで旧版は撤回されません。

標準の要素の名前は、金融庁が年 1 回公表する EDINET タクソノミから取ります。公表ページ（https://www.fsa.go.jp/search/）からまだ入れていない年版を見つけて `_source.taxonomy_labels` に入れるので、新しい年版の追加に手作業は要りません。直近 1 年の書類に名前の付かない要素があると、dbt のテスト（`stg_financial_facts_labels_present`）が失敗します。

```bash
git clone https://github.com/queria-io/dataset-shared.git shared  # 更新は git -C shared pull
uv sync
FDL_TOKEN=... bash scripts/build.sh
```

`scripts/build.sh` は公開中のバージョンを `fdl checkout` してから取り込み・ビルドし、`fdl commit` と `fdl push` で公開します。手元で実行するときは、queria.io で発行したトークンを `FDL_TOKEN` に渡します。GitHub Actions では OIDC で取得します。

取り込みを行う場合は、公開状態と公開テーブルを同じバージョンで更新するために dbt もビルドします。取り込み済みの入力で全モデルを作り直す場合は `bash scripts/build.sh python main.py build` を使います。
