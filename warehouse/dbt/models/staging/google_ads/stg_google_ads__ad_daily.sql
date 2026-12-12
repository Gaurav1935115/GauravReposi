{#
  Google Ads ad x day per brand (AdBasicStats from the BigQuery Data Transfer), summed over network,
  device and slot. Money is in the account currency. Accounts without transfer tables are skipped.
#}
{%- set accounts = [] -%}
{%- if execute -%}
  {%- for cid, brand in var('google_ads_accounts').items() -%}
    {%- set rel = adapter.get_relation(
          database=var('source_project'), schema=var('google_ads_dataset'),
          identifier='p_ads_AdBasicStats_' ~ cid) -%}
    {%- if rel is not none -%}{%- do accounts.append((cid, brand)) -%}{%- endif -%}
  {%- endfor -%}
{%- endif -%}

{% if accounts | length == 0 %}
select
  cast(null as string) as brand, cast(null as date) as date, cast(null as string) as ad_group_id,
  cast(null as string) as ad_id, cast(null as int64) as impressions, cast(null as int64) as clicks,
  cast(null as numeric) as cost, cast(null as float64) as conversions, cast(null as float64) as conversions_value,
  'google_ads_bq_transfer' as _source, cast(null as timestamp) as _fetched_at
limit 0
{% else %}
{% for cid, brand in accounts %}
select
  '{{ brand }}' as brand,
  s.segments_date as date,
  cast(s.ad_group_id as string) as ad_group_id,
  cast(s.ad_group_ad_ad_id as string) as ad_id,
  sum(s.metrics_impressions) as impressions,
  sum(s.metrics_clicks) as clicks,
  cast(sum(s.metrics_cost_micros) as numeric) / 1000000 as cost,
  sum(s.metrics_conversions) as conversions,
  sum(s.metrics_conversions_value) as conversions_value,
  'google_ads_bq_transfer' as _source,
  max(s._partitiontime) as _fetched_at
from {{ ads_table('AdBasicStats', cid) }} as s
group by brand, date, ad_group_id, ad_id
{% if not loop.last %}union all{% endif %}
{% endfor %}
{% endif %}
