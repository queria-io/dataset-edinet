{{ config(materialized='table') }}

-- 各決算期について、値を取れた当初の有報のうち最後に提出した書類を使う。
select * exclude (submit_datetime, doc_type_code, original_doc_id, parent_doc_id, unavailable_periods, currently_available)
from {{ ref('stg_annual_financials_by_document') }}
where doc_type_code = '120' and currently_available
qualify row_number() over (
    partition by edinet_code, period_end order by submit_datetime desc, doc_id desc
) = 1
