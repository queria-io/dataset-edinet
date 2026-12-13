{{ config(materialized='table') }}

-- company_financials から、財務分析でよく使う指標を 1 社 × 1 決算期 1 行で計算する。
-- 業種と上場区分は companies の今の値。前期比・3 年の年平均成長率は、同じ会社の前の決算期の行と比べる。
-- 決算期を変えた年は前の決算期と期間の長さが違うので、前期比と年平均成長率は NULL にする
with financials as (
    select * from {{ ref('mart_company_financials') }}
),

companies as (
    select edinet_code, industry, listing_status
    from {{ ref('mart_companies') }}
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
    from financials as f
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

-- 財務の健全性スコア（Queria 独自の配点）。安全性・収益性・キャッシュ・推移の 4 つを 25 点ずつ、計 0〜100 点。
-- 3 期の推移は、直近 3 期が欠けずに続いているときだけ見る
scored as (
    select
        *,
        case when total_assets is not null and net_assets is not null then
            -- 安全性: 自己資本比率。債務超過は 0 点
            case
                when net_assets < 0 then 0
                when equity_ratio >= 0.6 then 25
                when equity_ratio >= 0.4 then 20
                when equity_ratio >= 0.2 then 12
                when equity_ratio >= 0 then 5
                else 0
            end
            -- 収益性: 営業利益率。営業利益が無い会社（銀行など）は中間の 12 点
            + case
                when operating_margin >= 0.15 then 25
                when operating_margin >= 0.08 then 20
                when operating_margin >= 0.03 then 14
                when operating_margin >= 0 then 8
                when operating_margin < 0 then 0
                else 12
            end
            -- キャッシュ: 営業 CF が正、フリー CF が正、3 期続けて営業 CF が正
            + case when operating_cash_flow > 0 then 10 else 0 end
            + case when operating_cash_flow + investing_cash_flow > 0 then 8 else 0 end
            + case
                when has_2y and operating_cash_flow > 0 and operating_cash_flow_prior > 0 and operating_cash_flow_2y > 0
                    then 7
                else 0
            end
            -- 推移: 売上高の前期比、純資産の増加、3 期続けて純資産が増加
            + case
                when revenue_growth >= 0.05 then 10
                when revenue_growth >= 0 then 7
                when revenue_growth >= -0.05 then 3
                else 0
            end
            + case when has_prior and net_assets > net_assets_prior then 8 else 0 end
            + case when has_2y and net_assets > net_assets_prior and net_assets_prior > net_assets_2y then 7 else 0 end
        end as health_score
    from flagged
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
        health_score,
        case
            when health_score >= 80 then 'A'
            when health_score >= 60 then 'B'
            when health_score >= 40 then 'C'
            when health_score >= 20 then 'D'
            when health_score >= 0 then 'E'
        end as health_rank,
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
        -- 業種内の順位は、証券コードのある会社（その決算期に上場していた会社）の中で数える
        securities_code is not null and industry is not null as is_ranked,
        document_id,
        source_url
    from scored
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
