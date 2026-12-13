"""テキストブロックの中の表を、見出しの付いた行に分ける。

「主要な設備の状況」「主要な顧客ごとの情報」のように、会社ごとに列の並びが違う表を読む。
列の意味は見出しの文字で決まるので、ここでは表を見出しとセルの組に分けるところまでを行い、
見出しから列を選ぶのと数字の読み取りは dbt 側で行う。

- 見出しは、決めた言葉を含む行から、数字の入った最初の行の手前まで（2 段の見出しに対応）。
  1 つの列の見出しは、上の段から順に ``/`` でつなぐ（「帳簿価額（百万円）/建物及び構築物」）。
- 改ページで分かれた見出しの無い表は、列の数が同じなら直前の見出しを引き継ぐ。
- 表の前の短い段落（「（１）提出会社」「（３）在外子会社」）を区分として残す。
- 「（単位：千円）」は表の外の段落にも、1 列の表にも、表の中の行にも書かれるので、
  どれからも拾って単位として残す。
"""

from __future__ import annotations

import json
import re

from edinet.html_table import SEP, Table, parse_blocks

FIELDS = ("table_seq", "row_seq", "section", "unit", "headers", "cells")

# 要素 → 見出しの行に含まれる言葉。どれか 1 つを含む行が見出しの始まり
ELEMENTS = {
    "jpcrp_cor:MajorFacilitiesTextBlock": ("設備の内容", "帳簿価額"),
    "jpcrp_cor:InformationForEachOfMainCustomersTextBlock": ("顧客", "相手先"),
}

_UNIT = re.compile(r"単位\s*[:：]\s*([^）)\s]+)")
_DIGIT = re.compile(r"[0-9０-９]")
# 「（１）提出会社」「(2)国内子会社」「２．在外子会社」のような短い段落
_SECTION = re.compile(r"^(?:[（(][0-9０-９]+[)）]|[0-9０-９]+[.．、])\s*(\S.{0,30})$")


def _flat(text: str) -> str:
    """セルの文字の区切り (SEP) を外し、行は改行のまま残す。"""
    return "\n".join(line for line in text.split("\n") if line and line != SEP)


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s.replace(SEP, ""))


def _unit_of(text: str) -> str | None:
    m = _UNIT.search(text)
    return m.group(1) if m else None


def _header_rows(table: Table, words: tuple[str, ...]) -> tuple[int, int] | None:
    """見出しの (始まりの行, データの始まりの行) を返す。見出しが無ければ None。"""
    start = next(
        (i for i, row in enumerate(table) if any(w in _squash(c.text) for c in row for w in words)),
        None,
    )
    if start is None:
        return None
    end = start + 1
    while end < len(table) and not any(_DIGIT.search(c.text) for c in table[end]):
        end += 1
    return start, end


def _headers(table: Table, start: int, end: int) -> list[str]:
    width = len(table[start])
    return [
        "/".join(dict.fromkeys(t for r in range(start, end) if (t := _squash(table[r][c].text))))
        for c in range(width)
    ]


def parse_tables(html: str, words: tuple[str, ...]) -> list[dict[str, object]]:
    """テキストブロックの HTML から、見出しの付いた表の行を返す。

    1 行は ``table_seq``（何番目の表か）・``row_seq``（書類の中の通し番号）・``section``・
    ``unit``・``headers``（列ごとの見出しの JSON 配列）・``cells``（列ごとの値の JSON 配列）。
    """
    rows: list[dict[str, object]] = []
    section: str | None = None
    unit: str | None = None
    headers: list[str] | None = None
    table_seq = -1
    for kind, body in parse_blocks(html):
        if kind == "text":
            text = str(body).strip()
            if (m := _SECTION.match(text)) and not _DIGIT.search(m.group(1)) and not text.endswith("。"):
                section = m.group(1).strip()
                headers = None
            unit = _unit_of(text) or unit
            continue
        table: Table = body  # type: ignore[assignment]
        width = len(table[0]) if table else 0
        # 1 列の表は「（2026年3月31日現在）」「（単位：千円）」のような添え書き
        if width <= 1:
            unit = _unit_of(" ".join(c.text for row in table for c in row)) or unit
            continue
        found = _header_rows(table, words)
        if found:
            start, data = found
            # 見出しより上の行に書かれた単位（「(単位：千円)」だけの行）
            for row in table[:start]:
                unit = _unit_of(" ".join(c.text for c in row)) or unit
            headers = _headers(table, start, data)
        elif headers is not None and width == len(headers):
            data = 0  # 改ページで分かれた続きの表
        else:
            continue
        table_seq += 1
        for row in table[data:]:
            cells = [_flat(c.text) for c in row]
            if not any(cells):
                continue
            rows.append(
                {
                    "table_seq": table_seq,
                    "row_seq": len(rows),
                    "section": section,
                    "unit": unit,
                    "headers": json.dumps(headers, ensure_ascii=False),
                    "cells": json.dumps(cells, ensure_ascii=False),
                }
            )
    return rows
