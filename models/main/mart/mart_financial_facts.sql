{{ config(alias='stg_financial_facts', materialized='view') }}

-- 公開ファクトの収録範囲は、有報・半期報告書の当初提出分。
-- 訂正有報の値は、元の書類との対応を確認した履歴テーブルで提供する。
select *
from {{ ref('stg_financial_facts_by_document') }}
where doc_type_code in ('120', '160')
