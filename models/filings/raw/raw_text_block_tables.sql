select *
from {{ source('edinet_source', 'text_block_tables') }}
