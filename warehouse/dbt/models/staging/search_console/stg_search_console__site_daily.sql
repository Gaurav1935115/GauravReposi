{#
  Search Console property totals per brand x day x country x device (Search Analytics API, web search).
  Each sync re-reads the last few days, and Google revises recent days, so for every brand and day only
  the rows of the newest sync run are kept. Dates are Search Console dates (Pacific time).
#}
with raw as (
  select
    _brand as brand,
    _sync_run_id,
    _ingested_at,
    date(json_value(payload.date)) as date,
    payload
  from {{ source('raw_search_console', 'site_daily') }}
  where id is not null
),

latest as (
  select * from raw
  qualify _ingested_at = max(_ingested_at) over (partition by brand, date)
)

select
  brand,
  date,
  json_value(payload.site_url) as site_url,
  json_value(payload.country) as country,
  json_value(payload.device) as device,
  cast(cast(json_value(payload.clicks) as float64) as int64) as clicks,
  cast(cast(json_value(payload.impressions) as float64) as int64) as impressions,
  cast(json_value(payload.position) as float64) as position,
  'search_console_api' as _source,
  _ingested_at as _fetched_at
from latest
