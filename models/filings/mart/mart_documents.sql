{{ config(materialized='table') }}

-- 書類一覧は同じ書類を提出日と、取下げ・書類情報の修正などの操作日に載せるので、document_id ごとに 1 行へ畳む。
-- 最後の操作の行（操作の無い書類は提出日の行）を使うので、取下げ・修正・不開示の状態は今の状態になる。
-- 各回の行は document_history にある
select *
from {{ ref('stg_documents') }}
qualify row_number() over (
    partition by document_id
    order by operated_at desc nulls last, submitted_at desc nulls last, filer_name nulls last
) = 1
