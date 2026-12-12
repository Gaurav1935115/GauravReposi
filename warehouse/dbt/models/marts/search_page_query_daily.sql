{{ config(
    materialized='table',
    partition_by={'field': 'date', 'data_type': 'date', 'granularity': 'day'},
    cluster_by=['brand', 'query'],
) }}
{#
  Search Console query x page rows per brand and day, parsed once from raw JSON so the SEO page and the
  Action Centre read a small, partitioned table instead of re-parsing the raw payloads. Only Google's top
  rows per day are present (the connector's daily cap), and anonymised queries are never returned, so sums
  here are lower than the property totals in brand_daily.
#}
select
  brand || '|' || cast(date as string) || '|' || cast(rank as string) as brand_date_rank_key,
  brand,
  date,
  rank,
  query,
  page,
  clicks,
  impressions,
  position,
  _source,
  _fetched_at
from {{ ref('stg_search_console__page_query_daily') }}
where query is not null and page is not null
