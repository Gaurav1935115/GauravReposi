{#
  One row per Shopify order: the latest fetched version (the connector re-reads overlapping windows,
  so raw_shopify.orders holds several copies). Money is in the store's currency (shopMoney).

  Incremental: each run reads only raw partitions ingested since the last run (raw_shopify.orders is
  partitioned by _ingested_at) and merges by order, so a history import of ~1M orders doesn't make
  every hourly run rescan every payload. An incoming copy older than the stored one is ignored.
  line_items keeps only the fields stg_shopify__order_lines needs.
#}
{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key=['brand', 'order_id'],
    partition_by={'field': 'order_date', 'data_type': 'date', 'granularity': 'month'},
    cluster_by=['brand'],
    on_schema_change='append_new_columns'
) }}

{%- set since = '1970-01-01 00:00:00+00' -%}
{%- if execute and is_incremental() -%}
  {%- set found = run_query(
      'select cast(timestamp_sub(max(_fetched_at), interval 1 hour) as string) from ' ~ this
    ).columns[0].values()[0] -%}
  {%- if found -%}{%- set since = found -%}{%- endif -%}
{%- endif %}

with ranked as (
  select
    _brand as brand,
    id as order_id,
    updated_at,
    _ingested_at,
    -- Rows loaded before 2026-12-11 hold the payload as a JSON-encoded string; decode those.
    if(json_type(payload) = 'string', safe.parse_json(json_value(payload)), payload) as payload
  from {{ source('raw_shopify', 'orders') }}
  where id is not null
  {% if is_incremental() %}
    -- A literal (not a subquery) so BigQuery prunes raw partitions. An hour of overlap covers loads that
    -- were still being written when the last run read the table.
    and _ingested_at > timestamp('{{ since }}')
  {% endif %}
  qualify row_number() over (partition by _brand, id order by updated_at desc, _ingested_at desc) = 1
)
{% if is_incremental() %}
, fresh as (
  select r.*
  from ranked as r
  left join {{ this }} as t on t.brand = r.brand and t.order_id = r.order_id
  where t.order_id is null or r.updated_at >= t.updated_at
)
{% endif %}

select
  brand,
  order_id,
  json_value(payload.name) as order_name,
  timestamp(json_value(payload.created_at)) as created_at,
  timestamp(json_value(payload.processed_at)) as processed_at,
  timestamp(json_value(payload.cancelled_at)) as cancelled_at,
  updated_at,
  date(timestamp(json_value(payload.processed_at)), case brand
    {%- for b, tz in var('brand_timezones').items() %} when '{{ b }}' then '{{ tz }}'{% endfor %}
    else 'UTC' end) as order_date,
  coalesce(safe_cast(json_value(payload.test) as bool), false) as is_test,
  json_value(payload.source_name) as source_name,
  json_value(payload.shop_currency) as currency,
  json_value(payload.presentment_currency) as presentment_currency,
  json_value(payload.billing_country) as billing_country,
  json_value(payload.customer_hash) as customer_hash,
  safe_cast(json_value(payload.customer_order_index) as int64) as customer_order_index,
  {{ money('payload.subtotal') }} as subtotal,
  {{ money('payload.total_discounts') }} as total_discounts,
  {{ money('payload.total_tax') }} as total_tax,
  {{ money('payload.total_shipping') }} as total_shipping,
  {{ money('payload.total_price') }} as total_price,
  {{ money('payload.current_total_price') }} as current_total_price,
  {{ money('payload.total_refunded') }} as total_refunded,
  array(
    select as struct
      json_value(li.product_id) as product_id,
      json_value(li.variant_id) as variant_id,
      json_value(li.title) as title,
      safe_cast(json_value(li.quantity) as int64) as quantity
    from unnest(json_query_array(payload.line_items)) as li
  ) as line_items,
  'shopify' as _source,
  _ingested_at as _fetched_at
from {% if is_incremental() %}fresh{% else %}ranked{% endif %}
