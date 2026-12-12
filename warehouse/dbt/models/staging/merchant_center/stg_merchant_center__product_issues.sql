{#
  One row per Merchant Center product x item issue, from the newest Products snapshot per brand.
  servability: 'disapproved' issues stop the product showing; 'unaffected' ones are warnings.
#}
{%- set accounts = mc_accounts('Products') -%}
{% if accounts | length == 0 %}
select
  cast(null as string) as brand, cast(null as date) as snapshot_date, cast(null as string) as product_id,
  cast(null as string) as offer_id, cast(null as string) as title, cast(null as string) as link,
  cast(null as string) as code, cast(null as string) as servability, cast(null as string) as destination,
  cast(null as string) as attribute_name, cast(null as string) as short_description,
  cast(null as string) as detailed_description, cast(null as string) as documentation,
  cast(null as string) as resolution, cast(null as int64) as countries,
  'merchant_center_bq_transfer' as _source, cast(null as timestamp) as _fetched_at
limit 0
{% else %}
{% for account, brand in accounts %}
select
  '{{ brand }}' as brand,
  date(p._partitiontime) as snapshot_date,
  p.product_id,
  p.offer_id,
  p.title,
  p.link,
  i.code,
  i.servability,
  i.destination,
  i.attribute_name,
  i.short_description,
  i.detailed_description,
  i.documentation,
  i.resolution,
  array_length(i.applicable_countries) as countries,
  'merchant_center_bq_transfer' as _source,
  p._partitiontime as _fetched_at
from {{ mc_table('Products', account) }} as p, unnest(p.issues) as i
where p._partitiontime = (select max(_partitiontime) from {{ mc_table('Products', account) }})
{% if not loop.last %}union all{% endif %}
{% endfor %}
{% endif %}
