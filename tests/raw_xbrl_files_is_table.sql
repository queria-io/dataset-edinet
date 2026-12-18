-- tabledoc はビューの asset 列を FDL に登録しない。
{% set files = ref('raw_xbrl_files') %}
select 'raw_xbrl_files must be a base table' as error_message
where not exists (
    select 1 from information_schema.tables
    where table_catalog = '{{ files.database }}'
      and table_schema = '{{ files.schema }}'
      and table_name = '{{ files.identifier }}'
      and table_type = 'BASE TABLE'
)
