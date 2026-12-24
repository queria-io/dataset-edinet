{{ config(materialized='table') }}

-- company_text_blocks に入れる書類と、その書類の行を決める値のハッシュ。前回と違う書類だけを company_text_blocks で作り直す。
-- 1 度取得した書類の本文は変わらないので、ハッシュに入れるのは、company_financials から付ける列とモデルの SQL
select
    document_id,
    md5(cast({
        'code': '{{ models_code_hash(['mart_company_text_blocks', 'stg_xbrl_facts']) }}',
        'edinet_code': edinet_code,
        'securities_code': securities_code,
        'legal_entity_number': legal_entity_number,
        'filer_name': filer_name,
        'fiscal_year': fiscal_year,
        'period_end': period_end
    } as varchar)) as signature
from {{ ref('mart_company_financials') }}
