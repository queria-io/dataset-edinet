---
$schema: https://fdl.queria.io/schemas/table/v1.json
table: filings.company_segments
title:
  ja: EDINET セグメント情報
  en: EDINET segment information
description:
  ja: '有価証券報告書の「セグメント情報」を、1 書類 × 1 セグメント 1 行にまとめたテーブルです。事業や地域ごとの売上高・利益・資産・従業員数を比べるときに使います。


    - 書類は `company_financials` と同じで、決算期ごとに最後に提出した有報の当期の値です

    - セグメントの行のほかに、報告セグメントの合計・その他・調整額（消去又は全社）・合計の行があります。どの行かは `segment_type` で分かります。報告セグメントだけを足すときは
    `segment_type = ''segment''` で絞ってください

    - 単一セグメントの会社や、セグメント情報を XBRL の値で書いていない書類は行がありません


    そのほかの注意は、このテーブルのガイドにあります。'
  en: 'The segment information in annual securities reports, one row per document
    and segment. Use it to compare revenue, profit, assets and employees by business
    or region.


    - Documents are the same as in `company_financials`: the current-period values
    of the last annual report submitted for each fiscal period

    - Besides the segment rows, there are rows for the total of reportable segments,
    other segments, reconciling items (eliminations and corporate) and the grand total.
    `segment_type` tells which. To add up reportable segments only, filter on `segment_type
    = ''segment''`

    - Companies with a single segment, and documents that do not tag segment information
    as XBRL values, have no rows


    Other notes are in the guide for this table.'
primary_key:
- edinet_code
- period_end
- segment_member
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
- name: accounting_standard
  title:
    ja: 会計基準
    en: Accounting standards
  description:
    ja: Japan GAAP・IFRS・US GAAP など。company_financials と同じ
    en: Japan GAAP, IFRS, US GAAP, etc. Same as company_financials
  dimension: categorical
- name: is_consolidated
  title:
    ja: 連結
    en: Consolidated
  description:
    ja: true なら連結のセグメント情報、false なら個別
    en: true means consolidated segment information, false means non-consolidated
- name: segment_member
  title:
    ja: セグメントの XBRL メンバー
    en: XBRL member of the segment
  description:
    ja: 事業セグメントの軸（jpcrp_cor:OperatingSegmentsAxis）のメンバー。会社独自のメンバーは提出者ごとの名前空間が付く
    en: Member of the business segment axis (jpcrp_cor:OperatingSegmentsAxis). Company-specific
      members carry a namespace for each filer
- name: segment_name
  title:
    ja: セグメント名
    en: Segment name
  description:
    ja: 会社がメンバーに付けた名前（「日本」「自動車」など）。標準のメンバーはタクソノミの名前（「報告セグメント」「調整額」など）
    en: Name the company gave to the member ("日本" (Japan), "自動車" (automobiles), etc.).
      Standard members have the taxonomy names ("報告セグメント" (reportable segments), "調整額"
      (adjustments), etc.)
- name: segment_type
  title:
    ja: セグメントの区分
    en: Segment classification
  description:
    ja: segment = 報告セグメント、reportable_total = 報告セグメントの合計、other = その他（報告セグメントに含まれない事業）、reconciliation
      = 調整額（消去又は全社）、total = 報告セグメントとその他の合計、entity_total = 財務諸表計上額
    en: segment = reportable segment, reportable_total = total of reportable segments,
      other = other (businesses not included in reportable segments), reconciliation
      = adjustments (eliminations or corporate), total = total of reportable segments
      and other, entity_total = amount recorded in the financial statements
  dimension: categorical
- name: revenue
  title:
    ja: 売上高
    en: Net sales
  description:
    ja: セグメントの売上高（外部顧客への売上高と内部売上高の合計）。合計の要素が無いセグメントは 2 つを足した値
    en: Segment sales (total of sales to external customers and intersegment sales).
      For segments without a total element, the sum of the 2
- name: external_revenue
  title:
    ja: 外部顧客への売上高
    en: Sales to external customers
- name: intersegment_revenue
  title:
    ja: セグメント間の内部売上高又は振替高
    en: Intersegment internal sales or transfers
- name: segment_profit
  title:
    ja: セグメント利益
    en: Segment profit
  description:
    ja: 損失は負の値。どの段階の利益かは segment_profit_basis
    en: Losses are negative values. The profit stage is given by segment_profit_basis
- name: segment_profit_basis
  title:
    ja: セグメント利益の段階
    en: Segment profit stage
  description:
    ja: 営業利益・経常利益・税引前利益・セグメント利益（IFRS で会社が定義する利益）のどれで書かれているか
    en: Whether it is stated as operating profit, ordinary profit, profit before tax,
      or segment profit (profit defined by the company under IFRS)
  dimension: categorical
- name: assets
  title:
    ja: セグメント資産
    en: Segment assets
- name: depreciation
  title:
    ja: 減価償却費
    en: Depreciation expense
- name: capital_expenditure
  title:
    ja: 有形固定資産及び無形固定資産の増加額
    en: Increase in property, plant and equipment and intangible assets
  description:
    ja: 無ければ「設備の状況」のセグメント別の設備投資額
    en: If absent, the capital investment amount by segment in "Status of Facilities"
- name: impairment_loss
  title:
    ja: 減損損失
    en: Impairment losses
- name: goodwill_amortization
  title:
    ja: のれんの償却額
    en: Goodwill amortization
- name: research_and_development_expenses
  title:
    ja: 研究開発費
    en: Research and development expenses
  description:
    ja: 「研究開発活動」のセグメント別の金額
    en: Amount by segment under "研究開発活動" (research and development activities)
- name: number_of_employees
  title:
    ja: 従業員数
    en: Number of employees
  description:
    ja: 「従業員の状況」のセグメント別の就業人員
    en: Number of employees by segment under "従業員の状況" (status of employees)
- name: temporary_workers
  title:
    ja: 平均臨時雇用人員
    en: Average number of temporary employees
- name: segment_profit_margin
  title:
    ja: セグメント利益率
    en: Segment profit margin
  description: segment_profit / revenue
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
# EDINET セグメント情報

有価証券報告書の「セグメント情報」を、1 書類 × 1 セグメント 1 行にまとめたテーブルです。事業や地域ごとの売上高・利益・資産・従業員数を比べるときに使います。

- 書類は `company_financials` と同じで、決算期ごとに最後に提出した有報の当期の値です
- セグメントの行のほかに、報告セグメントの合計・その他・調整額（消去又は全社）・合計の行があります。どの行かは `segment_type` で分かります。報告セグメントだけを足すときは `segment_type = 'segment'` で絞ってください
- セグメント利益は、会社が業績の評価に使う段階の利益で書かれます（営業利益・経常利益など）。どの段階かは `segment_profit_basis` にあります
- 連結財務諸表を作らない会社は、個別のセグメント情報を載せています（`is_consolidated` が false）
- 単一セグメントの会社や、セグメント情報を XBRL の値で書いていない書類は行がありません
- 金額は円です。どの XBRL の要素を何の列にしたかは、リポジトリの `seeds/segment_items.csv` にあります
