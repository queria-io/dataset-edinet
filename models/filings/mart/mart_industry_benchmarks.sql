{{ config(materialized='table') }}

-- company_metrics の指標を、業種 × 会計年度 × 指標で集計する。
-- 業種内の順位と同じく、証券コードのある会社（その決算期に上場していた会社）だけで数える。
-- 外れ値に引っぱられないよう、平均ではなく四分位数を出す
{% set metrics = [
    'gross_margin', 'operating_margin', 'net_margin', 'sga_ratio', 'rnd_ratio',
    'roe', 'roa', 'equity_ratio', 'asset_turnover', 'current_ratio', 'debt_equity_ratio',
    'payout_ratio', 'dividend_on_equity', 'revenue_growth', 'operating_income_growth',
    'net_income_growth', 'revenue_cagr_3y', 'health_score',
] %}

with listed as (
    select *
    from {{ ref('mart_company_metrics') }}
    where securities_code is not null
        and industry is not null
),

long as (
    unpivot (
        select
            industry,
            fiscal_year,
            {% for m in metrics %}cast({{ m }} as double) as {{ m }}{{ ',' if not loop.last }}
            {% endfor %}
        from listed
    )
    on {{ metrics | join(', ') }}
    into name metric value value
)

select
    industry,
    fiscal_year,
    metric,
    count(*) as companies,
    round(quantile_cont(value, 0.25), 4) as p25,
    round(median(value), 4) as median,
    round(quantile_cont(value, 0.75), 4) as p75
from long
where value is not null
group by industry, fiscal_year, metric
