{{ config(materialized='ephemeral') }}

-- 書類一覧の 1 書類 1 行。同じ書類は、書類情報の修正や再掲で複数の取得日に載る。
-- 提出日時が同じ行は、修正した日時（operated_at）の新しい方を使う。残る同点は行の中身で決め、いつも同じ行を選ぶ
select *
from {{ ref('stg_documents') }} as d
qualify row_number() over (
    partition by document_id
    order by submitted_at desc nulls last, operated_at desc nulls last, cast(d as varchar) desc
) = 1
