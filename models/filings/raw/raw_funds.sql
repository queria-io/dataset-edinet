select *
from {{ source('edinet_source', 'funds') }}
