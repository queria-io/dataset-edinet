-- 銘柄を追加するときは (連番, '証券コード') を VALUES に追加します。
with watchlist(position, input_code) as (
    values (1, '7203'), (2, '130A0')
),

settings as (
    select timezone('Asia/Tokyo', current_timestamp) as as_of,
        as_of - interval '90 days' as corrections_since
),

inputs as (
    select position, input_code,
        case
            when regexp_full_match(upper(trim(input_code)), '[0-9A-Z]{4}')
                then upper(trim(input_code)) || '0'
            when regexp_full_match(upper(trim(input_code)), '[0-9A-Z]{5}')
                then upper(trim(input_code))
        end as sec_code
    from watchlist
),

companies as (
    select c.sec_code, min(c.edinet_code) as edinet_code, count(*) as matches
    from edinet.main.mart_companies as c
    where c.sec_code in (select sec_code from inputs)
    group by c.sec_code
),

history as (
    select h.*,
        coalesce(len(list_filter(h.unavailable_periods, p ->
            (p.starts_at is null or p.starts_at <= s.as_of)
            and (p.ends_at is null or s.as_of < p.ends_at)
        )), 0) = 0 as available_at_cutoff
    from edinet.main.mart_company_financial_history as h
    cross join settings as s
    where h.edinet_code in (select edinet_code from companies where matches = 1)
        and h.submit_datetime <= s.as_of
),

annual_reports as (
    select *
    from history
    where doc_id = original_doc_id and available_at_cutoff and currently_available
    qualify row_number() over (
        partition by edinet_code, period_end order by submit_datetime desc, doc_id desc
    ) = 1
),

recent_financials as (
    select *
    from annual_reports
    qualify row_number() over (
        partition by edinet_code order by period_end desc, submit_datetime desc, doc_id desc
    ) <= 3
),

financials as (
    select edinet_code,
        to_json(list(struct_pack(
            period_end := period_end,
            submitted_at := submit_datetime,
            accounting_standard := accounting_standard,
            consolidated := is_consolidated,
            revenue := revenue,
            operating_income := operating_income,
            ordinary_income := ordinary_income,
            net_income := net_income,
            total_assets := total_assets,
            net_assets := net_assets,
            doc_id := doc_id,
            source_url := source_url
        ) order by period_end desc, doc_id)) as financials
    from recent_financials
    group by edinet_code
),

correction_pairs as (
    select h.*,
        coalesce(
            h.available_at_cutoff and h.currently_available and p.available_at_cutoff and p.currently_available
            and h.accounting_standard = p.accounting_standard
            and h.is_consolidated = p.is_consolidated,
            false
        ) as same_accounting_basis,
        case when p.available_at_cutoff then p.source_url end as parent_source_url,
        p.revenue as previous_revenue,
        p.operating_income as previous_operating_income,
        p.ordinary_income as previous_ordinary_income,
        p.net_income as previous_net_income,
        p.total_assets as previous_total_assets,
        p.net_assets as previous_net_assets
    from history as h
    left join history as p on h.parent_doc_id = p.doc_id
    cross join settings as s
    where h.parent_doc_id is not null and h.submit_datetime >= s.corrections_since
),

corrections as (
    select edinet_code,
        to_json(list(struct_pack(
            period_end := period_end,
            submitted_at := submit_datetime,
            original_doc_id := original_doc_id,
            doc_id := doc_id,
            source_url := case when available_at_cutoff then source_url end,
            parent_doc_id := parent_doc_id,
            parent_source_url := parent_source_url,
            available_at_cutoff := available_at_cutoff,
            currently_available := currently_available,
            same_accounting_basis := same_accounting_basis,
            revenue_delta := case when same_accounting_basis then revenue - previous_revenue end,
            operating_income_delta := case when same_accounting_basis then operating_income - previous_operating_income end,
            ordinary_income_delta := case when same_accounting_basis then ordinary_income - previous_ordinary_income end,
            net_income_delta := case when same_accounting_basis then net_income - previous_net_income end,
            total_assets_delta := case when same_accounting_basis then total_assets - previous_total_assets end,
            net_assets_delta := case when same_accounting_basis then net_assets - previous_net_assets end
        ) order by submit_datetime desc, doc_id desc)) as corrections
    from correction_pairs
    group by edinet_code
)

select i.position, i.input_code, i.sec_code,
    case
        when i.sec_code is null then 'invalid_code'
        when c.matches is null then 'unknown_code'
        when c.matches > 1 then 'ambiguous_code'
        when f.financials is null then 'no_financials'
        else 'found'
    end as status,
    case when c.matches = 1 then c.edinet_code end as edinet_code,
    coalesce(f.financials, '[]'::json) as financials,
    coalesce(r.corrections, '[]'::json) as corrections
from inputs as i
left join companies as c using (sec_code)
left join financials as f on c.edinet_code = f.edinet_code and c.matches = 1
left join corrections as r on c.edinet_code = r.edinet_code and c.matches = 1
order by i.position
