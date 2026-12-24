{{ config(materialized='table') }}

-- financial_facts に入っている書類。次のビルドが int_financial_facts_signatures と比べる。
-- depends_on: {{ ref('mart_financial_facts') }}
select document_id, signature, code_hash
from {{ ref('int_financial_facts_signatures') }}
