"""European Central Bank euro foreign exchange reference rates.

The ECB publishes one rate per currency per TARGET business day (units of currency per 1 EUR), around
16:00 CET. Rows land in `raw_fx.ecb_rates` through the normal sink; dbt carries rates forward over
weekends and holidays and converts order money. The response is external data: it is parsed as CSV,
and every value is validated before it is stored.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from mos.sinks import Sink

ECB_URL = "https://data-api.ecb.europa.eu/service/data/EXR/D..EUR.SP00.A"
SOURCE = "ecb_reference_rate"
# First load reaches back to ETravelSim's first order (Dec 2020).
HISTORY_START = date(2020, 1, 1)
# Re-read a week on each run: the ECB occasionally revises a published rate.
OVERLAP = timedelta(days=7)
_CURRENCY = re.compile(r"^[A-Z]{3}$")


class FxError(Exception):
    pass


def parse_csv(text: str) -> list[dict[str, Any]]:
    """Parse the ECB SDMX `csvdata` response into raw rows; invalid lines are dropped, not guessed."""
    reader = csv.DictReader(io.StringIO(text))
    needed = {"CURRENCY", "CURRENCY_DENOM", "TIME_PERIOD", "OBS_VALUE"}
    if not reader.fieldnames or not needed.issubset(reader.fieldnames):
        raise FxError(f"unexpected ECB response columns: {reader.fieldnames}")
    rows: list[dict[str, Any]] = []
    for line in reader:
        cur, denom, period, value = (
            line.get(k, "").strip() for k in ("CURRENCY", "CURRENCY_DENOM", "TIME_PERIOD", "OBS_VALUE")
        )
        if denom != "EUR" or not _CURRENCY.match(cur):
            continue
        try:
            day = date.fromisoformat(period)
            rate = Decimal(value)
        except (ValueError, InvalidOperation):
            continue
        if not rate.is_finite() or rate <= 0:
            continue
        rows.append(
            {
                "id": f"{day.isoformat()}:{cur}",
                "updated_at": datetime(day.year, day.month, day.day, tzinfo=UTC).isoformat(),
                "date": day.isoformat(),
                "currency": cur,
                "per_eur": str(rate),
                "source": SOURCE,
            }
        )
    return rows


async def fetch(client: httpx.AsyncClient, start: date, end: date) -> str:
    resp = await client.get(
        ECB_URL,
        params={
            "format": "csvdata",
            "detail": "dataonly",
            "startPeriod": start.isoformat(),
            "endPeriod": end.isoformat(),
        },
        headers={"Accept": "text/csv"},
        timeout=60,
    )
    if resp.status_code == 404:  # SDMX answers 404 when the window holds no observations
        return ""
    resp.raise_for_status()
    return resp.text


async def refresh(
    *,
    sink: Sink,
    client: httpx.AsyncClient,
    last_loaded: Callable[[], Awaitable[date | None]],
    today: date,
    run_id: str,
) -> dict[str, Any]:
    """Load rates from the last loaded day (minus OVERLAP), or from HISTORY_START on the first run."""
    latest = await last_loaded()
    start = max(HISTORY_START, latest - OVERLAP) if latest else HISTORY_START
    text = await fetch(client, start, today)
    rows = parse_csv(text) if text else []
    written = (
        sink.write(brand_slug="global", source="fx", stream="ecb_rates", rows=rows, sync_run_id=run_id)
        if rows
        else 0
    )
    return {"start": start.isoformat(), "rows": written}
