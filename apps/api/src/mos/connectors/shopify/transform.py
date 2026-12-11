"""Shopify GraphQL order/product nodes → flat, PII-free rows for raw_shopify."""

import hashlib
import hmac
from decimal import Decimal, InvalidOperation
from typing import Any

from mos.security.redaction import redact_text


def gid_to_id(gid: str | None) -> str | None:
    return gid.rsplit("/", 1)[-1] if gid else None


def _money(node: dict[str, Any] | None, key: str = "shopMoney") -> str | None:
    if not node or not node.get(key):
        return None
    amount = node[key].get("amount")
    try:
        return str(Decimal(str(amount)))
    except (InvalidOperation, TypeError):
        return None


def _visit(v: dict[str, Any] | None, prefix: str) -> dict[str, Any]:
    v = v or {}
    utm = v.get("utmParameters") or {}
    page = v.get("landingPage")
    return {
        f"{prefix}_source": v.get("source"),
        f"{prefix}_source_type": v.get("sourceType"),
        f"{prefix}_landing_page": redact_text(page) if page else None,
        **{f"{prefix}_utm_{k}": utm.get(k) for k in ("source", "medium", "campaign", "content", "term")},
    }


def customer_hash(customer_gid: str | None, key: bytes) -> str | None:
    if not customer_gid:
        return None
    return hmac.new(key, customer_gid.encode(), hashlib.sha256).hexdigest()


def order_row(node: dict[str, Any], *, pii_key: bytes) -> dict[str, Any]:
    journey = node.get("customerJourneySummary") or {}
    li_conn = node.get("lineItems") or {}
    line_items = li_conn.get("nodes") or []
    return {
        "id": gid_to_id(node.get("id")),
        "name": node.get("name"),
        "created_at": node.get("createdAt"),
        "processed_at": node.get("processedAt"),
        "updated_at": node.get("updatedAt"),
        "cancelled_at": node.get("cancelledAt"),
        "test": bool(node.get("test")),
        "source_name": node.get("sourceName"),
        "shop_currency": node.get("currencyCode"),
        "presentment_currency": node.get("presentmentCurrencyCode"),
        "customer_locale": node.get("customerLocale"),
        "billing_country": (node.get("billingAddress") or {}).get("countryCodeV2"),
        "shipping_country": (node.get("shippingAddress") or {}).get("countryCodeV2"),
        "customer_hash": customer_hash((node.get("customer") or {}).get("id"), pii_key),
        "subtotal": _money(node.get("subtotalPriceSet")),
        "presentment_subtotal": _money(node.get("subtotalPriceSet"), "presentmentMoney"),
        "total_discounts": _money(node.get("totalDiscountsSet")),
        "total_tax": _money(node.get("totalTaxSet")),
        "total_shipping": _money(node.get("totalShippingPriceSet")),
        "total_price": _money(node.get("totalPriceSet")),
        "current_total_price": _money(node.get("currentTotalPriceSet")),
        "total_refunded": _money(node.get("totalRefundedSet")),
        "customer_order_index": journey.get("customerOrderIndex"),
        "days_to_conversion": journey.get("daysToConversion"),
        **_visit(journey.get("firstVisit"), "first_visit"),
        **_visit(journey.get("lastVisit"), "last_visit"),
        "line_items_truncated": bool((li_conn.get("pageInfo") or {}).get("hasNextPage")),
        "line_items": [
            {
                "id": gid_to_id(li.get("id")),
                "sku": li.get("sku"),
                "quantity": li.get("quantity"),
                "title": li.get("title"),
                "variant_id": gid_to_id((li.get("variant") or {}).get("id")),
                "product_id": gid_to_id((li.get("product") or {}).get("id")),
                "product_type": (li.get("product") or {}).get("productType"),
                "unit_price": _money(li.get("originalUnitPriceSet")),
                "total_discount": _money(li.get("totalDiscountSet")),
            }
            for li in line_items
        ],
        "refunds": [
            {
                "id": gid_to_id(r.get("id")),
                "created_at": r.get("createdAt"),
                "amount": _money(r.get("totalRefundedSet")),
            }
            for r in node.get("refunds") or []
        ],
    }


def product_row(node: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": gid_to_id(node.get("id")),
        "title": node.get("title"),
        "handle": node.get("handle"),
        "product_type": node.get("productType"),
        "vendor": node.get("vendor"),
        "status": node.get("status"),
        "tags": node.get("tags") or [],
        "created_at": node.get("createdAt"),
        "updated_at": node.get("updatedAt"),
        "variants": [
            {
                "id": gid_to_id(v.get("id")),
                "sku": v.get("sku"),
                "title": v.get("title"),
                "price": v.get("price"),
            }
            for v in ((node.get("variants") or {}).get("nodes") or [])
        ],
    }


def validate_order(row: dict[str, Any]) -> str | None:
    """Return a rejection reason, or None if the row is acceptable."""
    if not row.get("id") or not row.get("created_at") or not row.get("updated_at"):
        return "missing id/created_at/updated_at"
    cur = row.get("shop_currency")
    if not (isinstance(cur, str) and len(cur) == 3 and cur.isupper()):
        return f"bad shop_currency {cur!r}"
    for k in ("total_price", "subtotal"):
        if row.get(k) is None:
            return f"missing {k}"
        if Decimal(row[k]) < 0:
            return f"negative {k}"
    if any((li.get("quantity") or 0) <= 0 for li in row["line_items"]):
        return "line item with non-positive quantity"
    return None
