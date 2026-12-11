"""GraphQL documents. Field names were validated against the live Admin schema on 2026-12-11.
No customer names, emails, phones or street addresses are requested: country codes only."""

_ORDER_FIELDS = """
  id name createdAt processedAt updatedAt cancelledAt test sourceName
  currencyCode presentmentCurrencyCode customerLocale
  billingAddress { countryCodeV2 } shippingAddress { countryCodeV2 } customer { id }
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

# Page sizes keep requested cost well under the 1,000-point single-query cap.
ORDERS_PAGE = (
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

ORDERS_BULK_INNER = (
    '{ orders(query: "%s", sortKey: CREATED_AT) { edges { node {'
    + _ORDER_FIELDS
    + " lineItems { edges { node {"
    + _LINE_ITEM_FIELDS
    + "} } } } } } }"
)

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
