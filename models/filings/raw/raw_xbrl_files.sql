{# The original ZIP of each document is an asset of the dataset: this table points at it by sha256
   (asset: true in raw_xbrl_files.tabledoc.yml), so it stays a published table, hidden #}
{{ config(materialized='view') }}

select
    doc_id as document_id,
    sha256,
    bytes,
    'application/zip' as media_type,
    doc_id || '.zip' as file_name,
    'https://api.edinet-fsa.go.jp/api/v2/documents/' || doc_id || '?type=1' as source_url,
    fetched_at as retrieved_at
from {{ source('edinet_source', 'xbrl_files') }}
