-- テキストブロックの表（main.py の edinet/text_tables.py が見出しとセルの組に分けたもの）を、
-- 1 セル 1 行に開く。列の意味は見出しの文字で決まるので、mart 側で見出しから列を選ぶ。
-- 数字は全角を半角にし、桁区切りを外して読む。「△」「▲」は負。「－」「―」などの記号だけのセルは NULL
with cells as (
    select
        doc_id as document_id,
        element_id,
        context_id,
        table_seq,
        row_seq,
        section,
        unit,
        unnest(range(len(json_extract_string(headers, '$[*]')))) + 1 as column_number,
        unnest(json_extract_string(headers, '$[*]')) as header,
        unnest(json_extract_string(cells, '$[*]')) as cell
    from {{ ref('raw_text_block_tables') }}
),

ascii as (
    select
        *,
        translate(
            coalesce(cell, ''),
            '０１２３４５６７８９，．（）［］△▲',
            '0123456789,.()[]--'
        ) as cell_ascii
    from cells
)

select
    document_id,
    element_id,
    context_id,
    table_seq,
    row_seq,
    section,
    unit,
    column_number,
    header,
    nullif(trim(cell), '') as cell,
    -- セルの最初の数字（括弧の外）。「309\n(2,217.07)」なら 309
    try_cast(
        regexp_replace(
            regexp_extract(regexp_replace(cell_ascii, '[(\[][^)\]]*[)\]]', '', 'g'), '-?\s*[0-9][0-9,]*(\.[0-9]+)?'),
            '[,\s]', '', 'g'
        ) as decimal(24, 4)
    ) as number,
    -- 丸括弧の中の数字（土地の面積・臨時雇用者数など）
    try_cast(replace(regexp_extract(cell_ascii, '\(\s*([0-9][0-9,]*(\.[0-9]+)?)\s*\)', 1), ',', '') as decimal(24, 4))
        as number_in_parentheses,
    -- 角括弧の中の数字（賃借している土地の面積など）
    try_cast(replace(regexp_extract(cell_ascii, '\[\s*([0-9][0-9,]*(\.[0-9]+)?)\s*\]', 1), ',', '') as decimal(24, 4))
        as number_in_brackets
from ascii
