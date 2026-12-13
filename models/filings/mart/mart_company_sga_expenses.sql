{{ config(materialized='table') }}

-- 有価証券報告書の損益計算書の注記「販売費及び一般管理費のうち主要な費目及び金額」を、
-- 1 書類 × 1 費目 1 行の縦持ちに並べる。書類は company_financials と同じ（決算期ごとに最後に提出した有報）。
--
-- 費目は名前が SGA で終わる要素（jppfs_cor:SalariesAndAllowancesSGA など）。会社独自の費目
-- （jpcrp030000-asr_E02144-000:SecondmentFeeSGA など）も含め、項目名は書類のラベルを使う。
-- 連結の費目が 1 つでもある書類は連結（CurrentYearDuration）、無い書類は個別
-- （CurrentYearDuration_NonConsolidatedMember）の費目を使う。
-- 費目の中に小計（人件費など）がある会社もあるので、費目を足しても販管費の合計にはならない。
-- 同じ要素が書類内で重複して出ることがある（値は同じ）ので max で潰す
with docs as (
    select
        document_id, edinet_code, securities_code, legal_entity_number, filer_name,
        fiscal_year, period_end, accounting_standard, is_consolidated as financials_consolidated, revenue
    from {{ ref('mart_company_financials') }}
),

facts as (
    select
        document_id,
        element_id,
        max(item_name) as item_name,
        context_id = 'CurrentYearDuration_NonConsolidatedMember' as is_non_consolidated,
        max(numeric_value) as amount
    from {{ ref('mart_financial_facts') }}
    where document_type_code = '120'
        and document_id in (select document_id from docs)
        and context_id in ('CurrentYearDuration', 'CurrentYearDuration_NonConsolidatedMember')
        and numeric_value is not null
        and (
            element_id like '%SGA'
            or element_id = 'jppfs_cor:SellingGeneralAndAdministrativeExpenses'
        )
    group by all
),

-- 連結の費目がある書類は連結だけ、無い書類は個別を使う
chosen as (
    select *
    from facts
    qualify is_non_consolidated = min(is_non_consolidated) filter (
        where element_id <> 'jppfs_cor:SellingGeneralAndAdministrativeExpenses'
    ) over (partition by document_id)
),

totals as (
    select document_id, amount as sga_total
    from chosen
    where element_id = 'jppfs_cor:SellingGeneralAndAdministrativeExpenses'
)

select
    d.edinet_code,
    d.securities_code,
    d.legal_entity_number,
    d.filer_name,
    d.fiscal_year,
    d.period_end,
    d.accounting_standard,
    not c.is_non_consolidated as is_consolidated,
    c.element_id,
    -- 項目名は冗長ラベル（「給料及び手当、販売費及び一般管理費」）なので、後ろの「、販売費及び一般管理費」を落とす
    regexp_replace(c.item_name, '、販売費及び一般管理費$', '') as item_name,
    c.amount,
    round(c.amount / nullif(t.sga_total, 0), 4) as share_of_sga,
    -- 売上高は company_financials の値。費目と連結・個別がそろうときだけ割る
    case
        when d.financials_consolidated = not c.is_non_consolidated
            then round(c.amount / nullif(d.revenue, 0), 4)
    end as ratio_to_revenue,
    d.document_id,
    'https://disclosure2.edinet-fsa.go.jp/WZEK0040.aspx?' || d.document_id as source_url
from chosen as c
join docs as d using (document_id)
left join totals as t using (document_id)
where c.element_id <> 'jppfs_cor:SellingGeneralAndAdministrativeExpenses'
-- API が会社ごとに行グループを絞って読めるよう、会社の順に並べて書く（dbt_project.yml）
order by edinet_code, period_end, element_id
