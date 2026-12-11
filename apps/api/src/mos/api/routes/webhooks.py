"""Inbound Shopify webhooks: verified, de-duplicated, then turned into a targeted incremental sync."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from mos.api.routes.integrations import enqueue
from mos.connectors.shopify.webhooks import SUPPORTED_TOPICS, verify_hmac
from mos.db import get_session
from mos.models import IntegrationConnection, WebhookEvent
from mos.secrets import SecretNotFound, get_secret_store

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])


@router.post("/shopify/{cid}")
async def shopify_webhook(
    cid: uuid.UUID, request: Request, db: AsyncSession = Depends(get_session)
) -> dict[str, str]:
    unauthorised = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid webhook")
    raw = await request.body()
    conn = await db.get(IntegrationConnection, cid)
    if conn is None or conn.integration_key != "shopify":
        raise unauthorised
    config = conn.config or {}
    # App webhooks are signed with the app's client secret, which is what secret_ref holds for
    # Dev Dashboard (client-credentials) connections.
    ref = config.get("webhook_secret_ref") or (
        conn.secret_ref if config.get("auth") == "client_credentials" else None
    )
    try:
        secret = get_secret_store().get(ref) if ref else None
    except SecretNotFound:
        secret = None
    if not secret or not verify_hmac(raw, request.headers.get("X-Shopify-Hmac-Sha256"), secret):
        raise unauthorised
    if (request.headers.get("X-Shopify-Shop-Domain") or "").lower() != conn.external_account_id:
        raise unauthorised
    topic = request.headers.get("X-Shopify-Topic", "")
    event_id = request.headers.get("X-Shopify-Webhook-Id") or request.headers.get("X-Shopify-Event-Id")
    if not event_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing webhook id")
    inserted = await db.scalar(
        insert(WebhookEvent)
        .values(event_id=event_id, connection_id=conn.id, topic=topic)
        .on_conflict_do_nothing(index_elements=["event_id"])
        .returning(WebhookEvent.event_id)
    )
    await db.commit()
    if inserted and topic in SUPPORTED_TOPICS:
        # The incremental sync re-reads by updated_at, so the payload itself is never trusted or stored.
        enqueue("mos.worker.tasks.sync_connection", str(conn.id), "incremental")
        return {"status": "queued"}
    return {"status": "ignored" if inserted else "duplicate"}
