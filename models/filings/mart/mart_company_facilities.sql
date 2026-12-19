{{ config(materialized='table') }}

-- 有価証券報告書の「主要な設備の状況」を、表の 1 行 1 行に並べる。
-- 書類は company_financials と同じ（決算期ごとに最後に提出した有報）。
-- 表の列の並びは会社ごとに違うので、見出しの文字で列を選ぶ（stg_text_block_cells）。
-- 帳簿価額は見出しの単位（「帳簿価額（百万円）」）で円に直す。単位の書かれていない表は NULL
with docs as (
    select
        document_id, edinet_code, securities_code, legal_entity_number, filer_name, fiscal_year, period_end
    from {{ ref('mart_company_financials') }}
),

cells as (
    select
        *,
        -- 見出しの最後の段（「帳簿価額（百万円）/建物及び構築物」なら「建物及び構築物」）
        split_part(header, '/', -1) as last_header,
        -- 金額の単位。見出しの括弧書きを先に見て、無ければ表の前の「（単位：千円）」
        coalesce(
            nullif(regexp_extract(header, '[（(](千円|百万円|円)[)）]', 1), ''),
            nullif(regexp_extract(unit, '^(千円|百万円|円)$', 1), '')
        ) as amount_unit
    from {{ ref('stg_text_block_cells') }}
    where element_id = 'jpcrp_cor:MajorFacilitiesTextBlock'
        and context_id = 'FilingDateInstant'
        and document_id in (select document_id from docs)
),

labeled as (
    select
        *,
        case
            when header like '%会社名%' then 'company_name'
            when header like '%セグメント%' or header like '%事業部門%' or header like '%部門の名称%' then 'segment'
            when header like '%設備の内容%' or header like '%設備の種類%' then 'description'
            when header like '%従業員%' or header like '%人員%' then 'employees'
            when header like '%事業所%' or header like '%店舗名%' or header like '%所在地%' or header like '%設備名%'
                then 'facility_name'
            when header like '%建設仮勘定%' then 'construction_in_progress'
            when header like '%使用権%' then 'right_of_use_assets'
            when header like '%リース%' then 'lease_assets'
            when header like '%建物%' then 'buildings_and_structures'
            when header like '%機械%' or header like '%装置%' then 'machinery_and_equipment'
            -- 土地の面積と金額が別の列のとき（「土地/面積(㎡)」「土地/金額」）
            when header like '%土地%' and last_header like '面積%' then 'land_area'
            when header like '%土地%' then 'land'
            when last_header like '合計%' or last_header = '計' then 'total'
            when last_header like 'その他%' then 'other'
            -- 科目に分けず帳簿価額だけを 1 列で載せる表（在外子会社に多い）
            when header like '帳簿価額%' and last_header like '帳簿価額%' then 'total'
        end as field,
        -- colspan で同じ値が隣の列に写ったセル。事業所名を並べてつなぐときに 2 度数えない
        cell is not distinct from lag(cell) over (partition by document_id, row_seq order by column_number)
            as same_as_left
    from cells
),

rows as (
    select
        document_id,
        row_seq,
        any_value(table_seq) as table_seq,
        any_value(section) as section,
        arg_min(cell, column_number) filter (where field = 'company_name') as company_name,
        -- 事業所名が 2 列に分かれる表がある（「北海道」「10店舗」）ので、つなぐ
        string_agg(cell, ' ' order by column_number) filter (where field = 'facility_name' and not same_as_left)
            as facility_name,
        arg_min(cell, column_number) filter (where field = 'segment') as segment_name,
        arg_min(cell, column_number) filter (where field = 'description') as description,
        {% for f in ['buildings_and_structures', 'machinery_and_equipment', 'land', 'lease_assets',
                     'right_of_use_assets', 'construction_in_progress', 'other', 'total'] %}
        arg_min(
            number * case amount_unit when '円' then 1 when '千円' then 1000 when '百万円' then 1000000 end,
            column_number
        ) filter (where field = '{{ f }}') as {{ f }},
        {% endfor %}
        -- 土地のセルの丸括弧は所有している面積、角括弧は賃借している面積（注記でそう書く会社が多い）
        coalesce(
            arg_min(number, column_number) filter (where field = 'land_area'),
            arg_min(number_in_parentheses, column_number) filter (where field = 'land')
        ) as land_area,
        arg_min(number_in_brackets, column_number) filter (where field in ('land', 'land_area')) as leased_land_area,
        arg_min(number, column_number) filter (where field = 'employees')::integer as employees,
        arg_min(number_in_parentheses, column_number) filter (where field = 'employees')::integer as temporary_employees
    from labeled
    group by document_id, row_seq
)

select
    d.edinet_code,
    d.securities_code,
    d.legal_entity_number,
    d.filer_name,
    d.fiscal_year,
    d.period_end,
    r.row_seq + 1 as line_number,
    r.table_seq + 1 as table_number,
    r.section,
    case
        when r.section like '%提出会社%' then 'reporting_company'
        when r.section like '%国内子会社%' then 'domestic_subsidiary'
        when r.section like '%在外子会社%' or r.section like '%海外子会社%' then 'overseas_subsidiary'
    end as entity_type,
    regexp_replace(r.company_name, '\s+', ' ', 'g') as company_name,
    -- 事業所名のセルの 1 行目を名前、括弧書きを所在地とする（「本社工場\n(堺市中区)」）
    trim(regexp_replace(split_part(r.facility_name, chr(10), 1), '[（(][^）)]*[）)]$', '')) as facility_name,
    nullif(trim(regexp_extract(replace(r.facility_name, chr(10), ''), '[（(]([^（(）)]+)[）)]\s*$', 1)), '') as location,
    regexp_replace(r.segment_name, '\s+', '', 'g') as segment_name,
    regexp_replace(r.description, '\s+', '', 'g') as description,
    r.buildings_and_structures::bigint as buildings_and_structures,
    r.machinery_and_equipment::bigint as machinery_and_equipment,
    r.land::bigint as land,
    r.land_area,
    r.leased_land_area,
    r.lease_assets::bigint as lease_assets,
    r.right_of_use_assets::bigint as right_of_use_assets,
    r.construction_in_progress::bigint as construction_in_progress,
    r.other::bigint as other_assets,
    r.total::bigint as total_book_value,
    r.employees,
    r.temporary_employees,
    r.document_id,
    'https://disclosure2.edinet-fsa.go.jp/WZEK0040.aspx?' || r.document_id as source_url
from rows as r
join docs as d using (document_id)
-- 名前も金額も無い行（注記を表に書いた行など）は除く
where coalesce(r.facility_name, r.company_name) is not null
    or r.total is not null
-- API が会社ごとに行グループを絞って読めるよう、会社の順に並べて書く（dbt_project.yml）
order by edinet_code, period_end, table_number, line_number
