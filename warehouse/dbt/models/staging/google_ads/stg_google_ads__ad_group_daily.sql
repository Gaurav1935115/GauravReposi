{#
  Google Ads ad group x day per brand (AdGroupBasicStats from the BigQuery Data Transfer), summed over
  network and device. Names and status come from the newest AdGroup / Campaign snapshot. Money is in the
  account currency. Accounts without transfer tables are skipped, as in stg_google_ads__campaign_daily.
#}
{%- set accounts = [] -%}
{%- if execute -%}
  {%- for cid, brand in var('google_ads_accounts').items() -%}
    {%- set rel = adapter.get_relation(
          database=var('source_project'), schema=var('google_ads_dataset'),
          identifier='p_ads_AdGroupBasicStats_' ~ cid) -%}
    {%- if rel is not none -%}{%- do accounts.append((cid, brand)) -%}{%- endif -%}
  {%- endfor -%}
{%- endif -%}

{% if accounts | length == 0 %}
select
  cast(null as string) as brand, cast(null as date) as date, cast(null as string) as campaign_id,
  cast(null as string) as campaign_name, cast(null as string) as ad_group_id, cast(null as string) as ad_group_name,
  cast(null as string) as ad_group_status, cast(null as string) as currency, cast(null as int64) as impressions,
  cast(null as int64) as clicks, cast(null as numeric) as cost, cast(null as float64) as conversions,
  cast(null as float64) as conversions_value, 'google_ads_bq_transfer' as _source, cast(null as timestamp) as _fetched_at
limit 0
{% else %}
{% for cid, brand in accounts %}
select
  '{{ brand }}' as brand,
  s.segments_date as date,
  cast(s.campaign_id as string) as campaign_id,
  c.campaign_name,
  cast(s.ad_group_id as string) as ad_group_id,
  g.ad_group_name,
  g.ad_group_status,
  cu.currency,
  sum(s.metrics_impressions) as impressions,
  sum(s.metrics_clicks) as clicks,
  cast(sum(s.metrics_cost_micros) as numeric) / 1000000 as cost,
  sum(s.metrics_conversions) as conversions,
  sum(s.metrics_conversions_value) as conversions_value,
  'google_ads_bq_transfer' as _source,
  max(s._partitiontime) as _fetched_at
from {{ ads_table('AdGroupBasicStats', cid) }} as s
left join (
  select ad_group_id, ad_group_name, ad_group_status
  from {{ ads_table('AdGroup', cid) }}
  where _partitiontime >= timestamp_sub(current_timestamp(), interval 14 day)
  qualify row_number() over (partition by ad_group_id order by _partitiontime desc) = 1
) as g using (ad_group_id)
left join (
  select campaign_id, campaign_name
  from {{ ads_table('Campaign', cid) }}
  qualify row_number() over (partition by campaign_id order by _partitiontime desc) = 1
) as c using (campaign_id)
left join (
  select customer_id, customer_currency_code as currency
  from {{ ads_table('Customer', cid) }}
  qualify row_number() over (partition by customer_id order by _partitiontime desc) = 1
) as cu using (customer_id)
group by brand, date, campaign_id, campaign_name, ad_group_id, ad_group_name, ad_group_status, currency
{% if not loop.last %}union all{% endif %}
{% endfor %}
{% endif %}
