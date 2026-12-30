# ビルドと更新

データセットの概要は [README.md](README.md) にあります。ここにはこのリポジトリでデータセットをビルド・更新する手順を書きます。

## 更新

毎日 EDINET の書類一覧 API を日付単位で取得します。未取得の日だけを取得し（進捗は `_source.fetch_progress` に記録）、書類情報の修正・取下げを取り込むため直近 7 日分は毎回取得し直します。

1 回の実行で取得する日数には上限（`EDINET_MAX_DATES_PER_RUN`、既定 1000）があります。全期間を 1 回で取得すると CI のジョブの時間制限を超えるため、毎回ビルドと公開まで完了させ、進捗を `fetch_progress` に残します。次回の実行がその進捗を引き継ぐので、日次の実行で数日かけて履歴（新しい日付から順）が埋まります。遡って取得する開始日は環境変数 `EDINET_BACKFILL_START`（既定 `2016-01-01`）で変えられます。

財務データは、書類一覧で xbrlFlag=1 の有価証券報告書・訂正有価証券報告書・半期報告書を、書類取得 API（type=1 の XBRL）から書類ごとに取得します。インスタンスの値・context と、会社独自の項目の名前（ZIP 内の `_lab.xml`）を書かれたまま入れ、相対年度・連結/個別・項目名は dbt で付けます。取得済みの書類は `_source.xbrl_fetch_progress` に記録します。1 回の実行の書類数の上限は `EDINET_MAX_XBRL_DOCS_PER_RUN`（既定 1000）、取得をやめる時刻は `EDINET_FETCH_UNTIL`（`05:00` の形。夜間だけ取得するとき）、対象の書類の種類は `EDINET_XBRL_DOC_TYPES`（既定 `120,130,160`）で変えられます。EDINET が XBRL を配らなくなった過去の書類（2021 年の特定有価証券の有価証券報告書など約 1,600 件）だけは、以前に取った type=5 の CSV の行を使います（`financial_facts.source` が `csv`）。CSV はもう取得していません。

`scripts/build.sh` は書類取得 API（type=1）の ZIP を `EDINET_XBRL_DIR`（既定は `.xbrl/`）に保存します。`_source.xbrl_files` は取得履歴です。過去に取得しても ZIP を保存できなかった書類が含まれます。

`_source.xbrl_assets` には、配布する ZIP の書類管理番号、SHA-256、バイト数、取得日時を記録します。dbt はこの表から `filings.raw_xbrl_files` を実テーブルとして作ります。ビューは公開されず、アセットも登録されません。公開ビルドでは書類ごとに ZIP を手元に保存し、FDL と同じ認証で R2 の `assets/<sha256>` に転送します。すでにある場合も上書きせず、本体を読み戻します。取得時と読み戻し後の SHA-256 が一致したら、取得記録を作ります。手元の ZIP は公開が終わるまで残し、`main.py` が `data/assets/` に `<SHA-256>.zip` の名前でリンクを作ります。`fdl commit` はこのリンクからアセットを登録します。データセットの公開はその後の `fdl push` で行います。

転送や照合に失敗した場合は最大 3 回まで試し、確認できなければ ZIP を残してビルドを停止します。永続ディレクトリを使う場合は、次の取り込みで前回の配布表と R2 の両方に一致する残存ファイルを削除します。同じ書類を再取得して内容が変わった場合は別名で保存します。

### 転送に失敗した ZIP の復旧

main の Apply では転送または読み戻しが 3 回失敗したとき、配布表と同じ公開条件を満たす書類だけを GitHub Actions の Artifact に退避します。対象はその 1 件の ZIP と取得記録です。リポジトリは公開されているため、GitHub にログインした人はダウンロードできます。保存期間は 3 日で、復旧後も期限まで残ります。取下げなどで削除が必要な場合は、該当する実行の `edinet-zip-v1-実行ID-試行番号` を削除してください。

次に取り込みを実行するとき、同じリポジトリの main の Apply から退避分を取得します。Artifact と ZIP の SHA-256 を検証し、書類一覧の更新後に公開条件を再確認します。登録済みの原本は上書きしません。未登録なら元の取得日時を引き継いで再転送します。再転送にも失敗した場合は同じ Artifact を期限まで使います。

ジョブの強制終了、Artifact 自体の保存失敗、保存期限を過ぎた場合は復旧できないことがあります。障害が続く場合は期限内に Artifact を手元に保存してください。

### 過去の ZIP を復元する

通常の更新とは別に、次のコマンドで過去の ZIP を再取得して公開します。財務データと取得履歴は変更しません。

```bash
EDINET_RESTORE_ZIPS=100 bash scripts/build.sh python main.py restore-zips
```

未保存の書類を管理番号順に処理します。1 回の上限は既定で 10 件、最大 1,000 件です。続きから実行するには、ログの `last doc_id` を `EDINET_RESTORE_AFTER` に指定します。指定しなければ、前回取得できなかった書類も再試行します。

同じ書類でも取得時に ZIP 内の日時が変わります。手元の ZIP が取得履歴と一致すれば再利用し、一致しない場合は API から取得します。取得時刻をもとに ZIP ヘッダーの日時を復元し、バイト数と SHA-256 が当時の記録と一致したものだけを保存します。404 や不一致は書類管理番号をログに残してスキップします。

標準の要素の名前は、金融庁が年 1 回公表する EDINET タクソノミから取ります。公表ページ（https://www.fsa.go.jp/search/）からまだ入れていない年版を見つけて `_source.taxonomy_labels` に入れるので、新しい年版の追加に手作業は要りません。直近 1 年の書類に名前の付かない要素があると、dbt のテスト（`stg_financial_facts_labels_present`）が失敗します。

```bash
git clone https://github.com/queria-io/dataset-shared.git shared  # 更新は git -C shared pull
uv sync
FDL_TOKEN=... bash scripts/build.sh
```

`scripts/build.sh` は公開中のバージョンを `fdl checkout` してから取り込み・ビルドし、`fdl commit` と `fdl push` で公開します。手元で実行するときは、queria.io で発行したトークンを `FDL_TOKEN` に渡します。GitHub Actions では OIDC で取得します。

取り込みと dbt のビルドは、別々に実行して公開できます。ビルドやテストが失敗しても、先に公開した取り込みの分は残ります。取り込みだけのときも、公開する記述にモデルの SQL を載せるために `dbt compile` は実行します。

```bash
bash scripts/build.sh python main.py ingest   # 取り込みと ZIP の配布表の更新
bash scripts/build.sh python main.py build    # 新しいタクソノミの取り込みと、dbt のビルドとテスト
```

## 差分更新

`financial_facts` と `company_text_blocks` は、変わった書類の行だけを書き直します（`macros/replace_documents.sql`）。

- 書類ごとに、行を決める値のハッシュを `int_*_signatures` に作り、前回のハッシュ（`int_*_documents`）と比較します。違う書類と新しい書類の行を入れ替え、無くなった書類の行を消します
- ハッシュには、書類一覧から付ける列、タクソノミのラベル、相対年度が入っています
- モデルの SQL か、モデルが読む stg の SQL を直すと、次の更新で表を最初から作り直します。`macros/` を直したときは作り直さないので、`int_*_documents` を消してから更新してください
- 取得済みの書類の `_source` の行（ファクト・コンテキスト・会社のラベル）を手で直したときは、ハッシュが変わりません。`int_*_documents` の該当する書類の行を消してから更新してください
