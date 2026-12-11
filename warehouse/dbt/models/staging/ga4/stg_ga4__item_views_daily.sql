{{ config(
    materialized='incremental',
    incremental_strategy='insert_overwrite',
    partition_by={'field': 'date', 'data_type': 'date'},
    cluster_by=['brand'],
) }}
{#
  Product detail views per brand x day x Shopify product, from GA4 `view_item` events (daily export
  tables only). Shopify's GA4 integration sends item_id as shopify_<market>_<product id>_<variant id>;
  items in any other format are left out rather than guessed.
#}
{% set brands = ['matrix', 'etravelsim'] %}

with items as (
  {% for b in brands %}
  select
    '{{ b }}' as brand,
    parse_date('%Y%m%d', event_date) as date,
    user_pseudo_id,
    regexp_extract(i.item_id, r'^shopify_[A-Za-z]{2}_(\d+)_\d+$') as product_id,
    i.item_name
  from {{ source('ga4_' ~ b, 'events') }}, unnest(items) as i
  where event_name = 'view_item'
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
  product_id,
  -- Names vary by language (e.g. "Turkey eSIM" / "Türkei eSIM"): keep the most frequent one.
  approx_top_count(item_name, 1)[offset(0)].value as item_name,
  count(*) as item_views,
  count(distinct user_pseudo_id) as users,
  'ga4_bq_export' as _source,
  current_timestamp() as _fetched_at
from items
where product_id is not null
group by brand, date, product_id
