{{ config(materialized='table') }}

-- 有報の「従業員の状況」「提出会社の指標（女性活躍・育児休業）」「役員の状況」を
-- 1 書類 = 1 行に横持ちにした表。当期の値だけを持つ（過去分は前年の有報の行で追う）。
--
-- context_id の扱い:
--   - 従業員数・臨時雇用人員は CurrentYearInstant が連結、
--     CurrentYearInstant_NonConsolidatedMember が提出会社。セグメント別の行
--     （…ReportableSegment(s)Member・CorporateSharedMember）は使わない
--   - 提出会社の指標は会社ごとに context の付け方が揺れる（NonConsolidatedMember /
--     接尾辞なし / Row1Member）。この順に優先して 1 つ選ぶ。
--     連結子会社の指標（…MetricsOfConsolidatedSubsidiaries）は子会社ごとの行で、
--     数値ファクトに子会社名が無いのでここでは扱わない
--   - 女性役員は FilingDateInstant（提出日時点）。FilingDateInstant が無く
--     CurrentYearInstant（期末）にだけ付けた書類はそちらを使う（人数と比率は同じ時点にそろえる）
-- 同じ element_id × context_id の行が書類内で重複して出ることがある（値は同じ）ので max で潰す。
with facts as (
    select
        document_id,
        edinet_code,
        securities_code,
        legal_entity_number,
        filer_name,
        period_end,
        submit_date,
        element_id,
        context_id,
        numeric_value
    from {{ ref('mart_financial_facts') }}
    where numeric_value is not null
      -- 有報だけ（financial_facts の半期報告書 160 などは混ぜない）
      and document_type_code = '120'
      and (
          element_id in (
              'jpcrp_cor:NumberOfEmployees',
              'jpcrp_cor:AverageNumberOfTemporaryWorkers',
              'jpcrp_cor:AverageAgeYearsInformationAboutReportingCompanyInformationAboutEmployees',
              'jpcrp_cor:AverageAgeMonthsInformationAboutReportingCompanyInformationAboutEmployees',
              'jpcrp_cor:AverageLengthOfServiceYearsInformationAboutReportingCompanyInformationAboutEmployees',
              'jpcrp_cor:AverageLengthOfServiceMonthsInformationAboutReportingCompanyInformationAboutEmployees',
              'jpcrp_cor:AverageAnnualSalaryInformationAboutReportingCompanyInformationAboutEmployees',
              'jpcrp_cor:NumberOfFemaleDirectorsAndOtherOfficers',
              'jpcrp_cor:RatioOfFemaleDirectorsAndOtherOfficers'
          )
          or element_id like 'jpcrp\_cor:%MetricsOfReportingCompany' escape '\'
      )
),

-- 提出会社の指標で使う context の優先順位（小さいほど優先）
ranked as (
    select
        *,
        case context_id
            when 'CurrentYearInstant_NonConsolidatedMember' then 1
            when 'CurrentYearInstant' then 2
            when 'CurrentYearInstant_Row1Member' then 3
        end as context_rank
    from facts
),

metrics as (
    select
        document_id,
        element_id,
        arg_min(numeric_value, context_rank) as numeric_value
    from ranked
    where element_id like '%MetricsOfReportingCompany'
      and context_rank is not null
    group by document_id, element_id
),

-- 育児休業取得率は算出の根拠（育児・介護休業法施行規則 71 条の 4 第 1 号 / 第 2 号、
-- 女性活躍推進法）ごとに別の要素になる。会社はどれか 1 つで開示するので、
-- 全労働者の値を第 1 号 → 第 2 号 → 女性活躍推進法の順に 1 つ選び、根拠を別列に残す
childcare as (
    select
        document_id,
        arg_min(numeric_value, basis_rank) as male_childcare_leave_rate,
        arg_min(basis, basis_rank) as male_childcare_leave_rate_basis
    from (
        select
            document_id,
            numeric_value,
            case
                when element_id like '%Article714Item1Of%' then 1
                when element_id like '%Article714Item2Of%' then 2
                when element_id like '%ActOnPromotionOfWomensActiveEngagement%' then 3
            end as basis_rank,
            case
                when element_id like '%Article714Item1Of%' then '育児・介護休業法施行規則71条の4第1号'
                when element_id like '%Article714Item2Of%' then '育児・介護休業法施行規則71条の4第2号'
                when element_id like '%ActOnPromotionOfWomensActiveEngagement%' then '女性活躍推進法'
            end as basis
        from metrics
        where element_id like 'jpcrp\_cor:AllEmployees%RatioOfMaleEmployeesTakingChildcareLeaveMetricsOfReportingCompany' escape '\'
    )
    where basis_rank is not null
    group by document_id
),

-- 割合の列には % のまま入力された値（71.4 など）が混じる。賃金の差異は女性の方が高い
-- 会社で 1 を少し超えうるので、2 を超える値を % とみなして 100 で割る。
-- 女性管理職比率と女性役員比率は定義上 1 を超えないので、1 を超える値を % とみなす
pivoted as (
    select
        f.document_id,
        any_value(f.edinet_code) as edinet_code,
        any_value(f.securities_code) as securities_code,
        any_value(f.legal_entity_number) as legal_entity_number,
        any_value(f.filer_name) as filer_name,
        any_value(f.period_end) as period_end,
        any_value(f.submit_date) as submit_date,
        max(case when f.element_id = 'jpcrp_cor:NumberOfEmployees' and f.context_id = 'CurrentYearInstant' then f.numeric_value end) as number_of_employees_consolidated,
        max(case when f.element_id = 'jpcrp_cor:NumberOfEmployees' and f.context_id = 'CurrentYearInstant_NonConsolidatedMember' then f.numeric_value end) as number_of_employees,
        max(case when f.element_id = 'jpcrp_cor:AverageNumberOfTemporaryWorkers' and f.context_id = 'CurrentYearInstant' then f.numeric_value end) as temporary_workers_consolidated,
        max(case when f.element_id = 'jpcrp_cor:AverageNumberOfTemporaryWorkers' and f.context_id = 'CurrentYearInstant_NonConsolidatedMember' then f.numeric_value end) as temporary_workers,
        max(case when f.element_id = 'jpcrp_cor:AverageAgeYearsInformationAboutReportingCompanyInformationAboutEmployees' then f.numeric_value end) as average_age_years,
        max(case when f.element_id = 'jpcrp_cor:AverageAgeMonthsInformationAboutReportingCompanyInformationAboutEmployees' then f.numeric_value end) as average_age_months,
        max(case when f.element_id = 'jpcrp_cor:AverageLengthOfServiceYearsInformationAboutReportingCompanyInformationAboutEmployees' then f.numeric_value end) as length_of_service_years,
        max(case when f.element_id = 'jpcrp_cor:AverageLengthOfServiceMonthsInformationAboutReportingCompanyInformationAboutEmployees' then f.numeric_value end) as length_of_service_months,
        max(case when f.element_id = 'jpcrp_cor:AverageAnnualSalaryInformationAboutReportingCompanyInformationAboutEmployees' then f.numeric_value end) as average_annual_salary
    from facts as f
    group by f.document_id
),

-- 女性役員の人数と比率は同じ時点の値にそろえる。提出日時点（FilingDateInstant）の
-- 値が 1 つでもある書類はそれだけを使い、無い書類だけ期末（CurrentYearInstant）を使う
officers as (
    select
        document_id,
        max(case when element_id = 'jpcrp_cor:NumberOfFemaleDirectorsAndOtherOfficers' then numeric_value end) as female_officers,
        max(case when element_id = 'jpcrp_cor:RatioOfFemaleDirectorsAndOtherOfficers' then numeric_value end) as female_officer_ratio
    from facts
    where element_id in ('jpcrp_cor:NumberOfFemaleDirectorsAndOtherOfficers', 'jpcrp_cor:RatioOfFemaleDirectorsAndOtherOfficers')
      and context_id in ('FilingDateInstant', 'CurrentYearInstant')
    group by document_id, context_id
    qualify row_number() over (partition by document_id order by context_id = 'FilingDateInstant' desc) = 1
),

reporting_metrics as (
    select
        document_id,
        max(case when element_id = 'jpcrp_cor:RatioOfFemaleEmployeesInManagerialPositionsMetricsOfReportingCompany' then numeric_value end) as female_manager_ratio,
        max(case when element_id = 'jpcrp_cor:AllEmployeesDifferencesInWagesBetweenMaleAndFemaleEmployeesMetricsOfReportingCompany' then numeric_value end) as female_to_male_wage_ratio,
        max(case when element_id = 'jpcrp_cor:RegularEmployeesDifferencesInWagesBetweenMaleAndFemaleEmployeesMetricsOfReportingCompany' then numeric_value end) as female_to_male_wage_ratio_regular,
        max(case when element_id = 'jpcrp_cor:NonRegularEmployeesDifferencesInWagesBetweenMaleAndFemaleEmployeesMetricsOfReportingCompany' then numeric_value end) as female_to_male_wage_ratio_non_regular
    from metrics
    group by document_id
)

select
    p.document_id,
    p.edinet_code,
    p.securities_code,
    p.legal_entity_number,
    p.filer_name,
    p.period_end,
    year(p.period_end) as fiscal_year,
    p.submit_date,
    p.number_of_employees_consolidated::bigint as number_of_employees_consolidated,
    p.number_of_employees::bigint as number_of_employees,
    -- 人数が負の値は入力誤りなので落とす
    case when p.temporary_workers_consolidated >= 0 then p.temporary_workers_consolidated::bigint end as temporary_workers_consolidated,
    case when p.temporary_workers >= 0 then p.temporary_workers::bigint end as temporary_workers,
    -- 年と月で別の要素に分けて開示する会社がある（42 年 6 月 → 42.5）
    round(p.average_age_years + coalesce(p.average_age_months, 0) / 12, 1) as average_age,
    round(p.length_of_service_years + coalesce(p.length_of_service_months, 0) / 12, 1) as average_length_of_service,
    -- 5,000 万円を超える平均年間給与は桁の入力誤りとみなして落とす（正しい開示の最大は 3,000 万円台）。
    -- 10 万円未満は千円単位の値を円の欄に入れたもの（4,191 など）なので同じく落とす
    case when p.average_annual_salary between 100000 and 50000000 then p.average_annual_salary end as average_annual_salary,
    case when m.female_manager_ratio > 1 then m.female_manager_ratio / 100 else m.female_manager_ratio end as female_manager_ratio,
    case when m.female_to_male_wage_ratio > 2 then m.female_to_male_wage_ratio / 100 else m.female_to_male_wage_ratio end as female_to_male_wage_ratio,
    case when m.female_to_male_wage_ratio_regular > 2 then m.female_to_male_wage_ratio_regular / 100 else m.female_to_male_wage_ratio_regular end as female_to_male_wage_ratio_regular,
    case when m.female_to_male_wage_ratio_non_regular > 2 then m.female_to_male_wage_ratio_non_regular / 100 else m.female_to_male_wage_ratio_non_regular end as female_to_male_wage_ratio_non_regular,
    c.male_childcare_leave_rate,
    c.male_childcare_leave_rate_basis,
    o.female_officers::integer as female_officers,
    case when o.female_officer_ratio > 1 then o.female_officer_ratio / 100 else o.female_officer_ratio end as female_officer_ratio
from pivoted as p
left join reporting_metrics as m using (document_id)
left join childcare as c using (document_id)
left join officers as o using (document_id)
-- 人的資本の項目が 1 つも無い書類（投資法人など）は落とす
where coalesce(
    p.number_of_employees_consolidated, p.number_of_employees,
    p.temporary_workers_consolidated, p.temporary_workers,
    p.average_age_years, p.length_of_service_years, p.average_annual_salary,
    m.female_manager_ratio, m.female_to_male_wage_ratio,
    m.female_to_male_wage_ratio_regular, m.female_to_male_wage_ratio_non_regular,
    c.male_childcare_leave_rate, o.female_officers, o.female_officer_ratio
) is not null
