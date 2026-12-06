{{ config(materialized='table') }}

-- 有価証券報告書の当期の財務の値を、1 社 × 1 決算期 1 行に並べる。値の引き方は stg_company_financials_by_document にある。
-- 訂正有報は使わない（訂正の前後は mart_company_financial_history にある）。
-- 同じ決算期に有報が複数ある会社は、値を取れた書類のうち最後に提出した書類を使う
select * exclude (doc_type_code, original_doc_id, submit_datetime)
from {{ ref('stg_company_financials_by_document') }}
where doc_type_code = '120'
qualify row_number() over (
    partition by edinet_code, period_end order by submit_datetime desc, doc_id desc
) = 1
