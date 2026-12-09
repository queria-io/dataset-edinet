select *
from {{ source('edinet_source', 'taxonomy_labels') }}
