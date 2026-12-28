# EDINET 開示書類・財務データ

金融庁 [EDINET](https://disclosure2.edinet-fsa.go.jp/) の開示書類の一覧、提出者とファンドのマスタ、有価証券報告書・半期報告書の財務データを、SQL で検索・集計できるテーブルにしたデータセットです。主要経営指標は会計基準をまたいで同じ列に統一しているので、複数の会社・複数の年の比較に使えます。提出者の法人番号で houjin_bangou・gbizinfo と結合できます。

## 出典と利用条件

| 原典 | テーブル |
| --- | --- |
| 書類一覧 API（documents.json、Version 2） | `filings.documents` |
| EDINETコードリスト（EdinetcodeDlInfo.csv） | `filings.companies` |
| ファンドコードリスト（FundcodeDlInfo.csv） | `filings.funds` |
| 書類取得 API（type=1 の XBRL） | `filings.financial_facts`・`filings.company_financials`・`filings.company_financials_semiannual`・`filings.business_results`・`filings.human_capital`・`filings.company_profiles`・`filings.affiliated_entities`・`filings.company_segments`・`filings.company_sga_expenses`・`filings.company_major_shareholders`・`filings.company_cross_shareholdings`・`filings.company_text_blocks`・`filings.company_facilities`・`filings.company_main_customers` |
| EDINET タクソノミ（金融庁） | `filings.financial_facts` の項目名 |

- [EDINET の利用規約](https://disclosure2.edinet-fsa.go.jp/)に従います
- このサービスは、金融庁 EDINET の書類一覧 API・書類取得 API・EDINETコードリスト・ファンドコードリストを使用していますが、提供情報の最新性、正確性、完全性等が保証されたものではありません

## テーブル

| テーブル | 内容 |
| --- | --- |
| `filings.documents` | 1 行が 1 書類。有価証券報告書・四半期報告書・半期報告書・臨時報告書・大量保有報告書・公開買付関連書類などのメタデータ |
| `filings.document_history` | 1 行が 1 書類の 1 回の掲載。書類一覧に載った提出と、取下げ・書類情報の修正・不開示の操作の行をそのまま残したもの |
| `filings.companies` | 1 行が 1 提出者。企業・組合・外国法人などの業種・市場区分・資本金・決算日・法人番号 |
| `filings.funds` | 1 行が 1 ファンド。投資信託・ETF などの特定有価証券のファンド名・区分・発行者 |
| `filings.financial_facts` | 1 行が 1 要素・1 コンテキスト。有価証券報告書・半期報告書の財務データの本体 |
| `filings.company_financials` | 1 行が 1 社・1 決算期。有報の損益・貸借対照表・キャッシュ・フローの主要な項目と営業利益率・ROE などの指標を、会計基準をまたいで統一したもの |
| `filings.company_financials_semiannual` | 1 行が 1 社・1 中間期。半期報告書の同じ項目を `company_financials` と同じ列にまとめたもの（ROE・ROA は無し） |
| `filings.company_metrics` | 1 行が 1 社・1 決算期。`company_financials` から計算した EBITDA・フリー・キャッシュ・フロー・粗利率・販管費率・流動比率・D/E レシオ・配当性向・DOE・前期比・3 年の年平均成長率・決算期末の PER・PBR・時価総額・配当利回り・業種内の順位と、業種・上場区分 |
| `filings.industry_benchmarks` | 1 行が 1 業種・1 会計年度・1 指標。`company_metrics` の指標の業種内の四分位数と中央値 |
| `filings.company_financial_checks` | 1 行が 1 件の検算の不一致。`company_financials` の値のうち、総資産 = 負債 + 純資産 などの検算が合わなかったもの |
| `filings.company_financial_check_summary` | 1 行が 1 検算・1 列・1 会計年度・1 会計基準。検算で比べた件数と合わなかった件数 |
| `filings.company_financial_history` | 1 行が 1 書類。有報と訂正有報の財務の値を、EDINET で公表された日時とともに並べたもの。ある時点で公表済みだった値を引ける |
| `filings.business_results` | 1 行が 1 書類・1 会計年度。有報の主要経営指標を会計基準をまたいで統一したもの |
| `filings.human_capital` | 1 行が 1 書類。有報の従業員の状況・女性活躍と育児休業の指標・女性役員 |
| `filings.affiliated_entities` | 1 行が 1 書類・1 関係会社。有報の関係会社の状況（親会社・連結子会社・持分法適用関連会社などの名称・住所・資本金・事業・議決権の所有割合・関係内容） |
| `filings.company_profiles` | 1 行が 1 書類。有報の表紙（会社名・英訳名・本店の所在の場所・電話番号・最寄りの連絡場所）と連結子会社の数・研究開発費 |
| `filings.company_segments` | 1 行が 1 社・1 決算期・1 セグメント。有報のセグメント情報（売上高・セグメント利益・資産・減価償却費・設備投資・従業員数）と、調整額・合計の行 |
| `filings.company_sga_expenses` | 1 行が 1 社・1 決算期・1 費目。有報の販売費及び一般管理費のうち主要な費目と金額 |
| `filings.company_major_shareholders` | 1 行が 1 社・1 決算期・1 株主。有報の大株主の状況（氏名又は名称・住所・所有株式数・持株比率） |
| `filings.company_cross_shareholdings` | 1 行が 1 社・1 決算期・1 銘柄。有報の株式の保有状況のうち、純投資目的以外の投資株式（特定投資株式・みなし保有株式）の銘柄・株式数・貸借対照表計上額・保有目的 |
| `filings.company_text_blocks` | 1 行が 1 社・1 決算期・1 記載事項。有報の事業の内容・事業等のリスク・経営者による分析などの本文（HTML とタグを外した文字列） |
| `filings.company_facilities` | 1 行が 1 社・1 決算期・表の 1 行。有報の主要な設備の状況（事業所名・所在地・設備の内容・科目ごとの帳簿価額・土地の面積・従業員数） |
| `filings.company_main_customers` | 1 行が 1 社・1 決算期・1 顧客。有報のセグメント情報にある主要な顧客ごとの情報（顧客の名称・売上高・関連するセグメント） |

テーブルの結合:

- `documents` と `companies` は `edinet_code`、ファンドの書類と `funds` は `fund_code` で結合できます。ファンドの発行者（運用会社）は `edinet_code` で `companies` と結合できます
- 財務データのテーブルは `document_id` で `documents` と結合できます
- `legal_entity_number`（提出者の法人番号）で houjin_bangou・gbizinfo と結合できます

## 使い方

業種ごとに、直近の決算期の営業利益率と ROE の中央値を比べる:

```sql
WITH latest AS (
  SELECT *
  FROM edinet.filings.company_financials
  QUALIFY row_number() OVER (PARTITION BY edinet_code ORDER BY period_end DESC) = 1
)
SELECT c.industry,
       count(*) AS companies,
       median(l.operating_margin) AS median_operating_margin,
       median(l.roe) AS median_roe
FROM latest AS l
JOIN edinet.filings.companies AS c USING (edinet_code)
WHERE c.listing_status = '上場'
GROUP BY c.industry
ORDER BY median_roe DESC;
```

業種ごとに、直近の決算期の ROE の上位 3 社と、検算が合わなかった値を除いた D/E レシオを並べる:

```sql
SELECT industry, filer_name, fiscal_year, roe, roe_industry_rank, industry_companies, debt_equity_ratio
FROM edinet.filings.company_metrics AS m
WHERE is_latest
  AND listing_status = '上場'
  AND roe_industry_rank <= 3
  AND NOT EXISTS (
    SELECT 1 FROM edinet.filings.company_financial_checks AS c
    WHERE c.edinet_code = m.edinet_code AND c.period_end = m.period_end
  )
ORDER BY industry, roe_industry_rank;
```

検算ごとに、合った割合を調べる:

```sql
SELECT check_name, column_name, sum(compared_rows) AS compared,
  round(1 - sum(mismatched_rows) / sum(compared_rows), 4) AS match_rate
FROM edinet.filings.company_financial_check_summary
GROUP BY ALL
ORDER BY check_name, column_name;
```

2 社の売上高の推移を比べる:

```sql
SELECT filer_name, fiscal_year, net_sales
FROM edinet.filings.business_results
WHERE securities_code IN ('27530', '79740') AND year_offset = 0
ORDER BY filer_name, fiscal_year;
```

市区町村ごとに、本店のある上場会社を数える:

```sql
SELECT h.local_government_code, h.prefecture, h.city_and_county, count(*) AS companies
FROM edinet.filings.companies AS c
JOIN houjin_bangou.legal_entities.legal_entity_numbers AS h ON h.legal_entity_number = c.legal_entity_number
WHERE c.listing_status = '上場'
GROUP BY ALL
ORDER BY companies DESC;
```

全社の売上高を有報の連結・当期の総額で並べる（セグメントの内訳を除くため `context_id` で絞ります）:

```sql
SELECT edinet_code, filer_name, period_end, numeric_value AS net_sales
FROM edinet.filings.financial_facts
WHERE document_type_code = '120'
  AND element_id = 'jppfs_cor:NetSales'
  AND context_id = 'CurrentYearDuration'
ORDER BY numeric_value DESC
LIMIT 20;
```

業種ごとに、最新の有報の平均年間給与と男女の賃金の差異を比べる:

```sql
WITH latest AS (
  SELECT *
  FROM edinet.filings.human_capital
  QUALIFY row_number() OVER (PARTITION BY edinet_code ORDER BY period_end DESC, document_id DESC) = 1
)
SELECT c.industry,
       count(*) AS companies,
       median(l.average_annual_salary) AS median_salary,
       median(l.female_to_male_wage_ratio) AS median_wage_ratio
FROM latest AS l
JOIN edinet.filings.companies AS c USING (edinet_code)
GROUP BY c.industry
ORDER BY median_salary DESC;
```

ある会社の最新の有報に載っている連結子会社を、議決権の所有割合の高い順に並べる:

```sql
WITH latest AS (
  SELECT document_id
  FROM edinet.filings.documents
  WHERE securities_code = '72030' AND document_type_code = '120' AND NOT is_withdrawn
  ORDER BY submit_date DESC
  LIMIT 1
)
SELECT name, address, capital_amount, capital_unit, business, voting_rights_ratio
FROM edinet.filings.affiliated_entities
JOIN latest USING (document_id)
WHERE category_group = '連結子会社'
ORDER BY voting_rights_ratio DESC;
```

電話番号から会社を探す（数字だけにした列で比べます）:

```sql
SELECT edinet_code, company_name, head_office_address, submit_date
FROM edinet.filings.company_profiles
WHERE head_office_phone_digits = '0364358440'
ORDER BY submit_date DESC;
```

日付付きのデータ（株価や自分で作った特徴量など）に、各日付の時点で公表済みだった直近の決算期の財務の値をつなぐ。特徴量は Queria に自分のプライベートデータセットとして置けば、この表と同じ SQL で結合できます（下の例では `my_features.main.daily`、列 `code` は証券コード 4 桁、`ts` は日時）。後から公表された訂正や次の決算期の値は混ざりません。`disclosed_at` は日本時間です:

```sql
WITH history AS (
  -- 各書類が公表された時点で最新の決算期の行だけを残す（過去の決算期を後から訂正した行を外す）
  SELECT *, left(securities_code, 4) AS code
  FROM edinet.filings.company_financial_history
  QUALIFY period_end = max(period_end) OVER (PARTITION BY edinet_code ORDER BY disclosed_at)
)
SELECT f.*, h.period_end, h.revenue, h.operating_income, h.net_income, h.roe, h.disclosed_at
FROM my_features.main.daily AS f
ASOF LEFT JOIN history AS h
  ON f.code = h.code AND f.ts >= h.disclosed_at;
```

## 収録範囲の注意

- 財務データは有価証券報告書と半期報告書が対象です（`financial_facts` の `document_type_code` が 120 / 160）。`business_results`・`human_capital`・`company_profiles` は有価証券報告書だけから作っています。四半期報告書（2024 年 3 月で廃止）は対象外です
- 提出時点の本体だけで、訂正報告書による訂正は反映していません。過去の書類は新しい提出日から順に取り込んでいる途中で、全期間はまだそろっていません
- 書類の本文（PDF）や添付書類は含みません
- EDINET の閲覧可能期間は書類の種類ごとに最長 10 年（縦覧期間と延長期間）で、それを過ぎた書類は取得できません
- 企業マスタ・ファンドマスタは毎回全件を取得し直した最新の状態です

## 財務データの注意

- `financial_facts` は原典に忠実な縦持ちで、財務諸表（jppfs）・企業情報（jpcrp）・主要経営指標（jpcrp の Summary 系）をすべて収録しています。会社をまたいで比べるときは要素 ID（`element_id`、XBRL の標準タクソノミ。`jppfs_cor:NetSales` など）を使ってください
- `context_id` は期間・連結区分・セグメントを表します。個別は `_NonConsolidatedMember` が付き、年度は `CurrentYear`・`PriorNYear` で分かれます
- 半期報告書の値は中間期のものですが、`period_end` は中間期末ではなく事業年度末です。年度の値と混ぜないでください
- `business_results` は、連結の値があれば連結、無ければ個別の値です。IFRS 採用企業の値（RevenueIFRS など）は JP GAAP の列に統合しています。1 書類あたり当期から四期前までの最大 5 会計年度分の行があるので、同じ会計年度が複数の書類に出てきます。各年の有報の当期の値だけを使うときは `year_offset = 0` で絞ってください
- `affiliated_entities` は XBRL 本体（type=1）の「関係会社の状況」の表を列の見出しで読んで作っています。有報に載っている関係会社だけで、大きな会社は主要な関係会社だけを載せています（「上記以外の連結子会社数は 208 社」など）。名称に法人番号は付いていません。投資信託・投資法人の有報には関係会社の状況が無いので含みません。過去の書類は新しい提出日から順に取り込んでいる途中です
- `company_profiles` の表紙の値は提出日時点の記載のままです。電話番号の数字列（`head_office_phone_digits`）は、市外局番の無い記載（「東京(3352)1439」）や番号が 2 つある記載では NULL です。代表者・事務連絡者の氏名は含みません
- 1 株当たり純資産は、IFRS 採用企業では 1 株当たり親会社所有者帰属持分です。外貨建て（USD）で開示された値は含みません。自己資本比率は 0〜1 の比率で、債務超過なら負の値です
- 2026-12-24 に、`financial_facts` の書類の列（`period_end`・`document_description`・`filer_name` など）の選び方を直しました。書類情報の修正で同じ提出日時の行が複数ある書類では、どの行の値になるかが決まっていませんでした。修正後の行の値になります。対象は 757 書類です
- 2026-12-25 に、`company_financials` を訂正有報の値に変えました。訂正有報が出ている 5,820 決算期のうち、売上高が変わるのは 338 決算期です。`is_amended` と `original_document_id` の列を足しました。同じ日に、売上高と営業収益の両方を書いた書類の売上高の選び方も直しました。値が変わるのは 1 社の 10 決算期です
- 2026-12-29 に、`affiliated_entities` の読み方を直し、表の中に書かれた注記の行（「上記のほか、連結子会社５社があります。」など）を会社として数えないようにしました。注記の行にも名称の列があるため、文がそのまま会社名になっていました。対象は約 220 行です。過去の書類には、全件を読み直したビルドから反映されます

## 企業の財務指標の注意

- `company_financials` は、訂正有報が出ている決算期では、最後に提出された訂正有報の値です（`is_amended` が true）。訂正の前の値は `company_financial_history` にあり、`original_document_id` で引けます。公表された時点の値で分析するときは `company_financial_history` を使います
- 売上高・営業収益・営業総収入のうち複数を「主要な経営指標等の推移」に書いた書類は、値の大きいものを売上高にします（営業収益は売上高を含みます）
- `company_financials` の値は、各決算期の有報の財務諸表の本体から取っています。売上高だけは業種ごとに要素が違う（営業収益・経常収益など）ので、「主要な経営指標等の推移」の値を使っています。どの要素を何の列にしたかは `seeds/financial_items.csv` にあります
- 書類の会計基準の要素だけを使います。IFRS へ移った年の有報に載っている日本基準の値は使いません。経常利益は日本基準だけの項目で、IFRS・米国基準の会社は NULL です
- 会社独自の要素で開示された値は、売上高と営業利益の「主要な経営指標等の推移」の値（トヨタ自動車の営業収益など）だけを使います。それ以外の列と、米国基準の会社の財務諸表の本体の値（売上原価・販管費・負債など）は NULL です。米国基準の会社の営業利益は、主要な経営指標に営業利益を載せている会社だけ値があります
- IFRS の会社の 2018 年度以前の有報は、連結財務諸表の本体に XBRL の要素が付いていません。売上原価・販管費・流動資産・負債・純資産・設備投資・減価償却費は NULL で、売上高・営業利益・当期純利益・総資産・自己資本・キャッシュ・フローは主要な経営指標の値です（営業利益は主要な経営指標に載せた会社だけ）
- ROE・ROA は期首と期末の平均で割った値で、決算短信の自己資本当期純利益率と同じ計算です。期首の値と売上高の前期比の前期の値は、同じ有報に載った前期の値です。決算期を変更した年は当期と前期の月数が違うので、売上高の前期比・ROE・ROA もその月数のまま計算した値です
- ビルドのたびに 3 つの検査を流します。総資産 = 負債 + 純資産 が成り立つこと、財務諸表の本体の値と同じ書類の「主要な経営指標等の推移」の値が一致すること、当期純利益が翌年の有報に載った前期の値と一致すること（`tests/mart_company_financials_*.sql`）。会社の記載の誤りや遡って修正した値があるので、後の 2 つは比べた値のうち一定の割合（1%・5%）を超えて食い違ったときに失敗します
- `interest_bearing_debt`（有利子負債）は、貸借対照表の借入金・コマーシャル・ペーパー・社債の要素の合計です。リース債務・リース負債は含めません。ただし IFRS で会社が「有利子負債」の要素にリース負債を含めて書いている場合は、その額のまま使います。どの要素も無い書類は NULL で、借入の無い会社と、会社独自の要素だけで借入金を書いた会社の両方が NULL になります。銀行・保険などの金融業と米国基準の会社も NULL です。どの要素を足したかは `seeds/summed_items.csv` にあります
- `dividends_paid`（配当金の支払額）はキャッシュ・フロー計算書の値で、支出なので負の値です
- 棚卸資産（`inventories`）は、日本基準で「棚卸資産」の合計を書いていない会社は、商品及び製品・仕掛品・原材料及び貯蔵品・販売用不動産などの内訳を足した値です。どの要素を足したかは `seeds/summed_items.csv` にあります
- `reported_roe`・`reported_equity_ratio`・`reported_per`・`reported_payout_ratio` は、会社が「主要な経営指標等の推移」に書いた値をそのまま載せたものです（比率は 0.136 のような小数）。`roe`・`equity_ratio` はこのデータセットで計算した値で、計算の仕方が違うので一致しないことがあります
- `company_financials_semiannual` の期間は事業年度の期首から中間期の末日まで（`period_end`）の 6 か月で、`fiscal_year` と `fiscal_period_end` はその中間期が属する事業年度です。売上高の前期比は、同じ半期報告書に載った前年の中間期と比べた値です。上場会社の半期報告書は 2024 年 4 月以降に始まった事業年度からで、それより前の中間期は四半期報告書にあり、含みません

## 財務分析の指標の注意

- `company_metrics` は `company_financials` の 1 行ごとに指標を足したものです。行の数と `edinet_code`・`period_end` の組は `company_financials` と同じです
- 営業利益・当期純利益・1 株当たり当期純利益の前期比と 3 年の年平均成長率は、同じ会社の前の決算期の行と比べます。決算期を変更した年、間の決算期の行が無い年、比べる前の値が 0 以下の年は NULL です。売上高の前期比（`revenue_growth`）だけは、`company_financials` と同じく同じ有報に載った前期の値と比べた値です
- 配当性向は 1 株当たり配当額 / 1 株当たり当期純利益です。配当は提出会社（個別）の値、1 株当たり当期純利益は連結の会社は連結の値なので、会社が有報に載せる配当性向（個別）とは違うことがあります
- 業種内の順位は、証券コードのある会社の中で業種・会計年度ごとに数えます。業種と上場区分は EDINETコードリストの今の値です
- 株価は EDINET に無いので、`company_metrics` の `stock_price` は、会社が有報の「主要な経営指標等の推移」に書いた期末の PER（`company_financials` の `reported_per`）に 1 株当たり当期純利益を掛けて求めています。`pbr`・`market_cap`・`dividend_yield` はこの株価から計算した、決算期末の時点の値です。PER は丸めて書かれているので、株価と時価総額は概算です
- 時価総額の株数は自己資本 / 1 株当たり純資産で、自己株式を含みません。赤字などで PER が書かれていない決算期の株価は、前の決算期の株価と株主総利回りから求めています。株価を使う指標は、株価を求められない決算期、PER の桁の誤りと見られる行、株数や配当の単位がそろわない行では NULL です。条件は `company_metrics` の列の説明にあります
- `industry_benchmarks` は、`company_metrics` の指標を業種・会計年度ごとに集計した四分位数です。会社の値と同じ業種・会計年度の行を並べると、業種の中での位置がわかります
- `company_segments`・`company_sga_expenses`・`company_major_shareholders`・`company_cross_shareholdings`・`company_text_blocks` は、`company_financials` と同じ書類（決算期ごとに最後に提出した有報）から作っています。`edinet_code` と `period_end` で `company_financials` と結合できます
- `company_segments` には、報告セグメントの行のほかに、報告セグメントの合計・その他・調整額・合計の行があります。報告セグメントだけを足すときは `segment_type = 'segment'` で絞ってください。セグメント利益は会社によって営業利益・経常利益など段階が違うので、`segment_profit_basis` を見て比べてください
- `company_sga_expenses` の費目は会社が選んで載せたものです。小計（販売費・一般管理費など）を載せる会社もあるので、費目を足しても販管費の合計にはなりません
- `company_facilities` と `company_main_customers` は、有報の本文の表（HTML）を読んで列に分けたものです。表の列の並びは会社ごとに違うので、見出しの文字で列を選んでいます。会社独自の書き方の表は列がずれたり空になったりするので、大事な値は `source_url` の有報と見比べてください
- `company_text_blocks` は文章が多いので、読むときは `edinet_code`・`fiscal_year`・`section` で絞ってください

## 数字の検証

値の誤りには、会社が XBRL に書いた値そのものの誤り（単位の書き誤りなど）と、どの要素を何の列にするかの対応表の誤りの 2 つがあります。この 2 つを、有報の中で同じになるはずの数字どうしを比べて見つけます。

- 足し算: 総資産 = 負債 + 純資産、総資産 = 流動資産 + 固定資産 + 繰延資産、経常利益 = 営業利益 + 営業外の損益、現金の増減額 = 3 つのキャッシュ・フロー + 換算差額
- 上限: 売上総利益 ≦ 売上高 - 売上原価、有利子負債 ≦ 負債合計
- 同じ有報の別の場所: 財務諸表の本体の値と「主要な経営指標等の推移」の値、会社が載せた自己資本比率・ROE と計算した値
- 桁: 売上高が前後の決算期から 100 倍を超えて離れていないこと、1 株当たり当期純利益が 当期純利益 / 株数 から 10 倍を超えて離れていないこと
- 翌年の有報: 翌年の有報に前期の値として載った数字との一致。会社が過去の値を修正すると違ってくるので、件数だけを数えます

結果は次の 2 つの表にあります。

- `company_financial_checks` に、検算が合わなかった値を 1 件 1 行で載せます。外れ値に見える値を使う前に、この表に載っていないかを確かめてください
- `company_financial_check_summary` に、検算ごと・列ごと・会計年度ごとの比べた件数と合わなかった件数を載せます

合わない値を直したり消したりはしません。会社が書いた値のまま載せます。

- ビルドのたびに、どれかの検算で `company_financials` の 1% を超える行が合わなくなったら失敗します（`tests/mart_company_financial_checks_within_limits.sql`）。会社の記載の誤りは毎年いくらか出ますが、対応表の誤りは多くの会社で同時に合わなくなるので、ここで止まります
- `company_metrics` は、1 社 1 決算期 1 行であること、指標の値の範囲（流動比率・D/E レシオ・配当性向・PER・PBR・時価総額が負にならない、順位が 1 から業種の会社数まで）、会社ごとに最新の行がちょうど 1 行であることを検査します

営業利益 = 売上総利益 - 販売費及び一般管理費 は検算に使いません。小売・外食の多くは不動産賃貸などの営業収入を売上総利益の後に足すので、正しい値でも合わないためです。

## 従業員・女性活躍の指標の注意

- 値はその有報の当期分だけです。年をまたぐ推移は各年の有報の行を並べて確認してください。`fiscal_year` は `period_end` の年で、`business_results` の `year_offset = 0` の行と同じ数え方です
- 女性活躍・育児休業の指標は 2024 年以降に提出された有報から数値で取れます。2023 年提出分は本文の文章にしか無く、このテーブルでは空です。平均年齢・平均勤続年数・平均年間給与と女性役員は 2019 年提出分からです
- 平均年間給与は提出会社の値で、賞与と基準外賃金を含みます
- 男性の育児休業取得率は、前年度以前に生まれた子の分も数えるため 1 を超えることがあります。算出の根拠（育児・介護休業法施行規則 71 条の 4 第 1 号・第 2 号、女性活躍推進法）が違う値どうしは定義が違います（`male_childcare_leave_rate_basis`）
- 女性役員の比率は有報の提出日時点の値で、無い書類は当期末時点の値です

有報の開示どおりに取り込んだうえで、次のように整えています。

- 男女の賃金の差異に % のまま入力された値（71.4 など）は 100 で割って比率に直しています（2 を超える値が対象）
- 女性管理職比率と女性役員の比率は、1 を超える値を % とみなして 100 で割っています
- 平均年間給与が 10 万円未満か 5,000 万円を超える値は、桁の入力誤りとみなして NULL にしています。平均臨時雇用人員の負の値も NULL です
- 平均年齢・平均勤続年数を年と月に分けて開示している会社は、年に換算して足しています
- 連結子会社ごとの指標は、数値に子会社名が付いていないので含めていません

## 企業マスタの注意

- `address` は市区町村名から始まり、都道府県名は付きません。本店の市区町村コードは、法人番号で houjin_bangou（国税庁 法人番号公表サイト）と結合すると取れます。上場会社はほぼすべて（2026 年 10 月時点で 3,808 社中 3,805 社）が見つかります
- houjin_bangou は登記上の本店の最新の所在地なので、EDINET の `address` と市区町村が違う会社が数十社あります（移転や、実際の本社と登記上の本店が違う場合）

## ライセンス

このリポジトリのコードのライセンスは [MIT](LICENSE.md) です。データには適用されません。データの利用条件は、出典の説明を確認してください。
