{#
  Google Ads campaign x day x network x device for every account in var('google_ads_accounts'),
  from the BigQuery Data Transfer (tables suffixed with the customer id; partition date = segments_date,
  rewritten on refresh, so each partition holds one copy). Brand comes from the account mapping, never
  from the account's display name. Accounts whose transfer tables don't exist yet are skipped.
#}
{%- set accounts = [] -%}
{%- if execute -%}
  {%- for cid, brand in var('google_ads_accounts').items() -%}
    {%- set rel = adapter.get_relation(
          database=var('source_project'), schema=var('google_ads_dataset'),
          identifier='p_ads_CampaignBasicStats_' ~ cid) -%}
    {%- if rel is not none -%}{%- do accounts.append((cid, brand)) -%}{%- endif -%}
  {%- endfor -%}
{%- endif -%}

{% if accounts | length == 0 %}
-- No Google Ads transfer tables found (or parse-only run): an empty result with the right columns.
select
  cast(null as string) as brand, cast(null as date) as date, cast(null as string) as customer_id,
  cast(null as string) as campaign_id, cast(null as string) as campaign_name, cast(null as string) as channel_type,
  cast(null as string) as campaign_status, cast(null as string) as network, cast(null as string) as device,
  cast(null as string) as currency, cast(null as int64) as impressions, cast(null as int64) as clicks,
  cast(null as numeric) as cost, cast(null as float64) as conversions, cast(null as float64) as conversions_value,
  'google_ads_bq_transfer' as _source, cast(null as timestamp) as _fetched_at
limit 0
{% else %}
{% for cid, brand in accounts %}
select
  '{{ brand }}' as brand,
  s.segments_date as date,
  cast(s.customer_id as string) as customer_id,
  cast(s.campaign_id as string) as campaign_id,
  c.campaign_name,
  c.channel_type,
  c.campaign_status,
  s.segments_ad_network_type as network,
  s.segments_device as device,
  cu.currency,
  sum(s.metrics_impressions) as impressions,
  sum(s.metrics_clicks) as clicks,
  cast(sum(s.metrics_cost_micros) as numeric) / 1000000 as cost,
  sum(s.metrics_conversions) as conversions,
  sum(s.metrics_conversions_value) as conversions_value,
  'google_ads_bq_transfer' as _source,
  max(s._partitiontime) as _fetched_at
from {{ ads_table('CampaignBasicStats', cid) }} as s
left join (
  select campaign_id, campaign_name, campaign_advertising_channel_type as channel_type, campaign_status
  from {{ ads_table('Campaign', cid) }}
  qualify row_number() over (partition by campaign_id order by _partitiontime desc) = 1
) as c using (campaign_id)
left join (
  select customer_id, customer_currency_code as currency
  from {{ ads_table('Customer', cid) }}
  qualify row_number() over (partition by customer_id order by _partitiontime desc) = 1
) as cu using (customer_id)
group by all
{% if not loop.last %}union all{% endif %}
{% endfor %}
{% endif %}
