{#
  Google Ads search terms per brand x day x campaign (Search Query report from the BigQuery Data
  Transfer). Money is in the account currency (`currency`). Accounts without transfer tables are
  skipped, as in stg_google_ads__campaign_daily.
#}
{%- set accounts = [] -%}
{%- if execute -%}
  {%- for cid, brand in var('google_ads_accounts').items() -%}
    {%- set rel = adapter.get_relation(
          database=var('source_project'), schema=var('google_ads_dataset'),
          identifier='p_ads_SearchQueryStats_' ~ cid) -%}
    {%- if rel is not none -%}{%- do accounts.append((cid, brand)) -%}{%- endif -%}
  {%- endfor -%}
{%- endif -%}

{% if accounts | length == 0 %}
select
  cast(null as string) as brand, cast(null as date) as date, cast(null as string) as customer_id,
  cast(null as string) as campaign_id, cast(null as string) as campaign_name, cast(null as string) as search_term,
  cast(null as string) as search_term_status, cast(null as string) as currency, cast(null as int64) as impressions,
  cast(null as int64) as clicks, cast(null as numeric) as cost, cast(null as float64) as conversions,
  'google_ads_bq_transfer' as _source, cast(null as timestamp) as _fetched_at
limit 0
{% else %}
{% for cid, brand in accounts %}
select
  '{{ brand }}' as brand,
  s.segments_date as date,
  cast(s.customer_id as string) as customer_id,
  cast(s.campaign_id as string) as campaign_id,
  c.campaign_name,
  s.search_term_view_search_term as search_term,
  -- ADDED / EXCLUDED / ADDED_EXCLUDED / NONE: excluded terms are already negatives.
  any_value(s.search_term_view_status) as search_term_status,
  cu.currency,
  sum(s.metrics_impressions) as impressions,
  sum(s.metrics_clicks) as clicks,
  cast(sum(s.metrics_cost_micros) as numeric) / 1000000 as cost,
  sum(s.metrics_conversions) as conversions,
  'google_ads_bq_transfer' as _source,
  max(s._partitiontime) as _fetched_at
from {{ ads_table('SearchQueryStats', cid) }} as s
left join (
  select campaign_id, campaign_name
  from {{ ads_table('Campaign', cid) }}
  qualify row_number() over (partition by campaign_id order by _partitiontime desc) = 1
) as c using (campaign_id)
left join (
  select customer_id, customer_currency_code as currency
  from {{ ads_table('Customer', cid) }}
  qualify row_number() over (partition by customer_id order by _partitiontime desc) = 1
) as cu using (customer_id)
where s.search_term_view_search_term is not null
group by brand, date, customer_id, campaign_id, campaign_name, search_term, currency
{% if not loop.last %}union all{% endif %}
{% endfor %}
{% endif %}
