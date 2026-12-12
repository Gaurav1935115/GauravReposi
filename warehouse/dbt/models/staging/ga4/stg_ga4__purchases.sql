{{ config(
    materialized='incremental',
    incremental_strategy='insert_overwrite',
    partition_by={'field': 'date', 'data_type': 'date'},
    cluster_by=['brand'],
) }}
{#
  One row per GA4 purchase transaction per day (daily export tables only), for matching against
  Shopify orders: Shopify's GA4 integration sends the Shopify order id as transaction_id.
  channel_group is the session's default channel group (last non-direct click). Revenue is in the
  brand's base currency, as in stg_ga4__sessions (no FX guess for other currencies).
#}
{% set brands = ['matrix', 'etravelsim'] %}
{% set base = var('brand_base_currency') %}

with purchases as (
  {% for b in brands %}
  select
    '{{ b }}' as brand,
    parse_date('%Y%m%d', event_date) as date,
    event_timestamp,
    ecommerce.transaction_id,
    session_traffic_source_last_click.cross_channel_campaign.default_channel_group as channel_group,
    {% if base[b] == 'USD' %}
    ecommerce.purchase_revenue_in_usd as revenue
    {% else %}
    if((select value.string_value from unnest(event_params) where key = 'currency') = '{{ base[b] }}',
       ecommerce.purchase_revenue, null) as revenue
    {% endif %}
  from {{ source('ga4_' ~ b, 'events') }}
  where event_name = 'purchase'
    and regexp_contains(_table_suffix, r'^\d{8}$')
  {% if is_incremental() %}
    and _table_suffix >= format_date('%Y%m%d', date_sub(current_date(), interval {{ var('ga4_lookback_days') }} day))
  {% endif %}
  {% if not loop.last %}union all{% endif %}
  {% endfor %}
)

select
  brand,
  date,
  transaction_id,
  -- A transaction can be sent twice (page reloads); keep the first event's channel and revenue.
  array_agg(coalesce(channel_group, '(not set)') order by event_timestamp limit 1)[offset(0)] as channel_group,
  array_agg(revenue order by event_timestamp limit 1)[offset(0)] as revenue,
  count(*) as events,
  'ga4_bq_export' as _source,
  current_timestamp() as _fetched_at
from purchases
where transaction_id is not null and transaction_id != '(not set)'
group by brand, date, transaction_id
