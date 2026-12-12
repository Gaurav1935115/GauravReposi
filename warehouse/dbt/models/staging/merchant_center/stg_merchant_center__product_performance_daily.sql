{#
  Free and paid Shopping clicks and impressions per brand x day x offer x destination x network x
  customer country (Merchant Center ProductPerformance, BigQuery Data Transfer). The table's partition
  date is the performance date. A re-loaded day keeps only its newest load.
#}
{%- set accounts = mc_accounts('ProductPerformance') -%}
{% if accounts | length == 0 %}
select
  cast(null as string) as brand, cast(null as date) as date, cast(null as string) as offer_id,
  cast(null as string) as title, cast(null as string) as destination, cast(null as string) as network,
  cast(null as string) as customer_country, cast(null as int64) as impressions, cast(null as int64) as clicks,
  'merchant_center_bq_transfer' as _source, cast(null as timestamp) as _fetched_at
limit 0
{% else %}
{% for account, brand in accounts %}
select
  '{{ brand }}' as brand,
  _partitiondate as date,
  offer_id,
  any_value(title) as title,
  destination,
  network,
  customer_country_code as customer_country,
  sum(impressions) as impressions,
  sum(clicks) as clicks,
  'merchant_center_bq_transfer' as _source,
  max(_partitiontime) as _fetched_at
from {{ mc_table('ProductPerformance', account) }}
-- Positional: the export has its own `brand` column (the product's brand), which would shadow ours.
group by 1, 2, 3, 5, 6, 7
{% if not loop.last %}union all{% endif %}
{% endfor %}
{% endif %}
