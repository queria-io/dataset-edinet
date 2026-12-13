{{ config(materialized='table') }}

select * from {{ ref('stg_companies') }}
-- API が会社ごとに行グループを絞って読めるよう、会社の順に並べて書く（dbt_project.yml）
order by edinet_code
