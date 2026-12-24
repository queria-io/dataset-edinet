{#
  書類ごとに差分更新するモデルの部品。モデルは unique_key='document_id' の incremental にする。

  - <signatures>: いまのデータで作るべき書類と、その書類の行を決める値のハッシュ (signature) の表
  - <state>: モデルの表に入っている書類と signature の表。モデルの後に signatures を写して作る

  signature が state と違う書類だけを作って入れ替え、signatures に無くなった書類は消す。
  state が無いときは、すべての書類を作り直す。
#}
{% macro documents_state(state) %}
  {{ return(adapter.get_relation(this.database, this.schema, state)) }}
{% endmacro %}


{# signature が変わった書類と新しい書類 #}
{% macro changed_documents(signatures, state) %}
    select document_id from {{ signatures }}
    {%- set known = documents_state(state) if execute %}
    {%- if is_incremental() and known %}
    except
    select s.document_id
    from {{ signatures }} as s
    join {{ known }} as k on s.document_id = k.document_id and s.signature = k.signature
    {%- endif %}
{% endmacro %}


{# signatures に無くなった書類の行を消す (pre_hook) #}
{% macro delete_gone_documents(signatures) %}
  {%- if execute and is_incremental() %}
    delete from {{ this }}
    where document_id not in (select document_id from {{ signatures }})
  {%- endif %}
{% endmacro %}


{# モデルの SQL のハッシュ。signature に含め、列の作り方を変えたら全件を作り直す #}
{% macro models_code_hash(names) %}
  {%- set code = [] -%}
  {%- if execute -%}
    {%- for node in graph.nodes.values() if node.name in names -%}
      {%- do code.append(node.name ~ ':' ~ (node.checksum.checksum)) -%}
    {%- endfor -%}
    {%- if code | length != names | length -%}
      {% do exceptions.raise_compiler_error("models_code_hash: unknown model in " ~ names) %}
    {%- endif -%}
  {%- endif -%}
  {{ return(local_md5(code | sort | join('\n'))) }}
{% endmacro %}
