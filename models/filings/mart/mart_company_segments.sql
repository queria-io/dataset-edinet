{{ config(materialized='table') }}

-- 有価証券報告書の「セグメント情報」を、1 書類 × 1 セグメント 1 行に並べる。
-- 書類は company_financials と同じ（決算期ごとに最後に提出した有報）。
--
-- セグメントは、当期のコンテキスト（CurrentYearDuration_* / CurrentYearInstant_*）のうち、
-- 事業セグメントの軸（jpcrp_cor:OperatingSegmentsAxis）のメンバーを 1 つだけ持つものから取る。
-- 連結財務諸表を作らない会社は個別（NonConsolidatedMember）のセグメント情報を書くので、
-- 連結のセグメントが 1 つも無い書類に限って個別のメンバーを使う。
-- 会社独自のメンバー（jpcrp030000-asr_E03375-000:JapanReportableSegmentsMember など）は会社が付けた
-- 標準ラベル（「日本」など）を、標準のメンバーはタクソノミの標準ラベル（「調整額」など）をセグメント名にする。
-- どの要素を何の列にするかは seeds/segment_items.csv が決める（priority の小さい要素を優先）。
-- 外部顧客への売上高と内部売上高は書いてあるのに、合計の売上高の要素が無いセグメントは、2 つを足して売上高にする
with docs as (
    select
        document_id, edinet_code, securities_code, legal_entity_number, filer_name,
        fiscal_year, period_end, accounting_standard
    from {{ ref('mart_company_financials') }}
),

items as (
    select item, priority, element_id from {{ ref('segment_items') }}
),

contexts as (
    select
        doc_id as document_id,
        context_id,
        regexp_extract(members, '"jpcrp_cor:OperatingSegmentsAxis", "([^"]+)"', 1) as segment_member,
        members like '%NonConsolidatedMember%' as is_non_consolidated
    from {{ ref('raw_xbrl_contexts') }}
    where doc_id in (select document_id from docs)
        and (context_id like 'CurrentYearDuration\_%' escape '\' or context_id like 'CurrentYearInstant\_%' escape '\')
        and members like '%"jpcrp_cor:OperatingSegmentsAxis"%'
        and (
            json_array_length(members) = 1
            or json_array_length(members) = 2 and members like '%NonConsolidatedMember%'
        )
),

-- 連結のセグメントがある書類は連結だけ、無い書類は個別を使う
segment_contexts as (
    select *
    from contexts
    qualify is_non_consolidated = min(is_non_consolidated) over (partition by document_id)
),

facts as (
    select
        f.document_id,
        c.segment_member,
        c.is_non_consolidated,
        f.element_id,
        case
            when f.element_id like 'jpcrp0_____-_sr\_%' escape '\'
                then '*:' || split_part(f.element_id, ':', 2)
            else f.element_id
        end as element_key,
        try_cast(f.value as decimal(38, 4)) as numeric_value
    from {{ ref('stg_xbrl_facts') }} as f
    join segment_contexts as c
        on f.document_id = c.document_id and f.context_id = c.context_id
    where f.document_id in (select document_id from docs)
        and not f.is_nil
),

valued as (
    select
        f.document_id,
        f.segment_member,
        f.is_non_consolidated,
        i.item,
        arg_min(f.numeric_value, i.priority) as value,
        arg_min(f.element_id, i.priority) as element_id
    from facts as f
    join items as i on f.element_key = i.element_id
    where f.numeric_value is not null
    group by all
),

wide as (
    select
        document_id,
        segment_member,
        bool_or(is_non_consolidated) as is_non_consolidated,
        {%- for item in [
            'revenue', 'external_revenue', 'intersegment_revenue', 'segment_profit', 'assets',
            'depreciation', 'capital_expenditure', 'impairment_loss', 'goodwill_amortization',
            'research_and_development_expenses', 'number_of_employees', 'temporary_workers'
        ] %}
        max(value) filter (where item = '{{ item }}') as {{ item }},
        {%- endfor %}
        max(element_id) filter (where item = 'segment_profit') as segment_profit_element
    from valued
    group by document_id, segment_member
),

-- 会社独自のメンバーの名前は書類のラベル、標準のメンバーはタクソノミのラベルから取る
member_labels as (
    select doc_id as document_id, element_id, label
    from {{ ref('raw_xbrl_labels') }}
    where lang = 'ja' and role = 'http://www.xbrl.org/2003/role/label'
        and doc_id in (select document_id from docs)
    qualify row_number() over (partition by doc_id, element_id order by label) = 1
),

standard_labels as (
    select element_id, label
    from {{ ref('raw_taxonomy_labels') }}
    where lang = 'ja' and role = 'http://www.xbrl.org/2003/role/label'
        and element_id like 'jpcrp\_cor:%Member' escape '\'
    qualify row_number() over (partition by element_id order by release desc, file desc) = 1
)

select
    d.edinet_code,
    d.securities_code,
    d.legal_entity_number,
    d.filer_name,
    d.fiscal_year,
    d.period_end,
    d.accounting_standard,
    not w.is_non_consolidated as is_consolidated,
    w.segment_member,
    regexp_replace(coalesce(ml.label, sl.label), '\s*\[メンバー\]$', '') as segment_name,
    case
        -- 会社独自のメンバーは報告セグメントとする。ただし「その他」「消去又は全社」を
        -- 会社が独自に定義したもの（名前が Other で始まる、名前に Elimination などを含み ReportableSegment を含まない）は
        -- それぞれの区分に寄せる
        when w.segment_member not like 'jpcrp\_cor:%' escape '\' then
            case
                when regexp_matches(split_part(w.segment_member, ':', 2), '^(All)?(Other|Otehr)') then 'other'
                when split_part(w.segment_member, ':', 2) not like '%ReportableSegment%'
                    and regexp_matches(split_part(w.segment_member, ':', 2), 'Eliminat|Reconcil|Adjustment|Corporate|Unallocated')
                    then 'reconciliation'
                else 'segment'
            end
        when w.segment_member = 'jpcrp_cor:ReportableSegmentsMember' then 'reportable_total'
        when w.segment_member in (
            'jpcrp_cor:OtherReportableSegmentsMember',
            'jpcrp_cor:OperatingSegmentsNotIncludedInReportableSegmentsAndOtherRevenueGeneratingBusinessActivitiesMember',
            'jpcrp_cor:OtherOperatingSegmentsAxisMember'
        ) then 'other'
        when w.segment_member = 'jpcrp_cor:TotalOfReportableSegmentsAndOthersMember' then 'total'
        when w.segment_member in (
            'jpcrp_cor:ReconcilingItemsMember',
            'jpcrp_cor:UnallocatedAmountsAndEliminationMember',
            'jpcrp_cor:CorporateSharedMember'
        ) then 'reconciliation'
        when w.segment_member = 'jpcrp_cor:EntityTotalMember' then 'entity_total'
        else 'other'
    end as segment_type,
    coalesce(w.revenue, w.external_revenue + coalesce(w.intersegment_revenue, 0)) as revenue,
    w.external_revenue,
    w.intersegment_revenue,
    w.segment_profit,
    -- セグメント利益にどの段階の利益を使ったか
    case
        when w.segment_profit_element in (
            'jppfs_cor:OperatingIncome', 'jppfs_cor:OperatingIncomeINS', 'jpigp_cor:OperatingProfitLossIFRS'
        ) then '営業利益'
        when w.segment_profit_element = 'jpigp_cor:SegmentProfitLossIFRS' then 'セグメント利益'
        when w.segment_profit_element in ('jppfs_cor:OrdinaryIncome', 'jppfs_cor:OrdinaryIncomeBNK') then '経常利益'
        when w.segment_profit_element = 'jpigp_cor:ProfitLossBeforeTaxIFRS' then '税引前利益'
    end as segment_profit_basis,
    w.assets,
    w.depreciation,
    w.capital_expenditure,
    w.impairment_loss,
    w.goodwill_amortization,
    w.research_and_development_expenses,
    w.number_of_employees::bigint as number_of_employees,
    w.temporary_workers::bigint as temporary_workers,
    round(w.segment_profit / nullif(coalesce(w.revenue, w.external_revenue + coalesce(w.intersegment_revenue, 0)), 0), 4)
        as segment_profit_margin,
    d.document_id,
    'https://disclosure2.edinet-fsa.go.jp/WZEK0040.aspx?' || d.document_id as source_url
from wide as w
join docs as d using (document_id)
left join member_labels as ml
    on w.document_id = ml.document_id and w.segment_member = ml.element_id
left join standard_labels as sl
    on w.segment_member = sl.element_id
