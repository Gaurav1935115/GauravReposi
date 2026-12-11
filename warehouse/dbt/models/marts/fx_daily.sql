{#
  A rate for every calendar day and currency, units per 1 EUR. Weekends and ECB holidays carry the
  last published rate forward (rate_date says which publication was used). EUR itself is 1.
  A rate more than 7 days old is not carried further (null): a discontinued series must not keep
  converting at a stale value. To convert X -> Y on a day: amount / per_eur(X) * per_eur(Y).
#}
with rates as (
  select rate_date, currency, per_eur from {{ ref('stg_fx__ecb_rates') }}
  union all
  select distinct rate_date, 'EUR', cast(1 as numeric) from {{ ref('stg_fx__ecb_rates') }}
),

days as (
  select day
  from unnest(generate_date_array(
    (select min(rate_date) from rates), current_date('Asia/Kolkata')
  )) as day
),

currencies as (select distinct currency from rates),

grid as (
  select d.day, c.currency, r.per_eur, r.rate_date
  from days as d
  cross join currencies as c
  left join rates as r on r.rate_date = d.day and r.currency = c.currency
),

filled as (
  select
    day,
    currency,
    last_value(per_eur ignore nulls) over w as per_eur,
    last_value(rate_date ignore nulls) over w as rate_date
  from grid
  window w as (partition by currency order by day rows between unbounded preceding and current row)
)

select
  day as date,
  currency,
  if(date_diff(day, rate_date, DAY) <= 7, per_eur, null) as per_eur,
  if(date_diff(day, rate_date, DAY) <= 7, rate_date, null) as rate_date,
  currency || '|' || cast(day as string) as currency_date_key,
  'ecb_reference_rate' as _source
from filled
