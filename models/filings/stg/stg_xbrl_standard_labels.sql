-- 書類ごとの要素の日本語の標準ラベル（冗長ラベルではなく、会社が付けた短い名前）
select doc_id as document_id, element_id, label
from {{ ref('raw_xbrl_labels') }}
where lang = 'ja' and role = 'http://www.xbrl.org/2003/role/label'
