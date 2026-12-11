{#
  Top page x query pairs per brand and day (up to the connector's daily cap, ranked by clicks). Only the
  newest sync run per brand and day is kept. Anonymised queries are not returned by Google, so these
  rows never add up to the property totals in stg_search_console__site_daily.
#}
with raw as (
  select
    _brand as brand,
    _ingested_at,
    date(json_value(payload.date)) as date,
    payload
  from {{ source('raw_search_console', 'page_query_daily') }}
  where id is not null
),

latest as (
  select * from raw
  qualify _ingested_at = max(_ingested_at) over (partition by brand, date)
)

select
  brand,
  date,
  cast(cast(json_value(payload.rank) as float64) as int64) as rank,
  json_value(payload.page) as page,
  json_value(payload.query) as query,
  cast(cast(json_value(payload.clicks) as float64) as int64) as clicks,
  cast(cast(json_value(payload.impressions) as float64) as int64) as impressions,
  cast(json_value(payload.position) as float64) as position,
  'search_console_api' as _source,
  _ingested_at as _fetched_at
from latest
