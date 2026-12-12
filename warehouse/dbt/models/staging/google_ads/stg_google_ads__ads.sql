{#
  Responsive search ads per brand: the newest Ad snapshot from the BigQuery Data Transfer (headlines and
  descriptions with Google's per-asset performance label and pinning, ad strength, approval status, final
  URL), with campaign and ad group names. Removed ads are left out. Feeds the Creative Studio ad library.
  The Ad table is a daily full snapshot with large text columns: only the last 7 days of partitions are
  read, so a query stays well under a GB.
#}
{%- set accounts = [] -%}
{%- if execute -%}
  {%- for cid, brand in var('google_ads_accounts').items() -%}
    {%- set rel = adapter.get_relation(
          database=var('source_project'), schema=var('google_ads_dataset'),
          identifier='p_ads_Ad_' ~ cid) -%}
    {%- if rel is not none -%}{%- do accounts.append((cid, brand)) -%}{%- endif -%}
  {%- endfor -%}
{%- endif -%}

{% if accounts | length == 0 %}
select
  cast(null as string) as brand, cast(null as string) as ad_id, cast(null as string) as campaign_id,
  cast(null as string) as campaign_name, cast(null as string) as ad_group_id, cast(null as string) as ad_group_name,
  cast(null as string) as ad_status, cast(null as string) as ad_strength, cast(null as string) as approval_status,
  cast(null as string) as final_url, cast(null as string) as path1, cast(null as string) as path2,
  cast(null as string) as headlines, cast(null as string) as descriptions,
  'google_ads_bq_transfer' as _source, cast(null as timestamp) as _fetched_at
limit 0
{% else %}
{% for cid, brand in accounts %}
select
  case lower(net.reg_domain(json_value(a.ad_group_ad_ad_final_urls, '$[0]')))
    {%- for dom, b in var('brand_domains').items() %}
    when '{{ dom }}' then '{{ b }}'
    {%- endfor %}
    else '{{ brand }}'
  end as brand,
  cast(a.ad_group_ad_ad_id as string) as ad_id,
  cast(a.campaign_id as string) as campaign_id,
  c.campaign_name,
  cast(a.ad_group_id as string) as ad_group_id,
  g.ad_group_name,
  a.ad_group_ad_status as ad_status,
  a.ad_group_ad_ad_strength as ad_strength,
  a.ad_group_ad_policy_summary_approval_status as approval_status,
  json_value(a.ad_group_ad_ad_final_urls, '$[0]') as final_url,
  a.ad_group_ad_ad_responsive_search_ad_path1 as path1,
  a.ad_group_ad_ad_responsive_search_ad_path2 as path2,
  a.ad_group_ad_ad_responsive_search_ad_headlines as headlines,
  a.ad_group_ad_ad_responsive_search_ad_descriptions as descriptions,
  'google_ads_bq_transfer' as _source,
  a._partitiontime as _fetched_at
from {{ ads_table('Ad', cid) }} as a
left join (
  select ad_group_id, ad_group_name
  from {{ ads_table('AdGroup', cid) }}
  where _partitiontime >= timestamp_sub(current_timestamp(), interval 14 day)
  qualify row_number() over (partition by ad_group_id order by _partitiontime desc) = 1
) as g using (ad_group_id)
left join (
  select campaign_id, campaign_name
  from {{ ads_table('Campaign', cid) }}
  qualify row_number() over (partition by campaign_id order by _partitiontime desc) = 1
) as c using (campaign_id)
where a._partitiontime >= timestamp_sub(current_timestamp(), interval 7 day)
  and a.ad_group_ad_ad_type = 'RESPONSIVE_SEARCH_AD'
qualify row_number() over (partition by a.ad_group_id, a.ad_group_ad_ad_id order by a._partitiontime desc) = 1
  and a.ad_group_ad_status != 'REMOVED'
{% if not loop.last %}union all{% endif %}
{% endfor %}
{% endif %}
