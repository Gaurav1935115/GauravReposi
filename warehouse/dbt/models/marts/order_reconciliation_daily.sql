{{ config(partition_by={'field': 'date', 'data_type': 'date'}, cluster_by=['brand', 'status']) }}
{#
  Shopify orders matched to GA4 purchases, per brand x day x Shopify sales channel x GA4 channel x
  match status. Shopify's GA4 integration sends the Shopify order id as the GA4 transaction_id, so
  the match is exact (no fuzzy matching on time or amount).

  status: matched (in both), shopify_only (an order GA4 never saw: other sales channels, blocked tags,
  no consent), ga4_only (a GA4 purchase with no Shopify order in the warehouse: test or duplicate
  tags, or an order older than the Shopify history loaded so far).
  Shopify revenue is total_price in the brand base currency, converted at the ECB rate for the order
  date like brand_daily (null when no rate). Dates: Shopify order date in the brand's timezone; GA4
  date for ga4_only rows.
#}
with orders as (
  select
    o.brand,
    o.order_id,
    o.order_date,
    o.source_name,
    o.total_price,
    o.currency,
    case o.brand
      {%- for b, cur in var('brand_base_currency').items() %} when '{{ b }}' then '{{ cur }}'{% endfor %}
    end as base_currency,
    o._fetched_at
  from {{ ref('stg_shopify__orders') }} as o
  where not o.is_test and o.cancelled_at is null
),

converted as (
  select
    o.*,
    o.total_price * case
      when o.currency = o.base_currency then 1
      else safe_divide(fx_to.per_eur, fx_from.per_eur)
    end as revenue
  from orders as o
  left join {{ ref('fx_daily') }} as fx_from on fx_from.date = o.order_date and fx_from.currency = o.currency
  left join {{ ref('fx_daily') }} as fx_to on fx_to.date = o.order_date and fx_to.currency = o.base_currency
),

ga4 as (
  -- One row per transaction even if GA4 recorded it on two days.
  select
    brand,
    transaction_id,
    min(date) as date,
    array_agg(channel_group order by date limit 1)[offset(0)] as channel_group,
    array_agg(revenue order by date limit 1)[offset(0)] as revenue,
    max(_fetched_at) as _fetched_at
  from {{ ref('stg_ga4__purchases') }}
  group by brand, transaction_id
),

joined as (
  select
    coalesce(o.brand, g.brand) as brand,
    coalesce(o.order_date, g.date) as date,
    case
      when o.order_id is null then '(not in Shopify)'
      else coalesce(o.source_name, '(unknown)')
    end as sales_channel,
    case
      when o.order_id is null then 'ga4_only'
      when g.transaction_id is null then 'shopify_only'
      else 'matched'
    end as status,
    g.channel_group as ga4_channel,
    o.revenue as shopify_revenue,
    o.order_id is not null and o.revenue is null as shopify_unconverted,
    g.revenue as ga4_revenue,
    o._fetched_at as shopify_fetched_at,
    g._fetched_at as ga4_fetched_at
  from converted as o
  full outer join ga4 as g on g.brand = o.brand and g.transaction_id = o.order_id
)

select
  brand,
  date,
  sales_channel,
  status,
  ga4_channel,
  count(*) as orders,
  countif(shopify_unconverted) as orders_unconverted,
  sum(shopify_revenue) as shopify_revenue,
  sum(ga4_revenue) as ga4_revenue,
  max(shopify_fetched_at) as shopify_fetched_at,
  max(ga4_fetched_at) as ga4_fetched_at
from joined
group by brand, date, sales_channel, status, ga4_channel
