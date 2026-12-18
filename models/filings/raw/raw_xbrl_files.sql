{# tabledoc は実テーブルの列だけをアセットとして登録する。 #}
{{ config(materialized='table') }}

select
    doc_id as document_id,
    sha256,
    bytes,
    'application/zip' as media_type,
    doc_id || '.zip' as file_name,
    'https://api.edinet-fsa.go.jp/api/v2/documents/' || doc_id || '?type=1' as source_url,
    fetched_at as retrieved_at
from {{ source('edinet_source', 'xbrl_assets') }} as a
where exists (
    select 1
    from {{ source('edinet_source', 'documents') }} as d
    where d."docID" = a.doc_id
      and d."withdrawalStatus" = '0'
      and d."disclosureStatus" = '0'
      and d."legalStatus" in ('1', '2')
      and d."xbrlFlag" = '1'
)
