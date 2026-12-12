"""Reads `mos_marts.brand_daily`. Dashboards never query raw tables or compute in the browser."""

from __future__ import annotations

import re
import time
from datetime import date
from typing import Any, Protocol

from mos.config import get_settings

_PROJECT = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
BREAKDOWN_DIMENSIONS = ("query", "page", "country", "device")
BREAKDOWN_LIMIT = 200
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
    ) -> None:
        self.rows = rows
        self.queries = queries or {}
        self.terms = terms or {}
        self.products = products or {}
        self.ranks = ranks or {}
        self.breakdowns = breakdowns or {}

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
        self.terms_table = f"`{project}.mos_stg.stg_google_ads__search_term_daily`"
        self.products_table = f"`{project}.mos_marts.product_daily`"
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
              query,
              sum(clicks) as clicks,
              sum(impressions) as impressions,
              safe_divide(sum(position * impressions), sum(impressions)) as position,
              array_agg(page order by clicks desc, impressions desc limit 1)[offset(0)] as top_page
            from {self.queries_table}
            where brand = @brand and date between @start and @end and query is not null
            group by query
            having sum(impressions) >= 100
        """  # noqa: S608  # nosec B608
        return self._brand_window(sql, brand, start, end)

    def search_terms(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        sql = f"""
            select
              search_term,
              campaign_name,
              any_value(currency) as currency,
              logical_or(search_term_status in ('EXCLUDED', 'ADDED_EXCLUDED')) as excluded,
              sum(clicks) as clicks,
              sum(impressions) as impressions,
              sum(cost) as cost,
              sum(conversions) as conversions,
              max(_fetched_at) as fetched_at
            from {self.terms_table}
            where brand = @brand and date between @start and @end
            group by search_term, campaign_name
            having sum(cost) > 0
            order by cost desc
            limit 2000
        """  # noqa: S608  # nosec B608
        return self._brand_window(sql, brand, start, end)

    def product_traffic(self, brand: str, start: date, end: date) -> list[dict[str, Any]]:
        sql = f"""
            select
              product_id,
              any_value(product_name) as product_name,
              sum(item_views) as item_views,
              sum(orders) as orders,
              sum(units) as units,
              count(distinct if(item_views is not null, date, null)) as days_with_views
            from {self.products_table}
            where brand = @brand and date between @start and @end
            group by product_id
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
