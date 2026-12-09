select *
from {{ source('edinet_source', 'documents') }}
