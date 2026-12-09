{{ config(materialized='table') }}

-- 書類一覧に載った行を、提出と各回の操作（取下げ・書類情報の修正・不開示）ごとにそのまま残す。
-- 取得し直して同じ行が 2 回入ったものは 1 行にする
select distinct *
from {{ ref('stg_documents') }}
