"""Shopify connector exceptions."""


class ShopifyError(Exception):
    pass


class ShopifyAuthError(ShopifyError):
    pass
