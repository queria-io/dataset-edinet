---
$schema: https://fdl.queria.io/schemas/table/v1.json
table: filings.company_metrics
title:
  ja: EDINET 企業の財務分析指標（決算期ごと）
  en: EDINET company financial analysis metrics by fiscal period
description:
  ja: |-
    `company_financials` の値から計算した財務分析の指標（EBITDA・粗利率・D/E レシオ・配当性向・成長率・PER・PBR・時価総額・業種内の順位など）を、1 社 1 決算期 1 行にまとめたテーブルです。業種と上場区分の列があります。

    - 会社の最新の決算期の行は `is_latest` が true です
    - `stock_price`・`per`・`pbr`・`market_cap`・`dividend_yield` は決算期末の時点の概算で、今の株価の値ではありません。`per` は赤字の決算期では NULL です
    - 検算が合わなかった値は `company_financial_checks` にあります。除いて集計するときは `edinet_code` と `period_end` で除いてください

    そのほかの注意は、このテーブルのガイドにあります。
  en: |-
    Financial analysis metrics calculated from `company_financials` (EBITDA, gross margin, debt-to-equity ratio, payout ratio, growth rates, PER, PBR, market capitalization, rank within the industry, and others), with one row per company per fiscal period. Includes industry and listing status columns.

    - `is_latest` is true for the company's latest fiscal period.
    - `stock_price`, `per`, `pbr`, `market_cap`, and `dividend_yield` are approximate values as of the end of the fiscal period, not current values. `per` is NULL for loss-making periods.
    - Values that failed the cross-checks are listed in `company_financial_checks`. To exclude them, filter by `edinet_code` and `period_end`.

    Other notes are in the guide of this table.
primary_key: [edinet_code, period_end]
sources: [disclosure2]
columns:
  - name: edinet_code
    title:
      ja: 提出者EDINETコード
      en: Filer EDINET code
    description:
      ja: company_financials・companies と結合できる
      en: Can be joined with company_financials and companies
  - name: securities_code
    title:
      ja: 提出者証券コード
      en: Filer securities code
  - name: filer_name
    title:
      ja: 提出者名
      en: Filer name
  - name: industry
    title:
      ja: 業種
      en: Industry
    description:
      ja: EDINETコードリストの提出者業種（東証 33 業種など）。今の値
      en: Filer industry in the EDINET code list (such as the 33 TSE industries). Current value
    dimension: categorical
  - name: listing_status
    title:
      ja: 上場区分
      en: Listing category
    description:
      ja: 上場 / 非上場。今の値
      en: '"上場" (listed) / "非上場" (unlisted). Current value'
    dimension: categorical
  - name: fiscal_year
    title:
      ja: 会計年度
      en: Fiscal year
    description:
      ja: period_end の年
      en: Year of period_end
  - name: period_start
    title:
      ja: 当期会計期間（自）
      en: Current accounting period (from)
  - name: period_end
    title:
      ja: 当期会計期間（至）
      en: Current accounting period (to)
  - name: is_latest
    title:
      ja: 最新の決算期
      en: Latest fiscal period
    description:
      ja: この会社の行のうち period_end が最も新しい行なら true
      en: true if this is the row with the newest period_end among the rows of this company
  - name: accounting_standard
    title:
      ja: 会計基準
      en: Accounting standards
    dimension: categorical
  - name: is_consolidated
    title:
      ja: 連結の値
      en: Consolidated value
    description:
      ja: true なら連結、false なら個別の値
      en: true means consolidated values, false means non-consolidated values
  - name: revenue
    title:
      ja: 売上高
      en: Net sales
  - name: operating_income
    title:
      ja: 営業利益
      en: Operating profit
  - name: net_income
    title:
      ja: 親会社株主に帰属する当期純利益
      en: Net income attributable to owners of parent
  - name: ebitda
    title: EBITDA
    description:
      ja: operating_income + depreciation（営業利益 + 減価償却費）
      en: operating_income + depreciation (operating profit + depreciation)
  - name: free_cash_flow
    title:
      ja: フリー・キャッシュ・フロー
      en: Free cash flow
    description:
      ja: operating_cash_flow + investing_cash_flow（営業活動と投資活動のキャッシュ・フローの合計）
      en: operating_cash_flow + investing_cash_flow (sum of cash flows from operating and investing activities)
  - name: net_debt
    title:
      ja: 純有利子負債
      en: Net interest-bearing debt
    description:
      ja: interest_bearing_debt - cash_and_equivalents。負の値なら現金の方が多い
      en: interest_bearing_debt - cash_and_equivalents. A negative value means cash is larger
  - name: gross_margin
    title:
      ja: 売上総利益率
      en: Gross profit margin
    description: gross_profit / revenue
  - name: operating_margin
    title:
      ja: 売上高営業利益率
      en: Operating margin on sales
    description:
      ja: company_financials と同じ値
      en: Same value as company_financials
  - name: net_margin
    title:
      ja: 売上高当期純利益率
      en: Net profit margin on sales
    description: net_income / revenue
  - name: sga_ratio
    title:
      ja: 販管費率
      en: SG&A ratio
    description:
      ja: 販売費及び一般管理費 ÷ 売上高
      en: Selling, general and administrative expenses ÷ sales
  - name: rnd_ratio
    title:
      ja: 研究開発費率
      en: R&D expense ratio
    description:
      ja: 研究開発費 ÷ 売上高
      en: Research and development expenses ÷ net sales
  - name: free_cash_flow_margin
    title:
      ja: フリー・キャッシュ・フロー・マージン
      en: Free cash flow margin
    description:
      ja: フリー・キャッシュ・フロー ÷ 売上高
      en: Free cash flow ÷ sales
  - name: roe
    title:
      ja: 自己資本利益率（ROE）
      en: Return on equity (ROE)
    description:
      ja: company_financials と同じ値
      en: Same value as company_financials
  - name: roa
    title:
      ja: 総資産利益率（ROA）
      en: Return on assets (ROA)
    description:
      ja: company_financials と同じ値
      en: Same value as company_financials
  - name: equity_ratio
    title:
      ja: 自己資本比率
      en: Equity ratio
    description:
      ja: company_financials と同じ値
      en: Same value as company_financials
  - name: asset_turnover
    title:
      ja: 総資産回転率
      en: Total asset turnover
    description:
      ja: 売上高 ÷ 期末の総資産（回）
      en: Net sales ÷ total assets at period end (times)
  - name: current_ratio
    title:
      ja: 流動比率
      en: Current ratio
    description:
      ja: current_assets / current_liabilities（1.5 なら 150%）
      en: current_assets / current_liabilities (1.5 means 150%)
  - name: debt_equity_ratio
    title:
      ja: D/E レシオ
      en: D/E ratio
    description:
      ja: interest_bearing_debt / owners_equity。自己資本が 0 以下なら NULL。銀行・保険などの金融業は借入の書き方が違うので、有利子負債が NULL のことが多い
      en: interest_bearing_debt / owners_equity. NULL if equity is 0 or less. Financial businesses such as banks and insurers report borrowings differently, so interest-bearing debt is often NULL
  - name: interest_coverage_ratio
    title:
      ja: インタレスト・カバレッジ・レシオ
      en: Interest coverage ratio
    description:
      ja: 営業利益 ÷ 支払利息（倍）。支払利息が 0 か無い行（IFRS の会社の多く）は NULL
      en: Operating profit ÷ interest expense (times). NULL for rows where interest expense is 0 or missing (many IFRS companies)
  - name: payout_ratio
    title:
      ja: 配当性向
      en: Payout ratio
    description:
      ja: dividend_per_share / basic_eps。1 株当たり当期純利益が 0 以下なら NULL。配当は提出会社の値、1 株当たり当期純利益は連結の会社は連結の値
      en: dividend_per_share / basic_eps. NULL if earnings per share is 0 or less. Dividends are the filing company's value; earnings per share is the consolidated value for companies with consolidated statements
  - name: dividend_on_equity
    title:
      ja: 株主資本配当率（DOE）
      en: Dividend on equity ratio (DOE)
    description:
      ja: キャッシュ・フロー計算書の配当金の支払額 ÷ 期末の自己資本。期首と期末の平均ではないので、会社が公表する DOE とは少し違う
      en: Dividends paid in the cash flow statement ÷ equity at the end of the period. Because it is not the average of the beginning and end of the period, it differs slightly from the DOE published by companies
  - name: capex_to_depreciation
    title:
      ja: 設備投資・減価償却費比率
      en: Ratio of capital investment to depreciation
    description:
      ja: 有形固定資産の取得による支出 ÷ 減価償却費。1 を超えると、減価償却費より多く設備に投資している
      en: Purchase of property, plant and equipment ÷ depreciation. Above 1 means investing in equipment more than depreciation
  - name: revenue_per_employee
    title:
      ja: 従業員 1 人当たり売上高
      en: Net sales per 1 employee
    description:
      ja: 売上高 ÷ 期末の従業員数（円）。連結の会社は連結の従業員数で割る
      en: Net sales ÷ number of employees at period end (yen). Consolidated companies are divided by the consolidated number of employees
  - name: operating_income_per_employee
    title:
      ja: 従業員 1 人当たり営業利益
      en: Operating profit per 1 employee
    description:
      ja: 営業利益 ÷ 期末の従業員数（円）
      en: Operating profit ÷ number of employees at period end (yen)
  - name: revenue_growth
    title:
      ja: 売上高の前期比
      en: Net sales change from previous period
    description:
      ja: company_financials と同じ値（同じ有報に載った前期の値と比べる）
      en: Same value as company_financials (compare with the previous period's value reported in the same annual securities report)
  - name: operating_income_growth
    title:
      ja: 営業利益の前期比
      en: Operating profit change from previous period
    description:
      ja: 前の決算期の行の operating_income と比べた値（0.05 なら 5% 増）
      en: Value compared with operating_income in the row of the previous fiscal period (0.05 means a 5% increase)
  - name: net_income_growth
    title:
      ja: 当期純利益の前期比
      en: Net income change from previous period
    description:
      ja: 前の決算期の行の net_income と比べた値
      en: Value compared with net_income in the row of the previous fiscal period
  - name: eps_growth
    title:
      ja: 1株当たり当期純利益の前期比
      en: Year-on-year ratio of net income per share
    description:
      ja: 前の決算期の行の basic_eps と比べた値。株式分割の年は分割の前後で比べた値になる
      en: Value compared with basic_eps in the row of the previous fiscal period. In years with a stock split, it compares values before and after the split
  - name: revenue_cagr_3y
    title:
      ja: 売上高の 3 年の年平均成長率
      en: 3-year compound annual growth rate of net sales
    description:
      ja: 3 つ前の決算期（36 か月前に終わる決算期）の行と比べた年平均成長率
      en: Compound annual growth rate compared with the row 3 fiscal periods earlier (the period ending 36 months earlier)
  - name: operating_income_cagr_3y
    title:
      ja: 営業利益の 3 年の年平均成長率
      en: 3-year compound annual growth rate of operating profit
  - name: net_income_cagr_3y
    title:
      ja: 当期純利益の 3 年の年平均成長率
      en: 3-year compound annual growth rate of net income
  - name: eps_cagr_3y
    title:
      ja: 1 株当たり当期純利益の 3 年の年平均成長率
      en: 3-year average annual growth rate of net income per share
    description:
      ja: 3 期前と今期の 1 株当たり当期純利益から計算。どちらかが 0 以下なら NULL
      en: Calculated from earnings per share 3 periods earlier and in the current period. NULL if either is 0 or less
  - name: stock_price
    title:
      ja: 決算期末の株価（概算）
      en: Stock price at fiscal period end (approximate)
    description:
      ja: 会社が書いた PER × 1 株当たり当期純利益（円）。PER が書かれていない決算期は、同じ有報の前の決算期の株価 × 株主総利回りの伸び − その後の配当。株式分割の調整は有報の 1 株当たり当期純利益と同じ
      en: PER stated by the company × basic EPS (JPY). For a period without a stated PER, the price of an earlier period in the same report × growth in total shareholder return − dividends since then. Adjustment for stock splits follows the basic EPS in the annual securities report
  - name: per
    title:
      ja: 株価収益率（PER）
      en: Price-earnings ratio (PER)
    description:
      ja: 決算期末の株価 ÷ 1 株当たり当期純利益（倍）。company_financials の reported_per のうち、桁の誤りと見られる値を除いたもの。1 株当たり当期純利益が 0 以下なら NULL
      en: Stock price at fiscal period end ÷ basic EPS (times). reported_per in company_financials, excluding values that appear to have a digit error. NULL when basic EPS is 0 or less
  - name: pbr
    title:
      ja: 株価純資産倍率（PBR）
      en: Price-to-book ratio (PBR)
    description:
      ja: stock_price ÷ 1 株当たり純資産（倍）。1 株当たり純資産が 0 以下なら NULL
      en: stock_price ÷ net assets per share (times). NULL when net assets per share is 0 or less
  - name: market_cap
    title:
      ja: 決算期末の時価総額（概算）
      en: Market capitalization at fiscal period end (approximate)
    description:
      ja: stock_price × 期末の株数（円）。株数は自己資本 ÷ 1 株当たり純資産で求め、自己株式を含まない。優先株があるなどで普通株の数と合わない行は、当期純利益 ÷ 1 株当たり当期純利益（期中の平均の株数）を使い、それも発行済株式総数と合わなければ NULL
      en: stock_price × number of shares at period end (JPY). The number of shares is equity ÷ net assets per share and excludes treasury shares. When it does not match the number of common shares, for example because of preferred shares, net income ÷ basic EPS (the average number of shares during the period) is used, or NULL if that does not match the total number of issued shares either
  - name: dividend_yield
    title:
      ja: 配当利回り
      en: Dividend yield
    description:
      ja: 1 株当たり配当額 ÷ stock_price（0.03 なら 3%）。その決算期の配当の実績で、特別配当を含む。株式の分割・併合で配当と株価の単位がそろわない行は NULL
      en: Dividend per share ÷ stock_price (0.03 is 3%). Based on actual dividends for the fiscal period, including special dividends. NULL for rows where the dividend and the stock price are not on the same share basis because of a stock split or reverse split
  - name: industry_companies
    title:
      ja: 業種の会社数
      en: Number of companies in the industry
    description:
      ja: 同じ業種・同じ会計年度で、証券コードのある会社の数
      en: Number of companies with a securities code in the same industry and fiscal year
  - name: revenue_industry_rank
    title:
      ja: 売上高の業種内順位
      en: Net sales rank within industry
    description:
      ja: 同じ業種・同じ会計年度の中で売上高の大きい順。1 が最も大きい
      en: Rank by net sales, descending, within the same industry and fiscal year. 1 is the largest
  - name: operating_margin_industry_rank
    title:
      ja: 営業利益率の業種内順位
      en: Operating margin rank within industry
  - name: roe_industry_rank
    title:
      ja: ROE の業種内順位
      en: ROE rank within industry
  - name: document_id
    title:
      ja: 書類管理番号
      en: Document control number
    description:
      ja: 値を取った有価証券報告書
      en: Annual securities report from which the value was taken
  - name: source_url
    title:
      ja: 出典 URL
      en: Source URL
    description:
      ja: EDINET の書類の閲覧ページ
      en: EDINET document viewing page
---
# EDINET 企業の財務分析指標（決算期ごと）

`company_financials` の値から、財務分析でよく使う指標（EBITDA・フリー・キャッシュ・フロー・粗利率・販管費率・流動比率・D/E レシオ・配当性向・DOE・前期比・3 年の年平均成長率・PER・PBR・時価総額・配当利回り・業種内の順位）を計算し、1 社 1 決算期 1 行にまとめたテーブルです。業種と上場区分の列があるので、`companies` と結合せずに業種ごとの比較ができます。

- 会社の最新の決算期の行は `is_latest` が true です
- 前期比と 3 年の年平均成長率は、同じ会社の前の決算期の行と比べた値です。決算期を変更した年と、間の決算期の行が無い年は NULL です。比べる前の値が 0 以下（赤字）のときも NULL です
- 業種内の順位は、証券コードのある会社の中で、業種（`industry`）と会計年度（`fiscal_year`）ごとに大きい順に数えた順位です
- 業種と上場区分は EDINETコードリストの今の値です。過去に業種を変えた会社も、今の業種で数えます
- `stock_price`・`per`・`pbr`・`market_cap`・`dividend_yield` は決算期末（`period_end`）の時点の値で、今の株価の値ではありません。EDINET に株価は無いので、有報に会社が書いた PER に 1 株当たり当期純利益を掛けて期末の株価を求めています。PER は丸めて書かれているので、株価と時価総額は概算です
- 赤字の決算期は PER が書かれないことが多いので、同じ有報の前の決算期の株価と株主総利回り（期末の株価と配当の合計の比率）から株価を求めています。両方が分かる決算期で比べると、差の中央値は 1.2%、95% の行で 7% 以内です。有報に載っている前の 4 期がすべて赤字の会社と、上場して最初の有報の会社は、株価を使う指標が NULL です
- PER の桁の誤りと見られる行（翌期の有報の同じ期の値の 10 倍を超える行と、同じ有報の前期から株価が 30 倍を超えて増えた行）も NULL です
- 検算が合わなかった値は `company_financial_checks` にあります。除いて集計するときは `edinet_code` と `period_end` で除いてください
