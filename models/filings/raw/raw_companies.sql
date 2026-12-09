select *
from {{ source('edinet_source', 'companies') }}
