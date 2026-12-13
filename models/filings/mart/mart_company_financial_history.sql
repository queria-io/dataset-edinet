{{ config(materialized='table') }}

-- 有報と訂正有報の財務の値を、1 書類 1 行で、EDINET で公表された時刻（提出日時）とともに残す。
-- ある時刻に公表済みだった値は、disclosed_at がその時刻以前の行のうち最後の行。手元の時系列と
-- ASOF JOIN でつなぐと、その時点では知り得なかった値（後の訂正）を混ぜずに済む。
-- 取下げられた書類と、今不開示の書類は含めない。半期報告書は company_financials_semiannual にある
with hidden as (
    select document_id
    from {{ ref('mart_documents') }}
    where disclosure_status in ('1', '2')
)

select
    edinet_code,
    securities_code,
    legal_entity_number,
    filer_name,
    fiscal_year,
    period_start,
    period_end,
    submitted_at as disclosed_at,
    lead(submitted_at) over (
        partition by edinet_code, period_end order by submitted_at, document_id
    ) as superseded_at,
    document_type_code = '130' as is_amendment,
    * exclude (
        edinet_code, securities_code, legal_entity_number, filer_name, fiscal_year, period_start, period_end,
        submitted_at, document_type_code, document_id, original_document_id, submit_date, source_url, fiscal_period_end
    ),
    document_id,
    original_document_id,
    source_url
from {{ ref('int_company_financials_by_document') }} as f
where f.document_type_code in ('120', '130')
    and not exists (select 1 from hidden as h where h.document_id = f.document_id)
