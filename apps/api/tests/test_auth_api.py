"""End-to-end API tests against real Postgres: login, sessions, CSRF, brand isolation, admin, kill switch."""

from collections.abc import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient

from mos.api.main import app

DB = "postgresql://mos:mos@localhost:5432/mos"


@pytest.fixture(autouse=True)
def clean_db() -> Iterator[None]:
    try:
        conn = psycopg.connect(DB, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    conn.execute("truncate users cascade")
    conn.execute("update system_flags set value = true where key = 'kill_switch'")
    yield
    conn.execute("update system_flags set value = true where key = 'kill_switch'")
    conn.close()


def brand_ids() -> dict[str, str]:
    with psycopg.connect(DB) as c:
        return {slug: str(i) for slug, i in c.execute("select slug, id from brands")}


def login(email: str) -> TestClient:
    c = TestClient(app)
    r = c.post("/api/v1/auth/dev-login", json={"email": email})
    assert r.status_code == 200, r.text
    return c


def csrf(c: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": c.cookies["mos_csrf"]}


def owner() -> TestClient:
    return login("owner@matrix.in")


def test_unauthenticated_requests_rejected() -> None:
    c = TestClient(app)
    for path in ["/api/v1/me", "/api/v1/brands", "/api/v1/admin/users", "/api/v1/system/kill-switch"]:
        assert c.get(path).status_code == 401


def test_uninvited_user_cannot_sign_in() -> None:
    r = TestClient(app).post("/api/v1/auth/dev-login", json={"email": "stranger@matrix.in"})
    assert r.status_code == 403


def test_bootstrap_owner_sees_both_brands_and_only_once() -> None:
    me = owner().get("/api/v1/me").json()
    assert {b["slug"] for b in me["brands"]} == {"matrix", "etravelsim"}
    assert all(b["roles"] == ["owner"] for b in me["brands"])
    # Session cookie is HttpOnly; CSRF cookie is not.
    c = TestClient(app)
    r = c.post("/api/v1/auth/dev-login", json={"email": "owner@matrix.in"})
    cookies = r.headers.get_list("set-cookie")
    assert any(h.startswith("mos_session=") and "HttpOnly" in h for h in cookies)
    assert any(h.startswith("mos_csrf=") and "HttpOnly" not in h for h in cookies)


def test_csrf_required_for_writes() -> None:
    c = owner()
    assert c.post("/api/v1/system/kill-switch", json={"enabled": False}).status_code == 403
    r = c.post("/api/v1/system/kill-switch", json={"enabled": False}, headers={"X-CSRF-Token": "wrong"})
    assert r.status_code == 403
    r = c.post("/api/v1/system/kill-switch", json={"enabled": False}, headers=csrf(c))
    assert r.status_code == 200 and r.json() == {"kill_switch": False}


def invite_with_role(o: TestClient, email: str, brand: str, roles: list[str]) -> str:
    uid: str = o.post("/api/v1/admin/users", json={"email": email}, headers=csrf(o)).json()["id"]
    r = o.put(
        f"/api/v1/admin/users/{uid}/brands/{brand_ids()[brand]}/roles", json={"roles": roles}, headers=csrf(o)
    )
    assert r.status_code == 200, r.text
    return uid


def test_brand_isolation() -> None:
    o = owner()
    invite_with_role(o, "viewer@etravelsim.com", "etravelsim", ["viewer"])
    v = login("viewer@etravelsim.com")
    assert [b["slug"] for b in v.get("/api/v1/brands").json()] == ["etravelsim"]
    # Viewer cannot administer, cannot touch the kill switch.
    assert v.get("/api/v1/admin/users").status_code == 403
    assert v.post("/api/v1/system/kill-switch", json={"enabled": False}, headers=csrf(v)).status_code == 403


def test_admin_cannot_escalate_or_cross_brands() -> None:
    o = owner()
    ids = brand_ids()
    admin_id = invite_with_role(o, "admin@matrix.in", "matrix", ["admin"])
    target = invite_with_role(o, "spec@matrix.in", "matrix", ["specialist"])
    a = login("admin@matrix.in")
    url = f"/api/v1/admin/users/{target}/brands/{ids['matrix']}/roles"
    assert a.put(url, json={"roles": ["marketing_manager"]}, headers=csrf(a)).status_code == 200
    assert a.put(url, json={"roles": ["owner"]}, headers=csrf(a)).status_code == 403  # owner only
    assert (
        a.put(url, json={"roles": ["executive"]}, headers=csrf(a)).status_code == 403
    )  # lacks high_risk perm
    other = f"/api/v1/admin/users/{target}/brands/{ids['etravelsim']}/roles"
    assert a.put(other, json={"roles": ["viewer"]}, headers=csrf(a)).status_code == 404  # brand not visible
    own = f"/api/v1/admin/users/{admin_id}/brands/{ids['matrix']}/roles"
    assert a.put(own, json={"roles": ["owner"]}, headers=csrf(a)).status_code == 403  # self-change blocked
    assert a.put(url, json={"roles": ["wizard"]}, headers=csrf(a)).status_code == 422


def test_changes_are_audited() -> None:
    o = owner()
    o.post("/api/v1/system/kill-switch", json={"enabled": False}, headers=csrf(o))
    with psycopg.connect(DB) as c:
        actions = {
            a for (a,) in c.execute("select action from audit_log where at > now() - interval '1 minute'")
        }
    assert {"auth.login", "user.bootstrap_owner", "system.kill_switch.set"} <= actions


def test_logout_ends_session() -> None:
    c = owner()
    assert c.get("/api/v1/me").status_code == 200
    c.post("/api/v1/auth/logout")
    assert c.get("/api/v1/me").status_code == 401
