{#
  Merchant Center products per brand: the newest daily snapshot of each account's Products table
  (BigQuery Data Transfer). One row per product id (channel:language:feed label:offer id), so one
  Shopify variant can appear once per language and feed label.
  status, from the destinations' country lists:
    approved     approved somewhere, disapproved nowhere
    limited      approved in some countries, disapproved in others
    disapproved  disapproved and approved nowhere
    pending      only pending
    not_listed   in no destination (for example excluded from Shopping)
#}
{%- set accounts = mc_accounts('Products') -%}
{% if accounts | length == 0 %}
select
  cast(null as string) as brand, cast(null as string) as merchant_id, cast(null as date) as snapshot_date,
  cast(null as string) as product_id, cast(null as string) as offer_id, cast(null as string) as item_group_id,
  cast(null as string) as title, cast(null as string) as link, cast(null as string) as image_link,
  cast(null as string) as content_language, cast(null as string) as feed_label, cast(null as string) as availability,
  cast(null as numeric) as price, cast(null as numeric) as sale_price, cast(null as string) as currency,
  cast(null as int64) as approved_countries, cast(null as int64) as disapproved_countries,
  cast(null as int64) as pending_countries, cast(null as string) as status,
  cast(null as int64) as disapproving_issues, cast(null as int64) as other_issues,
  'merchant_center_bq_transfer' as _source, cast(null as timestamp) as _fetched_at
limit 0
{% else %}
{% for account, brand in accounts %}
select
  '{{ brand }}' as brand,
  cast(p.merchant_id as string) as merchant_id,
  date(p._partitiontime) as snapshot_date,
  p.product_id,
  p.offer_id,
  p.item_group_id,
  p.title,
  p.link,
  p.image_link,
  p.content_language,
  p.feed_label,
  p.availability,
  p.price.value as price,
  p.sale_price.value as sale_price,
  p.price.currency as currency,
  c.approved as approved_countries,
  c.disapproved as disapproved_countries,
  c.pending as pending_countries,
  case
    when c.disapproved > 0 and c.approved > 0 then 'limited'
    when c.disapproved > 0 then 'disapproved'
    when c.approved > 0 then 'approved'
    when c.pending > 0 then 'pending'
    else 'not_listed'
  end as status,
  (select count(*) from unnest(p.issues) as i where i.servability = 'disapproved') as disapproving_issues,
  (select count(*) from unnest(p.issues) as i where i.servability != 'disapproved') as other_issues,
  'merchant_center_bq_transfer' as _source,
  p._partitiontime as _fetched_at
from {{ mc_table('Products', account) }} as p,
  unnest([struct(
    (select coalesce(sum(array_length(d.approved_countries)), 0) from unnest(p.destinations) as d) as approved,
    (select coalesce(sum(array_length(d.disapproved_countries)), 0) from unnest(p.destinations) as d) as disapproved,
    (select coalesce(sum(array_length(d.pending_countries)), 0) from unnest(p.destinations) as d) as pending
  )]) as c
where p._partitiontime = (select max(_partitiontime) from {{ mc_table('Products', account) }})
{% if not loop.last %}union all{% endif %}
{% endfor %}
{% endif %}
