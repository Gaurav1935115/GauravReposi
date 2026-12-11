{#
  One row per brand x business day joining Shopify orders, Google Ads spend and GA4 sessions.
  Revenue is in the brand's base currency and includes only orders whose Shopify money is in that
  currency; orders in other currencies are counted in orders_other_currency (revenue_complete = false)
  until FX conversion lands, rather than being summed across currencies or converted with a guess.
  ROAS is only computed when revenue and ad currencies match.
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

shopify as (
  select
    brand,
    order_date as date,
    any_value(base_currency) as currency,
    count(*) as orders,
    countif(currency != base_currency) as orders_other_currency,
    sum(if(currency = base_currency, total_price, 0)) as gross_revenue,
    sum(if(currency = base_currency, total_refunded, 0)) as refunds,
    sum(if(currency = base_currency, total_price - total_refunded, 0)) as net_revenue,
    countif(customer_order_index = 1) as first_orders,
    max(_fetched_at) as shopify_fetched_at
  from orders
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
  s.orders_other_currency = 0 as revenue_complete,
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
