{#
  Per brand x day x Shopify product: GA4 product views and Shopify orders and units. A product with
  views and no orders that day has orders = 0; a product with orders and no tracked views has
  item_views = null (unknown, not zero).
#}
with views as (
  select brand, date, product_id, any_value(item_name) as item_name, sum(item_views) as item_views
  from {{ ref('stg_ga4__item_views_daily') }}
  group by brand, date, product_id
),

sales as (
  select
    brand,
    order_date as date,
    product_id,
    any_value(title) as title,
    count(distinct order_id) as orders,
    sum(quantity) as units
  from {{ ref('stg_shopify__order_lines') }}
  where product_id is not null
  group by brand, order_date, product_id
)

select
  brand || '|' || cast(date as string) || '|' || product_id as brand_date_product_key,
  brand,
  date,
  product_id,
  coalesce(s.title, v.item_name) as product_name,
  v.item_views,
  coalesce(s.orders, 0) as orders,
  coalesce(s.units, 0) as units
from views as v
full outer join sales as s using (brand, date, product_id)
