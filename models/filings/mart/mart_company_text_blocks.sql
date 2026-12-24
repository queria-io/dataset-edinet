{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='document_id',
    pre_hook=[
        "SET preserve_insertion_order = false",
        "{{ delete_changed_documents(ref('int_company_text_blocks_signatures'), 'int_company_text_blocks_documents') }}"
    ],
    post_hook="RESET preserve_insertion_order"
) }}

-- 文章が多いので、新しい書類と、会社の項目が変わった書類だけを作る（macros/replace_documents.sql）

-- 有価証券報告書の主な記載事項（事業の内容・事業等のリスク・経営者による分析など）の本文を、
-- 1 書類 × 1 記載事項 1 行に並べる。書類は company_financials と同じ（決算期ごとに最後に提出した有報）。
-- 本文は XBRL のテキストブロック（jpcrp_cor:*TextBlock）の HTML。html 列にそのまま、text 列にタグを外した文字列を置く。
-- 記載事項の並びは有報の目次の順（section_order）
with sections (section_order, section, section_title, element_id) as (
    values
        (1, 'company_history', '沿革', 'jpcrp_cor:CompanyHistoryTextBlock'),
        (2, 'business_description', '事業の内容', 'jpcrp_cor:DescriptionOfBusinessTextBlock'),
        (3, 'affiliated_entities', '関係会社の状況', 'jpcrp_cor:OverviewOfAffiliatedEntitiesTextBlock'),
        (4, 'employees', '従業員の状況', 'jpcrp_cor:InformationAboutEmployeesTextBlock'),
        (5, 'management_policy', '経営方針、経営環境及び対処すべき課題等', 'jpcrp_cor:BusinessPolicyBusinessEnvironmentIssuesToAddressEtcTextBlock'),
        (6, 'sustainability', 'サステナビリティに関する考え方及び取組', 'jpcrp_cor:DisclosureOfSustainabilityRelatedFinancialInformationTextBlock'),
        (7, 'business_risks', '事業等のリスク', 'jpcrp_cor:BusinessRisksTextBlock'),
        (8, 'business_results_overview', '業績等の概要', 'jpcrp_cor:OverviewOfBusinessResultsTextBlock'),
        (9, 'management_analysis', '経営者による財政状態、経営成績及びキャッシュ・フローの状況の分析', 'jpcrp_cor:ManagementAnalysisOfFinancialPositionOperatingResultsAndCashFlowsTextBlock'),
        (10, 'critical_contracts', '経営上の重要な契約等', 'jpcrp_cor:CriticalContractsForOperationTextBlock'),
        (11, 'research_and_development', '研究開発活動', 'jpcrp_cor:ResearchAndDevelopmentActivitiesTextBlock'),
        (12, 'capital_expenditures', '設備投資等の概要', 'jpcrp_cor:OverviewOfCapitalExpendituresEtcTextBlock'),
        (13, 'major_facilities', '主要な設備の状況', 'jpcrp_cor:MajorFacilitiesTextBlock'),
        (14, 'planned_facilities', '設備の新設、除却等の計画', 'jpcrp_cor:PlannedAdditionsRetirementsEtcOfFacilitiesTextBlock'),
        (15, 'major_shareholders', '大株主の状況', 'jpcrp_cor:MajorShareholdersTextBlock'),
        (16, 'dividend_policy', '配当政策', 'jpcrp_cor:DividendPolicyTextBlock'),
        (17, 'corporate_governance', 'コーポレート・ガバナンスの概要', 'jpcrp_cor:OverviewOfCorporateGovernanceTextBlock'),
        (18, 'officers', '役員の状況', 'jpcrp_cor:InformationAboutOfficersTextBlock'),
        (19, 'shareholdings', '株式の保有状況', 'jpcrp_cor:ShareholdingsTextBlock')
),

docs as (
    select
        document_id, edinet_code, securities_code, legal_entity_number, filer_name, fiscal_year, period_end
    from {{ ref('mart_company_financials') }}
    where document_id in (
        {{- changed_documents(ref('int_company_text_blocks_signatures'), 'int_company_text_blocks_documents') }}
    )
),

-- 同じ要素が 1 書類に複数あるときは最初の行（空でない行を優先）を使う。本文を集計に載せるとメモリに収まらないので、行の番号だけを集計する
first_rows as (
    select document_id, element_id, arg_min(row_sequence, (value is null, row_sequence)) as row_sequence
    from {{ ref('stg_xbrl_facts') }}
    where document_id in (select document_id from docs)
        and element_id in (select element_id from sections)
        and not is_nil
    group by document_id, element_id
),

blocks as (
    select f.document_id, f.element_id, f.value as html
    from {{ ref('stg_xbrl_facts') }} as f
    join first_rows using (document_id, element_id, row_sequence)
),

-- 並べ替えのメモリを減らすため、本文は並べ替えてから文字列にする
ordered as (
    select
        d.edinet_code,
        d.securities_code,
        d.legal_entity_number,
        d.filer_name,
        d.fiscal_year,
        d.period_end,
        s.section_order,
        s.section,
        s.section_title,
        b.html,
        d.document_id
    from blocks as b
    join sections as s using (element_id)
    join docs as d using (document_id)
    order by d.edinet_code, d.period_end, s.section_order
)

select
    edinet_code,
    securities_code,
    legal_entity_number,
    filer_name,
    fiscal_year,
    period_end,
    section_order,
    section,
    section_title,
    html,
    -- HTML の中の改行は表示に関係ないので先に消し、段落・行・見出しの終わりを改行に、
    -- 表のセルの終わりをタブにしてからタグを外し、よく使う文字参照を戻す。
    -- 空白（全角・ノーブレークスペースを含む）だけの行は詰める
    trim(
        regexp_replace(
            replace(replace(replace(replace(replace(replace(
                regexp_replace(
                    regexp_replace(
                        regexp_replace(regexp_replace(html, '[\r\n]+', '', 'g'), '(?i)<br\s*/?>|</p>|</tr>|</h[1-6]>|</li>|</div>', chr(10), 'g'),
                        '(?i)</t[dh]>', chr(9), 'g'
                    ),
                    '<[^>]*>', '', 'g'
                ),
                '&nbsp;', ' '), '&#160;', ' '), '&lt;', '<'), '&gt;', '>'), '&quot;', '"'), '&amp;', '&'),
            '\n[ \t\x{3000}\x{00A0}]*(\n[ \t\x{3000}\x{00A0}]*)+', chr(10), 'g'
        ),
        chr(10) || chr(9) || ' ' || chr(12288) || chr(160)
    ) as text,
    document_id,
    'https://disclosure2.edinet-fsa.go.jp/WZEK0040.aspx?' || document_id as source_url
from ordered
