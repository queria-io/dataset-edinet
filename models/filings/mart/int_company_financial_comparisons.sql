{{ config(materialized='table') }}

-- company_financials の値と、それと合うはずの値を、1 決算期 × 1 検算 × 1 列に 1 行で並べる。
-- 合った行も残し、company_financial_checks（合わなかった行）と company_financial_check_summary（件数）が読む。
-- 比べる相手の値が無い決算期は行を作らない（比べた件数に数えない）。
-- 差の許容は、百万円単位で開示した値の端数を認める幅（比べる値の 0.1% か 100 万円の大きい方）を基本にし、
-- 記載の書き分けがある項目だけ広げる
with financials as (
    select
        *,
        lag(revenue) over (partition by edinet_code order by period_end) as revenue_prior_row,
        lead(revenue) over (partition by edinet_code order by period_end) as revenue_next_row
    from {{ ref('mart_company_financials') }}
),

{#- 主要な経営指標等の推移と比べる列（company_financials の列, business_results の式） -#}
{%- set summary_columns = [
    ('revenue', 's.net_sales'),
    ('net_income', 'coalesce(s.profit_attributable_to_owners, s.net_income)'),
    ('total_assets', 's.total_assets'),
    ('net_assets', "case when f.accounting_standard = 'Japan GAAP' then s.net_assets end"),
    ('owners_equity', "case when f.accounting_standard = 'IFRS' then s.net_assets end"),
    ('cash_and_equivalents', 's.cash_and_equivalents'),
    ('operating_cash_flow', 's.operating_cash_flow'),
    ('investing_cash_flow', 's.investing_cash_flow'),
    ('financing_cash_flow', 's.financing_cash_flow'),
] %}

-- 主要な経営指標等の推移。書類の会計基準と連結・個別は company_financials の同じ書類の行のもの。
-- 後に訂正された有報は、訂正前の数字なので比べない（company_financials に行があるのは訂正後の書類だけ）
summary as (
    select b.*, d.accounting_standard, d.is_consolidated
    from {{ ref('mart_business_results') }} as b
    join financials as d
        on b.document_id = d.document_id
),

compared as (
    -- 総資産 = 負債 + 純資産
    select
        edinet_code, period_end,
        'balance_sheet' as check_name,
        'total_assets' as column_name,
        total_assets as value,
        total_liabilities + net_assets as expected_value,
        abs(value - expected_value) <= greatest(abs(expected_value) * 0.001, 1000000) as is_matched
    from financials

    union all

    -- 総資産 = 流動資産 + 固定資産（IFRS は非流動資産） + 繰延資産
    select
        edinet_code, period_end,
        'asset_breakdown', 'total_assets',
        total_assets as value,
        current_assets + noncurrent_assets + coalesce(deferred_assets, 0) as expected_value,
        abs(value - expected_value) <= greatest(abs(expected_value) * 0.001, 1000000)
    from financials

    union all

    -- 売上総利益は 売上高 - 売上原価 を超えない。
    -- 小売・コンビニは売上高（営業総収入）に不動産賃貸などの営業収入を含め、売上総利益には含めないので、
    -- 売上総利益が 売上高 - 売上原価 より小さいのは正しい。大きいときだけ、売上高か売上原価の取り違えとして出す。
    -- 営業利益 = 売上総利益 - 販売費及び一般管理費 も同じ理由（営業収入が間に入る）で多くの小売で合わないため、検算に使わない
    select
        edinet_code, period_end,
        'gross_profit', 'gross_profit',
        gross_profit as value,
        revenue - cost_of_sales as expected_value,
        value <= expected_value + greatest(abs(revenue) * 0.01, 1000000)
    from financials

    union all

    -- 経常利益 = 営業利益 + 営業外収益 - 営業外費用（日本基準だけにある段階）。
    -- 百万円未満を切り捨てた 3 つの値を足すので、端数の差は 200 万円まで認める
    select
        edinet_code, period_end,
        'ordinary_income', 'ordinary_income',
        ordinary_income as value,
        operating_income + non_operating_income - non_operating_expenses as expected_value,
        abs(value - expected_value) <= greatest(abs(expected_value) * 0.001, 2000000)
    from financials
    where accounting_standard = 'Japan GAAP'

    union all

    -- 現金及び現金同等物の増減額 = 営業・投資・財務のキャッシュ・フロー + 換算差額。
    -- 投資・財務・換算差額の行が無い会社は 0 として足す。端数の差は総資産の 0.1% まで認める
    select
        edinet_code, period_end,
        'cash_flow', 'net_change_in_cash',
        net_change_in_cash as value,
        operating_cash_flow + coalesce(investing_cash_flow, 0) + coalesce(financing_cash_flow, 0)
            + coalesce(exchange_effect_on_cash, 0) as expected_value,
        abs(value - expected_value) <= greatest(total_assets * 0.001, 2000000)
    from financials

    union all

    -- 有利子負債は負債合計の内訳なので、負債合計を超えない
    select
        edinet_code, period_end,
        'interest_bearing_debt', 'interest_bearing_debt',
        interest_bearing_debt as value,
        total_liabilities as expected_value,
        value <= expected_value + greatest(abs(expected_value) * 0.001, 1000000)
    from financials

    union all

    -- 売上高が前後の決算期の 100 倍を超える、または 100 分の 1 を下回る（単位の書き誤りのことが多い）
    select
        edinet_code, period_end,
        'revenue_jump', 'revenue',
        revenue as value,
        revenue_prior_row as expected_value,
        not (
            (value > 100 * expected_value and value > 100 * revenue_next_row)
            or (value * 100 < expected_value and value * 100 < revenue_next_row)
        )
    from financials
    where revenue_prior_row > 0
        and revenue_next_row > 0

    union all

    -- 1 株当たり当期純利益 = 当期純利益 / 株数。株数は期中の平均で割り、株式分割・併合の扱いも会社で違うので、
    -- 期末の発行済株式総数と、自己資本 / 1 株当たり純資産の両方と 10 倍を超えて違うときだけ、単位の誤りとして出す
    select
        edinet_code, period_end,
        'eps_scale', 'basic_eps',
        basic_eps as value,
        net_income / nullif(total_issued_shares, 0) as expected_value,
        abs(value) between abs(expected_value) / 10 and abs(expected_value) * 10
            or abs(value) between abs(net_income * bps / nullif(owners_equity, 0)) / 10
                and abs(net_income * bps / nullif(owners_equity, 0)) * 10
    from financials
    where basic_eps <> 0
        and net_income <> 0
        and bps <> 0
        and owners_equity <> 0

    union all

    -- 会社が載せた自己資本比率と、自己資本 / 総資産。差は 0.02（2 ポイント）まで認める
    select
        edinet_code, period_end,
        'reported_equity_ratio', 'reported_equity_ratio',
        reported_equity_ratio as value,
        equity_ratio as expected_value,
        abs(value - expected_value) <= 0.02
    from financials

    union all

    -- 会社が載せた ROE と、計算した ROE。分母を期首と期末の平均にする会社と期末にする会社があるので、
    -- どちらかと 0.02（2 ポイント）か計算値の 2 割の大きい方までの差なら合ったとみなす
    select
        edinet_code, period_end,
        'reported_roe', 'reported_roe',
        reported_roe as value,
        roe as expected_value,
        least(abs(value - expected_value), abs(value - net_income / nullif(owners_equity, 0)))
            <= greatest(0.02, 0.2 * abs(expected_value))
    from financials
    where owners_equity > 0
{% for column, summary_value in summary_columns %}
    union all

    -- 財務諸表の本体の値と、同じ有報の「主要な経営指標等の推移」の当期の値。
    -- IFRS で個別の値の会社は、経営指標の欄に別の定義の利益を書く会社が多いので比べない
    select
        f.edinet_code, f.period_end,
        '{{ 'net_income_matches_summary' if column == 'net_income' else 'matches_summary' }}', '{{ column }}',
        f.{{ column }} as value,
        {{ summary_value }} as expected_value,
        abs(value - expected_value) <= greatest(abs(expected_value) * {{ '0.01' if column in ('net_income', 'revenue') else '0.001' }}, 1000000)
    from financials as f
    join summary as s using (document_id)
    where s.year_offset = 0
        and f.accounting_standard in ('Japan GAAP', 'IFRS')
        and not (f.accounting_standard = 'IFRS' and not f.is_consolidated)

    union all

    -- 当期の値と、翌年の有報の「主要な経営指標等の推移」に前期として載った値。
    -- 会計方針の変更などで会社が過去の値を修正すると食い違うので、不一致は誤りを意味しない。
    -- 会計基準か連結・個別が変わった年は比べない
    select
        f.edinet_code, f.period_end,
        'matches_next_report', '{{ column }}',
        f.{{ column }} as value,
        {{ summary_value }} as expected_value,
        abs(value - expected_value) <= greatest(abs(expected_value) * 0.001, 1000000)
    from financials as f
    join summary as s
        on f.edinet_code = s.edinet_code
        and last_day(f.period_end) = last_day((s.period_end - interval 1 year)::date)
        and f.accounting_standard = s.accounting_standard
        and f.is_consolidated = s.is_consolidated
    where s.year_offset = -1
        and f.accounting_standard in ('Japan GAAP', 'IFRS')
        and not (f.accounting_standard = 'IFRS' and not f.is_consolidated)
{% endfor %}
)

select *
from compared
where value is not null
    and expected_value is not null
order by edinet_code, period_end
