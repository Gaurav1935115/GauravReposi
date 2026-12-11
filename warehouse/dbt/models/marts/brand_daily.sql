{#
  One row per brand x business day joining Shopify orders, Google Ads spend and GA4 sessions.
  Revenue is in the brand's base currency. Orders whose Shopify money is in another currency (some
  ETravelSim orders are EUR, GBP, ...) are converted at the ECB reference rate for the order date
  (fx_daily); an order with no usable rate is counted in orders_unconverted and left out of revenue,
  and revenue_complete is false for that day. ROAS is only computed when revenue and ad currencies match.
  Each block carries its own *_fetched_at so the UI can show source and freshness.
#}
with orders as (
  select
    o.*,
    case o.brand
      {%- for b, cur in var('brand_base_currency').items() %} when '{{ b }}' then '{{ cur }}'{% endfor %}
    end as base_currency
  from {{ ref('stg_shopify__orders') }} as o
  where not o.is_test and o.cancelled_at is null
),

converted as (
  select
    o.*,
    case
      when o.currency = o.base_currency then 1
      else safe_divide(fx_to.per_eur, fx_from.per_eur)
    end as fx_factor
  from orders as o
  left join {{ ref('fx_daily') }} as fx_from on fx_from.date = o.order_date and fx_from.currency = o.currency
  left join {{ ref('fx_daily') }} as fx_to on fx_to.date = o.order_date and fx_to.currency = o.base_currency
),

shopify as (
  select
    brand,
    order_date as date,
    any_value(base_currency) as currency,
    count(*) as orders,
    countif(currency != base_currency) as orders_other_currency,
    countif(fx_factor is null) as orders_unconverted,
    sum(round(total_price * fx_factor, 2)) as gross_revenue,
    sum(round(total_refunded * fx_factor, 2)) as refunds,
    sum(round((total_price - total_refunded) * fx_factor, 2)) as net_revenue,
    countif(customer_order_index = 1) as first_orders,
    max(_fetched_at) as shopify_fetched_at
  from converted
  group by brand, order_date
),

ads as (
  select
    brand,
    date,
    any_value(currency) as ad_currency,
    sum(impressions) as ad_impressions,
    sum(clicks) as ad_clicks,
    sum(cost) as ad_cost,
    sum(conversions) as ad_conversions,
    sum(conversions_value) as ad_conversions_value,
    max(_fetched_at) as ads_fetched_at
  from {{ ref('stg_google_ads__campaign_daily') }}
  group by brand, date
),

ga4 as (
  select
    brand,
    date,
    sum(sessions) as sessions,
    sum(transactions) as ga4_transactions,
    sum(purchase_revenue_usd) as ga4_revenue_usd,
    max(_fetched_at) as ga4_fetched_at
  from {{ ref('stg_ga4__sessions_daily') }}
  group by brand, date
),

keys as (
  select brand, date from shopify
  union distinct select brand, date from ads
  union distinct select brand, date from ga4
)

select
  k.brand || '|' || cast(k.date as string) as brand_date_key,
  k.brand,
  k.date,
  s.currency,
  -- Null (not 0) where no Shopify rows exist for the day: e.g. before history import reaches it.
  s.orders,
  s.orders_other_currency,
  s.orders_unconverted,
  s.orders_unconverted = 0 as revenue_complete,
  s.gross_revenue,
  s.refunds,
  s.net_revenue,
  s.first_orders,
  a.ad_currency,
  a.ad_impressions,
  a.ad_clicks,
  a.ad_cost,
  a.ad_conversions,
  a.ad_conversions_value,
  g.sessions,
  g.ga4_transactions,
  g.ga4_revenue_usd,
  case
    when a.ad_cost > 0 and s.currency = a.ad_currency then round(s.net_revenue / a.ad_cost, 4)
  end as blended_roas,
  case when g.sessions > 0 then round(safe_divide(s.orders, g.sessions), 6) end as conversion_rate,
  s.shopify_fetched_at,
  a.ads_fetched_at,
  g.ga4_fetched_at
from keys as k
left join shopify as s using (brand, date)
left join ads as a using (brand, date)
left join ga4 as g using (brand, date)
