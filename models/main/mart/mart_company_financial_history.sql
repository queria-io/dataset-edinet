{{ config(materialized='table') }}

select
    f.doc_id,
    f.original_doc_id,
    f.parent_doc_id,
    f.edinet_code,
    f.corporate_number,
    f.filer_name,
    f.period_start,
    f.period_end,
    f.submit_datetime,
    f.unavailable_periods,
    f.currently_available,
    f.accounting_standard,
    f.is_consolidated,
    case when f.currently_available then f.revenue end as revenue,
    case when f.currently_available then f.operating_income end as operating_income,
    case when f.currently_available then f.ordinary_income end as ordinary_income,
    case when f.currently_available then f.net_income end as net_income,
    case when f.currently_available then f.total_assets end as total_assets,
    case when f.currently_available then f.net_assets end as net_assets,
    case when f.currently_available then f.source_url end as source_url
from {{ ref('stg_annual_financials_by_document') }} as f
where f.submit_datetime is not null
    and f.period_end is not null
