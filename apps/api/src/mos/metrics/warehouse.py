"""Reads `mos_marts.brand_daily`. Dashboards never query raw tables or compute in the browser."""

from __future__ import annotations

import re
import time
from datetime import date
from typing import Any, Protocol

from mos.config import get_settings

_PROJECT = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
CACHE_SECONDS = 300  # marts rebuild hourly; 5 minutes keeps dashboards cheap without going stale


class MartReader(Protocol):
    def brand_daily(self, brands: list[str], start: date, end: date) -> list[dict[str, Any]]: ...


class EmptyMartReader:
    """No warehouse configured (dev/test): every KPI is unavailable, never invented."""

    def brand_daily(self, brands: list[str], start: date, end: date) -> list[dict[str, Any]]:
        return []


class StaticMartReader:
    """Tests: serves the rows it was given, filtered like the real query."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def brand_daily(self, brands: list[str], start: date, end: date) -> list[dict[str, Any]]:
        return [r for r in self.rows if r["brand"] in brands and start <= r["date"] <= end]


class BigQueryMartReader:  # pragma: no cover - exercised in staging against a real project
    def __init__(self, project: str, location: str) -> None:
        if not _PROJECT.match(project):
            raise ValueError("invalid GCP project id")
        from google.cloud import bigquery

        self._bq = bigquery
        self.client = bigquery.Client(project=project, location=location)
        self.table = f"`{project}.mos_marts.brand_daily`"
        self._cache: dict[tuple[tuple[str, ...], date, date], tuple[float, list[dict[str, Any]]]] = {}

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
