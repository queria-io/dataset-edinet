-- 指標の値の範囲を検証する。結果が 0 行ならテスト成功。
-- 流動比率・D/E レシオ・配当性向は、分母が正のときだけ計算しているので負にならない
-- （有利子負債・流動資産・配当は負にならない）。順位は 1 から業種の会社数まで。
-- 株価を使う指標は、PER が正の行だけで計算しているので負にならない（配当の無い会社の配当利回りは 0）。
-- 会社ごとに is_latest の行はちょうど 1 行。
select
    edinet_code,
    filer_name,
    period_end,
    current_ratio,
    debt_equity_ratio,
    payout_ratio,
    industry_companies,
    revenue_industry_rank,
    roe_industry_rank
from {{ ref('mart_company_metrics') }}
where current_ratio < 0
   or debt_equity_ratio < 0
   or payout_ratio < 0
   or stock_price <= 0
   or per <= 0
   or pbr < 0
   or market_cap <= 0
   or dividend_yield < 0
   or revenue_industry_rank not between 1 and industry_companies
   or operating_margin_industry_rank not between 1 and industry_companies
   or roe_industry_rank not between 1 and industry_companies

union all

select edinet_code, null, null, null, null, null, null, null, null
from {{ ref('mart_company_metrics') }}
group by edinet_code
having count(*) filter (where is_latest) <> 1
