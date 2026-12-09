{{ config(materialized='table') }}

-- 有報の「関係会社の状況」を 1 社 1 行にした表。行の読み取りと型付けは stg_affiliated_entities
with docs as (
    select *
    from {{ ref('stg_documents') }}
    qualify row_number() over (partition by document_id order by submitted_at desc) = 1
)

select
    a.document_id,
    d.edinet_code,
    d.securities_code,
    d.legal_entity_number,
    d.filer_name,
    d.period_end,
    year(d.period_end) as fiscal_year,
    d.submit_date,
    a.* exclude (document_id)
from {{ ref('stg_affiliated_entities') }} as a
left join docs as d on a.document_id = d.document_id
