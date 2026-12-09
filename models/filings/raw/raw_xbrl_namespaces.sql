select *
from {{ source('edinet_source', 'xbrl_namespaces') }}
