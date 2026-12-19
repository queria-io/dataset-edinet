{{ config(materialized='table') }}

-- 有価証券報告書の「大株主の状況」を、1 書類 × 1 株主 1 行に並べる。
-- 書類は company_financials と同じ（決算期ごとに最後に提出した有報）。
-- 株主ごとの値は CurrentYearInstant_No{n}MajorShareholdersMember のコンテキストにあり、n が表の上からの順番。
-- 氏名又は名称・住所は表のセルの文字列なので、改行やタブを空白 1 つにする
with docs as (
    select
        document_id, edinet_code, securities_code, legal_entity_number, filer_name, fiscal_year, period_end
    from {{ ref('mart_company_financials') }}
),

facts as (
    select
        document_id,
        element_id,
        try_cast(regexp_extract(context_id, '^CurrentYearInstant_No([0-9]+)MajorShareholdersMember$', 1) as integer) as rank,
        max(value) as value
    from {{ ref('stg_xbrl_facts') }}
    where document_id in (select document_id from docs)
        and context_id like 'CurrentYearInstant\_No%MajorShareholdersMember' escape '\'
        and element_id in (
            'jpcrp_cor:NameMajorShareholders',
            'jpcrp_cor:AddressMajorShareholders',
            'jpcrp_cor:NumberOfSharesHeld',
            'jpcrp_cor:ShareholdingRatio'
        )
        and not is_nil
    group by all
),

wide as (
    select
        document_id,
        rank,
        trim(regexp_replace(max(value) filter (where element_id = 'jpcrp_cor:NameMajorShareholders'), '[\r\n\t ]+', ' ', 'g'))
            as shareholder_name,
        trim(regexp_replace(max(value) filter (where element_id = 'jpcrp_cor:AddressMajorShareholders'), '[\r\n\t ]+', ' ', 'g'))
            as shareholder_address,
        try_cast(max(value) filter (where element_id = 'jpcrp_cor:NumberOfSharesHeld') as decimal(38, 0)) as shares_held,
        try_cast(max(value) filter (where element_id = 'jpcrp_cor:ShareholdingRatio') as decimal(10, 4)) as shareholding_ratio
    from facts
    where rank is not null
    group by document_id, rank
)

select
    d.edinet_code,
    d.securities_code,
    d.legal_entity_number,
    d.filer_name,
    d.fiscal_year,
    d.period_end,
    w.rank,
    w.shareholder_name,
    w.shareholder_address,
    w.shares_held,
    w.shareholding_ratio,
    d.document_id,
    'https://disclosure2.edinet-fsa.go.jp/WZEK0040.aspx?' || d.document_id as source_url
from wide as w
join docs as d using (document_id)
where w.shareholder_name is not null
-- API が会社ごとに行グループを絞って読めるよう、会社の順に並べて書く（dbt_project.yml）
order by edinet_code, period_end, rank
