-- 当期のコンテキストのうち、事業セグメントの軸（jpcrp_cor:OperatingSegmentsAxis）のメンバーを
-- 1 つだけ持つもの（個別のメンバーとの組み合わせを含む）。company_segments のセグメントの元になる
select
    doc_id as document_id,
    context_id,
    regexp_extract(members, '"jpcrp_cor:OperatingSegmentsAxis", "([^"]+)"', 1) as segment_member,
    members like '%NonConsolidatedMember%' as is_non_consolidated
from {{ ref('raw_xbrl_contexts') }}
where (context_id like 'CurrentYearDuration\_%' escape '\' or context_id like 'CurrentYearInstant\_%' escape '\')
    and members like '%"jpcrp_cor:OperatingSegmentsAxis"%'
    and (
        json_array_length(members) = 1
        or json_array_length(members) = 2 and members like '%NonConsolidatedMember%'
    )
