-- セグメント・販管費の内訳・大株主・政策保有株式・設備・主要な顧客の表が、tabledoc の primary_key で 1 行に決まることを検証する。
-- 結果が 0 行ならテスト成功。大株主の持株比率が 0〜1 に収まることも見る
select 'company_segments' as model, edinet_code, period_end, segment_member as item_key
from {{ ref('mart_company_segments') }}
group by edinet_code, period_end, segment_member
having count(*) > 1

union all

select 'company_sga_expenses', edinet_code, period_end, element_id
from {{ ref('mart_company_sga_expenses') }}
group by edinet_code, period_end, element_id
having count(*) > 1

union all

select 'company_major_shareholders', edinet_code, period_end, rank::varchar
from {{ ref('mart_company_major_shareholders') }}
group by edinet_code, period_end, rank
having count(*) > 1

union all

select 'company_major_shareholders_ratio', edinet_code, period_end, rank::varchar
from {{ ref('mart_company_major_shareholders') }}
where shareholding_ratio not between 0 and 1

union all

select 'company_cross_shareholdings', edinet_code, period_end, holder || '/' || holding_type || '/' || line_number
from {{ ref('mart_company_cross_shareholdings') }}
group by edinet_code, period_end, holder, holding_type, line_number
having count(*) > 1

union all

select 'company_facilities', edinet_code, period_end, table_number || '/' || line_number
from {{ ref('mart_company_facilities') }}
group by edinet_code, period_end, table_number, line_number
having count(*) > 1

union all

select 'company_main_customers', edinet_code, period_end, line_number::varchar
from {{ ref('mart_company_main_customers') }}
group by edinet_code, period_end, line_number
having count(*) > 1
