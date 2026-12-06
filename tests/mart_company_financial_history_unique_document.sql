select doc_id
from {{ ref('mart_company_financial_history') }}
group by doc_id
having doc_id is null or count(*) > 1
