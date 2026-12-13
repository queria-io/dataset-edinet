-- 検算（company_financial_checks）に合わなかった行の割合を検証する。結果が 0 行ならテスト成功。
-- 会社の記載の誤りは毎年いくらか出るので 1 件でも落とすことはしない。どれかの検算で、
-- company_financials の 1% を超える行が合わなかったときに失敗する。
-- 対応表（seeds/financial_items.csv・seeds/interest_bearing_debt_items.csv）で別の要素を拾うと、
-- 多くの会社で同時に合わなくなるので、ここで止まる。
-- 2026-12 時点で、約 4 万 2 千行のうち合わなかったのは各検算で 30 行以下
select
    c.check_name,
    count(*) as failed_rows,
    any_value(f.rows) as financial_rows
from {{ ref('mart_company_financial_checks') }} as c,
    (select count(*) as rows from {{ ref('mart_company_financials') }}) as f
group by c.check_name
having count(*) > 0.01 * any_value(f.rows)
