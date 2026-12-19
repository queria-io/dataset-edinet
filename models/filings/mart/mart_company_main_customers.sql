{{ config(materialized='table') }}

-- 有価証券報告書のセグメント情報の「主要な顧客ごとの情報」を、1 書類 × 1 顧客 1 行に並べる。
-- 売上高の 10% 以上を占める外部の顧客が載る。該当が無く記載を省いた会社は行が無い。
-- 書類は company_financials と同じ（決算期ごとに最後に提出した有報）で、当期（CurrentYearDuration）の表だけを使う。
-- 表の列の並びは会社ごとに違うので、見出しの文字で列を選ぶ（stg_text_block_cells）
with docs as (
    select
        document_id, edinet_code, securities_code, legal_entity_number, filer_name, fiscal_year, period_end
    from {{ ref('mart_company_financials') }}
),

cells as (
    select
        *,
        coalesce(
            nullif(regexp_extract(header, '[（(](千円|百万円|円)[)）]', 1), ''),
            nullif(regexp_extract(unit, '^(千円|百万円|円)$', 1), '')
        ) as amount_unit,
        case
            when header like '%セグメント%' then 'segment'
            when header like '%割合%' or header like '%比率%' or header like '%(\%)%' escape '\' or header like '%（\%）%' escape '\'
                or header like '%（％）%' or header like '%(％)%' then 'ratio'
            when header like '%売上%' or header like '%販売%' or header like '%収益%' or header like '%金額%' then 'revenue'
            when header like '%顧客%' or header like '%相手先%' or header like '%名称%' or header like '%氏名%' then 'customer_name'
        end as field
    from {{ ref('stg_text_block_cells') }}
    where element_id = 'jpcrp_cor:InformationForEachOfMainCustomersTextBlock'
        and context_id = 'CurrentYearDuration'
        and document_id in (select document_id from docs)
),

rows as (
    select
        document_id,
        row_seq,
        arg_min(cell, column_number) filter (where field = 'customer_name') as customer_name,
        arg_min(
            number * case amount_unit when '円' then 1 when '千円' then 1000 when '百万円' then 1000000 end,
            column_number
        ) filter (where field = 'revenue') as revenue,
        arg_min(cell, column_number) filter (where field = 'segment') as segment_name,
        arg_min(number, column_number) filter (where field = 'ratio') as revenue_ratio_pct
    from cells
    group by document_id, row_seq
)

select
    d.edinet_code,
    d.securities_code,
    d.legal_entity_number,
    d.filer_name,
    d.fiscal_year,
    d.period_end,
    row_number() over (partition by r.document_id order by r.row_seq) as line_number,
    -- 名称の末尾の注記番号（「（注）１」「※２」）を外し、改行を空白にする
    trim(regexp_replace(
        regexp_replace(r.customer_name, '\s*(（注[）)]|\(注\)|※)\s*[0-9０-９,、，・.．\s]*$', ''),
        '\s+', ' ', 'g'
    )) as customer_name,
    r.revenue::bigint as revenue,
    regexp_replace(r.segment_name, '\s+', '', 'g') as segment_name,
    -- 有報に割合の列があるときだけ（0〜1）
    r.revenue_ratio_pct / 100 as reported_revenue_ratio,
    r.document_id,
    'https://disclosure2.edinet-fsa.go.jp/WZEK0040.aspx?' || r.document_id as source_url
from rows as r
join docs as d using (document_id)
-- 名称の無い行、「合計」の行は除く
where r.customer_name is not null
    and regexp_replace(r.customer_name, '\s+', '', 'g') not in ('計', '合計', '小計')
-- API が会社ごとに行グループを絞って読めるよう、会社の順に並べて書く（dbt_project.yml）
order by edinet_code, period_end, line_number
