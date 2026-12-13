-- 標準タクソノミ（jpcrp_cor）のメンバーの日本語の標準ラベル。年版ごと・ファイルごとの行がある
select element_id, label, release, file
from {{ ref('raw_taxonomy_labels') }}
where lang = 'ja' and role = 'http://www.xbrl.org/2003/role/label'
    and element_id like 'jpcrp\_cor:%Member' escape '\'
