{{ config(materialized='table') }}

-- 有報と訂正有報の財務の値を、1 書類 1 行で、EDINET で公表された時刻（提出日時）とともに残す。
-- ある時刻に公表済みだった値は、disclosed_at がその時刻以前の行のうち最後の行。手元の時系列と
-- ASOF JOIN でつなぐと、その時点では知り得なかった値（後の訂正）を混ぜずに済む。
-- 取下げられた書類と、今不開示の書類は含めない
with hidden as (
    select doc_id
    from {{ ref('mart_documents') }}
    where disclosure_status in ('1', '2')
)

select
    edinet_code,
    sec_code,
    corporate_number,
    filer_name,
    fiscal_year,
    period_start,
    period_end,
    submit_datetime as disclosed_at,
    lead(submit_datetime) over (
        partition by edinet_code, period_end order by submit_datetime, doc_id
    ) as superseded_at,
    doc_type_code = '130' as is_amendment,
    * exclude (
        edinet_code, sec_code, corporate_number, filer_name, fiscal_year, period_start, period_end,
        submit_datetime, doc_type_code, doc_id, original_doc_id, submit_date, source_url
    ),
    doc_id,
    original_doc_id,
    source_url
from {{ ref('stg_company_financials_by_document') }} as f
where not exists (select 1 from hidden as h where h.doc_id = f.doc_id)
