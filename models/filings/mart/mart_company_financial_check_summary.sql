{{ config(materialized='table') }}

-- company_financials の検算ごと・列ごとに、比べた件数と合わなかった件数を会計年度と会計基準で分けて数える。
-- 検算の式と差の許容は int_company_financial_comparisons にある
select
    c.check_name,
    c.column_name,
    f.fiscal_year,
    f.accounting_standard,
    count(*) as compared_rows,
    count(*) filter (where not c.is_matched) as mismatched_rows
from {{ ref('int_company_financial_comparisons') }} as c
join {{ ref('mart_company_financials') }} as f using (edinet_code, period_end)
group by all
order by check_name, column_name, fiscal_year, accounting_standard
