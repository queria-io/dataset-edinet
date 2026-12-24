{{ config(materialized='table') }}

-- company_text_blocks に入っている書類。次のビルドが int_company_text_blocks_signatures と比べる。
-- depends_on: {{ ref('mart_company_text_blocks') }}
select document_id, signature, code_hash
from {{ ref('int_company_text_blocks_signatures') }}
