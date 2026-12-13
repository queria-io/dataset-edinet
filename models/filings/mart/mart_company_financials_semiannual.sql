{{ config(materialized='table') }}

-- 半期報告書の中間期の財務の値を、1 社 × 1 中間期 1 行に並べる。値の引き方は int_company_financials_by_document にある。
-- 列は company_financials と同じで、期間は事業年度の期首から中間期の末日まで（period_end は中間期の末日）。
-- 期首の値（前期末）が同じ書類に無いので、期首と期末の平均で割る ROE・ROA は入れない。
-- 前期の値（revenue_growth の分母）は、同じ書類に載った前年の中間期の値。
-- 同じ中間期に書類が複数ある会社は、値を取れた書類のうち最後に提出した書類を使う
select * exclude (document_type_code, original_document_id, submitted_at, roe, roa)
from {{ ref('int_company_financials_by_document') }}
where document_type_code = '160'
    and period_end is not null
qualify row_number() over (
    partition by edinet_code, period_end order by submitted_at desc, document_id desc
) = 1
-- API が会社ごとに行グループを絞って読めるよう、会社の順に並べて書く（dbt_project.yml）
order by edinet_code, period_end
