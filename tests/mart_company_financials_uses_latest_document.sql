-- company_financials の各行が、同じ会社・同じ決算期の最後に公表された書類（訂正有報があれば訂正有報）の
-- 値であることを確かめる。company_financial_history で訂正されていない行（superseded_at が NULL）と
-- 書類が違う行を返す。is_amended と original_document_id が書類の種類と合わない行も返す
select f.edinet_code, f.period_end, f.document_id, h.document_id as latest_document_id
from {{ ref('mart_company_financials') }} as f
join {{ ref('mart_company_financial_history') }} as h
    on f.edinet_code = h.edinet_code
    and f.period_end = h.period_end
    and h.superseded_at is null
where f.document_id in (select document_id from {{ ref('mart_company_financial_history') }})
    and (
        f.document_id <> h.document_id
        or f.is_amended <> h.is_amendment
        or f.original_document_id is distinct from h.original_document_id
    )
