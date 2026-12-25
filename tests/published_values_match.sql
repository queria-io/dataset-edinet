-- 表の値が、会社が有価証券報告書で公表した値と一致することを検証する。結果が0行ならテスト成功。
--
-- 1行が1つの公表値。source_url はその値が載っている書類を検索できるページ、expected は書類の値（円）、
-- actual は表から同じ条件で読んだ値。値が違う行と、表に行が無い (actual が NULL) 行を返す。
-- 公表値を足すときは、書類で値を確かめてから行を足す。

WITH toyota AS (
    SELECT * FROM {{ ref('mart_company_financials') }}
    WHERE securities_code LIKE '7203%'
),

published (label, source_url, expected, actual) AS (
    VALUES
    (
        'トヨタ自動車 2024年3月期 連結の営業収益',
        'https://disclosure2.edinet-fsa.go.jp/',
        45095325000000,
        (SELECT revenue FROM toyota WHERE fiscal_year = 2024)
    ),
    (
        'トヨタ自動車 2024年3月期 連結の当期利益',
        'https://disclosure2.edinet-fsa.go.jp/',
        4944933000000,
        (SELECT net_income FROM toyota WHERE fiscal_year = 2024)
    ),
    (
        'トヨタ自動車 2025年3月期 連結の営業収益',
        'https://disclosure2.edinet-fsa.go.jp/',
        48036704000000,
        (SELECT revenue FROM toyota WHERE fiscal_year = 2025)
    ),
    (
        'トヨタ自動車 2025年3月期 連結の当期利益',
        'https://disclosure2.edinet-fsa.go.jp/',
        4765086000000,
        (SELECT net_income FROM toyota WHERE fiscal_year = 2025)
    )
)

SELECT label, source_url, expected, actual
FROM published
WHERE actual IS DISTINCT FROM expected
