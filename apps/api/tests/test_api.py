from fastapi.testclient import TestClient

from mos.api.main import app


def test_healthz_and_security_headers() -> None:
    r = TestClient(app).get("/healthz")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert r.headers["X-Frame-Options"] == "DENY" and "X-Request-ID" in r.headers
