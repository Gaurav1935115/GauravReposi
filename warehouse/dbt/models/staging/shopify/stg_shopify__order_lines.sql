{#
  One row per line item of the latest version of each Shopify order (stg_shopify__orders), for
  product-level sales. Test and cancelled orders are excluded here, as in brand_daily.
#}
with orders as (
  select
    o._brand as brand,
    o.id as order_id,
    if(json_type(o.payload) = 'string', safe.parse_json(json_value(o.payload)), o.payload) as payload
  from {{ source('raw_shopify', 'orders') }} as o
  where o.id is not null
  qualify row_number() over (partition by o._brand, o.id order by o.updated_at desc, o._ingested_at desc) = 1
)

select
  s.brand,
  s.order_id,
  s.order_date,
  json_value(li.product_id) as product_id,
  json_value(li.variant_id) as variant_id,
  json_value(li.title) as title,
  safe_cast(json_value(li.quantity) as int64) as quantity,
  'shopify' as _source,
  s._fetched_at
from orders as o
join {{ ref('stg_shopify__orders') }} as s on s.brand = o.brand and s.order_id = o.order_id
cross join unnest(json_query_array(o.payload.line_items)) as li
where not s.is_test and s.cancelled_at is null
