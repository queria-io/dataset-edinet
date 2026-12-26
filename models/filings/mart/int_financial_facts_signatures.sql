{{ config(materialized='table') }}

-- financial_facts に入れる書類と、その書類の行を決める値のハッシュ。前回と違う書類だけを financial_facts で作り直す。
-- 1 度取得した書類のファクトは変わらないので、ハッシュに入れるのは、書類一覧から付ける列・元データの種類・
-- 項目名を引くタクソノミのラベル・相対年度。code_hash はモデルの SQL のハッシュ
with docs as (
    select * from {{ ref('int_latest_documents') }}
),

xbrl_docs as (
    select distinct document_id from {{ ref('stg_xbrl_contexts') }}
),

sources as (
    select document_id, 'xbrl' as source from xbrl_docs
    union all
    select distinct document_id, 'csv' as source
    from {{ ref('stg_csv_facts') }}
    where csv_type not like 'jpaud%'
        and document_id not in (select document_id from xbrl_docs)
),

labels as (
    select namespace, md5(string_agg(element_id || '=' || label, chr(10) order by element_id)) as h
    from {{ ref('stg_taxonomy_item_names') }}
    group by namespace
),

-- 名前空間のラベルが無い書類の項目名は、'*'（最も新しい年版）から引く
document_labels as (
    select
        n.document_id,
        string_agg(n.prefix || '=' || coalesce(l.h, latest.h, ''), ',' order by n.prefix) as h
    from {{ ref('stg_xbrl_namespaces') }} as n
    left join labels as l on n.namespace = l.namespace
    left join labels as latest on latest.namespace = '*'
    where n.namespace <> ''
    group by n.document_id
),

relative_years as (
    select document_id, string_agg(context_prefix || '=' || coalesce(relative_year, ''), ',' order by context_prefix) as h
    from (
        select distinct document_id, split_part(context_id, '_', 1) as context_prefix
        from {{ ref('stg_xbrl_contexts') }}
    )
    join {{ ref('context_relative_years') }} using (context_prefix)
    group by document_id
)

select
    s.document_id,
    md5(cast({
        'source': s.source,
        'labels': l.h,
        'relative_years': r.h,
        'edinet_code': d.edinet_code,
        'securities_code': d.securities_code,
        'legal_entity_number': d.legal_entity_number,
        'filer_name': d.filer_name,
        'document_type_code': d.document_type_code,
        'period_end': d.period_end,
        'submit_date': d.submit_date,
        'document_description': d.document_description
    } as varchar)) as signature,
    '{{ models_code_hash('mart_financial_facts') }}' as code_hash
from sources as s
left join docs as d using (document_id)
left join document_labels as l using (document_id)
left join relative_years as r using (document_id)
