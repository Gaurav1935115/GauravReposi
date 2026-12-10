"""Runs against the real Postgres from docker-compose / CI service (migrated to head)."""

import os

import psycopg
import pytest

URL = os.environ.get("MOS_TEST_DB", "postgresql://mos:mos@localhost:5432/mos")


@pytest.fixture
def conn() -> psycopg.Connection:  # type: ignore[type-arg]
    try:
        c = psycopg.connect(URL, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("Postgres not available")
    yield c
    c.close()


def test_brands_seeded(conn: psycopg.Connection) -> None:  # type: ignore[type-arg]
    slugs = {r[0] for r in conn.execute("select slug from brands")}
    assert {"matrix", "etravelsim"} <= slugs


def test_kill_switch_defaults_on(conn: psycopg.Connection) -> None:  # type: ignore[type-arg]
    assert conn.execute("select value from system_flags where key='kill_switch'").fetchone() == (True,)


def test_audit_log_append_only(conn: psycopg.Connection) -> None:  # type: ignore[type-arg]
    row = conn.execute(
        "insert into audit_log (actor_type, actor_id, action, object_type, object_id) "
        "values ('system','test','test.event','test','1') returning id"
    ).fetchone()
    assert row is not None
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("update audit_log set action='tampered' where id=%s", (row[0],))
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("delete from audit_log where id=%s", (row[0],))
