{{ config(
    materialized='incremental',
    incremental_strategy='insert_overwrite',
    partition_by={'field': 'date', 'data_type': 'date'},
    cluster_by=['brand', 'channel_group'],
) }}
{#
  One row per GA4 session per day (a session that crosses midnight counts on both days, as in GA4),
  from the native export's daily tables. Feeds the Website analytics page: channels, sources,
  landing pages, devices, countries and the shopping funnel.

  Revenue is GA4-reported purchase revenue in the brand's base currency (var brand_base_currency):
  USD brands use GA4's own USD conversion (purchase_revenue_in_usd); other brands use purchase_revenue
  only where the event currency equals the base currency, so no FX guess is ever made here.
  user_pseudo_id is GA4's pseudonymous browser id (no personal data); it is kept only to count users.
#}
{% set brands = ['matrix', 'etravelsim'] %}
{% set base = var('brand_base_currency') %}

with events as (
  {% for b in brands %}
  select
    '{{ b }}' as brand,
    parse_date('%Y%m%d', event_date) as date,
    event_timestamp,
    user_pseudo_id,
    (select value.int_value from unnest(event_params) where key = 'ga_session_id') as ga_session_id,
    (select value.string_value from unnest(event_params) where key = 'page_location') as page_location,
    (select coalesce(value.string_value, cast(value.int_value as string))
       from unnest(event_params) where key = 'session_engaged') as session_engaged,
    (select value.int_value from unnest(event_params) where key = 'engagement_time_msec') as engagement_msec,
    event_name,
    session_traffic_source_last_click.cross_channel_campaign.default_channel_group as channel_group,
    session_traffic_source_last_click.cross_channel_campaign.source as source,
    session_traffic_source_last_click.cross_channel_campaign.medium as medium,
    session_traffic_source_last_click.cross_channel_campaign.campaign_name as campaign,
    device.category as device,
    geo.country as country,
    ecommerce.transaction_id,
    {% if base[b] == 'USD' %}
    ecommerce.purchase_revenue_in_usd as revenue
    {% else %}
    if((select value.string_value from unnest(event_params) where key = 'currency') = '{{ base[b] }}',
       ecommerce.purchase_revenue, null) as revenue
    {% endif %}
  from {{ source('ga4_' ~ b, 'events') }}
  where regexp_contains(_table_suffix, r'^\d{8}$')
  {% if is_incremental() %}
    and _table_suffix >= format_date('%Y%m%d', date_sub(current_date(), interval {{ var('ga4_lookback_days') }} day))
  {% endif %}
  {% if not loop.last %}union all{% endif %}
  {% endfor %}
)

select
  brand,
  date,
  concat(user_pseudo_id, '.', cast(ga_session_id as string)) as session_key,
  user_pseudo_id,
  logical_or(event_name = 'first_visit') as new_user,
  coalesce(max(channel_group), '(not set)') as channel_group,
  coalesce(max(source), '(direct)') as source,
  coalesce(max(medium), '(none)') as medium,
  coalesce(max(campaign), '(not set)') as campaign,
  coalesce(any_value(device), '(not set)') as device,
  coalesce(nullif(any_value(country), ''), '(not set)') as country,
  -- First page of the session: host + path, lower-cased, without query string or fragment.
  coalesce(
    lower(regexp_extract(
      array_agg(page_location ignore nulls order by event_timestamp limit 1)[safe_offset(0)],
      r'^https?://([^?#]*)')),
    '(not set)') as landing_page,
  logical_or(session_engaged = '1') as engaged,
  coalesce(sum(engagement_msec), 0) / 1000 as engagement_seconds,
  countif(event_name = 'page_view') as page_views,
  logical_or(event_name = 'view_item') as viewed_item,
  logical_or(event_name = 'add_to_cart') as added_to_cart,
  logical_or(event_name = 'begin_checkout') as began_checkout,
  logical_or(event_name = 'purchase') as purchased,
  count(distinct if(event_name = 'purchase', transaction_id, null)) as transactions,
  coalesce(sum(if(event_name = 'purchase', revenue, 0)), 0) as revenue,
  'ga4_bq_export' as _source,
  current_timestamp() as _fetched_at
from events
where ga_session_id is not null
group by brand, date, user_pseudo_id, ga_session_id
