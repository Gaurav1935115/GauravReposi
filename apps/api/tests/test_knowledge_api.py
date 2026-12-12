"""Knowledge Base API: entry workflow, versions, permissions and brand isolation (real Postgres)."""

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

import psycopg
import pytest
from fastapi.testclient import TestClient

from mos.api.main import app
from mos.metrics.warehouse import StaticMartReader, get_mart_reader

DB = "postgresql://mos:mos@localhost:5432/mos"


@pytest.fixture(autouse=True)
def clean_db() -> Iterator[None]:
    try:
        conn = psycopg.connect(DB, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    conn.execute("truncate users cascade")
    conn.execute("truncate kb_entries cascade")
    yield
    conn.close()


def brand_ids() -> dict[str, str]:
    with psycopg.connect(DB) as c:
        return {slug: str(i) for slug, i in c.execute("select slug, id from brands")}


def login(email: str) -> TestClient:
    c = TestClient(app)
    assert c.post("/api/v1/auth/dev-login", json={"email": email}).status_code == 200
    return c


def csrf(c: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": c.cookies["mos_csrf"]}


def grant(owner: TestClient, email: str, brand: str, roles: list[str]) -> None:
    uid = owner.post("/api/v1/admin/users", json={"email": email}, headers=csrf(owner)).json()["id"]
    r = owner.put(
        f"/api/v1/admin/users/{uid}/brands/{brand}/roles", json={"roles": roles}, headers=csrf(owner)
    )
    assert r.status_code == 200


def test_entry_workflow_versions_and_audit() -> None:
    ids = brand_ids()
    o = login("owner@matrix.in")
    r = o.post(
        "/api/v1/knowledge/entries",
        headers=csrf(o),
        json={
            "brand_id": ids["etravelsim"],
            "type": "claim",
            "title": "Instant delivery",
            "body": "eSIM QR code is emailed within minutes of purchase.",
            "source_url": "https://etravelsim.com/pages/faq",
        },
    )
    assert r.status_code == 201, r.text
    e = r.json()
    assert (e["status"], e["version"], e["can_approve"]) == ("draft", 1, True)

    r = o.post(f"/api/v1/knowledge/entries/{e['id']}/decision", headers=csrf(o), json={"decision": "approve"})
    assert r.json()["status"] == "approved" and r.json()["approved_by_email"] == "owner@matrix.in"
    assert (
        o.post(
            f"/api/v1/knowledge/entries/{e['id']}/decision", headers=csrf(o), json={"decision": "approve"}
        ).status_code
        == 409
    )

    # Editing an approved entry sends it back to draft with a new version.
    r = o.put(
        f"/api/v1/knowledge/entries/{e['id']}",
        headers=csrf(o),
        json={"title": "Instant delivery", "body": "QR code emailed within 5 minutes."},
    )
    assert (r.json()["status"], r.json()["version"], r.json()["approved_by_email"]) == ("draft", 2, None)

    versions = o.get(f"/api/v1/knowledge/entries/{e['id']}/versions").json()
    assert [(v["version"], v["status"]) for v in versions] == [(2, "draft"), (1, "approved"), (1, "draft")]

    assert o.get("/api/v1/knowledge/entries", params={"q": "5 minutes"}).json()[0]["id"] == e["id"]
    assert o.get("/api/v1/knowledge/entries", params={"status": "approved"}).json() == []

    o.post(f"/api/v1/knowledge/entries/{e['id']}/decision", headers=csrf(o), json={"decision": "archive"})
    assert o.get("/api/v1/knowledge/entries").json() == []  # archived entries are hidden by default
    assert len(o.get("/api/v1/knowledge/entries", params={"status": "all"}).json()) == 1
    assert (
        o.put(
            f"/api/v1/knowledge/entries/{e['id']}", headers=csrf(o), json={"title": "x", "body": "y"}
        ).status_code
        == 409
    )

    with psycopg.connect(DB) as c:
        actions = [
            a
            for (a,) in c.execute("select action from audit_log where object_id = %s order by id", (e["id"],))
        ]
    assert actions == ["kb_entry.create", "kb_entry.approve", "kb_entry.update", "kb_entry.archive"]


def test_permissions_and_brand_isolation() -> None:
    ids = brand_ids()
    o = login("owner@matrix.in")
    made = o.post(
        "/api/v1/knowledge/entries",
        headers=csrf(o),
        json={
            "brand_id": ids["etravelsim"],
            "type": "policy",
            "title": "Refunds",
            "body": "Unused eSIMs: 30 days.",
        },
    )
    eid = made.json()["id"]
    grant(o, "editor@matrix.in", ids["etravelsim"], ["editor"])
    grant(o, "matrixonly@matrix.in", ids["matrix"], ["marketing_manager"])

    ed = login("editor@matrix.in")
    assert (
        ed.post(
            f"/api/v1/knowledge/entries/{eid}/decision", headers=csrf(ed), json={"decision": "approve"}
        ).status_code
        == 403
    )  # editors can't approve
    assert (
        ed.put(
            f"/api/v1/knowledge/entries/{eid}",
            headers=csrf(ed),
            json={"title": "Refunds", "body": "Unused eSIMs: 14 days."},
        ).status_code
        == 200
    )

    other = login("matrixonly@matrix.in")
    assert other.get("/api/v1/knowledge/entries").json() == []
    assert other.get(f"/api/v1/knowledge/entries/{eid}/versions").status_code == 404
    assert (
        other.post(
            "/api/v1/knowledge/entries",
            headers=csrf(other),
            json={"brand_id": ids["etravelsim"], "type": "policy", "title": "x", "body": "y"},
        ).status_code
        == 404
    )


def test_product_facts_from_catalog() -> None:
    rows = [
        {
            "brand": "etravelsim",
            "product_id": "p1",
            "product_title": "Japan eSIM",
            "handle": "japan-esim",
            "product_status": "ACTIVE",
            "variant_id": "v1",
            "variant_title": "5 GB - 30 Days",
            "sku": "T2",
            "price": Decimal("7.99"),
            "updated_at": datetime(2026, 12, 12, tzinfo=UTC),
            "fetched_at": datetime.now(UTC),
        }
    ]
    app.dependency_overrides[get_mart_reader] = lambda: StaticMartReader([], catalog={"etravelsim": rows})
    try:
        o = login("owner@matrix.in")
        body = o.get("/api/v1/knowledge/products").json()
    finally:
        app.dependency_overrides.pop(get_mart_reader, None)
    by = {b["brand"]: b for b in body["brands"]}
    assert by["matrix"]["facts"] == [] and by["matrix"]["data_status"] == "unavailable"
    [f] = by["etravelsim"]["facts"]
    assert (f["destination"], f["data"], f["validity"], f["readable"]) == (
        "Japan",
        "5 GB",
        "30 days",
        "complete",
    )
    assert by["etravelsim"]["data_status"] == "live"
