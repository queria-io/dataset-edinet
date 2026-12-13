{{ config(materialized='table') }}

-- 有価証券報告書の「株式の保有状況」のうち、保有目的が純投資目的以外の目的である投資株式
-- （特定投資株式・みなし保有株式）の銘柄ごとの明細を、1 書類 × 1 銘柄 1 行に並べる。
-- 書類は company_financials と同じ（決算期ごとに最後に提出した有報）。
--
-- 要素の名前は {項目}DetailsOf{特定投資株式 / みなし保有株式}...PurposesOtherThanPureInvestment{開示する会社} の形をしている。
-- 開示する会社は、提出会社（ReportingCompany）か、持株会社の場合の投資株式の計上額が最も大きい会社
-- （LargestHoldingCompany）・次に大きい会社（SecondLargestHoldingCompany）。
-- 銘柄ごとの値は CurrentYearInstant_Row{n}Member（当期）と Prior1YearInstant_Row{n}Member（前期）にあり、
-- 同じ n が同じ銘柄の行。銘柄名・保有目的などの文字列は当期のコンテキストにだけある
with docs as (
    select
        document_id, edinet_code, securities_code, legal_entity_number, filer_name, fiscal_year, period_end
    from {{ ref('mart_company_financials') }}
),

facts as (
    select
        document_id,
        regexp_extract(
            element_id,
            '^jpcrp_cor:(\w+?)DetailsOf(SpecifiedInvestment|DeemedHoldingsOf)(?:EquitySecurities|Shares)HeldForPurposesOtherThanPureInvestment(ReportingCompany|LargestHoldingCompany|SecondLargestHoldingCompany)$',
            ['field', 'holding_type', 'holder']
        ) as parts,
        context_id like 'Prior1YearInstant%' as is_prior,
        try_cast(regexp_extract(context_id, '_Row([0-9]+)Member$', 1) as integer) as line_number,
        max(value) as value
    from {{ ref('stg_xbrl_facts') }}
    where document_id in (select document_id from docs)
        and element_id like 'jpcrp\_cor:%DetailsOf%PurposesOtherThanPureInvestment%Company' escape '\'
        and (context_id like 'CurrentYearInstant\_Row%Member' escape '\' or context_id like 'Prior1YearInstant\_Row%Member' escape '\')
        and not is_nil
    group by all
),

fields as (
    select
        document_id,
        case parts.holder
            when 'ReportingCompany' then 'reporting_company'
            when 'LargestHoldingCompany' then 'largest_holding_company'
            when 'SecondLargestHoldingCompany' then 'second_largest_holding_company'
        end as holder,
        case parts.holding_type when 'SpecifiedInvestment' then 'specified' else 'deemed' end as holding_type,
        line_number,
        parts.field as field,
        is_prior,
        trim(regexp_replace(value, '[\r\n\t ]+', ' ', 'g')) as value
    from facts
    where parts.field <> '' and line_number is not null
),

wide as (
    select
        document_id,
        holder,
        holding_type,
        line_number,
        max(value) filter (where field = 'NameOfSecurities' and not is_prior) as security_name,
        try_cast(max(value) filter (where field = 'NumberOfSharesHeld' and not is_prior) as decimal(38, 0)) as shares_held,
        try_cast(max(value) filter (where field = 'BookValue' and not is_prior) as decimal(38, 0)) as book_value,
        try_cast(max(value) filter (where field = 'NumberOfSharesHeld' and is_prior) as decimal(38, 0)) as shares_held_prior,
        try_cast(max(value) filter (where field = 'BookValue' and is_prior) as decimal(38, 0)) as book_value_prior,
        -- 保有目的は、目的・業務提携の概要・定量的な保有効果・株式数が増えた理由を 1 つのセルに書く要素と、
        -- 分けて書く要素がある。1 つのセルの要素を優先する
        coalesce(
            max(value) filter (
                where field = 'PurposeOfShareholdingOverviewOfBusinessAllianceQuantitativeEffectsOfShareholdingAndReasonForIncreaseInNumberOfShares'
                    and not is_prior
            ),
            max(value) filter (
                where field = 'PurposeOfShareholdingQuantitativeEffectsOfShareholdingAndReasonForIncreaseInNumberOfShares'
                    and not is_prior
            ),
            max(value) filter (where field = 'PurposesOfHolding' and not is_prior)
        ) as holding_purpose,
        max(value) filter (
            where field = 'WhetherIssuerOfAforementionedSharesHoldsReportingCompanysShares' and not is_prior
        ) as issuer_holds_shares
    from fields
    group by document_id, holder, holding_type, line_number
)

select
    d.edinet_code,
    d.securities_code,
    d.legal_entity_number,
    d.filer_name,
    d.fiscal_year,
    d.period_end,
    w.holder,
    w.holding_type,
    w.line_number,
    w.security_name,
    w.shares_held,
    w.book_value,
    w.shares_held_prior,
    w.book_value_prior,
    w.holding_purpose,
    w.issuer_holds_shares,
    d.document_id,
    'https://disclosure2.edinet-fsa.go.jp/WZEK0040.aspx?' || d.document_id as source_url
from wide as w
join docs as d using (document_id)
where w.security_name is not null
-- API が会社ごとに行グループを絞って読めるよう、会社の順に並べて書く（dbt_project.yml）
order by edinet_code, period_end, holder, holding_type, line_number
