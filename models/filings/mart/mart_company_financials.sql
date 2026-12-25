{{ config(materialized='table') }}

-- 有価証券報告書の当期の財務の値を、1 社 × 1 決算期 1 行に並べる。値の引き方は int_company_financials_by_document にある。
-- 同じ決算期に有報と訂正有報が複数あるときは、値を取れた書類のうち最後に提出した書類を使う（訂正後の値）。
-- 訂正の前の値と、いつ訂正されたかは company_financial_history にある。
-- 今不開示の訂正有報は company_financial_history と同じく使わない
with hidden as (
    select document_id
    from {{ ref('mart_documents') }}
    where disclosure_status in ('1', '2')
)

select
<<<<<<< HEAD
    * exclude (document_type_code, original_document_id, submitted_at, fiscal_period_end, document_id, submit_date, source_url)
    -- 訂正有報は書類一覧に証券コードが無いことがあるので、同じ決算期の書類の証券コードで埋める
    replace (
        coalesce(securities_code, any_value(securities_code) over (partition by edinet_code, period_end)) as securities_code
    ),
=======
    * exclude (document_type_code, original_document_id, submitted_at, fiscal_period_end, document_id, submit_date, source_url),
>>>>>>> origin/main
    document_type_code = '130' as is_amended,
    document_id,
    original_document_id,
    submit_date,
    source_url
from {{ ref('int_company_financials_by_document') }} as f
where f.document_type_code = '120'
    or f.document_type_code = '130'
    and f.period_end is not null
    and not exists (select 1 from hidden as h where h.document_id = f.document_id)
qualify row_number() over (
    partition by edinet_code, period_end order by submitted_at desc, document_id desc
) = 1
-- API が会社ごとに行グループを絞って読めるよう、会社の順に並べて書く（dbt_project.yml）
order by edinet_code, period_end
