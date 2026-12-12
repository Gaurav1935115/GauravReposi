"""Search Console via a person's Google sign-in ("Connect with Google").

Google currently refuses to add new service accounts as Search Console users, so a brand owner can
instead grant read-only access with their own Google account. The app asks only for
`webmasters.readonly` (plus `openid email`, to show which account was connected), keeps the refresh
token in Secret Manager (never in the database or logs) and exchanges it for short-lived access tokens.
The person can revoke it at any time at https://myaccount.google.com/permissions.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx

from mos.connectors.search_console.client import SCOPE, SearchConsoleAuthError, SearchConsoleError

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105  # nosec B105 - a URL, not a secret
SCOPES = f"openid email {SCOPE}"
CALLBACK_PATH = "/integrations/google/callback"
STATE_SECONDS = 900


class StateError(ValueError):
    pass


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign_state(payload: dict[str, Any], key: str, now: float | None = None) -> str:
    """Tamper-proof, expiring state for the OAuth round trip (binds it to the user who started it)."""
    body = _b64(json.dumps({**payload, "exp": int((now or time.time()) + STATE_SECONDS)}).encode())
    sig = _b64(hmac.new(key.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def read_state(state: str, key: str, now: float | None = None) -> dict[str, Any]:
    body, _, sig = state.partition(".")
    good = _b64(hmac.new(key.encode(), body.encode(), hashlib.sha256).digest())
    if not sig or not hmac.compare_digest(sig, good):
        raise StateError("The sign-in link is invalid. Start again from the Integrations page.")
    payload: dict[str, Any] = json.loads(_unb64(body))
    if payload.get("exp", 0) < (now or time.time()):
        raise StateError("The sign-in took too long. Start again from the Integrations page.")
    return payload


def valid_redirect(uri: str) -> bool:
    """The callback page of this web app: https, or http on localhost for development. Google also only
    redirects to URIs registered on the OAuth client, so a forged host can't receive a code."""
    u = urlsplit(uri)
    local = u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1")
    return (u.scheme == "https" or local) and u.path == CALLBACK_PATH and not u.query and not u.fragment


def auth_url(client_id: str, redirect_uri: str, state: str, login_hint: str | None = None) -> str:
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPES,
        "access_type": "offline",  # a refresh token, so syncs run without the person present
        "prompt": "consent",  # always return a refresh token, even if access was granted before
        "include_granted_scopes": "false",
        "state": state,
    }
    if login_hint:
        params["login_hint"] = login_hint
    return f"{AUTH_URL}?{urlencode(params)}"


def id_token_email(id_token: str | None) -> str | None:
    """Email claim of the ID token Google returned with the tokens, for display only (the token came
    straight from Google's token endpoint over TLS; nothing is authorised on the strength of it)."""
    if not id_token or id_token.count(".") != 2:
        return None
    try:
        claims = json.loads(_unb64(id_token.split(".")[1]))
    except ValueError:
        return None
    email = claims.get("email")
    return str(email) if email else None


async def exchange_code(
    code: str,
    *,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    async with httpx.AsyncClient(transport=transport, timeout=30) as http:
        resp = await http.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
    data: dict[str, Any] = resp.json() if resp.content else {}
    if resp.status_code >= 400:
        raise SearchConsoleAuthError(f"Google refused the sign-in: {data.get('error', resp.status_code)}")
    if not data.get("refresh_token"):
        raise SearchConsoleAuthError("Google returned no refresh token")
    return data


class RefreshTokenSource:
    """Turns a stored refresh token into access tokens, reusing each until shortly before it expires."""

    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._form = {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
        self._transport = transport
        self._token: str | None = None
        self._expires = 0.0

    async def __call__(self) -> str:
        if self._token and time.monotonic() < self._expires - 60:
            return self._token
        async with httpx.AsyncClient(transport=self._transport, timeout=30) as http:
            resp = await http.post(TOKEN_URL, data=self._form)
        data: dict[str, Any] = resp.json() if resp.content else {}
        if resp.status_code in (400, 401) and data.get("error") in ("invalid_grant", "unauthorized_client"):
            raise SearchConsoleAuthError(
                "Google access was revoked or expired. "
                "Use Connect with Google again on the Integrations page."
            )
        if resp.status_code >= 400 or not data.get("access_token"):
            raise SearchConsoleError(f"Google token refresh failed: HTTP {resp.status_code}")
        self._token = str(data["access_token"])
        self._expires = time.monotonic() + float(data.get("expires_in", 3600))
        return self._token
