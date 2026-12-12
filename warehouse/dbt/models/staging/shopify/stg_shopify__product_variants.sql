{#
  One row per variant of each Shopify product, from the newest fetched copy of the product. Feeds the
  Knowledge Base product facts: the API parses data allowance, validity and calls out of the variant
  title (deterministic, unit-tested) and never guesses a value it can't read. Prices are in the store's
  currency. The products table is small (hundreds of products), so this is a view.
#}
{{ config(materialized='view') }}

with latest as (
  select
    _brand as brand,
    id as product_id,
    _ingested_at as fetched_at,
    if(json_type(payload) = 'string', safe.parse_json(json_value(payload)), payload) as payload
  from {{ source('raw_shopify', 'products') }}
  where id is not null
  qualify row_number() over (partition by _brand, id order by updated_at desc, _ingested_at desc) = 1
)

select
  l.brand,
  l.product_id,
  json_value(l.payload, '$.title') as product_title,
  json_value(l.payload, '$.handle') as handle,
  json_value(l.payload, '$.status') as product_status,
  array(select json_value(t) from unnest(json_query_array(l.payload, '$.tags')) as t) as tags,
  json_value(v, '$.id') as variant_id,
  json_value(v, '$.title') as variant_title,
  json_value(v, '$.sku') as sku,
  safe_cast(json_value(v, '$.price') as numeric) as price,
  timestamp(json_value(l.payload, '$.updated_at')) as updated_at,
  l.fetched_at
from latest as l, unnest(json_query_array(l.payload, '$.variants')) as v
