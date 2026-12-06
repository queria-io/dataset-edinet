{{ config(materialized='view') }}

-- 取下げの日時は取下書の提出日時。取下げられた書類の再掲には日時がない。
with documents as (
    select * from {{ ref('stg_documents') }}
),

withdrawals as (
    select parent_doc_id as doc_id, min(submit_datetime) as starts_at
    from documents
    where withdrawal_status = '1' and parent_doc_id is not null
    group by parent_doc_id
),

nondisclosure_events as (
    select doc_id, ope_datetime, max(disclosure_status) as disclosure_status
    from documents
    where disclosure_status in ('1', '3') and ope_datetime is not null
    group by doc_id, ope_datetime
),

nondisclosure_periods as (
    select doc_id, ope_datetime as starts_at,
        min(ope_datetime) filter (where disclosure_status = '3') over (
            partition by doc_id order by ope_datetime
            rows between 1 following and unbounded following
        ) as ends_at,
        disclosure_status
    from nondisclosure_events
),

periods as (
    select doc_id, starts_at, null::timestamp as ends_at, 'withdrawn' as reason
    from withdrawals

    union all

    select distinct d.doc_id, null, null, 'withdrawn'
    from documents as d
    where d.withdrawal_status = '2'
        and not exists (select 1 from withdrawals as w where w.doc_id = d.doc_id)

    union all

    select doc_id, starts_at, ends_at, 'non_disclosed'
    from nondisclosure_periods
    where disclosure_status = '1'

    union all

    -- 状態 2 が残り、開示再開の通知がある場合も、開始と状態の観測順は確定できない。
    -- 現在の開示を確認できる状態に更新されるまで、区間の開始と終了を未確認にする。
    select distinct d.doc_id, null, null, 'non_disclosure_time_unknown'
    from documents as d
    where d.disclosure_status = '2'
        and not exists (
            select 1 from nondisclosure_periods as p
            where p.doc_id = d.doc_id and p.disclosure_status = '1' and p.ends_at is null
        )

    union all

    select distinct d.doc_id, null, null, 'non_disclosure_time_unknown'
    from documents as d
    where d.disclosure_status = '1' and d.ope_datetime is null
        and not exists (
            select 1 from nondisclosure_events as e where e.doc_id = d.doc_id
        )
)

select doc_id, starts_at, ends_at, reason
from periods
where doc_id is not null
