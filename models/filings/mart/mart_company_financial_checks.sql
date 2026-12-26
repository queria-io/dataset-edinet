{{ config(materialized='table') }}

-- company_financials の値のうち、検算が合わなかったものを 1 行 1 件で並べる。
-- 有報の数字は会社が XBRL に書いた値をそのまま使っているので、会社の記載の誤り（単位の誤りなど）と、
-- 対応表（seeds/financial_items.csv）が別の要素を拾った誤りの両方がここに出る。
-- 合わなかった行を使わずに集計したいときは、edinet_code と period_end でこの表を除く。
-- 検算の式と差の許容は int_company_financial_comparisons にある。
-- 翌年の有報に載った前期の値との違い（matches_next_report）は、会社が過去の値を修正したものがほとんどなので、
-- ここには載せず、company_financial_check_summary の件数にだけ入れる
select
    f.edinet_code,
    f.securities_code,
    f.filer_name,
    f.fiscal_year,
    f.period_end,
    f.accounting_standard,
    f.is_consolidated,
    c.check_name,
    c.column_name,
    c.value,
    c.expected_value,
    c.value - c.expected_value as difference,
    round((c.value - c.expected_value) / nullif(abs(c.expected_value), 0), 4) as relative_difference,
    f.document_id,
    f.source_url
from {{ ref('int_company_financial_comparisons') }} as c
join {{ ref('mart_company_financials') }} as f using (edinet_code, period_end)
where not c.is_matched
    and c.check_name <> 'matches_next_report'
-- API が会社ごとに行グループを絞って読めるよう、会社の順に並べて書く（dbt_project.yml）
order by f.edinet_code, f.period_end
