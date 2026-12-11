{# One ECB reference rate per (date, currency): units of `currency` per 1 EUR, latest load wins. #}
with decoded as (
  select
    _ingested_at,
    if(json_type(payload) = 'string', safe.parse_json(json_value(payload)), payload) as payload
  from {{ source('raw_fx', 'ecb_rates') }}
)

select
  date(json_value(payload.date)) as rate_date,
  json_value(payload.currency) as currency,
  safe_cast(json_value(payload.per_eur) as numeric) as per_eur,
  'ecb_reference_rate' as _source,
  _ingested_at as _fetched_at
from decoded
where safe_cast(json_value(payload.per_eur) as numeric) > 0
qualify row_number() over (
  partition by json_value(payload.date), json_value(payload.currency) order by _ingested_at desc
) = 1
