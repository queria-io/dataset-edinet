-- company_metrics は company_financials と同じく 1 社 × 1 決算期 1 行。結果が 0 行ならテスト成功。
-- 行数が company_financials と違えば、companies との結合で行が増えたか減った。
select edinet_code, period_end, count(*) as rows
from {{ ref('mart_company_metrics') }}
group by all
having count(*) > 1

union all

select 'row count differs' as edinet_code, null as period_end, abs(m.rows - f.rows) as rows
from (select count(*) as rows from {{ ref('mart_company_metrics') }}) as m,
    (select count(*) as rows from {{ ref('mart_company_financials') }}) as f
where m.rows <> f.rows
