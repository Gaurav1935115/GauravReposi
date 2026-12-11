import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from mos.connectors.base import DataStatus
from mos.connectors.shopify.bulk import assemble_orders, assemble_orders_async
from mos.connectors.shopify.client import ShopifyAuthError, ShopifyClient
from mos.connectors.shopify.connector import ShopifyConnector
from mos.connectors.shopify.transform import order_row, validate_order
from mos.connectors.shopify.webhooks import verify_hmac
from tests.fixtures.shopify import ORDER, bulk_jsonl, gql, order

KEY = b"k"


def test_order_row_is_flat_and_pii_free() -> None:
    row = order_row(ORDER, pii_key=KEY)
    assert row["id"] == "1001" and row["shop_currency"] == "USD" and row["billing_country"] == "GB"
    assert (
        row["total_price"] == "20.00"
        and row["current_total_price"] == "15.00"
        and row["total_refunded"] == "5.00"
    )
    assert row["line_items"][0] == {
        "id": "77",
        "sku": "JP-10GB",
        "quantity": 1,
        "title": "Japan eSIM 10GB",
        "variant_id": "88",
        "product_id": "99",
        "product_type": "eSIM",
        "unit_price": "20.00",
        "total_discount": "0.0",
    }
    assert row["refunds"] == [{"id": "9", "created_at": "2026-12-02T00:00:00Z", "amount": "5.00"}]
    assert row["last_visit_utm_medium"] == "cpc" and row["first_visit_source"] is None
    blob = json.dumps(row)
    assert "Customer/555" not in blob and len(row["customer_hash"]) == 64
    assert "jane.doe@example.com" not in blob  # emails in landing URLs are redacted


def test_customer_hash_is_keyed() -> None:
    assert order_row(ORDER, pii_key=b"a")["customer_hash"] != order_row(ORDER, pii_key=b"b")["customer_hash"]


@pytest.mark.parametrize(
    "mutate,reason",
    [
        (lambda o: o.update(currencyCode="usd"), "bad shop_currency"),
        (lambda o: o.update(totalPriceSet={"shopMoney": {"amount": "-1"}}), "negative total_price"),
        (lambda o: o.update(updatedAt=None), "missing id/created_at/updated_at"),
        (lambda o: o["lineItems"]["nodes"][0].update(quantity=0), "line item with non-positive quantity"),
    ],
)
def test_validation_rejects(mutate: Any, reason: str) -> None:
    o = order(1)
    mutate(o)
    assert (validate_order(order_row(o, pii_key=KEY)) or "").startswith(reason)


def test_bulk_reassembly() -> None:
    orders = list(assemble_orders(bulk_jsonl([order(1), order(2)]).splitlines()))
    assert [o["id"] for o in orders] == ["gid://shopify/Order/1", "gid://shopify/Order/2"]
    assert (
        len(orders[1]["lineItems"]["nodes"]) == 1 and "__parentId" not in orders[1]["lineItems"]["nodes"][0]
    )


def test_bulk_orphan_child_rejected() -> None:
    bad = [json.dumps({"id": "gid://shopify/LineItem/1", "__parentId": "gid://shopify/Order/404"})]
    with pytest.raises(ValueError):
        list(assemble_orders(bad))


async def test_bulk_async_streaming() -> None:
    async def lines() -> AsyncIterator[str]:
        for line in bulk_jsonl([order(1), order(2), order(3)]).splitlines():
            yield line

    assert len([o async for o in assemble_orders_async(lines())]) == 3


def test_webhook_hmac() -> None:
    import base64
    import hashlib
    import hmac

    body = b'{"id":1}'
    sig = base64.b64encode(hmac.new(b"s3cret", body, hashlib.sha256).digest()).decode()
    assert verify_hmac(body, sig, "s3cret")
    assert not verify_hmac(body + b" ", sig, "s3cret")
    assert not verify_hmac(body, None, "s3cret")


def transport(handler: Any) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


async def test_client_retries_throttle_and_tracks_cost(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_sleep(_: float) -> None:
        return None

    monkeypatch.setattr("mos.connectors.shopify.client.asyncio.sleep", no_sleep)
    calls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        assert req.headers["X-Shopify-Access-Token"] == "tok"
        assert req.url.path == "/admin/api/2026-10/graphql.json"
        if calls["n"] == 1:
            return httpx.Response(
                200, json={"errors": [{"message": "Throttled", "extensions": {"code": "THROTTLED"}}]}
            )
        if calls["n"] == 2:
            return httpx.Response(503)
        return httpx.Response(200, json=gql({"shop": {"name": "x"}}, cost=12))

    c = ShopifyClient("x.myshopify.com", "tok", transport=transport(handler))
    assert (await c.query("{ shop { name } }"))["shop"]["name"] == "x"
    assert c.usage.calls == 3 and c.usage.throttled == 1 and c.usage.points == 12


async def test_client_auth_error() -> None:
    c = ShopifyClient("x.myshopify.com", "bad", transport=transport(lambda r: httpx.Response(401)))
    with pytest.raises(ShopifyAuthError):
        await c.query("{ shop { name } }")


def paged_handler(pages: dict[str, list[dict[str, Any]]]) -> Any:
    """Serves orders in two pages, products in one page."""

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        stream = "orders" if "orders(" in body["query"] else "products"
        nodes = pages[stream]
        if stream == "orders":
            first = body["variables"]["after"] is None
            chunk = nodes[:2] if first else nodes[2:]
            info = {"hasNextPage": first, "endCursor": "c1" if first else None}
        else:
            chunk, info = nodes, {"hasNextPage": False, "endCursor": None}
        return httpx.Response(200, json=gql({stream: {"pageInfo": info, "nodes": chunk}}))

    return handler


PRODUCT = {
    "id": "gid://shopify/Product/99",
    "title": "Japan eSIM",
    "handle": "japan-esim",
    "productType": "eSIM",
    "vendor": "ETravelSim",
    "status": "ACTIVE",
    "tags": ["asia"],
    "createdAt": "2026-01-01T00:00:00Z",
    "updatedAt": "2026-12-03T00:00:00Z",
    "variants": {
        "nodes": [
            {"id": "gid://shopify/ProductVariant/88", "sku": "JP-10GB", "title": "10GB", "price": "20.00"}
        ]
    },
}


async def test_incremental_pages_and_advances_cursor() -> None:
    orders = [
        order(1, "2026-12-01T10:00:00Z"),
        order(2, "2026-12-01T11:00:00Z"),
        order(3, "2026-12-02T09:00:00Z"),
    ]
    client = ShopifyClient(
        "x.myshopify.com",
        "tok",
        transport=transport(paged_handler({"orders": orders, "products": [PRODUCT]})),
    )
    conn = ShopifyConnector(client, pii_key=KEY)
    batches = [b async for b in conn.incremental_sync({})]
    by_stream = {b.stream: b for b in batches}
    assert (
        len(by_stream["orders"].rows) == 3
        and by_stream["products"].rows[0]["variants"][0]["sku"] == "JP-10GB"
    )
    assert batches[-1].cursor["orders_updated_at"] == "2026-12-02T09:00:00+00:00"
    assert batches[-1].cursor["products_updated_at"] == "2026-12-03T00:00:00+00:00"
    assert all(b.data_status is DataStatus.LIVE for b in batches)


async def test_backfill_via_bulk_operation() -> None:
    state = {"polls": 0}
    jsonl = bulk_jsonl([order(i) for i in range(1, 6)])

    def api(req: httpx.Request) -> httpx.Response:
        q = json.loads(req.content)["query"]
        if "bulkOperationRunQuery" in q:
            assert "created_at:>='2026-11-01T00:00:00Z'" in json.loads(req.content)["variables"]["q"]
            return httpx.Response(
                200,
                json=gql(
                    {
                        "bulkOperationRunQuery": {
                            "bulkOperation": {"id": "gid://shopify/BulkOperation/1", "status": "CREATED"},
                            "userErrors": [],
                        }
                    }
                ),
            )
        state["polls"] += 1
        status = "RUNNING" if state["polls"] < 2 else "COMPLETED"
        return httpx.Response(
            200,
            json=gql(
                {
                    "bulkOperation": {
                        "id": "x",
                        "status": status,
                        "errorCode": None,
                        "objectCount": "10",
                        "url": "https://dl.test/f.jsonl",
                        "partialDataUrl": None,
                    }
                }
            ),
        )

    conn = ShopifyConnector(
        ShopifyClient("x.myshopify.com", "tok", transport=transport(api)),
        pii_key=KEY,
        poll_seconds=0,
        download_transport=transport(lambda r: httpx.Response(200, text=jsonl)),
    )
    batches = [
        b async for b in conn.backfill(datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 12, 1, tzinfo=UTC))
    ]
    assert sum(len(b.rows) for b in batches) == 5 and state["polls"] == 2
    assert batches[0].rows[0]["line_items"][0]["sku"] == "JP-10GB"


async def test_first_incremental_run_looks_back_only_a_few_days() -> None:
    """A new connection must not page the whole store through the regular API; history is the bulk backfill."""
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        seen.append(body["variables"]["q"])
        stream = "orders" if "orders(" in body["query"] else "products"
        return httpx.Response(
            200, json=gql({stream: {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}})
        )

    conn = ShopifyConnector(
        ShopifyClient("x.myshopify.com", "tok", transport=transport(handler)), pii_key=KEY
    )
    [b async for b in conn.incremental_sync({})]
    [b async for b in conn.incremental_sync({"orders_updated_at": "2020-12-08T12:08:16+00:00"})]

    def age_days(q: str) -> float:
        since = datetime.fromisoformat(q.split("'")[1].replace("Z", "+00:00"))
        return (datetime.now(UTC) - since).total_seconds() / 86400

    assert 2.9 < age_days(seen[0]) < 3.1  # new connection
    assert 29.9 < age_days(seen[2]) < 30.1  # stale cursor is capped


def test_customer_id_only_requested_when_opted_in() -> None:
    """Without read_customers, Shopify rejects any query that selects customer { id }."""
    from mos.connectors.shopify import queries

    assert "customer {" not in queries.orders_page()
    assert "customer {" not in queries.orders_bulk_inner("created_at:>='2020-12-01'")
    assert "customer { id }" in queries.orders_page(customer_ids=True)
    assert "customer { id }" in queries.orders_bulk_inner("x", customer_ids=True)
    assert order_row({**ORDER, "customer": None}, pii_key=KEY)["customer_hash"] is None


async def test_customer_ids_detected_from_granted_scopes() -> None:
    for scopes, expected in ((["read_orders"], False), (["read_customers", "read_orders"], True)):
        sent: list[str] = []

        def handler(req: httpx.Request, scopes: list[str] = scopes, sent: list[str] = sent) -> httpx.Response:
            body = json.loads(req.content)
            if "currentAppInstallation" in body["query"]:
                data = {"currentAppInstallation": {"accessScopes": [{"handle": h} for h in scopes]}}
                return httpx.Response(200, json=gql(data))
            sent.append(body["query"])
            stream = "orders" if "orders(" in body["query"] else "products"
            info = {"hasNextPage": False, "endCursor": None}
            return httpx.Response(200, json=gql({stream: {"pageInfo": info, "nodes": []}}))

        client = ShopifyClient("x.myshopify.com", "tok", transport=transport(handler))
        conn = ShopifyConnector(client, pii_key=KEY, customer_ids=None)
        [b async for b in conn.incremental_sync({})]
        assert ("customer { id }" in sent[0]) is expected
