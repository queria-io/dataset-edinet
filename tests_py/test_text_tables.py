import json

from edinet.text_tables import ELEMENTS, parse_tables

FACILITIES = ELEMENTS["jpcrp_cor:MajorFacilitiesTextBlock"]
CUSTOMERS = ELEMENTS["jpcrp_cor:InformationForEachOfMainCustomersTextBlock"]

# 区分が表の外の段落、見出し 2 段（帳簿価額の下に科目）、改ページで見出しの無い続きの表
FACILITY_HTML = """
<h3>２【主要な設備の状況】</h3>
<p>（１）提出会社</p>
<table><tr><td><p>（2026年3月31日現在）</p></td></tr></table>
<table>
<tr><td rowspan="2"><p>事業所名</p><p>（所在地）</p></td><td rowspan="2">設備の内容</td>
<td colspan="3">帳簿価額（百万円）</td><td rowspan="2">従業員数（人）</td></tr>
<tr><td>建物及び構築物</td><td><p>土地</p><p>(面積㎡)</p></td><td>合計</td></tr>
<tr><td><p>本社工場</p><p>(堺市中区)</p></td><td>生産設備</td><td>102</td><td><p>309</p><p>(2,217.07)</p></td><td>432</td><td><p>73</p><p>(184)</p></td></tr>
</table>
<table>
<tr><td>東京支店</td><td>事務所</td><td>5</td><td>－</td><td>5</td><td>12</td></tr>
</table>
<p>（注）１．帳簿価額のうち「その他」は、工具、器具及び備品であります。</p>
<p>（２）在外子会社</p>
<table>
<tr><td>会社名</td><td>事業所名</td><td>設備の内容</td><td>帳簿価額（百万円）</td><td>従業員数（人）</td></tr>
<tr><td>Kura USA,Inc.</td><td>米国</td><td>店舗設備</td><td>45,003</td><td>439</td></tr>
</table>
"""

# 単位が表の中の行にあり、見出しが 1 段
CUSTOMER_HTML = """
<p>３．主要な顧客ごとの情報</p>
<table>
<tr><td> </td><td> </td><td>(単位：千円)</td></tr>
<tr><td>顧客の氏名又は名称</td><td>売上高</td><td>関連するセグメント名</td></tr>
<tr><td>株式会社エー</td><td>530,347</td><td>コンサルティング事業</td></tr>
<tr><td>ビー株式会社</td><td>237,390</td><td>コンサルティング事業</td></tr>
</table>
"""


def test_facilities_sections_headers_and_continuation():
    rows = parse_tables(FACILITY_HTML, FACILITIES)
    assert [(r["section"], json.loads(r["cells"])[0]) for r in rows] == [
        ("提出会社", "本社工場\n(堺市中区)"),
        ("提出会社", "東京支店"),
        ("在外子会社", "Kura USA,Inc."),
    ]
    headers = json.loads(rows[0]["headers"])
    assert headers == [
        "事業所名（所在地）",
        "設備の内容",
        "帳簿価額（百万円）/建物及び構築物",
        "帳簿価額（百万円）/土地(面積㎡)",
        "帳簿価額（百万円）/合計",
        "従業員数（人）",
    ]
    assert rows[1]["headers"] == rows[0]["headers"]
    assert json.loads(rows[0]["cells"])[3] == "309\n(2,217.07)"
    assert [r["table_seq"] for r in rows] == [0, 1, 2]
    assert [r["row_seq"] for r in rows] == [0, 1, 2]


def test_customers_unit_in_table_row():
    rows = parse_tables(CUSTOMER_HTML, CUSTOMERS)
    assert [json.loads(r["cells"]) for r in rows] == [
        ["株式会社エー", "530,347", "コンサルティング事業"],
        ["ビー株式会社", "237,390", "コンサルティング事業"],
    ]
    assert json.loads(rows[0]["headers"]) == ["顧客の氏名又は名称", "売上高", "関連するセグメント名"]
    assert rows[0]["unit"] == "千円"


def test_customers_omitted_has_no_rows():
    html = "<p>３．主要な顧客ごとの情報</p><p>売上高の10％以上を占める相手先がないため、記載を省略しております。</p>"
    assert parse_tables(html, CUSTOMERS) == []
