{#
  Google Ads campaign x day x network x device, from the BigQuery Data Transfer (Matrix account).
  The transfer rewrites a day's partition when it refreshes, so each partition holds one copy.
#}
with customer as (
  select customer_id, customer_currency_code as currency, customer_time_zone as account_timezone
  from {{ source('google_ads', 'customer') }}
  qualify row_number() over (partition by customer_id order by _partitiontime desc) = 1
),

campaign as (
  select campaign_id, campaign_name, campaign_advertising_channel_type as channel_type, campaign_status
  from {{ source('google_ads', 'campaign') }}
  qualify row_number() over (partition by campaign_id order by _partitiontime desc) = 1
)

select
  'matrix' as brand,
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
from {{ source('google_ads', 'campaign_basic_stats') }} as s
left join campaign as c using (campaign_id)
left join customer as cu using (customer_id)
group by all
