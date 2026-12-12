{#
  Google organic rank per brand x day x keyword x country x device, from the DataForSEO connector.
  A null rank means the brand's domain was not in the first `depth` results that day (observed, not
  missing). If a day was fetched twice, the newest fetch wins. A check where the domain wasn't found but some
  results were unresolved Google /goto redirects (domain google.com) proves nothing, so it is dropped
  rather than shown as "not ranking"; the connector now rejects these, and this also removes the ones
  loaded on 12 Dec 2026 before goto resolution was switched on. `top_domains` holds the first ten organic
  domains for competitor tracking.
#}
with raw as (
  select
    _brand as brand,
    _ingested_at,
    date(json_value(payload.date)) as date,
    json_value(payload.keyword) as keyword,
    json_value(payload.country) as country,
    json_value(payload.device) as device,
    payload
  from {{ source('raw_dataforseo', 'serp_rank_daily') }}
  where id is not null
    and not (
      json_value(payload.rank_group) is null
      and exists (
        select 1 from unnest(json_query_array(payload.top_domains)) as d
        where lower(json_value(d)) in ('google.com', 'www.google.com')
      )
    )
),

latest as (
  select * from raw
  qualify row_number() over (
    partition by brand, date, keyword, country, device order by _ingested_at desc
  ) = 1
)

select
  brand || '|' || cast(date as string) || '|' || country || '|' || device || '|' || keyword as rank_key,
  brand,
  date,
  keyword,
  country,
  device,
  json_value(payload.target_domain) as target_domain,
  cast(json_value(payload.depth) as int64) as depth,
  cast(json_value(payload.rank_group) as int64) as rank_group,
  cast(json_value(payload.rank_absolute) as int64) as rank_absolute,
  json_value(payload.url) as url,
  array(select json_value(d) from unnest(json_query_array(payload.top_domains)) as d) as top_domains,
  'dataforseo_serp' as _source,
  _ingested_at as _fetched_at
from latest
