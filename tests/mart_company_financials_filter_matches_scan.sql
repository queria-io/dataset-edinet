-- 金額の列で絞り込んだ件数が、列の統計を使わずに全行を読んだ件数と一致することを確かめる。
-- 列の統計（最小・最大）が実際の値と合わないと、絞り込みで行が欠ける。件数が違うときに 1 行返す
with counts as (
    select
        (select count(*) from {{ ref('mart_company_financials') }} where revenue > 2000000000000) as filtered,
        (select count(*) from {{ ref('mart_company_financials') }} where revenue + 0 > 2000000000000) as scanned
)

select * from counts where filtered <> scanned
