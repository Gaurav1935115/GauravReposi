{# A Google Ads Data Transfer table for one customer id, e.g. p_ads_CampaignBasicStats_3481271595. #}
{% macro ads_table(name, cid) -%}
  `{{ var('source_project') }}.{{ var('google_ads_dataset') }}.p_ads_{{ name }}_{{ cid }}`
{%- endmacro %}
