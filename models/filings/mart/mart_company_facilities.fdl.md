---
$schema: https://fdl.queria.io/schemas/table/v1.json
table: filings.company_facilities
title:
  ja: EDINET 主要な設備の状況
  en: EDINET major facilities
description:
  ja: '有価証券報告書の「主要な設備の状況」を、1 書類 × 表の 1 行 1 行にまとめたテーブルです。会社がどこにどんな設備を持ち、帳簿価額と従業員数がいくらかを見るときに使います。


    - 書類は `company_financials` と同じで、決算期ごとに最後に提出した有報の表です

    - 金額は円です。有報の単位（千円・百万円）を見出しから読んで円にしています

    - 表の文字から読み取った値なので、会社独自の書き方の表は列がずれたり空になったりします。使う前に `source_url` の有報と見比べてください


    そのほかの注意は、このテーブルのガイドにあります。'
  en: 'The major facilities table in annual securities reports, one row per document
    and table row. Use it to see where a company has which facilities, with their
    book values and employees.


    - Documents are the same as in `company_financials`: the table in the last annual
    report submitted for each fiscal period

    - Amounts are in yen, converted from the unit given in the headings (thousands
    or millions of yen)

    - Values are read from the text of the table, so tables in a company''s own layout
    may have shifted or empty columns. Compare with the report at `source_url` before
    use


    Other notes are in the guide for this table.'
primary_key:
- edinet_code
- period_end
- table_number
- line_number
sources:
- disclosure2
columns:
- name: edinet_code
  title:
    ja: 提出者EDINETコード
    en: Filer EDINET code
  description:
    ja: companies と結合でき、業種や上場区分を取得できる
    en: Can be joined with companies to get industry, listing category, etc.
- name: securities_code
  title:
    ja: 提出者証券コード
    en: Filer securities code
- name: legal_entity_number
  title:
    ja: 提出者法人番号
    en: Filer corporate number
  description:
    ja: 13桁。houjin_bangou / gbizinfo と結合できる
    en: 13 digits. Can be joined with houjin_bangou / gbizinfo
  entity: jp.legal_entity
- name: filer_name
  title:
    ja: 提出者名
    en: Filer name
- name: fiscal_year
  title:
    ja: 会計年度
    en: Fiscal year
  description:
    ja: period_end の年
    en: Year of period_end
- name: period_end
  title:
    ja: 当期会計期間（至）
    en: Current accounting period (to)
- name: line_number
  title:
    ja: 行の番号
    en: Row number
  description:
    ja: 書類の設備の表を上から数えた行の番号（1 から）
    en: Row number in the facilities table of the document, counted from the top (from
      1)
- name: table_number
  title:
    ja: 表の番号
    en: Table number
  description:
    ja: 書類の設備の表を上から数えた番号（1 から）。改ページで分かれた表は別の番号になる
    en: Number of the facilities table in the document, counted from the top (from
      1). Tables split by page breaks get separate numbers
- name: section
  title:
    ja: 区分
    en: Category
  description:
    ja: 表の前の見出しの文字（「提出会社」「国内子会社」「在外子会社」など）
    en: Heading text before the table ("提出会社" (reporting company), "国内子会社" (domestic
      subsidiaries), "在外子会社" (overseas subsidiaries), etc.)
- name: entity_type
  title:
    ja: 区分の種類
    en: Category type
  description:
    ja: reporting_company = 提出会社、domestic_subsidiary = 国内子会社、overseas_subsidiary =
      在外子会社。見出しで決まらない表は NULL
    en: reporting_company = filing company, domestic_subsidiary = domestic subsidiary,
      overseas_subsidiary = overseas subsidiary. NULL for tables where the heading
      does not determine it
  dimension: categorical
- name: company_name
  title:
    ja: 会社名
    en: Company name
  description:
    ja: 子会社の表の会社名
    en: Company name in the subsidiary table
- name: facility_name
  title:
    ja: 事業所名
    en: Establishment name
  description:
    ja: 事業所名・店舗名などの列の 1 行目。括弧の所在地は location に分けている
    en: Line 1 of the column for establishment name, store name, etc. The location
      in parentheses is split into location
- name: location
  title:
    ja: 所在地
    en: Location
  description:
    ja: 事業所名の後ろに括弧で書かれた所在地
    en: Location written in parentheses after the establishment name
- name: segment_name
  title:
    ja: セグメントの名称
    en: Segment name
- name: description
  title:
    ja: 設備の内容
    en: Equipment details
- name: buildings_and_structures
  title:
    ja: 建物及び構築物
    en: Buildings and structures
  description:
    ja: 帳簿価額（円）
    en: Book value (yen)
- name: machinery_and_equipment
  title:
    ja: 機械装置及び運搬具
    en: Machinery, equipment and vehicles
  description:
    ja: 帳簿価額（円）
    en: Book value (yen)
- name: land
  title:
    ja: 土地
    en: Land
  description:
    ja: 帳簿価額（円）
    en: Book value (yen)
- name: land_area
  title:
    ja: 土地の面積
    en: Land area
  description: ㎡
- name: leased_land_area
  title:
    ja: 賃借している土地の面積
    en: Area of leased land
  description:
    ja: 有報が角括弧で書いた面積（㎡）
    en: Area that the annual securities report states in square brackets (㎡)
- name: lease_assets
  title:
    ja: リース資産
    en: Leased assets
  description:
    ja: 帳簿価額（円）
    en: Book value (yen)
- name: right_of_use_assets
  title:
    ja: 使用権資産
    en: Right-of-use assets
  description:
    ja: 帳簿価額（円）
    en: Book value (yen)
- name: construction_in_progress
  title:
    ja: 建設仮勘定
    en: Construction in progress
  description:
    ja: 帳簿価額（円）
    en: Book value (yen)
- name: other_assets
  title:
    ja: その他
    en: Other
  description:
    ja: 帳簿価額（円）。会社が「その他」にまとめた科目
    en: Book value (yen). Accounts the company grouped into "その他" (other)
- name: total_book_value
  title:
    ja: 帳簿価額の合計
    en: Total carrying amount
  description:
    ja: 円。科目に分けず帳簿価額だけを載せる表はその値
    en: yen. For tables that list only the carrying amount without breaking it into
      accounts, that value
- name: employees
  title:
    ja: 従業員数
    en: Number of employees
- name: temporary_employees
  title:
    ja: 臨時従業員数
    en: Number of temporary employees
  description:
    ja: 従業員数の後ろに括弧で書かれた人数（多くは年間の平均人員）
    en: Number written in parentheses after the number of employees (mostly the annual
      average number of personnel)
- name: document_id
  title:
    ja: 書類管理番号
    en: Document control number
  description:
    ja: 値を取った有報。documents / financial_facts と結合できる
    en: Annual securities report from which the value was taken. Can be joined to
      documents / financial_facts
- name: source_url
  title:
    ja: 出典 URL
    en: Source URL
  description:
    ja: EDINET の書類の閲覧ページ
    en: EDINET document viewing page
---
# EDINET 主要な設備の状況

有価証券報告書の「主要な設備の状況」を、1 書類 × 表の 1 行 1 行にまとめたテーブルです。会社がどこにどんな設備を持ち、帳簿価額と従業員数がいくらかを見るときに使います。

- 書類は `company_financials` と同じで、決算期ごとに最後に提出した有報の表です
- 有報の表は会社ごとに列の並びが違います。見出しの文字（「建物及び構築物」「土地」「合計」など）で列を選んで、決まった列に並べています。見出しに無い科目の列は空です
- 提出会社・国内子会社・在外子会社の区分は `entity_type` にあります。表の前の見出し（「(1) 提出会社」など）から取っています
- 金額は円です。有報の単位（千円・百万円）を見出しから読んで円にしています
- 土地の面積は㎡です。有報が括弧で書いた面積を `land_area`、角括弧で書いた賃借中の面積を `leased_land_area` にしています。従業員数の括弧内（臨時従業員の平均人数）は `temporary_employees` です
- 表の文字から読み取った値なので、会社独自の書き方の表は列がずれたり空になったりします。使う前に `source_url` の有報と見比べてください
