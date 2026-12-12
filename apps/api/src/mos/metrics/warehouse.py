"""Reads `mos_marts.brand_daily`. Dashboards never query raw tables or compute in the browser."""

from __future__ import annotations

import re
import time
from datetime import date
from typing import Any, Protocol

from mos.config import get_settings
from mos.metrics.ai_traffic import engine_sql

_PROJECT = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
BREAKDOWN_DIMENSIONS = ("query", "page", "country", "device")
BREAKDOWN_LIMIT = 200
MC_SQL: dict[str, str] = {
    "status": """
                select status, count(*) as products, countif(availability = 'in stock') as in_stock,
                  max(snapshot_date) as snapshot_date, max(_fetched_at) as fetched_at,
                  (select count(distinct offer_id) from $products where brand = @brand) as all_offers
                from $products where brand = @brand group by status""",
    "issues": """
                select code, servability, any_value(short_description) as description,
                  any_value(attribute_name) as attribute, any_value(documentation) as documentation,
                  any_value(resolution) as resolution, count(distinct product_id) as products,
                  count(distinct offer_id) as offers
                from $issues where brand = @brand group by code, servability""",
    "issue_products": """
                select i.product_id, any_value(i.offer_id) as offer_id, any_value(i.title) as title,
                  any_value(i.link) as link, any_value(p.status) as status,
                  array_agg(distinct i.code order by i.code) as codes,
                  logical_or(i.servability = 'disapproved') as disapproving
                from $issues as i
                left join $products as p using (brand, product_id)
                where i.brand = @brand
                group by i.product_id
                order by disapproving desc, any_value(p.status), i.product_id
                limit 2000""",
    "daily": """
                select date, sum(clicks) as clicks, sum(impressions) as impressions,
                  max(_fetched_at) as fetched_at
                from $performance
                where brand = @brand and date between @prev_start and @end group by date""",
    "offers": """
                select offer_id, any_value(title) as title,
                  sum(if(date >= @start, clicks, 0)) as clicks,
                  sum(if(date >= @start, impressions, 0)) as impressions,
                  sum(if(date < @start, clicks, 0)) as prev_clicks,
                  sum(if(date < @start, impressions, 0)) as prev_impressions
                from $performance
                where brand = @brand and date between @prev_start and @end
                group by offer_id
                having impressions > 0 or prev_impressions > 0
                order by clicks desc, impressions desc
                limit 500""",
}
MERCHANT_VIEWS = tuple(MC_SQL)
_ADS_SUMS = """
                  sum(if(date >= @start, cost, 0)) as cost, sum(if(date >= @start, clicks, 0)) as clicks,
                  sum(if(date >= @start, impressions, 0)) as impressions,
                  sum(if(date >= @start, conversions, 0)) as conversions,
                  sum(if(date < @start, cost, 0)) as prev_cost,
                  sum(if(date < @start, clicks, 0)) as prev_clicks,
                  sum(if(date < @start, conversions, 0)) as prev_conversions"""
ADS_SQL: dict[str, str] = {
    "daily": """
                select date, any_value(currency) as currency, sum(cost) as cost, sum(clicks) as clicks,
                  sum(impressions) as impressions, sum(conversions) as conversions,
                  sum(conversions_value) as conversions_value, max(_fetched_at) as fetched_at
                from $campaigns
                where brand = @brand and date between @prev_start and @end group by date""",
    "campaigns": """
                select campaign_id, any_value(campaign_name) as name, any_value(channel_type) as channel,
                  any_value(campaign_status) as status, $sums, $value
                from $campaigns
                where brand = @brand and date between @prev_start and @end
                group by campaign_id
                having cost > 0 or prev_cost > 0 or impressions > 0
                order by cost desc
                limit 500""",
    "ad_groups": """
                select ad_group_id, any_value(ad_group_name) as name, any_value(campaign_name) as campaign,
                  any_value(ad_group_status) as status, $sums, $value
                from $ad_groups
                where brand = @brand and date between @prev_start and @end
                group by ad_group_id
                having cost > 0 or prev_cost > 0 or impressions > 0
                order by cost desc
                limit 1000""",
    "keywords": """
                select concat(ad_group_id, '~', criterion_id) as keyword_id, any_value(keyword) as keyword,
                  any_value(match_type) as match_type, any_value(keyword_status) as status,
                  any_value(quality_score) as quality_score, any_value(ad_group_name) as ad_group,
                  any_value(campaign_name) as campaign, $sums, $value
                from $keywords
                where brand = @brand and date between @prev_start and @end
                group by keyword_id
                having cost > 0 or prev_cost > 0 or impressions > 0
                order by cost desc
                limit 2000""",
    "ads": """
                select a.ad_id, a.ad_group_id, a.ad_group_name as ad_group, a.campaign_name as campaign,
                  a.ad_status as status, a.ad_strength, a.approval_status, a.final_url, a.path1, a.path2,
                  a.headlines, a.descriptions, a._fetched_at as fetched_at,
                  coalesce(s.cost, 0) as cost, coalesce(s.clicks, 0) as clicks,
                  coalesce(s.impressions, 0) as impressions, coalesce(s.conversions, 0) as conversions,
                  coalesce(s.conversions_value, 0) as conversions_value,
                  coalesce(s.prev_cost, 0) as prev_cost
                from $rsa as a
                left join (
                  select ad_group_id, ad_id, $sums, $value
                  -- no brand filter: an ad's brand follows its landing page (stg_google_ads__ads), not its account
                  from $ad_daily
                  where date between @prev_start and @end
                  group by ad_group_id, ad_id
                ) as s using (ad_group_id, ad_id)
                where a.brand = @brand
                order by cost desc, impressions desc
                limit 3000""",
    "terms": """
                select search_term, any_value(campaign_name) as campaign,
                  any_value(search_term_status) as status, $sums
                from $terms
                where brand = @brand and date between @prev_start and @end
                group by search_term
                having cost > 0
                order by cost desc
                limit 1000""",
}
_ADS_VALUE = """sum(if(date >= @start, conversions_value, 0)) as conversions_value,
                  sum(if(date < @start, conversions_value, 0)) as prev_conversions_value"""
ADS_SQL = {k: v.replace("$sums", _ADS_SUMS.strip()).replace("$value", _ADS_VALUE) for k, v in ADS_SQL.items()}
ADS_VIEWS = tuple(ADS_SQL)
_GA4_SUMS = """
                  countif(date >= @start) as sessions,
                  count(distinct if(date >= @start, user_pseudo_id, null)) as users,
                  countif(date >= @start and new_user) as new_users,
                  countif(date >= @start and engaged) as engaged_sessions,
                  sum(if(date >= @start, engagement_seconds, 0)) as engagement_seconds,
                  sum(if(date >= @start, page_views, 0)) as page_views,
                  sum(if(date >= @start, transactions, 0)) as transactions,
                  sum(if(date >= @start, revenue, 0)) as revenue,
                  countif(date < @start) as prev_sessions,
                  count(distinct if(date < @start, user_pseudo_id, null)) as prev_users,
                  countif(date < @start and engaged) as prev_engaged_sessions,
                  sum(if(date < @start, transactions, 0)) as prev_transactions,
                  sum(if(date < @start, revenue, 0)) as prev_revenue"""
# GA4 breakdowns: the dimension expression per view (fixed strings, never user input).
GA4_DIMENSIONS: dict[str, str] = {
    "totals": "'all'",
    "channels": "channel_group",
    "sources": "concat(source, ' / ', medium)",
    "campaigns": "campaign",
    "landing_pages": "landing_page",
    "devices": "device",
    "countries": "country",
}
AI_DIMENSIONS: dict[str, str] = {
    "totals": "'all'",
    "engines": "$ai",
    "landing_pages": "landing_page",
    "countries": "country",
    "devices": "device",
}
_GA4_BREAKDOWN = """
                select $dim as key, $sums, max(_fetched_at) as fetched_at
                from $sessions
                where brand = @brand and date between @prev_start and @end$filter
                group by key
                having sessions > 0 or prev_sessions > 0
                order by sessions desc, prev_sessions desc
                limit 1000"""
GA4_SQL: dict[str, str] = {
    "daily": """
                select date, count(*) as sessions, count(distinct user_pseudo_id) as users,
                  countif(engaged) as engaged_sessions, sum(transactions) as transactions,
                  sum(revenue) as revenue, max(_fetched_at) as fetched_at
                from $sessions
                where brand = @brand and date between @prev_start and @end group by date""",
    "funnel": """
                select countif(date >= @start) as sessions,
                  countif(date >= @start and viewed_item) as viewed_item,
                  countif(date >= @start and added_to_cart) as added_to_cart,
                  countif(date >= @start and began_checkout) as began_checkout,
                  countif(date >= @start and purchased) as purchased,
                  countif(date < @start) as prev_sessions,
                  countif(date < @start and viewed_item) as prev_viewed_item,
                  countif(date < @start and added_to_cart) as prev_added_to_cart,
                  countif(date < @start and began_checkout) as prev_began_checkout,
                  countif(date < @start and purchased) as prev_purchased
                from $sessions
                where brand = @brand and date between @prev_start and @end""",
    **{
        k: _GA4_BREAKDOWN.replace("$dim", dim).replace("$sums", _GA4_SUMS.strip()).replace("$filter", "")
        for k, dim in GA4_DIMENSIONS.items()
    },
    # AI referral traffic (metrics.ai_traffic): the same measures, only for sessions from an AI assistant.
    "ai_daily": """
                select date, count(*) as sessions, count(distinct user_pseudo_id) as users,
                  countif(engaged) as engaged_sessions, sum(transactions) as transactions,
                  sum(revenue) as revenue, max(_fetched_at) as fetched_at
                from $sessions
                where brand = @brand and date between @prev_start and @end and $ai is not null
                group by date""",
    **{
        f"ai_{k}": _GA4_BREAKDOWN.replace("$dim", dim)
        .replace("$sums", _GA4_SUMS.strip())
        .replace("$filter", " and $ai is not null")
        for k, dim in AI_DIMENSIONS.items()
    },
}
GA4_SQL = {k: v.replace("$ai", engine_sql()) for k, v in GA4_SQL.items()}
GA4_VIEWS = tuple(GA4_SQL)
_RECON_CUR = "date >= @start"
RECON_SQL: dict[str, str] = {
    "daily": """
                select date,
                  sum(if(status != 'ga4_only', orders, 0)) as shopify_orders,
                  sum(if(status != 'ga4_only', shopify_revenue, 0)) as shopify_revenue,
                  sum(if(status != 'ga4_only', orders_unconverted, 0)) as orders_unconverted,
                  sum(if(status = 'matched', orders, 0)) as matched_orders,
                  sum(if(status = 'matched', shopify_revenue, 0)) as matched_revenue,
                  sum(if(status != 'shopify_only', orders, 0)) as ga4_purchases,
                  sum(if(status = 'ga4_only', orders, 0)) as ga4_only,
                  sum(ga4_revenue) as ga4_revenue,
                  max(shopify_fetched_at) as shopify_fetched_at, max(ga4_fetched_at) as ga4_fetched_at
                from $recon
                where brand = @brand and date between @prev_start and @end group by date""",
    "sales_channels": """
                select sales_channel as key,
                  sum(if($cur and status != 'ga4_only', orders, 0)) as orders,
                  sum(if($cur, shopify_revenue, 0)) as revenue,
                  sum(if($cur and status = 'matched', orders, 0)) as matched,
                  sum(if($cur and status = 'ga4_only', orders, 0)) as ga4_only,
                  sum(if(not $cur and status != 'ga4_only', orders, 0)) as prev_orders,
                  sum(if(not $cur and status = 'matched', orders, 0)) as prev_matched
                from $recon
                where brand = @brand and date between @prev_start and @end
                group by key order by orders desc, ga4_only desc""",
    "ga4_channels": """
                select coalesce(ga4_channel, '(not set)') as key,
                  sum(if($cur, orders, 0)) as purchases,
                  sum(if($cur and status = 'matched', orders, 0)) as matched,
                  sum(if($cur and status = 'matched', shopify_revenue, 0)) as shopify_revenue,
                  sum(if($cur, ga4_revenue, 0)) as ga4_revenue,
                  sum(if(not $cur, orders, 0)) as prev_purchases
                from $recon
                where brand = @brand and date between @prev_start and @end and status != 'shopify_only'
                group by key order by purchases desc""",
    "ads": """
                select date, ad_currency, ad_cost, ad_conversions, ad_conversions_value, ads_fetched_at
                from $brand_daily
                where brand = @brand and date between @prev_start and @end and ad_conversions is not null""",
}
RECON_SQL = {k: v.replace("$cur", _RECON_CUR) for k, v in RECON_SQL.items()}
RECON_VIEWS = tuple(RECON_SQL)
CACHE_SECONDS = 300  # marts rebuild hourly; 5 minutes keeps dashboards cheap without going stale


class MartReader(Protocol):
    def brand_daily(self, brands: list[str], start: date, end: date) -> list[dict[str, Any]]: ...

    def search_queries(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        """One row per Search Console query over the window: clicks, impressions, weighted position,
        and the page with the most clicks for it."""
        ...

    def search_terms(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        """One row per Google Ads search term x campaign over the window (account currency)."""
        ...

    def product_traffic(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        """One row per Shopify product over the window: GA4 product views, Shopify orders and units."""
        ...

    def keyword_ranks(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        """One row per DataForSEO check (brand x day x keyword x country x device) over the window."""
        ...

    def search_breakdown(
        self, brand: str, dimension: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        """Search Console totals per `dimension` (query, page, country or device) for [start, end] and the
        previous period [prev_start, start): key, clicks, impressions, position, prev_* and, for queries,
        the top page; for pages, the number of queries. Queries and pages: the top rows by clicks plus
        the top rows by impressions at positions 4-20."""
        ...

    def merchant_center(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        """Merchant Center rows for one view (see MERCHANT_VIEWS): status counts, issue groups, products
        with issues, daily Shopping clicks and impressions, or per-offer performance against the
        previous period [prev_start, start)."""
        ...

    def google_ads(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        """Google Ads rows for one view (see ADS_VIEWS): daily account totals, campaigns or search terms,
        each with the previous period [prev_start, start) alongside."""
        ...

    def website(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        """GA4 rows for one view (see GA4_VIEWS): daily totals, the shopping funnel, or sessions,
        users, engagement, transactions and revenue per channel, source / medium, campaign, landing
        page, device or country, each with the previous period [prev_start, start) alongside."""
        ...

    def reconciliation(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        """Shopify orders vs GA4 purchases vs Google Ads conversions for one view (see RECON_VIEWS):
        daily totals, Shopify sales channels, GA4 channels, or daily Ads conversions."""
        ...

    def catalog(self, brand: str) -> list[dict[str, Any]]:
        """Shopify product variants (newest copy of each product) for the Knowledge Base."""
        ...


CATALOG_SQL = """
select brand, product_id, product_title, handle, product_status, variant_id, variant_title, sku, price,
  updated_at, fetched_at
from $catalog
where brand = @brand
order by product_title, variant_title
"""


class EmptyMartReader:
    """No warehouse configured (dev/test): every KPI is unavailable, never invented."""

    def brand_daily(self, brands: list[str], start: date, end: date) -> list[dict[str, Any]]:
        return []

    def search_queries(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        return []

    def search_terms(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        return []

    def product_traffic(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        return []

    def keyword_ranks(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        return []

    def search_breakdown(
        self, brand: str, dimension: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        return []

    def merchant_center(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        return []

    def google_ads(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        return []

    def website(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        return []

    def reconciliation(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        return []

    def catalog(self, brand: str) -> list[dict[str, Any]]:
        return []


class StaticMartReader:
    """Tests: serves the rows it was given, filtered like the real query."""

    def __init__(
        self,
        rows: list[dict[str, Any]],
        queries: dict[str, list[dict[str, Any]]] | None = None,
        terms: dict[str, list[dict[str, Any]]] | None = None,
        products: dict[str, list[dict[str, Any]]] | None = None,
        ranks: dict[str, list[dict[str, Any]]] | None = None,
        breakdowns: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
        merchant: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
        ads: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
        web: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
        recon: dict[tuple[str, str], list[dict[str, Any]]] | None = None,
        catalog: dict[str, list[dict[str, Any]]] | None = None,
    ) -> None:
        self.rows = rows
        self.queries = queries or {}
        self.terms = terms or {}
        self.products = products or {}
        self.ranks = ranks or {}
        self.breakdowns = breakdowns or {}
        self.merchant = merchant or {}
        self.ads = ads or {}
        self.web = web or {}
        self.recon = recon or {}
        self.catalogs = catalog or {}

    def brand_daily(self, brands: list[str], start: date, end: date) -> list[dict[str, Any]]:
        return [r for r in self.rows if r["brand"] in brands and start <= r["date"] <= end]

    def search_queries(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        return self.queries.get(brand, [])

    def search_terms(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        return self.terms.get(brand, [])

    def product_traffic(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        return self.products.get(brand, [])

    def keyword_ranks(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        return [r for r in self.ranks.get(brand, []) if start <= r["date"] <= end]

    def search_breakdown(
        self, brand: str, dimension: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        return self.breakdowns.get((brand, dimension), [])

    def merchant_center(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        return self.merchant.get((brand, kind), [])

    def google_ads(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        return self.ads.get((brand, kind), [])

    def website(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        return self.web.get((brand, kind), [])

    def reconciliation(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        return self.recon.get((brand, kind), [])

    def catalog(self, brand: str) -> list[dict[str, Any]]:
        return self.catalogs.get(brand, [])


class BigQueryMartReader:  # pragma: no cover - exercised in staging against a real project
    def __init__(self, project: str, location: str) -> None:
        if not _PROJECT.match(project):
            raise ValueError("invalid GCP project id")
        from google.cloud import bigquery

        self._bq = bigquery
        self.client = bigquery.Client(project=project, location=location)
        self.table = f"`{project}.mos_marts.brand_daily`"
        self.queries_table = f"`{project}.mos_marts.search_page_query_daily`"
        self.sites_table = f"`{project}.mos_stg.stg_search_console__site_daily`"
        self.mc_tables = {
            "products": f"`{project}.mos_stg.stg_merchant_center__products`",
            "issues": f"`{project}.mos_stg.stg_merchant_center__product_issues`",
            "performance": f"`{project}.mos_stg.stg_merchant_center__product_performance_daily`",
        }
        self.terms_table = f"`{project}.mos_stg.stg_google_ads__search_term_daily`"
        self.ads_tables = {
            "campaigns": f"`{project}.mos_stg.stg_google_ads__campaign_daily`",
            "terms": self.terms_table,
            "ad_groups": f"`{project}.mos_stg.stg_google_ads__ad_group_daily`",
            "keywords": f"`{project}.mos_stg.stg_google_ads__keyword_daily`",
            "rsa": f"`{project}.mos_stg.stg_google_ads__ads`",
            "ad_daily": f"`{project}.mos_stg.stg_google_ads__ad_daily`",
        }
        self.ga4_tables = {"sessions": f"`{project}.mos_stg.stg_ga4__sessions`"}
        self.recon_tables = {
            "recon": f"`{project}.mos_marts.order_reconciliation_daily`",
            "brand_daily": self.table,
        }
        self.products_table = f"`{project}.mos_marts.product_daily`"
        self.catalog_table = f"`{project}.mos_stg.stg_shopify__product_variants`"
        self.ranks_table = f"`{project}.mos_stg.stg_dataforseo__serp_rank_daily`"
        self._cache: dict[tuple[tuple[str, ...], date, date], tuple[float, list[dict[str, Any]]]] = {}
        self._sc_cache: dict[tuple[Any, ...], tuple[float, list[dict[str, Any]]]] = {}

    def brand_daily(self, brands: list[str], start: date, end: date) -> list[dict[str, Any]]:
        key = (tuple(sorted(brands)), start, end)
        hit = self._cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1]
        bq = self._bq
        # Table name is built from a validated project id; every value is a query parameter.
        sql = f"select * from {self.table} where brand in unnest(@brands) and date between @start and @end"  # noqa: S608  # nosec B608
        job = self.client.query(
            sql,
            job_config=bq.QueryJobConfig(
                query_parameters=[
                    bq.ArrayQueryParameter("brands", "STRING", list(brands)),
                    bq.ScalarQueryParameter("start", "DATE", start),
                    bq.ScalarQueryParameter("end", "DATE", end),
                ],
                maximum_bytes_billed=1_000_000_000,
            ),
        )
        rows = [dict(r.items()) for r in job.result()]
        self._cache[key] = (time.monotonic(), rows)
        return rows

    def search_queries(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        # Table names is built from a validated project id; every value is a query parameter.
        sql = f"""
            select
              t.query,
              sum(t.clicks) as clicks,
              sum(t.impressions) as impressions,
              safe_divide(sum(t.position * t.impressions), sum(t.impressions)) as position,
              array_agg(t.page ignore nulls order by t.clicks desc, t.impressions desc limit 1)
                [safe_offset(0)] as top_page
            from {self.queries_table} as t
            where t.brand = @brand and t.date between @start and @end and t.query is not null
            group by t.query
            having sum(t.impressions) >= 100
        """  # noqa: S608  # nosec B608
        return self._brand_window(sql, brand, start, end)

    # Columns are qualified with the table alias: in BigQuery an unqualified name inside an aggregate
    # (e.g. sum(cost) in HAVING) resolves to the SELECT alias of the same name, which fails with
    # "Aggregations of aggregations are not allowed". These queries only run against real BigQuery.
    def search_terms(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        sql = f"""
            select
              t.search_term,
              t.campaign_name,
              any_value(t.currency) as currency,
              logical_or(t.search_term_status in ('EXCLUDED', 'ADDED_EXCLUDED')) as excluded,
              sum(t.clicks) as clicks,
              sum(t.impressions) as impressions,
              sum(t.cost) as cost,
              sum(t.conversions) as conversions,
              max(t._fetched_at) as fetched_at
            from {self.terms_table} as t
            where t.brand = @brand and t.date between @start and @end
            group by t.search_term, t.campaign_name
            having sum(t.cost) > 0
            order by cost desc
            limit 2000
        """  # noqa: S608  # nosec B608
        return self._brand_window(sql, brand, start, end)

    def product_traffic(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        sql = f"""
            select
              t.product_id,
              any_value(t.product_name) as product_name,
              sum(t.item_views) as item_views,
              sum(t.orders) as orders,
              sum(t.units) as units,
              count(distinct if(t.item_views is not null, t.date, null)) as days_with_views
            from {self.products_table} as t
            where t.brand = @brand and t.date between @start and @end
            group by t.product_id
        """  # noqa: S608  # nosec B608
        return self._brand_window(sql, brand, start, end)

    def keyword_ranks(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        sql = f"""
            select date, keyword, country, device, target_domain, depth, rank_group, url, top_domains,
              _fetched_at as fetched_at
            from {self.ranks_table}
            where brand = @brand and date between @start and @end
        """  # noqa: S608  # nosec B608
        return self._brand_window(sql, brand, start, end)

    def search_breakdown(
        self, brand: str, dimension: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        if dimension not in BREAKDOWN_DIMENSIONS:
            raise ValueError(f"unknown dimension {dimension!r}")
        key = ("sc", brand, dimension, start, end, prev_start)
        hit = self._sc_cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1]
        rowwise = dimension in ("query", "page")
        table = self.queries_table if rowwise else self.sites_table
        extra = {
            "query": ", array_agg(if(date >= @start, page, null) ignore nulls order by clicks desc limit 1)"
            "[safe_offset(0)] as top_page",
            "page": ", count(distinct if(date >= @start, query, null)) as queries",
        }.get(dimension, "")
        cur, prev = "date >= @start", "date < @start"
        # Column and table names come from the fixed lists above; every value is a query parameter.
        sql = f"""
            with agg as (
              select
                {dimension} as key,
                sum(if({cur}, clicks, 0)) as clicks,
                sum(if({cur}, impressions, 0)) as impressions,
                safe_divide(sum(if({cur}, position * impressions, 0)), sum(if({cur}, impressions, 0)))
                  as position,
                sum(if({prev}, clicks, 0)) as prev_clicks,
                sum(if({prev}, impressions, 0)) as prev_impressions,
                safe_divide(sum(if({prev}, position * impressions, 0)), sum(if({prev}, impressions, 0)))
                  as prev_position
                {extra}
              from {table}
              where brand = @brand and date between @prev_start and @end and {dimension} is not null
              group by key
            )
            select * from agg
            where impressions > 0
            qualify not @rowwise
              or row_number() over (order by clicks desc, impressions desc) <= @limit
              or (position between 4 and 20
                  and row_number() over (partition by position between 4 and 20 order by impressions desc)
                    <= @limit)
        """  # noqa: S608  # nosec B608
        bq = self._bq
        job = self.client.query(
            sql,
            job_config=bq.QueryJobConfig(
                query_parameters=[
                    bq.ScalarQueryParameter("brand", "STRING", brand),
                    bq.ScalarQueryParameter("start", "DATE", start),
                    bq.ScalarQueryParameter("end", "DATE", end),
                    bq.ScalarQueryParameter("prev_start", "DATE", prev_start),
                    bq.ScalarQueryParameter("rowwise", "BOOL", rowwise),
                    bq.ScalarQueryParameter("limit", "INT64", BREAKDOWN_LIMIT),
                ],
                maximum_bytes_billed=2_000_000_000,
            ),
        )
        rows = [dict(r.items()) for r in job.result()]
        self._sc_cache[key] = (time.monotonic(), rows)
        return rows

    def merchant_center(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        if kind not in MERCHANT_VIEWS:
            raise ValueError(f"unknown view {kind!r}")
        return self._view("mc", MC_SQL[kind], self.mc_tables, brand, kind, start, end, prev_start)

    def google_ads(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        if kind not in ADS_VIEWS:
            raise ValueError(f"unknown view {kind!r}")
        return self._view("ads", ADS_SQL[kind], self.ads_tables, brand, kind, start, end, prev_start)

    def website(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        if kind not in GA4_VIEWS:
            raise ValueError(f"unknown view {kind!r}")
        return self._view("ga4", GA4_SQL[kind], self.ga4_tables, brand, kind, start, end, prev_start)

    def reconciliation(
        self, brand: str, kind: str, start: date, end: date, prev_start: date
    ) -> list[dict[str, Any]]:
        if kind not in RECON_VIEWS:
            raise ValueError(f"unknown view {kind!r}")
        return self._view("recon", RECON_SQL[kind], self.recon_tables, brand, kind, start, end, prev_start)

    def catalog(self, brand: str) -> list[dict[str, Any]]:
        key = ("catalog", brand)
        hit = self._sc_cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1]
        bq = self._bq
        job = self.client.query(
            CATALOG_SQL.replace("$catalog", self.catalog_table),
            job_config=bq.QueryJobConfig(
                query_parameters=[bq.ScalarQueryParameter("brand", "STRING", brand)],
                maximum_bytes_billed=2_000_000_000,
            ),
        )
        rows = [dict(r.items()) for r in job.result()]
        self._sc_cache[key] = (time.monotonic(), rows)
        return rows

    def _view(
        self,
        ns: str,
        sql: str,
        tables: dict[str, str],
        brand: str,
        kind: str,
        start: date,
        end: date,
        prev_start: date,
    ) -> list[dict[str, Any]]:
        key = (ns, brand, kind, start, end, prev_start)
        hit = self._sc_cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1]
        # Table names come from the fixed dicts in __init__; every value is a query parameter.
        for name, table in tables.items():
            sql = sql.replace(f"${name}", table)
        bq = self._bq
        job = self.client.query(
            sql,
            job_config=bq.QueryJobConfig(
                query_parameters=[
                    bq.ScalarQueryParameter("brand", "STRING", brand),
                    bq.ScalarQueryParameter("start", "DATE", start),
                    bq.ScalarQueryParameter("end", "DATE", end),
                    bq.ScalarQueryParameter("prev_start", "DATE", prev_start),
                ],
                maximum_bytes_billed=2_000_000_000,
            ),
        )
        rows = [dict(r.items()) for r in job.result()]
        self._sc_cache[key] = (time.monotonic(), rows)
        return rows

    def _brand_window(self, sql: str, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        bq = self._bq
        job = self.client.query(
            sql,
            job_config=bq.QueryJobConfig(
                query_parameters=[
                    bq.ScalarQueryParameter("brand", "STRING", brand),
                    bq.ScalarQueryParameter("start", "DATE", start),
                    bq.ScalarQueryParameter("end", "DATE", end),
                ],
                maximum_bytes_billed=2_000_000_000,
            ),
        )
        return [dict(r.items()) for r in job.result()]


_reader: MartReader | None = None


def get_mart_reader() -> MartReader:
    global _reader
    if _reader is None:
        s = get_settings()
        _reader = (
            BigQueryMartReader(s.gcp_project, s.bigquery_location)
            if s.sink == "bigquery" and s.gcp_project
            else EmptyMartReader()
        )
    return _reader
