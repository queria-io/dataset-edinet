{#
  書類ごとに差分更新するモデルの部品。モデルは unique_key='document_id' の incremental にする。

  - <signatures>: いまのデータで作るべき書類と、その書類の行を決める値のハッシュ (signature) の表
  - <state>: モデルの表に入っている書類と signature の表。モデルの後に signatures を写して作る

  signature が state と違う書類だけを作って入れ替え、signatures に無くなった書類は消す。
  モデルの SQL (code_hash) が state と違うとき、state が無いときは、表を最初から作り直す。
#}

{# 差分更新するモデル: state の表と、行の作り方を決めるモデル #}
{% macro models_by_document() %}
  {{ return({
    'mart_financial_facts': {
      'state': 'int_financial_facts_documents',
      'code': ['mart_financial_facts', 'int_latest_documents', 'stg_documents', 'stg_xbrl_facts', 'stg_xbrl_contexts',
               'stg_xbrl_labels', 'stg_xbrl_namespaces', 'stg_csv_facts'],
    },
    'mart_company_text_blocks': {
      'state': 'int_company_text_blocks_documents',
      'code': ['mart_company_text_blocks', 'stg_xbrl_facts'],
    },
  }) }}
{% endmacro %}


{# モデルの SQL のハッシュ #}
{% macro models_code_hash(model_name) %}
  {%- set names = models_by_document()[model_name]['code'] -%}
  {%- set code = [] -%}
  {%- if execute -%}
    {%- for node in graph.nodes.values() if node.resource_type == 'model' and node.name in names -%}
      {%- do code.append(node.name ~ ':' ~ node.checksum.checksum) -%}
    {%- endfor -%}
    {%- if code | length != names | length -%}
      {% do exceptions.raise_compiler_error("models_code_hash: unknown model in " ~ names) %}
    {%- endif -%}
  {%- endif -%}
  {{ return(local_md5(code | sort | join('\n'))) }}
{% endmacro %}


{# 今回作るモデルのうち、SQL を直したものと state の無いものの表を消す (on-run-start)。消した表は dbt が最初から作る #}
{% macro drop_changed_models() %}
  {%- if execute and flags.WHICH in ('run', 'build') -%}
    {%- for name, parts in models_by_document().items() -%}
      {%- set node = graph.nodes.values() | selectattr('resource_type', 'equalto', 'model') | selectattr('name', 'equalto', name) | first -%}
      {%- set table = adapter.get_relation(node.database, node.schema, node.alias) -%}
      {%- if node.unique_id in selected_resources and table is not none and not table.is_view -%}
        {%- set state = adapter.get_relation(node.database, node.schema, parts['state']) -%}
        {%- set same = false -%}
        {%- if state is not none and 'code_hash' in (adapter.get_columns_in_relation(state) | map(attribute='name')) -%}
          {%- set same = run_query("select count(*) > 0 and bool_and(code_hash = '" ~ models_code_hash(name) ~ "') from " ~ state).columns[0].values()[0] -%}
        {%- endif -%}
        {%- if not same -%}
          {%- do log(node.alias ~ ": the SQL changed, so the table is built from the start", info=true) -%}
          {%- do adapter.drop_relation(table) -%}
          {#- on-run-start の後に dbt が巻き戻すので、ここで確定する -#}
          {%- do adapter.commit() -%}
        {%- endif -%}
      {%- endif -%}
    {%- endfor -%}
  {%- endif -%}
{% endmacro %}


{# signature が変わった書類と新しい書類 #}
{% macro changed_documents(signatures, state) %}
    select document_id from {{ signatures }}
    {%- if execute and is_incremental() %}
    except
    select s.document_id
    from {{ signatures }} as s
    join {{ adapter.get_relation(this.database, this.schema, state) }} as k
        on s.document_id = k.document_id and s.signature = k.signature
    {%- endif %}
{% endmacro %}


{# signature が変わった書類と、signatures に無くなった書類の行を消す (pre_hook)。
   作り直した行が 0 行になる書類もあるので、モデルの delete+insert だけでは足りない #}
{% macro delete_changed_documents(signatures, state) %}
  {%- if execute and is_incremental() %}
    delete from {{ this }}
    where document_id in (
        select k.document_id
        from {{ adapter.get_relation(this.database, this.schema, state) }} as k
        left join {{ signatures }} as s on s.document_id = k.document_id and s.signature = k.signature
        where s.document_id is null
    )
  {%- endif %}
{% endmacro %}
