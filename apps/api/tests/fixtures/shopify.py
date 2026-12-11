"""Synthetic Shopify payloads. Shapes match the live Admin API response captured on 2026-12-11
(field names only); every id and amount here is made up."""

import copy
import json
from typing import Any

ORDER: dict[str, Any] = {
    "id": "gid://shopify/Order/1001",
    "name": "#1001",
    "createdAt": "2026-12-01T10:00:00Z",
    "processedAt": "2026-12-01T09:59:58Z",
    "updatedAt": "2026-12-01T10:05:00Z",
    "cancelledAt": None,
    "test": False,
    "sourceName": "web",
    "currencyCode": "USD",
    "presentmentCurrencyCode": "GBP",
    "customerLocale": "en",
    "billingAddress": {"countryCodeV2": "GB"},
    "shippingAddress": None,
    "customer": {"id": "gid://shopify/Customer/555"},
    "subtotalPriceSet": {
        "shopMoney": {"amount": "20.00"},
        "presentmentMoney": {"amount": "16.0", "currencyCode": "GBP"},
    },
    "totalDiscountsSet": {"shopMoney": {"amount": "0.0"}},
    "totalTaxSet": {"shopMoney": {"amount": "0.0"}},
    "totalShippingPriceSet": {"shopMoney": {"amount": "0.0"}},
    "totalPriceSet": {"shopMoney": {"amount": "20.00"}},
    "currentTotalPriceSet": {"shopMoney": {"amount": "15.00"}},
    "totalRefundedSet": {"shopMoney": {"amount": "5.00"}},
    "customerJourneySummary": {
        "customerOrderIndex": 1,
        "daysToConversion": 2,
        "firstVisit": None,
        "lastVisit": {
            "source": "google",
            "sourceType": "SEARCH",
            "landingPage": "https://example.test/products/japan-esim?ref=jane.doe@example.com",
            "utmParameters": {
                "source": "google",
                "medium": "cpc",
                "campaign": "jp",
                "content": None,
                "term": None,
            },
        },
    },
    "refunds": [
        {
            "id": "gid://shopify/Refund/9",
            "createdAt": "2026-12-02T00:00:00Z",
            "totalRefundedSet": {"shopMoney": {"amount": "5.00"}},
        }
    ],
    "lineItems": {
        "pageInfo": {"hasNextPage": False},
        "nodes": [
            {
                "id": "gid://shopify/LineItem/77",
                "sku": "JP-10GB",
                "quantity": 1,
                "title": "Japan eSIM 10GB",
                "variant": {"id": "gid://shopify/ProductVariant/88"},
                "product": {"id": "gid://shopify/Product/99", "productType": "eSIM"},
                "originalUnitPriceSet": {"shopMoney": {"amount": "20.00"}},
                "totalDiscountSet": {"shopMoney": {"amount": "0.0"}},
            }
        ],
    },
}


def order(n: int, updated: str = "2026-12-01T10:05:00Z") -> dict[str, Any]:
    o = copy.deepcopy(ORDER)
    o["id"] = f"gid://shopify/Order/{n}"
    o["name"] = f"#{n}"
    o["updatedAt"] = updated
    return o


def bulk_jsonl(orders: list[dict[str, Any]]) -> str:
    lines = []
    for o in orders:
        top = {k: v for k, v in o.items() if k != "lineItems"}
        lines.append(json.dumps(top))
        for li in o["lineItems"]["nodes"]:
            lines.append(json.dumps({**li, "__parentId": o["id"]}))
    return "\n".join(lines) + "\n"


def gql(data: dict[str, Any], *, cost: int = 50, available: int = 19000) -> dict[str, Any]:
    return {
        "data": data,
        "extensions": {
            "cost": {
                "requestedQueryCost": cost,
                "actualQueryCost": cost,
                "throttleStatus": {
                    "maximumAvailable": 20000,
                    "currentlyAvailable": available,
                    "restoreRate": 1000,
                },
            }
        },
    }
