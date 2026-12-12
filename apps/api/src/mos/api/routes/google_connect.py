""" "Connect with Google" for Search Console: a brand manager grants read-only access with their own
Google account, because Google currently refuses to add new service accounts as Search Console users.

Flow: the web app asks `start` for Google's consent URL (state is signed and bound to the user);
Google sends the person back to the web app's callback page, which posts the code to `finish`. The
refresh token goes to Secret Manager; the connection stores only its reference.
"""

from __future__ import annotations

import re
import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from mos import audit
from mos.api.routes.integrations import MIN_FREQUENCY_MINUTES, ConnectionOut, _out
from mos.auth.deps import require_brand_permission
from mos.auth.rbac import Principal
from mos.auth.sessions import current_principal
from mos.config import get_settings
from mos.connectors.search_console.client import (
    SearchConsoleAuthError,
    SearchConsoleClient,
    SearchConsoleError,
)
from mos.connectors.search_console.oauth import (
    StateError,
    auth_url,
    exchange_code,
    id_token_email,
    read_state,
    sign_state,
    valid_redirect,
)
from mos.db import get_session
from mos.models import IntegrationConnection
from mos.secrets import SecretNotFound, SecretStore, TokenVault, get_secret_store, get_token_vault

router = APIRouter(prefix="/api/v1/integrations/google", tags=["integrations"])

PROPERTY = re.compile(r"sc-domain:[a-z0-9.-]+\.[a-z]{2,}|https?://[^\s]+/")
# Tests swap in a mock transport for Google's token and Search Console endpoints.
TRANSPORT: httpx.AsyncBaseTransport | None = None


class StartIn(BaseModel):
    brand_id: uuid.UUID
    property: str = Field(min_length=3, max_length=255)
    display_name: str = Field(default="Search Console", max_length=200)
    redirect_uri: str = Field(max_length=500)


class FinishIn(BaseModel):
    code: str = Field(min_length=1, max_length=2000)
    state: str = Field(min_length=1, max_length=4000)
    redirect_uri: str = Field(max_length=500)


def _client_secret(secrets: SecretStore) -> str:
    s = get_settings()
    if not s.oidc_client_id or not s.google_oauth_client_secret_ref:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Connect with Google isn't configured yet.")
    try:
        return secrets.get(s.google_oauth_client_secret_ref)
    except SecretNotFound as e:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Connect with Google isn't set up yet: the Google OAuth client secret hasn't been added "
            "to Secret Manager (mos-google-oauth-client-secret).",
        ) from e


@router.post("/start")
async def start(
    body: StartIn,
    principal: Principal = Depends(current_principal),
    secrets: SecretStore = Depends(get_secret_store),
) -> dict[str, str]:
    require_brand_permission(principal, "integrations.manage", body.brand_id)
    prop = body.property.strip()
    if not PROPERTY.fullmatch(prop):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Search Console property must look like sc-domain:example.com or https://www.example.com/",
        )
    if not valid_redirect(body.redirect_uri):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid redirect address")
    _client_secret(secrets)  # fail before sending the person to Google, not after
    s = get_settings()
    state = sign_state(
        {
            "u": str(principal.user_id),
            "b": str(body.brand_id),
            "p": prop,
            "n": body.display_name,
            "r": body.redirect_uri,
            "x": uuid.uuid4().hex,
        },
        s.session_secret.get_secret_value(),
    )
    return {"url": auth_url(s.oidc_client_id, body.redirect_uri, state, login_hint=principal.email)}


@router.post("/finish", response_model=ConnectionOut)
async def finish(
    body: FinishIn,
    request: Request,
    principal: Principal = Depends(current_principal),
    db: AsyncSession = Depends(get_session),
    secrets: SecretStore = Depends(get_secret_store),
    vault: TokenVault = Depends(get_token_vault),
) -> ConnectionOut:
    s = get_settings()
    try:
        st = read_state(body.state, s.session_secret.get_secret_value())
    except StateError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    if st.get("u") != str(principal.user_id) or st.get("r") != body.redirect_uri:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This sign-in was started by someone else.")
    brand_id = uuid.UUID(str(st["b"]))
    require_brand_permission(principal, "integrations.manage", brand_id)
    prop = str(st["p"])
    try:
        tokens = await exchange_code(
            body.code,
            client_id=s.oidc_client_id,
            client_secret=_client_secret(secrets),
            redirect_uri=body.redirect_uri,
            transport=TRANSPORT,
        )
    except SearchConsoleAuthError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{e}. Try again.") from e
    google_account = id_token_email(tokens.get("id_token"))

    async def access_token() -> str:
        return str(tokens["access_token"])

    # Check the account can read the property before storing anything.
    try:
        await SearchConsoleClient(prop, access_token, transport=TRANSPORT, max_retries=1).site()
    except SearchConsoleAuthError as e:
        who = google_account or "That Google account"
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{who} can't open {prop} in Search Console. Sign in with an owner or user of the property.",
        ) from e
    except SearchConsoleError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Search Console didn't answer: {e}") from e

    ref = vault.add(str(tokens["refresh_token"]))
    config = {"auth": "oauth", "google_account": google_account}
    conn = await db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.brand_id == brand_id,
            IntegrationConnection.integration_key == "search_console",
            IntegrationConnection.external_account_id == prop,
        )
    )
    before = None
    if conn is None:
        conn = IntegrationConnection(
            brand_id=brand_id,
            integration_key="search_console",
            external_account_id=prop,
            display_name=str(st.get("n") or "Search Console"),
            status="disconnected",
            automation_level=1,
            secret_ref=ref,
            sync_frequency_minutes=MIN_FREQUENCY_MINUTES["search_console"],
            cursor={},
            config=config,
        )
        db.add(conn)
        await db.flush()
    else:
        before = {"auth": (conn.config or {}).get("auth", "service_account")}
        conn.secret_ref = ref
        conn.config = {**(conn.config or {}), **config}
        conn.status = "disconnected"
        conn.last_error_message = None
    audit.record(
        db,
        actor_type="user",
        actor_id=str(principal.user_id),
        action="integration.google_connect",
        object_type="integration_connection",
        object_id=str(conn.id),
        brand_id=brand_id,
        before=before,
        after={"integration": "search_console", "account": prop, "google_account": google_account},
        request_id=request.headers.get("X-Request-ID"),
    )
    await db.commit()
    return await _out(db, conn)
