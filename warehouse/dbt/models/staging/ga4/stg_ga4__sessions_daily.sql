{{ config(
    materialized='incremental',
    incremental_strategy='insert_overwrite',
    partition_by={'field': 'date', 'data_type': 'date'},
    cluster_by=['brand'],
) }}
{#
  GA4 sessions, users and purchases per brand x day x default channel group, from the native export
  (daily tables only; intraday tables are partial and excluded). Incremental runs re-read the last
  `ga4_lookback_days` days and overwrite those partitions.
#}
{% set brands = ['matrix', 'etravelsim'] %}

with events as (
  {% for b in brands %}
  select
    '{{ b }}' as brand,
    parse_date('%Y%m%d', event_date) as date,
    user_pseudo_id,
    (select value.int_value from unnest(event_params) where key = 'ga_session_id') as ga_session_id,
    event_name,
    session_traffic_source_last_click.cross_channel_campaign.default_channel_group as channel_group,
    ecommerce.purchase_revenue_in_usd as purchase_revenue_usd,
    ecommerce.transaction_id
  from {{ source('ga4_' ~ b, 'events') }}
  where regexp_contains(_table_suffix, r'^\d{8}$')
  {% if is_incremental() %}
    and _table_suffix >= format_date('%Y%m%d', date_sub(current_date(), interval {{ var('ga4_lookback_days') }} day))
  {% endif %}
  {% if not loop.last %}union all{% endif %}
  {% endfor %}
),

sessions as (
  select
    brand,
    date,
    user_pseudo_id,
    ga_session_id,
    -- One channel per session: the attributed value GA4 stamps on its events.
    coalesce(max(channel_group), '(not set)') as channel_group,
    countif(event_name = 'purchase') as purchase_events,
    count(distinct if(event_name = 'purchase', transaction_id, null)) as transactions,
    sum(if(event_name = 'purchase', purchase_revenue_usd, 0)) as purchase_revenue_usd
  from events
  where ga_session_id is not null
  group by brand, date, user_pseudo_id, ga_session_id
)

select
  brand,
  date,
  channel_group,
  count(*) as sessions,
  count(distinct user_pseudo_id) as users,
  sum(transactions) as transactions,
  sum(purchase_revenue_usd) as purchase_revenue_usd,
  'ga4_bq_export' as _source,
  current_timestamp() as _fetched_at
from sessions
group by brand, date, channel_group
