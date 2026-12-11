{#
  One row per brand x business day joining Shopify orders, Google Ads spend, GA4 sessions and
  Search Console clicks and impressions.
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
  -- Ad money converted from the account currency to the brand base currency at the day's ECB rate;
  -- a day without a usable rate keeps ad_cost null rather than mixing currencies.
  select
    a.brand,
    a.date,
    any_value(b.base_currency) as ad_currency,
    sum(a.impressions) as ad_impressions,
    sum(a.clicks) as ad_clicks,
    sum(round(a.cost * b.fx_factor, 2)) as ad_cost,
    sum(a.conversions) as ad_conversions,
    sum(a.conversions_value * cast(b.fx_factor as float64)) as ad_conversions_value,
    logical_or(b.fx_factor is null) as ad_fx_missing,
    max(a._fetched_at) as ads_fetched_at
  from {{ ref('stg_google_ads__campaign_daily') }} as a
  cross join unnest([struct(
    case a.brand
      {%- for b, cur in var('brand_base_currency').items() %} when '{{ b }}' then '{{ cur }}'{% endfor %}
    end as base_currency
  )]) as bc
  left join {{ ref('fx_daily') }} as fx_from on fx_from.date = a.date and fx_from.currency = a.currency
  left join {{ ref('fx_daily') }} as fx_to on fx_to.date = a.date and fx_to.currency = bc.base_currency
  cross join unnest([struct(
    bc.base_currency,
    if(a.currency = bc.base_currency, cast(1 as numeric), safe_divide(fx_to.per_eur, fx_from.per_eur)) as fx_factor
  )]) as b
  group by a.brand, a.date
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

search as (
  -- Search Console days are Pacific time, not the brand's reporting timezone: close, not identical.
  select
    brand,
    date,
    sum(clicks) as search_clicks,
    sum(impressions) as search_impressions,
    -- Impression-weighted average position, as Search Console reports it for the property.
    round(safe_divide(sum(position * impressions), sum(impressions)), 2) as search_position,
    -- Numerator for re-weighting position over several days: sum(position x impressions).
    sum(position * impressions) as search_position_weighted,
    max(_fetched_at) as search_fetched_at
  from {{ ref('stg_search_console__site_daily') }}
  group by brand, date
),

keys as (
  select brand, date from shopify
  union distinct select brand, date from ads
  union distinct select brand, date from ga4
  union distinct select brand, date from search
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
  if(a.ad_fx_missing, null, a.ad_cost) as ad_cost,
  a.ad_conversions,
  if(a.ad_fx_missing, null, a.ad_conversions_value) as ad_conversions_value,
  g.sessions,
  g.ga4_transactions,
  g.ga4_revenue_usd,
  sc.search_clicks,
  sc.search_impressions,
  sc.search_position,
  sc.search_position_weighted,
  case
    when not a.ad_fx_missing and a.ad_cost > 0 and s.currency = a.ad_currency
      then round(s.net_revenue / a.ad_cost, 4)
  end as blended_roas,
  case when g.sessions > 0 then round(safe_divide(s.orders, g.sessions), 6) end as conversion_rate,
  s.shopify_fetched_at,
  a.ads_fetched_at,
  g.ga4_fetched_at,
  sc.search_fetched_at
from keys as k
left join shopify as s using (brand, date)
left join ads as a using (brand, date)
left join ga4 as g using (brand, date)
left join search as sc using (brand, date)
