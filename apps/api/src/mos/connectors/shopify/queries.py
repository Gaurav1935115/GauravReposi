"""GraphQL documents. Field names were validated against the live Admin schema on 2026-12-11.
No customer names, emails, phones or street addresses are requested: country codes only.

`customer { id }` needs the `read_customers` scope (Shopify refuses the whole query without it), so it is
only requested when the app holds that scope (detected at sync time) or the connection config forces it.
The id is HMAC-pseudonymised before it leaves the connector and powers repeat-customer and LTV metrics."""

_ORDER_FIELDS = """
  id name createdAt processedAt updatedAt cancelledAt test sourceName
  currencyCode presentmentCurrencyCode customerLocale
  billingAddress { countryCodeV2 } shippingAddress { countryCodeV2 }%(customer)s
  subtotalPriceSet { shopMoney { amount } presentmentMoney { amount currencyCode } }
  totalDiscountsSet { shopMoney { amount } } totalTaxSet { shopMoney { amount } }
  totalShippingPriceSet { shopMoney { amount } } totalPriceSet { shopMoney { amount } }
  currentTotalPriceSet { shopMoney { amount } } totalRefundedSet { shopMoney { amount } }
  customerJourneySummary {
    customerOrderIndex daysToConversion
    firstVisit { source sourceType landingPage utmParameters { source medium campaign content term } }
    lastVisit { source sourceType landingPage utmParameters { source medium campaign content term } }
  }
  refunds { id createdAt totalRefundedSet { shopMoney { amount } } }
"""

_LINE_ITEM_FIELDS = """
  id sku quantity title variant { id } product { id productType }
  originalUnitPriceSet { shopMoney { amount } } totalDiscountSet { shopMoney { amount } }
"""

_CUSTOMER_ID = " customer { id }"

# Page sizes keep requested cost well under the 1,000-point single-query cap.
_ORDERS_PAGE = (
    "query($first: Int!, $after: String, $q: String!) {"
    " orders(first: $first, after: $after, query: $q, sortKey: UPDATED_AT) {"
    "  pageInfo { hasNextPage endCursor }"
    "  nodes {"
    + _ORDER_FIELDS
    + " lineItems(first: 10) { pageInfo { hasNextPage } nodes {"
    + _LINE_ITEM_FIELDS
    + "} } }"
    " } }"
)

_ORDERS_BULK_INNER = (
    '{ orders(query: "%s", sortKey: CREATED_AT) { edges { node {'
    + _ORDER_FIELDS
    + " lineItems { edges { node {"
    + _LINE_ITEM_FIELDS
    + "} } } } } } }"
)


def orders_page(*, customer_ids: bool = False) -> str:
    return _ORDERS_PAGE.replace("%(customer)s", _CUSTOMER_ID if customer_ids else "")


def orders_bulk_inner(search: str, *, customer_ids: bool = False) -> str:
    """Bulk query text; `search` is embedded in a GraphQL string literal, so quotes are escaped here."""
    doc = _ORDERS_BULK_INNER.replace("%(customer)s", _CUSTOMER_ID if customer_ids else "")
    return doc.replace("%s", search.replace('"', '\\"'))


BULK_RUN = """
mutation($q: String!) {
  bulkOperationRunQuery(query: $q) { bulkOperation { id status } userErrors { field message } }
}"""

BULK_STATUS = """
query($id: ID!) { bulkOperation(id: $id) { id status errorCode objectCount url partialDataUrl } }"""

PRODUCTS_PAGE = """
query($first: Int!, $after: String, $q: String!) {
  products(first: $first, after: $after, query: $q, sortKey: UPDATED_AT) {
    pageInfo { hasNextPage endCursor }
    nodes {
      id title handle productType vendor status tags createdAt updatedAt
      variants(first: 50) { nodes { id sku title price } }
    }
  }
}"""

SHOP_INFO = (
    "{ shop { name myshopifyDomain currencyCode ianaTimezone plan { partnerDevelopment shopifyPlus } } }"
)
