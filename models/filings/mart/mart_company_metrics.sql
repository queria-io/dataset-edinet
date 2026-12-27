{{ config(materialized='table') }}

-- company_financials から、財務分析でよく使う指標を 1 社 × 1 決算期 1 行で計算する。
-- 業種と上場区分は companies の今の値。前期比・3 年の年平均成長率は、同じ会社の前の決算期の行と比べる。
-- 決算期を変えた年は前の決算期と期間の長さが違うので、前期比と年平均成長率は NULL にする。
-- 期末の株価は EDINET に無いので、会社が書いた PER（期末の株価 ÷ EPS）に EPS を掛けて求める。
-- 赤字などで PER が書かれない決算期は、同じ有報の前の決算期の株価と株主総利回りから求める。
-- 株価を使う指標（PBR・時価総額・配当利回り）は、その株価から計算する
with financials as (
    select * exclude (is_amended, original_document_id) from {{ ref('mart_company_financials') }}
),

companies as (
    select edinet_code, industry, listing_status
    from {{ ref('mart_companies') }}
),

-- 有報の「主要な経営指標等の推移」に書かれた 1 つ前の決算期の PER と EPS
prior_year_figures as (
    select
        edinet_code,
        period_end,
        min(per) filter (where per > 0) as per,
        min(per * basic_eps) as stock_price
    from {{ ref('mart_business_results') }}
    where year_offset = -1 and per * basic_eps > 0
    group by edinet_code, period_end
),

-- 会社が書いた PER から求めた期末の株価。赤字の期の PER をマイナスで書く会社があり、EPS を掛ければ株価になる。
-- PER の桁の誤りを 2 つの方法で見つけて NULL にする。
-- 1. 翌期の有報に書かれた同じ期の PER の 10 倍を超える（後の有報で直されている）
-- 2. 同じ有報の前期の株価（分割の調整済み）の 30 倍を超える
stock_prices as (
    select
        f.edinet_code,
        f.period_end,
        if(f.reported_per > 0, f.reported_per, null) as per,
        f.basic_eps * f.reported_per as stock_price
    from financials as f
    left join prior_year_figures as same_report
        on same_report.edinet_code = f.edinet_code
        and same_report.period_end = f.period_end
    left join prior_year_figures as next_report
        on next_report.edinet_code = f.edinet_code
        and date_trunc('month', next_report.period_end) = date_trunc('month', f.period_end + interval 1 year)
    where f.basic_eps * f.reported_per > 0
        and coalesce(f.reported_per <= next_report.per * 10, true)
        and coalesce(f.basic_eps * f.reported_per <= same_report.stock_price * 30, true)
),

-- 株主総利回りは、5 期前の末日の株価に対する、期末の株価とその間の配当の合計の比率。
-- 株価 = 前の決算期の株価 × 株主総利回りの伸び − その後に受け取った配当。
-- 前の決算期は、同じ有報に PER と株主総利回りのある最も新しい期を使う（分割の調整が同じ値どうしで計算する）
-- 財務の値は訂正後の書類から取るが、株主総利回りの表は元の有報にあるので、書類でなく会社と決算期で結合する
returns as (
    select
        t.edinet_code,
        t.period_end,
        b.year_offset as base_offset,
        b.per * b.basic_eps * t.total_shareholder_return / b.total_shareholder_return as base_price
    from {{ ref('mart_business_results') }} as t
    join {{ ref('mart_business_results') }} as b on b.document_id = t.document_id and b.year_offset < t.year_offset
    where t.year_offset = 0 and b.per * b.basic_eps > 0 and b.total_shareholder_return > 0
    qualify row_number() over (
        partition by t.edinet_code, t.period_end order by b.year_offset desc, t.document_id desc
    ) = 1
),

return_prices as (
    select
        r.edinet_code,
        r.period_end,
        r.base_price - coalesce(sum(d.dividend_per_share), 0) as stock_price
    from returns as r
    left join financials as d
        on d.edinet_code = r.edinet_code
        and d.period_end <= r.period_end
        and date_diff('month', d.period_end, r.period_end) < -12 * r.base_offset
    group by r.edinet_code, r.period_end, r.base_price
    having stock_price > 0
),

-- 期末の株数（自己株式を除く）は、自己資本 ÷ BPS で求める。EPS・BPS と同じく株式分割の調整後の株数になる
priced as (
    select
        f.*,
        s.per,
        coalesce(s.stock_price, cast(r.stock_price as decimal(38, 4))) as stock_price,
        f.owners_equity / nullif(f.bps, 0) as outstanding_shares,
        f.net_income / nullif(f.basic_eps, 0) as average_shares
    from financials as f
    left join stock_prices as s using (edinet_code, period_end)
    left join return_prices as r using (edinet_code, period_end)
),

ordered as (
    select
        f.*,
        c.industry,
        c.listing_status,
        lag(f.period_end) over w as prior_period_end,
        lag(f.operating_income) over w as operating_income_prior,
        lag(f.net_income) over w as net_income_prior,
        lag(f.basic_eps) over w as basic_eps_prior,
        lag(f.total_issued_shares) over w as total_issued_shares_prior,
        lag(f.period_end, 3) over w as period_end_3y,
        lag(f.revenue, 3) over w as revenue_3y,
        lag(f.operating_income, 3) over w as operating_income_3y,
        lag(f.net_income, 3) over w as net_income_3y,
        lag(f.basic_eps, 3) over w as basic_eps_3y,
        lag(f.period_end, 2) over w as period_end_2y,
        lag(f.net_assets) over w as net_assets_prior,
        lag(f.net_assets, 2) over w as net_assets_2y,
        lag(f.operating_cash_flow) over w as operating_cash_flow_prior,
        lag(f.operating_cash_flow, 2) over w as operating_cash_flow_2y,
        f.period_end = max(f.period_end) over (partition by f.edinet_code) as is_latest
    from priced as f
    left join companies as c using (edinet_code)
    window w as (partition by f.edinet_code order by f.period_end)
),

-- has_prior: 1 つ前の行が、この決算期の期首の前日に終わる決算期（決算期を変えていない）。
-- has_2y・has_3y: 2 つ前・3 つ前の行が、ちょうど 24・36 か月前に終わる決算期（間に決算期の変更も欠けた年も無い）
flagged as (
    select
        *,
        coalesce(prior_period_end = period_start - 1, false) as has_prior,
        coalesce(date_diff('month', period_end_2y, period_end) = 24, false) as has_2y,
        coalesce(date_diff('month', period_end_3y, period_end) = 36, false) as has_3y
    from ordered
),

metrics as (
    select
        edinet_code,
        securities_code,
        filer_name,
        industry,
        listing_status,
        fiscal_year,
        period_start,
        period_end,
        is_latest,
        accounting_standard,
        is_consolidated,
        revenue,
        operating_income,
        net_income,
        operating_income + depreciation as ebitda,
        operating_cash_flow + investing_cash_flow as free_cash_flow,
        interest_bearing_debt - cash_and_equivalents as net_debt,
        round(gross_profit / nullif(revenue, 0), 4) as gross_margin,
        operating_margin,
        round(net_income / nullif(revenue, 0), 4) as net_margin,
        round(sga_expenses / nullif(revenue, 0), 4) as sga_ratio,
        round(research_and_development_expenses / nullif(revenue, 0), 4) as rnd_ratio,
        round((operating_cash_flow + investing_cash_flow) / nullif(revenue, 0), 4) as free_cash_flow_margin,
        roe,
        roa,
        equity_ratio,
        round(revenue / nullif(total_assets, 0), 4) as asset_turnover,
        round(current_assets / nullif(current_liabilities, 0), 4) as current_ratio,
        case when owners_equity > 0 then round(interest_bearing_debt / owners_equity, 4) end as debt_equity_ratio,
        case when interest_expenses > 0 then round(operating_income / interest_expenses, 2) end as interest_coverage_ratio,
        case when basic_eps > 0 then round(dividend_per_share / basic_eps, 4) end as payout_ratio,
        case when owners_equity > 0 then round(-dividends_paid / owners_equity, 4) end as dividend_on_equity,
        round(-capital_expenditure / nullif(depreciation, 0), 4) as capex_to_depreciation,
        round(revenue / nullif(number_of_employees, 0)) as revenue_per_employee,
        round(operating_income / nullif(number_of_employees, 0)) as operating_income_per_employee,
        revenue_growth,
        case when has_prior and operating_income_prior > 0
            then round(operating_income / operating_income_prior - 1, 4) end as operating_income_growth,
        case when has_prior and net_income_prior > 0
            then round(net_income / net_income_prior - 1, 4) end as net_income_growth,
        case when has_prior and basic_eps_prior > 0
            then round(basic_eps / basic_eps_prior - 1, 4) end as eps_growth,
        case when has_3y and revenue_3y > 0 and revenue > 0
            then round(power(revenue / revenue_3y, 1 / 3) - 1, 4) end as revenue_cagr_3y,
        case when has_3y and operating_income_3y > 0 and operating_income > 0
            then round(power(operating_income / operating_income_3y, 1 / 3) - 1, 4) end as operating_income_cagr_3y,
        case when has_3y and net_income_3y > 0 and net_income > 0
            then round(power(net_income / net_income_3y, 1 / 3) - 1, 4) end as net_income_cagr_3y,
        case when has_3y and basic_eps_3y > 0 and basic_eps > 0
            then round(power(basic_eps / basic_eps_3y, 1 / 3) - 1, 4) end as eps_cagr_3y,
        round(stock_price, 2) as stock_price,
        per,
        case when bps > 0 then round(stock_price / bps, 2) end as pbr,
        -- 優先株のある会社は自己資本 ÷ BPS が普通株の数にならない。発行済株式総数以下か、
        -- 純利益 ÷ EPS（期中平均の株数）との差が 5% 以内のときだけ使う。
        -- 使えないときは、発行済株式総数の 1.05 倍までの期中平均の株数を使う
        case
            when bps > 0 and (
                outstanding_shares <= total_issued_shares
                or abs(outstanding_shares / nullif(average_shares, 0) - 1) <= 0.05
            ) then round(stock_price * outstanding_shares)
            when average_shares > 0 and average_shares <= total_issued_shares * 1.05
                then round(stock_price * average_shares)
        end as market_cap,
        -- 株式の分割・併合をした期は、EPS だけが分割後の値で、配当は分割前の値（または中間と期末の混在）のことがある。
        -- 期末の株数が発行済株式総数と合わない行と、発行済株式総数が前期の 1.2 倍以上か 0.8 倍以下の行は NULL にする
        case when outstanding_shares between total_issued_shares * 0.5 and total_issued_shares * 1.05
            and coalesce(total_issued_shares > total_issued_shares_prior * 0.8
                and total_issued_shares < total_issued_shares_prior * 1.2, true)
            then round(dividend_per_share / nullif(stock_price, 0), 4) end as dividend_yield,
        -- 業種内の順位は、証券コードのある会社（その決算期に上場していた会社）の中で数える
        securities_code is not null and industry is not null as is_ranked,
        document_id,
        source_url
    from flagged
)

select
    * exclude (is_ranked, document_id, source_url),
    case when is_ranked then count(*) over (partition by is_ranked, industry, fiscal_year) end as industry_companies,
    case when is_ranked and revenue is not null
        then rank() over (partition by is_ranked, industry, fiscal_year, revenue is null order by revenue desc) end
        as revenue_industry_rank,
    case when is_ranked and operating_margin is not null
        then rank() over (partition by is_ranked, industry, fiscal_year, operating_margin is null order by operating_margin desc) end
        as operating_margin_industry_rank,
    case when is_ranked and roe is not null
        then rank() over (partition by is_ranked, industry, fiscal_year, roe is null order by roe desc) end
        as roe_industry_rank,
    document_id,
    source_url
from metrics
-- API が会社ごとに行グループを絞って読めるよう、会社の順に並べて書く（dbt_project.yml）
order by edinet_code, period_end
