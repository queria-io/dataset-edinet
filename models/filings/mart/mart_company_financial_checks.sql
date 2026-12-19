{{ config(materialized='table') }}

-- company_financials の値のうち、検算が合わなかったものを 1 行 1 件で並べる。
-- 有報の数字は会社が XBRL に書いた値をそのまま使っているので、会社の記載の誤り（単位の誤りなど）と、
-- 対応表（seeds/financial_items.csv）が別の要素を拾った誤りの両方がここに出る。
-- 合わなかった行を使わずに集計したいときは、edinet_code と period_end でこの表を除く。
-- 差の許容は、百万円単位で開示した値の端数を認める幅（比べる値の 0.1% か 100 万円の大きい方）。
-- 主要な経営指標と比べる当期純利益と売上総利益は、記載の書き分けがあるので比べる値の 1% まで認める
with financials as (
    select
        *,
        lag(revenue) over (partition by edinet_code order by period_end) as revenue_prior_row,
        lead(revenue) over (partition by edinet_code order by period_end) as revenue_next_row
    from {{ ref('mart_company_financials') }}
),

summary as (
    select
        document_id,
        net_sales,
        coalesce(profit_attributable_to_owners, net_income) as net_income
    from {{ ref('mart_business_results') }}
    where year_offset = 0
),

checks as (
    -- 総資産 = 負債 + 純資産
    select
        f.*,
        'balance_sheet' as check_name,
        'total_assets' as column_name,
        f.total_assets as value,
        f.total_liabilities + f.net_assets as expected_value,
        greatest(abs(f.total_liabilities + f.net_assets) * 0.001, 1000000) as tolerance
    from financials as f

    union all by name

    -- 売上総利益は 売上高 - 売上原価 を超えない。
    -- 小売・コンビニは売上高（営業総収入）に不動産賃貸などの営業収入を含め、売上総利益には含めないので、
    -- 売上総利益が 売上高 - 売上原価 より小さいのは正しい。大きいときだけ、売上高か売上原価の取り違えとして出す。
    -- 営業利益 = 売上総利益 - 販売費及び一般管理費 も同じ理由（営業収入が間に入る）で多くの小売で合わないため、検算に使わない
    select
        f.*,
        'gross_profit' as check_name,
        'gross_profit' as column_name,
        f.gross_profit as value,
        f.revenue - f.cost_of_sales as expected_value,
        null as tolerance
    from financials as f
    where f.gross_profit > f.revenue - f.cost_of_sales + greatest(abs(f.revenue) * 0.01, 1000000)

    union all by name

    -- 損益計算書の当期純利益と、同じ有報の「主要な経営指標等の推移」の当期純利益。
    -- IFRS で個別の値の会社は、経営指標の欄に別の定義の利益を書く会社が多いので比べない
    select
        f.*,
        'net_income_matches_summary' as check_name,
        'net_income' as column_name,
        f.net_income as value,
        s.net_income as expected_value,
        greatest(abs(s.net_income) * 0.01, 1000000) as tolerance
    from financials as f
    join summary as s using (document_id)
    where not (f.accounting_standard = 'IFRS' and not f.is_consolidated)

    union all by name

    -- 売上高が前後の決算期の 100 倍を超える、または 100 分の 1 を下回る（単位の書き誤りのことが多い）
    select
        f.*,
        'revenue_jump' as check_name,
        'revenue' as column_name,
        f.revenue as value,
        f.revenue_prior_row as expected_value,
        null as tolerance
    from financials as f
    where f.revenue_prior_row > 0
        and f.revenue_next_row > 0
        and (
            (f.revenue > 100 * f.revenue_prior_row and f.revenue > 100 * f.revenue_next_row)
            or (f.revenue * 100 < f.revenue_prior_row and f.revenue * 100 < f.revenue_next_row)
        )

    union all by name

    -- 有利子負債は負債合計の内訳なので、負債合計を超えない
    select
        f.*,
        'interest_bearing_debt' as check_name,
        'interest_bearing_debt' as column_name,
        f.interest_bearing_debt as value,
        f.total_liabilities as expected_value,
        null as tolerance
    from financials as f
    where f.interest_bearing_debt > f.total_liabilities + greatest(abs(f.total_liabilities) * 0.001, 1000000)
)

select
    edinet_code,
    securities_code,
    filer_name,
    fiscal_year,
    period_end,
    accounting_standard,
    is_consolidated,
    check_name,
    column_name,
    value,
    expected_value,
    value - expected_value as difference,
    round((value - expected_value) / nullif(abs(expected_value), 0), 4) as relative_difference,
    document_id,
    source_url
from checks
where value is not null
    and expected_value is not null
    and (tolerance is null or abs(value - expected_value) > tolerance)
-- API が会社ごとに行グループを絞って読めるよう、会社の順に並べて書く（dbt_project.yml）
order by edinet_code, period_end
