{# A Google Ads Data Transfer table for one customer id, e.g. p_ads_CampaignBasicStats_3481271595. #}
{% macro ads_table(name, cid) -%}
  `{{ var('source_project') }}.{{ var('google_ads_dataset') }}.p_ads_{{ name }}_{{ cid }}`
{%- endmacro %}

{# A Merchant Center Data Transfer table for one account, e.g. Products_492245114. #}
{% macro mc_table(name, account) -%}
  `{{ var('source_project') }}.{{ var('merchant_center_dataset') }}.{{ name }}_{{ account }}`
{%- endmacro %}

{# Merchant Center (account, brand) pairs whose transfer table `name` exists; others are skipped. #}
{% macro mc_accounts(name) -%}
  {%- set found = [] -%}
  {%- if execute -%}
    {%- for account, brand in var('merchant_center_accounts').items() -%}
      {%- set rel = adapter.get_relation(
            database=var('source_project'), schema=var('merchant_center_dataset'),
            identifier=name ~ '_' ~ account) -%}
      {%- if rel is not none -%}{%- do found.append((account, brand)) -%}{%- endif -%}
    {%- endfor -%}
  {%- endif -%}
  {{ return(found) }}
{%- endmacro %}
