from datetime import date
from typing import Any

import httpx
import pytest

from mos.fx import ecb
from mos.sinks import MemorySink

# Shape of the ECB SDMX csvdata response with detail=dataonly.
CSV = """KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE
EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-12-09,1.0412
EXR.D.INR.EUR.SP00.A,D,INR,EUR,SP00,A,2026-12-09,88.215
EXR.D.GBP.EUR.SP00.A,D,GBP,EUR,SP00,A,2026-12-09,
EXR.D.ZAR.EUR.SP00.A,D,ZAR,EUR,SP00,A,2026-12-09,NaN
EXR.D.XXX.EUR.SP00.A,D,xx1,EUR,SP00,A,2026-12-09,1.5
EXR.D.CHF.EUR.SP00.A,D,CHF,EUR,SP00,A,not-a-date,0.93
EXR.D.SEK.EUR.SP00.A,D,SEK,EUR,SP00,A,2026-12-09,-1
"""


def test_parse_keeps_only_valid_rates() -> None:
    rows = ecb.parse_csv(CSV)
    assert [(r["currency"], r["per_eur"]) for r in rows] == [("USD", "1.0412"), ("INR", "88.215")]
    assert rows[0]["id"] == "2026-12-09:USD"
    assert rows[0]["date"] == "2026-12-09"
    assert rows[0]["source"] == "ecb_reference_rate"


def test_parse_rejects_an_unexpected_response() -> None:
    with pytest.raises(ecb.FxError):
        ecb.parse_csv("<html>maintenance</html>")


def _client(seen: list[httpx.Request], status: int = 200, body: str = CSV) -> httpx.AsyncClient:
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(status, text=body)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_first_run_loads_full_history() -> None:
    seen: list[httpx.Request] = []
    sink = MemorySink()

    async def none() -> date | None:
        return None

    async with _client(seen) as client:
        out = await ecb.refresh(
            sink=sink, client=client, last_loaded=none, today=date(2026, 12, 11), run_id="r"
        )
    assert seen[0].url.params["startPeriod"] == "2020-01-01"
    assert seen[0].url.params["endPeriod"] == "2026-12-11"
    assert out == {"start": "2020-01-01", "rows": 2}
    assert len(sink.tables["raw_fx.ecb_rates"]) == 2


async def test_later_runs_reread_one_week() -> None:
    seen: list[httpx.Request] = []

    async def latest() -> date | None:
        return date(2026, 12, 9)

    async with _client(seen) as client:
        await ecb.refresh(
            sink=MemorySink(), client=client, last_loaded=latest, today=date(2026, 12, 11), run_id="r"
        )
    assert seen[0].url.params["startPeriod"] == "2026-12-02"


async def test_no_observations_writes_nothing() -> None:
    sink = MemorySink()

    async def latest() -> date | None:
        return date(2026, 12, 9)

    async with _client([], status=404, body="No results found") as client:
        out: dict[str, Any] = await ecb.refresh(
            sink=sink, client=client, last_loaded=latest, today=date(2026, 12, 11), run_id="r"
        )
    assert out["rows"] == 0
    assert "raw_fx.ecb_rates" not in sink.tables


async def test_server_error_raises_for_retry() -> None:
    async def latest() -> date | None:
        return None

    async with _client([], status=503, body="down") as client:
        with pytest.raises(httpx.HTTPStatusError):
            await ecb.refresh(
                sink=MemorySink(), client=client, last_loaded=latest, today=date(2026, 12, 11), run_id="r"
            )
