{#
  One row per Shopify order: the latest fetched version (the connector re-reads overlapping windows,
  so raw_shopify.orders holds several copies). Money is in the store's currency (shopMoney).
#}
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
  qualify row_number() over (partition by _brand, id order by updated_at desc, _ingested_at desc) = 1
)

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
  'shopify' as _source,
  _ingested_at as _fetched_at
from ranked
