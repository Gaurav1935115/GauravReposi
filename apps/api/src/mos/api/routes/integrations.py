"""Integration hub API: connection status, sync history, usage, data quality, manual refresh and backfill."""

import re
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.auth.deps import require_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.connectors.dataforseo.connector import DEFAULT_BUDGET_USD, normalise_keywords
from mos.db import get_session
from mos.models import ApiUsage, Brand, DataQualityCheck, IntegrationConnection, SyncError, SyncRun
from mos.sync.factory import UnsupportedIntegration, build_connector

router = APIRouter(prefix="/api/v1/integrations", tags=["integrations"])

# What the hub knows about. `available` = a working connector exists in this build.
CATALOG: list[dict[str, Any]] = [
    {"key": "shopify", "name": "Shopify Admin API", "phase": 1, "available": True},
    {"key": "google_ads", "name": "Google Ads API", "phase": 1, "available": False},
    {"key": "ga4", "name": "Google Analytics 4 (BigQuery export)", "phase": 1, "available": False},
    {"key": "search_console", "name": "Google Search Console", "phase": 1, "available": True},
    {"key": "dataforseo", "name": "DataForSEO (keyword rankings)", "phase": 1, "available": True},
    {"key": "merchant_center", "name": "Google Merchant API", "phase": 2, "available": False},
    {"key": "bing_webmaster", "name": "Bing Webmaster Tools", "phase": 2, "available": False},
    {"key": "meta_ads", "name": "Meta Marketing API", "phase": 3, "available": False},
    {"key": "microsoft_ads", "name": "Microsoft Advertising", "phase": 3, "available": False},
    {"key": "internal_mysql", "name": "Internal MySQL (read replica)", "phase": 2, "available": False},
]
AVAILABLE = {c["key"] for c in CATALOG if c["available"]}
# Integrations that read with the runtime service account: no secret is stored for them.
SERVICE_ACCOUNT_AUTH = {"search_console"}
SERVICE_ACCOUNT_REF = "none:service-account"
# Search Console data changes daily; syncing more often only re-reads the same days.
MIN_FREQUENCY_MINUTES = {"search_console": 720, "dataforseo": 1440}
TEST_FAILED = {
    "shopify": "Connection test failed: check the token and app scopes",
    "search_console": (
        "Connection test failed: add the runtime service account to the property in Search Console"
    ),
    "dataforseo": (
        "Connection test failed: DataForSEO rejected the login or password. Use the API login and "
        "API password from app.dataforseo.com → API Access (not the account sign-in password)"
    ),
}
DOMAIN = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")


def enqueue(task_name: str, *args: Any) -> None:
    """Indirection so tests can capture enqueues without a broker."""
    from mos.worker.celery_app import app

    app.send_task(task_name, args=list(args))


class ConnectionIn(BaseModel):
    brand_id: uuid.UUID
    integration_key: str
    external_account_id: str = Field(min_length=3, max_length=255)
    display_name: str = ""
    # The secret behind secret_ref is the app's client secret when client_id is given (Shopify Dev
    # Dashboard apps), otherwise a long-lived Admin API access token.
    # Not used for integrations that authenticate with the runtime service account (Search Console).
    secret_ref: str | None = None
    client_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{8,128}$")
    webhook_secret_ref: str | None = None
    sync_frequency_minutes: int = Field(default=15, ge=5, le=1440)
    # DataForSEO: the password sits behind secret_ref and the API login behind login_ref.
    login_ref: str | None = None
    keywords: list[dict[str, str]] | None = None
    monthly_budget_usd: Decimal | None = Field(default=None, ge=1, le=1000)

    @field_validator("secret_ref", "webhook_secret_ref", "login_ref")
    @classmethod
    def _ref(cls, v: str | None) -> str | None:
        if v is not None and not v.startswith(("gsm:", "env:")):
            raise ValueError("secret_ref must be a gsm: or env: reference, never the secret itself")
        return v


def _connection_config(body: ConnectionIn) -> dict[str, Any]:
    config: dict[str, Any] = {}
    if body.webhook_secret_ref:
        config["webhook_secret_ref"] = body.webhook_secret_ref
    if body.client_id:
        config["client_id"] = body.client_id
        config["auth"] = "client_credentials"
    if body.integration_key == "dataforseo":
        config["login_ref"] = body.login_ref
        config["keywords"] = _keywords(body.keywords)
        config["monthly_budget_usd"] = str(body.monthly_budget_usd or DEFAULT_BUDGET_USD)
    return config


def _keywords(raw: Any) -> list[dict[str, Any]]:
    try:
        return normalise_keywords(raw)
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Keywords: {e}") from e


class KeywordsIn(BaseModel):
    keywords: list[dict[str, str]]
    monthly_budget_usd: Decimal | None = Field(default=None, ge=1, le=1000)


class BackfillIn(BaseModel):
    start_date: date


class RunOut(BaseModel):
    id: str
    kind: str
    status: str
    rows_in: int
    rows_valid: int
    rows_rejected: int
    started_at: datetime
    finished_at: datetime | None
    error: str | None
    sample_errors: list[str] = []
    progress_done: int | None = None
    progress_total: int | None = None


class RunningOut(BaseModel):
    kind: str
    started_at: datetime
    progress_done: int | None
    progress_total: int | None


class ConnectionOut(BaseModel):
    id: str
    brand_id: str
    integration_key: str
    external_account_id: str
    display_name: str
    status: str
    automation_level: int
    scopes_granted: list[str]
    sync_frequency_minutes: int
    last_success_at: datetime | None
    last_error_at: datetime | None
    last_error_message: str | None
    backfill_until: str | None
    backfill_completed_at: datetime | None
    data_status: Literal["live", "cached", "unavailable"]
    usage_30d: dict[str, float]
    quality: list[dict[str, str]]
    keywords: list[dict[str, Any]] | None = None
    monthly_budget_usd: str | None = None
    running: RunningOut | None = None
    google_account: str | None = None  # Search Console connected with a person's Google sign-in


def _locked(c: IntegrationConnection) -> bool:
    return c.sync_lock_until is not None and c.sync_lock_until > datetime.now(UTC)


def _data_status(c: IntegrationConnection) -> Literal["live", "cached", "unavailable"]:
    if not c.last_success_at:
        return "unavailable"
    fresh = datetime.now(UTC) - c.last_success_at <= timedelta(minutes=2 * c.sync_frequency_minutes + 5)
    return "live" if fresh and c.status == "connected" else "cached"


async def _out(db: AsyncSession, c: IntegrationConnection) -> ConnectionOut:
    since = date.today() - timedelta(days=30)
    usage_rows = await db.execute(
        select(ApiUsage.unit, func.sum(ApiUsage.calls), func.sum(ApiUsage.units))
        .where(ApiUsage.connection_id == c.id, ApiUsage.day >= since)
        .group_by(ApiUsage.unit)
    )
    usage: dict[str, float] = {}
    for unit, calls, units in usage_rows:
        usage["calls"] = usage.get("calls", 0) + float(calls or 0)
        usage[unit] = float(units or 0)
    last = await db.scalar(
        select(SyncRun).where(SyncRun.connection_id == c.id).order_by(SyncRun.started_at.desc()).limit(1)
    )
    running = None
    if last and last.status == "running" and _locked(c):
        running = RunningOut(
            kind=last.kind,
            started_at=last.started_at,
            progress_done=last.progress_done,
            progress_total=last.progress_total,
        )
    quality = []
    # Data-quality checks are written when a run finishes, so show the last finished run's.
    finished = await db.scalar(
        select(SyncRun.id)
        .where(SyncRun.connection_id == c.id, SyncRun.status != "running")
        .order_by(SyncRun.started_at.desc())
        .limit(1)
    )
    if finished:
        checks = await db.scalars(select(DataQualityCheck).where(DataQualityCheck.sync_run_id == finished))
        quality = [
            {"check": q.check_key, "status": q.status, "observed": q.observed, "expected": q.expected}
            for q in checks
        ]
    return ConnectionOut(
        id=str(c.id),
        brand_id=str(c.brand_id),
        integration_key=c.integration_key,
        external_account_id=c.external_account_id,
        display_name=c.display_name,
        status=c.status,
        automation_level=c.automation_level,
        scopes_granted=c.scopes_granted or [],
        sync_frequency_minutes=c.sync_frequency_minutes,
        last_success_at=c.last_success_at,
        last_error_at=c.last_error_at,
        last_error_message=c.last_error_message,
        backfill_until=(c.cursor or {}).get("backfill_until"),
        backfill_completed_at=c.backfill_completed_at,
        data_status=_data_status(c),
        usage_30d=usage,
        quality=quality,
        running=running,
        google_account=(c.config or {}).get("google_account")
        if (c.config or {}).get("auth") == "oauth"
        else None,
        keywords=(c.config or {}).get("keywords"),
        monthly_budget_usd=(c.config or {}).get("monthly_budget_usd"),
    )


async def _get_conn(
    db: AsyncSession, principal: Principal, cid: uuid.UUID, perm: str
) -> IntegrationConnection:
    conn = await db.get(IntegrationConnection, cid)
    if conn is None or conn.brand_id not in principal.brands():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Connection not found")
    require_brand_permission(principal, perm, conn.brand_id)
    return conn


@router.get("/catalog")
async def catalog(_: Principal = Depends(current_principal)) -> list[dict[str, Any]]:
    return CATALOG


@router.get("", response_model=list[ConnectionOut])
async def list_connections(
    brand_id: uuid.UUID | None = None,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> list[ConnectionOut]:
    brands = {b for b in principal.brands() if principal.can("integrations.view", b)}
    if brand_id is not None:
        require_brand_permission(principal, "integrations.view", brand_id)
        brands = {brand_id}
    if not brands:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing permission integrations.view")
    conns = (
        await db.scalars(
            select(IntegrationConnection)
            .where(IntegrationConnection.brand_id.in_(brands))
            .order_by(IntegrationConnection.integration_key)
        )
    ).all()
    return [await _out(db, c) for c in conns]


@router.post("", response_model=ConnectionOut, status_code=status.HTTP_201_CREATED)
async def create_connection(
    body: ConnectionIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> ConnectionOut:
    require_brand_permission(principal, "integrations.manage", body.brand_id)
    if body.integration_key not in AVAILABLE:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"{body.integration_key} is not available yet"
        )
    service_account = body.integration_key in SERVICE_ACCOUNT_AUTH
    if not service_account and not body.secret_ref:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "secret_ref is required")
    account = body.external_account_id.strip()
    if body.integration_key == "dataforseo":
        account = account.lower().removeprefix("https://").removeprefix("http://").removeprefix("www.")
        account = account.rstrip("/")
        if not DOMAIN.fullmatch(account):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Enter the brand's domain, e.g. etravelsim.com"
            )
        if not body.login_ref:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "login_ref is required")
    elif body.integration_key == "search_console":
        if not re.fullmatch(r"sc-domain:[a-z0-9.-]+\.[a-z]{2,}|https?://[^\s]+/", account):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Search Console property must look like sc-domain:example.com or https://www.example.com/",
            )
    else:
        account = account.lower()
    frequency = max(body.sync_frequency_minutes, MIN_FREQUENCY_MINUTES.get(body.integration_key, 0))
    conn = IntegrationConnection(
        brand_id=body.brand_id,
        integration_key=body.integration_key,
        external_account_id=account,
        display_name=body.display_name,
        status="disconnected",
        automation_level=1,
        secret_ref=SERVICE_ACCOUNT_REF if service_account else str(body.secret_ref),
        sync_frequency_minutes=frequency,
        cursor={},
        config=_connection_config(body),
    )
    db.add(conn)
    await db.flush()
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="integration.create",
        object_type="integration_connection",
        object_id=str(conn.id),
        brand_id=body.brand_id,
        after={"integration": body.integration_key, "account": conn.external_account_id},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return await _out(db, conn)


@router.post("/{cid}/test", response_model=ConnectionOut)
async def test_connection(
    cid: uuid.UUID,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> ConnectionOut:
    conn = await _get_conn(db, principal, cid, "integrations.manage")
    try:
        connector = build_connector(conn)
        conn.status = (await connector.test_connection()).value
        if conn.status == "connected":
            conn.scopes_granted = await connector.scopes_granted()
            conn.last_error_message = None
        else:
            conn.last_error_at = datetime.now(UTC)
            conn.last_error_message = TEST_FAILED.get(conn.integration_key, TEST_FAILED["shopify"])
    except (UnsupportedIntegration, Exception) as e:  # noqa: BLE001
        conn.status = "error"
        conn.last_error_at = datetime.now(UTC)
        conn.last_error_message = f"Connection test failed: {type(e).__name__}"
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="integration.test",
        object_type="integration_connection",
        object_id=str(conn.id),
        brand_id=conn.brand_id,
        after={"status": conn.status},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return await _out(db, conn)


def _not_running(conn: IntegrationConnection) -> None:
    if _locked(conn):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A sync is already running for this connection. Wait for it to finish."
        )


@router.post("/{cid}/refresh", status_code=status.HTTP_202_ACCEPTED)
async def refresh(
    cid: uuid.UUID,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    conn = await _get_conn(db, principal, cid, "integrations.manage")
    _not_running(conn)
    enqueue("mos.worker.tasks.sync_connection", str(conn.id), "manual")
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="integration.refresh",
        object_type="integration_connection",
        object_id=str(conn.id),
        brand_id=conn.brand_id,
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return {"status": "queued"}


@router.post("/{cid}/backfill", status_code=status.HTTP_202_ACCEPTED)
async def backfill(
    cid: uuid.UUID,
    body: BackfillIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    conn = await _get_conn(db, principal, cid, "integrations.manage")
    _not_running(conn)
    # The date means midnight in the brand's reporting timezone (IST): reports group orders by local day,
    # so a UTC midnight would leave out the first hours of the chosen day.
    brand = await db.get(Brand, conn.brand_id)
    tz = ZoneInfo(brand.timezone if brand and brand.timezone else "UTC")
    start = datetime(body.start_date.year, body.start_date.month, body.start_date.day, tzinfo=tz).astimezone(
        UTC
    )
    enqueue("mos.worker.tasks.backfill_connection", str(conn.id), start.isoformat())
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="integration.backfill",
        object_type="integration_connection",
        object_id=str(conn.id),
        brand_id=conn.brand_id,
        after={"start": start.isoformat()},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return {"status": "queued"}


@router.get("/{cid}/runs", response_model=list[RunOut])
async def runs(
    cid: uuid.UUID, principal: Principal = Depends(current_principal), db: AsyncSession = Depends(get_session)
) -> list[RunOut]:
    conn = await _get_conn(db, principal, cid, "integrations.view")
    rows = (
        await db.scalars(
            select(SyncRun)
            .where(SyncRun.connection_id == conn.id)
            .order_by(SyncRun.started_at.desc())
            .limit(20)
        )
    ).all()
    out = []
    for r in rows:
        errs = (
            await db.scalars(select(SyncError.message).where(SyncError.sync_run_id == r.id).limit(5))
        ).all()
        out.append(
            RunOut(
                id=str(r.id),
                kind=r.kind,
                status=r.status,
                rows_in=r.rows_in,
                rows_valid=r.rows_valid,
                rows_rejected=r.rows_rejected,
                started_at=r.started_at,
                finished_at=r.finished_at,
                error=r.error,
                sample_errors=list(errs),
                progress_done=r.progress_done,
                progress_total=r.progress_total,
            )
        )
    return out


@router.put("/{cid}/keywords", response_model=ConnectionOut)
async def update_keywords(
    cid: uuid.UUID,
    body: KeywordsIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
) -> ConnectionOut:
    """Replace a DataForSEO connection's tracked keywords (and optionally its monthly budget)."""
    conn = await _get_conn(db, principal, cid, "integrations.manage")
    if conn.integration_key != "dataforseo":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Only DataForSEO connections track keywords"
        )
    config = dict(conn.config or {})
    before = {"keywords": len(config.get("keywords") or []), "budget": config.get("monthly_budget_usd")}
    config["keywords"] = _keywords(body.keywords)
    if body.monthly_budget_usd is not None:
        config["monthly_budget_usd"] = str(body.monthly_budget_usd)
    conn.config = config
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="integration.keywords",
        object_type="integration_connection",
        object_id=str(conn.id),
        brand_id=conn.brand_id,
        before=before,
        after={"keywords": len(config["keywords"]), "budget": config.get("monthly_budget_usd")},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return await _out(db, conn)
