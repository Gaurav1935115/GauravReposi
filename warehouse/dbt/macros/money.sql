{# Shopify money values arrive as decimal strings; NUMERIC keeps them exact. #}
{% macro money(json_expr) -%}
  SAFE_CAST(JSON_VALUE({{ json_expr }}) AS NUMERIC)
{%- endmacro %}
