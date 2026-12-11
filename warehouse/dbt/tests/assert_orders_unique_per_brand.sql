-- Dedup guard: the staging model must hold one row per (brand, order_id).
select brand, order_id, count(*) as n
from {{ ref('stg_shopify__orders') }}
group by brand, order_id
having count(*) > 1
