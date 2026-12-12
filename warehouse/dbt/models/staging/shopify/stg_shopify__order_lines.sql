{#
  One row per line item of the latest version of each Shopify order (stg_shopify__orders), for
  product-level sales. Test and cancelled orders are excluded here, as in brand_daily.
  A view over the compact line_items column, so it never reads raw order payloads.
#}
select
  s.brand,
  s.order_id,
  s.order_date,
  li.product_id,
  li.variant_id,
  li.title,
  li.quantity,
  s._source,
  s._fetched_at
from {{ ref('stg_shopify__orders') }} as s
cross join unnest(s.line_items) as li
where not s.is_test and s.cancelled_at is null
