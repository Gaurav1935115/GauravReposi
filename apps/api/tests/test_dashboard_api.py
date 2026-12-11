"""Dashboard API against real Postgres (sessions, RBAC) with an in-memory mart."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from mos.api.main import app
from mos.api.routes import dashboard as dashboard_routes
from mos.metrics.warehouse import EmptyMartReader, StaticMartReader, get_mart_reader

DB = "postgresql://mos:mos@localhost:5432/mos"


@pytest.fixture(autouse=True)
def clean_db() -> Iterator[None]:
    try:
        conn = psycopg.connect(DB, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    conn.execute("truncate users cascade")
    yield
    app.dependency_overrides.clear()
    conn.close()


def login(email: str) -> TestClient:
    c = TestClient(app)
    assert c.post("/api/v1/auth/dev-login", json={"email": email}).status_code == 200
    return c


def brand_ids() -> dict[str, str]:
    with psycopg.connect(DB) as c:
        return {slug: str(i) for slug, i in c.execute("select slug, id from brands")}


def test_summary_per_brand(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dashboard_routes, "_today", lambda tz: date(2026, 12, 11))
    fresh = datetime.now(UTC) - timedelta(hours=1)
    rows: list[dict[str, Any]] = [
        {
            "brand": "matrix",
            "date": date(2026, 12, 10),
            "orders": 400,
            "net_revenue": Decimal("800000"),
            "first_orders": 200,
            "ad_cost": None,
            "sessions": 3000,
            "revenue_complete": True,
            "shopify_fetched_at": fresh,
            "ads_fetched_at": None,
            "ga4_fetched_at": fresh,
        },
        {
            "brand": "etravelsim",
            "date": date(2026, 12, 10),
            "orders": 700,
            "net_revenue": Decimal("12000"),
            "first_orders": 300,
            "ad_cost": Decimal("3800"),
            "sessions": 9000,
            "revenue_complete": False,
            "shopify_fetched_at": fresh,
            "ads_fetched_at": fresh,
            "ga4_fetched_at": fresh,
        },
    ]
    app.dependency_overrides[get_mart_reader] = lambda: StaticMartReader(rows)
    o = login("owner@matrix.in")
    r = o.get("/api/v1/dashboard/summary?period=last_7")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["start"], body["end"]) == ("2026-12-04", "2026-12-10")
    by = {b["brand"]: b for b in body["brands"]}
    assert by["matrix"]["currency"] == "INR" and by["etravelsim"]["currency"] == "USD"
    mk = {k["key"]: k for k in by["matrix"]["kpis"]}
    assert Decimal(mk["net_revenue"]["value"]) == Decimal("800000")
    assert mk["ad_cost"]["value"] is None and mk["ad_cost"]["data_status"] == "unavailable"
    assert mk["orders"]["days_covered"] == 1 and mk["orders"]["days_in_period"] == 7
    ek = {k["key"]: k for k in by["etravelsim"]["kpis"]}
    assert Decimal(ek["roas"]["value"]).quantize(Decimal("0.01")) == Decimal("3.16")
    assert by["etravelsim"]["revenue_incomplete_days"] == 1
    assert len(by["etravelsim"]["days"]) == 7

    one = o.get(f"/api/v1/dashboard/summary?period=mtd&brand_id={brand_ids()['matrix']}").json()
    assert [b["brand"] for b in one["brands"]] == ["matrix"]
    assert o.get("/api/v1/dashboard/summary?period=forever").status_code == 422


def test_no_warehouse_means_unavailable_and_brand_scope_is_enforced() -> None:
    app.dependency_overrides[get_mart_reader] = EmptyMartReader
    o = login("owner@matrix.in")
    body = o.get("/api/v1/dashboard/summary").json()
    assert all(
        k["value"] is None and k["data_status"] == "unavailable" for b in body["brands"] for k in b["kpis"]
    )

    ids = brand_ids()
    csrf = {"X-CSRF-Token": o.cookies["mos_csrf"]}
    uid = o.post("/api/v1/admin/users", json={"email": "viewer@matrix.in"}, headers=csrf).json()["id"]
    o.put(f"/api/v1/admin/users/{uid}/brands/{ids['matrix']}/roles", json={"roles": ["viewer"]}, headers=csrf)
    v = login("viewer@matrix.in")
    assert [b["brand"] for b in v.get("/api/v1/dashboard/summary").json()["brands"]] == ["matrix"]
    # A brand the user can't see answers 404 (no existence leak), like the integrations API.
    assert v.get(f"/api/v1/dashboard/summary?brand_id={ids['etravelsim']}").status_code == 404
    assert TestClient(app).get("/api/v1/dashboard/summary").status_code == 401
