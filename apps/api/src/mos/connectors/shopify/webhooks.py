import base64
import hashlib
import hmac


def verify_hmac(raw_body: bytes, header_value: str | None, secret: str) -> bool:
    """Shopify signs the raw body with the app's client secret (HMAC-SHA256, base64)."""
    if not header_value:
        return False
    digest = base64.b64encode(hmac.new(secret.encode(), raw_body, hashlib.sha256).digest()).decode()
    return hmac.compare_digest(digest, header_value)


SUPPORTED_TOPICS = {
    "orders/create",
    "orders/updated",
    "orders/cancelled",
    "refunds/create",
    "products/update",
    "products/create",
}
