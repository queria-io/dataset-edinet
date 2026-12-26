{{ config(materialized='table') }}

-- 有価証券報告書・訂正有価証券報告書・半期報告書の当期の財務の値を、1 書類 1 行に並べる。
-- company_financials（決算期ごとに有報 1 通）と company_financial_history（訂正を含む書類ごと）、
-- company_financials_semiannual（半期報告書）が読む。
-- 半期報告書は中間期（Interim*）のコンテキストを当期、前年の中間期（Prior1Interim*）を前期として読む。
-- 両方が読むので、ファクトを 1 回だけ読むよう table にする
-- どの要素を何の列にするかは seeds/financial_items.csv が決める（priority の小さい要素を優先）。
-- priority が同じ要素が 1 書類に複数あるときは、値の大きい要素を使う。
-- 値は財務諸表の本体の要素を先に、主要な経営指標（jpcrp_cor:*SummaryOfBusinessResults）を後に引く。
-- 売上高だけは業種ごとに本体の要素が違う（営業収益・経常収益など）ので、会社が選んで書いた経営指標を先に引く。
-- 書類一覧は取下げの操作日にも同じ document_id を載せるので、取下げを示す行が 1 つでもある書類は使わない。
-- 先に取下げの行を外してから document_id で畳むと、取下げ前に取得した行が残る
with listed as (
    select
        document_id, document_type_code, parent_document_id, edinet_code, securities_code, legal_entity_number, filer_name,
        period_start, period_end, submit_date, submitted_at
    from {{ ref('stg_documents') }}
    where document_type_code in ('120', '130', '160')
        and fund_code is null
    -- 財務局が書類情報（決算期など）を修正すると、同じ提出日時の行が修正の操作日にも載る。修正後の行を使う
    qualify not bool_or(is_withdrawn) over (partition by document_id)
        and row_number() over (
            partition by document_id order by submitted_at desc, operated_at desc nulls last
        ) = 1
),

-- 半期報告書の中間期の末日。書類一覧の決算期は事業年度の期首と期末なので、中間期の末日はコンテキストから取る
interim_ends as (
    select document_id, max(context_end) as interim_end
    from {{ ref('stg_xbrl_contexts') }}
    where context_id = 'InterimDuration'
    group by document_id
),

-- 訂正有報は書類一覧に決算期が無いので、訂正の元の有報（parent_document_id）の決算期を使う。
-- 半期報告書の period_end は中間期の末日、fiscal_period_end は事業年度の末日
docs as (
    select
        l.document_id,
        l.document_type_code,
        case when l.document_type_code = '130' then l.parent_document_id else l.document_id end as original_document_id,
        l.edinet_code,
        l.securities_code,
        l.legal_entity_number,
        l.filer_name,
        coalesce(l.period_start, p.period_start) as period_start,
        case
            when l.document_type_code = '160' then i.interim_end
            else coalesce(l.period_end, p.period_end)
        end as period_end,
        coalesce(l.period_end, p.period_end) as fiscal_period_end,
        l.submit_date,
        l.submitted_at
    from listed as l
    left join listed as p
        on l.parent_document_id = p.document_id
    left join interim_ends as i
        on l.document_id = i.document_id
),

-- 会計基準（Japan GAAP・IFRS・US GAAP）。type=5 の CSV しか無い書類には無い
standards as (
    select
        document_id,
        any_value(trim(value, chr(9) || chr(10) || chr(13) || ' ')) as accounting_standard
    from {{ ref('stg_xbrl_facts') }}
    where element_id = 'jpdei_cor:AccountingStandardsDEI'
    group by document_id
),

items as (
    select
        item,
        priority,
        element_id,
        unit_id,
        basis,
        nullif(accounting_standard, '') as accounting_standard
    from {{ ref('financial_items') }}
),

-- 足して 1 列にする項目（有利子負債・棚卸資産）の要素。item と side ごとに、値のある要素のうち tier の最も小さい組を足す
summed_items as (
    select item, side, tier, element_id, accounting_standard
    from {{ ref('summed_items') }}
),

-- 対応表（financial_items・summed_items）に載った要素の当期と前期の値。
-- 対応表の *:Name は、会社独自の要素（有報の jpcrp030000-asr_E02144-000:Name、半期報告書の
-- jpcrp040300-ssr_E02144-000:Name など、提出者ごとに名前空間が違う）を
-- 名前の後ろ半分だけで引く。標準の要素は名前空間ごと一致させる。
-- 2 つの対応表の要素を 1 回で読むので、ファクトを読むのは 1 回だけ
fact_rows as (
    select
        f.document_id,
        case
            when f.element_id like 'jpcrp0_____-_sr\_%' escape '\'
                then '*:' || split_part(f.element_id, ':', 2)
            else f.element_id
        end as element_key,
        f.unit_id,
        f.context_id like 'Prior1%' as is_prior,
        f.context_id not like '%NonConsolidatedMember' as is_consolidated,
        f.numeric_value,
        s.accounting_standard
    from {{ ref('mart_financial_facts') }} as f
    left join standards as s
        on f.document_id = s.document_id
    where (
            f.document_type_code in ('120', '130')
            and f.context_id in (
                'CurrentYearDuration', 'CurrentYearInstant',
                'CurrentYearDuration_NonConsolidatedMember', 'CurrentYearInstant_NonConsolidatedMember',
                'Prior1YearDuration', 'Prior1YearInstant',
                'Prior1YearDuration_NonConsolidatedMember', 'Prior1YearInstant_NonConsolidatedMember'
            )
            or f.document_type_code = '160'
            and f.context_id in (
                'InterimDuration', 'InterimInstant',
                'InterimDuration_NonConsolidatedMember', 'InterimInstant_NonConsolidatedMember',
                'Prior1InterimDuration', 'Prior1InterimInstant',
                'Prior1InterimDuration_NonConsolidatedMember', 'Prior1InterimInstant_NonConsolidatedMember'
            )
        )
        and f.numeric_value is not null
        and f.document_id in (select document_id from docs)
        and (
            case
                when f.element_id like 'jpcrp0_____-_sr\_%' escape '\'
                    then '*:' || split_part(f.element_id, ':', 2)
                else f.element_id
            end
        ) in (
            select element_id from items
            union all
            select element_id from summed_items
        )
),

-- 要素は書類の会計基準のものだけを使う。IFRS へ移った年の有報には日本基準の連結の値も載っているが、
-- IFRS の行に日本基準の経常利益などを混ぜない
facts as (
    select
        r.document_id,
        i.item,
        i.priority,
        i.basis,
        r.is_prior,
        r.is_consolidated,
        r.numeric_value
    from fact_rows as r
    join items as i
        on r.element_key = i.element_id
        and r.unit_id = i.unit_id
    where i.accounting_standard is null or r.accounting_standard is null or i.accounting_standard = r.accounting_standard
),

-- 連結の総資産・純資産がある書類は連結、無い書類は個別の値を使う。1 書類の中で混ぜない。
-- 従業員数などは連結財務諸表を作らない会社でも連結のコンテキストに書かれることがあるので、判定に使わない
doc_basis as (
    select document_id, bool_or(is_consolidated) as is_consolidated
    from facts
    where item in ('total_assets', 'net_assets') and not is_prior
    group by document_id
),

-- 有利子負債は、借入金・コマーシャル・ペーパー・社債の要素の当期末の値を足す。リース債務・リース負債は含めない。
-- 棚卸資産は、合計の要素が無い日本基準の書類で、商品及び製品・仕掛品・原材料及び貯蔵品などの内訳を足す。
-- 1 書類 × 1 要素に 1 つの値で、書類と同じ連結 / 個別のコンテキストの値を先に使う。
-- 連結の書類では個別のコンテキストの値を使わない（提出会社だけの借入金を連結の値に混ぜない）。
-- IFRS は同じ借入金を「有利子負債」「社債及び借入金」「借入金」「社債」のどの粒度でも書けるので、
-- item と side ごとに tier の最も小さい組だけを足し、粒度の違う要素を二重に数えない
summed_values as (
    select
        r.document_id,
        d.item,
        d.side,
        d.tier,
        r.element_key,
        arg_min(r.numeric_value, r.is_consolidated <> b.is_consolidated) as value
    from fact_rows as r
    join summed_items as d
        on r.element_key = d.element_id
        and r.accounting_standard = d.accounting_standard
    join doc_basis as b using (document_id)
    where r.unit_id = 'JPY'
        and not r.is_prior
        and (r.is_consolidated or not b.is_consolidated)
    group by all
),

summed_tiers as (
    select *
    from summed_values
    qualify tier = min(tier) over (partition by document_id, item, side)
),

summed as (
    select
        document_id,
        sum(value) filter (where item = 'interest_bearing_debt') as interest_bearing_debt,
        sum(value) filter (where item = 'inventories') as inventories
    from summed_tiers
    group by document_id
),

-- 1 書類 × 1 列に 1 つの値。株式数と配当は提出会社の値（個別）しか無いので、basis = company で個別を引く。
-- 連結財務諸表の無い書類は個別の値を先に使い、個別のコンテキストに無い列（連結のコンテキストに書かれた
-- 従業員数など）だけ連結のコンテキストの値を使う。連結財務諸表の無い書類の値はどちらも提出会社の値。
-- 連結の書類では連結のコンテキストの値を先に使い、basis = company の行は連結の値が無いときだけ使う
-- 売上高・営業収益・営業総収入は priority が同じ。営業収益は売上高を含むので、同じ書類に複数あるときは大きい値が売上高にあたる
picked as (
    select
        f.document_id,
        f.item,
        f.is_prior,
        arg_min(f.numeric_value, (f.is_consolidated <> b.is_consolidated, f.priority, -f.numeric_value)) as value
    from facts as f
    join doc_basis as b using (document_id)
    where case
        when f.basis = 'company' then not f.is_consolidated
        when b.is_consolidated then f.is_consolidated
        else true
    end
    group by all
),

-- 前期の値（Prior1Year）は、増収率と ROE・ROA の期首の値に使う。同じ書類に載った前期の値なので、
-- 遡って修正した会社でも当期と同じ基準で比べられる
wide as (
    select
        document_id,
        {%- for item in [
            'revenue', 'cost_of_sales', 'gross_profit', 'sga_expenses', 'operating_income',
            'ordinary_income', 'profit_before_tax', 'net_income',
            'total_assets', 'current_assets', 'total_liabilities', 'current_liabilities',
            'net_assets', 'owners_equity', 'subscription_rights', 'non_controlling_interests',
            'cash_and_equivalents', 'operating_cash_flow', 'investing_cash_flow', 'financing_cash_flow',
            'capital_expenditure', 'depreciation', 'research_and_development_expenses',
            'number_of_employees', 'total_issued_shares', 'basic_eps', 'bps', 'dividend_per_share', 'dividends_paid',
            'non_operating_income', 'non_operating_expenses', 'interest_income', 'interest_expenses',
            'finance_income', 'finance_costs', 'extraordinary_income', 'extraordinary_loss',
            'income_taxes', 'impairment_loss', 'comprehensive_income',
            'trade_receivables', 'noncurrent_assets', 'property_plant_and_equipment', 'land',
            'buildings_and_structures', 'construction_in_progress', 'intangible_assets', 'goodwill', 'software',
            'investment_securities', 'deferred_tax_assets', 'trade_payables', 'noncurrent_liabilities',
            'short_term_loans', 'commercial_papers', 'current_portion_of_long_term_loans', 'current_portion_of_bonds',
            'bonds_payable', 'long_term_loans', 'lease_liabilities_current', 'lease_liabilities_noncurrent',
            'deferred_tax_liabilities', 'net_defined_benefit_liability',
            'capital_stock', 'capital_surplus', 'retained_earnings', 'treasury_stock',
            'purchase_of_intangible_assets', 'exchange_effect_on_cash', 'net_change_in_cash', 'deferred_assets',
            'diluted_eps', 'interim_dividend_per_share',
            'reported_roe', 'reported_equity_ratio', 'reported_per', 'reported_payout_ratio'
        ] %}
        max(value) filter (where item = '{{ item }}' and not is_prior) as {{ item }},
        {%- endfor %}
        {%- for item in ['revenue', 'total_assets', 'net_assets', 'owners_equity', 'subscription_rights', 'non_controlling_interests'] %}
        max(value) filter (where item = '{{ item }}' and is_prior) as {{ item }}_prior{{ ',' if not loop.last }}
        {%- endfor %}
    from picked
    group by document_id
),

-- 日本基準の自己資本は、純資産から新株予約権と非支配株主持分を引いた額。
-- IFRS・米国基準は親会社の所有者に帰属する持分の要素をそのまま使う。
-- 連結財務諸表の無い IFRS の会社は親会社の所有者に帰属する持分を開示しないので、資本合計を使う
equity as (
    select
        w.document_id,
        {%- for suffix in ['', '_prior'] %}
        coalesce(
            w.owners_equity{{ suffix }},
            case
                when coalesce(s.accounting_standard, 'Japan GAAP') = 'Japan GAAP'
                    then w.net_assets{{ suffix }} - coalesce(w.subscription_rights{{ suffix }}, 0)
                        - coalesce(w.non_controlling_interests{{ suffix }}, 0)
                when not b.is_consolidated then w.net_assets{{ suffix }}
            end
        ) as owners_equity{{ suffix }}{{ ',' if not loop.last }}
        {%- endfor %}
    from wide as w
    join doc_basis as b using (document_id)
    left join standards as s using (document_id)
),

shaped as (
    select
        d.edinet_code,
        d.securities_code,
        d.legal_entity_number,
        d.filer_name,
        year(d.fiscal_period_end) as fiscal_year,
        d.period_start,
        d.period_end,
        d.fiscal_period_end,
        s.accounting_standard,
        b.is_consolidated,
        w.revenue,
        w.cost_of_sales,
        w.gross_profit,
        w.sga_expenses,
        w.operating_income,
        w.non_operating_income,
        w.non_operating_expenses,
        w.interest_income,
        w.interest_expenses,
        w.finance_income,
        w.finance_costs,
        w.ordinary_income,
        w.extraordinary_income,
        w.extraordinary_loss,
        w.impairment_loss,
        w.profit_before_tax,
        w.income_taxes,
        w.net_income,
        w.comprehensive_income,
        w.total_assets,
        w.current_assets,
        w.cash_and_equivalents,
        w.trade_receivables,
        summed.inventories,
        w.noncurrent_assets,
        w.property_plant_and_equipment,
        w.land,
        w.buildings_and_structures,
        w.construction_in_progress,
        w.intangible_assets,
        w.goodwill,
        w.software,
        w.investment_securities,
        w.deferred_tax_assets,
        w.deferred_assets,
        w.total_liabilities,
        w.current_liabilities,
        w.trade_payables,
        w.short_term_loans,
        w.commercial_papers,
        w.current_portion_of_long_term_loans,
        w.current_portion_of_bonds,
        w.lease_liabilities_current,
        w.noncurrent_liabilities,
        w.bonds_payable,
        w.long_term_loans,
        w.lease_liabilities_noncurrent,
        w.deferred_tax_liabilities,
        w.net_defined_benefit_liability,
        summed.interest_bearing_debt,
        w.net_assets,
        w.capital_stock,
        w.capital_surplus,
        w.retained_earnings,
        w.treasury_stock,
        e.owners_equity,
        w.subscription_rights,
        w.non_controlling_interests,
        w.operating_cash_flow,
        w.investing_cash_flow,
        w.financing_cash_flow,
        w.exchange_effect_on_cash,
        w.net_change_in_cash,
        w.capital_expenditure,
        w.purchase_of_intangible_assets,
        w.depreciation,
        w.research_and_development_expenses,
        w.number_of_employees::bigint as number_of_employees,
        w.total_issued_shares::bigint as total_issued_shares,
        w.basic_eps,
        w.diluted_eps,
        w.bps,
        w.dividend_per_share,
        w.interim_dividend_per_share,
        w.dividends_paid,
        w.reported_roe,
        w.reported_equity_ratio,
        w.reported_per,
        w.reported_payout_ratio,
        w.revenue_prior,
        w.total_assets_prior,
        e.owners_equity_prior,
        d.document_id,
        d.submit_date,
        d.document_type_code,
        d.original_document_id,
        d.submitted_at
    from docs as d
    join wide as w using (document_id)
    join equity as e using (document_id)
    join doc_basis as b using (document_id)
    left join standards as s using (document_id)
    left join summed using (document_id)
    where d.period_end is not null
)

-- ROE・ROA は期首と期末の平均で割る（決算短信の自己資本当期純利益率と同じ）
select
    * exclude (revenue_prior, total_assets_prior, owners_equity_prior, document_id, submit_date),
    round(operating_income / nullif(revenue, 0), 4) as operating_margin,
    round(net_income / nullif((owners_equity + owners_equity_prior) / 2, 0), 4) as roe,
    round(net_income / nullif((total_assets + total_assets_prior) / 2, 0), 4) as roa,
    round(owners_equity / nullif(total_assets, 0), 4) as equity_ratio,
    round(revenue / nullif(revenue_prior, 0) - 1, 4) as revenue_growth,
    document_id,
    submit_date,
    'https://disclosure2.edinet-fsa.go.jp/WZEK0040.aspx?' || document_id as source_url
from shaped
