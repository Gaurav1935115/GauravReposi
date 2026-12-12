"""Build a connector and sink for a stored connection."""

from decimal import Decimal

from mos.config import get_settings
from mos.connectors.base import BaseConnector
from mos.connectors.dataforseo.client import DataForSEOClient
from mos.connectors.dataforseo.connector import DEFAULT_BUDGET_USD, DataForSEOConnector
from mos.connectors.search_console.client import SearchConsoleClient, TokenSource, adc_token_source
from mos.connectors.search_console.connector import SearchConsoleConnector
from mos.connectors.search_console.oauth import RefreshTokenSource
from mos.connectors.shopify.auth import ClientCredentialsToken, StaticToken, TokenProvider
from mos.connectors.shopify.client import ShopifyClient
from mos.connectors.shopify.connector import ShopifyConnector
from mos.models import IntegrationConnection
from mos.secrets import SecretStore, get_secret_store
from mos.sinks import BigQuerySink, MemorySink, Sink


class UnsupportedIntegration(Exception):
    pass


def build_connector(conn: IntegrationConnection, secrets: SecretStore | None = None) -> BaseConnector:
    secrets = secrets or get_secret_store()
    settings = get_settings()
    if conn.integration_key == "shopify":
        client = ShopifyClient(
            shop_domain=conn.external_account_id, access_token=shopify_tokens(conn, secrets)
        )
        return ShopifyConnector(
            client,
            pii_key=settings.pii_hash_key.get_secret_value().encode(),
            # Hashed customer ids when the app holds read_customers; a config value overrides detection.
            customer_ids=(conn.config or {}).get("customer_ids"),
        )
    if conn.integration_key == "search_console":
        if (conn.config or {}).get("auth") == "oauth":
            # Connected with a person's Google sign-in: their refresh token is behind secret_ref.
            token: TokenSource = RefreshTokenSource(
                client_id=settings.oidc_client_id,
                client_secret=secrets.get(settings.google_oauth_client_secret_ref),
                refresh_token=secrets.get(conn.secret_ref),
            )
        else:
            # The runtime service account reads the property; nothing is stored behind secret_ref.
            token = gsc_token_source()
        return SearchConsoleConnector(SearchConsoleClient(conn.external_account_id, token))
    if conn.integration_key == "dataforseo":
        config = conn.config or {}
        dfs = DataForSEOClient(secrets.get(str(config["login_ref"])), secrets.get(conn.secret_ref))
        return DataForSEOConnector(
            dfs,
            target_domain=conn.external_account_id,
            keywords=list(config.get("keywords") or []),
            monthly_budget_usd=Decimal(str(config.get("monthly_budget_usd") or DEFAULT_BUDGET_USD)),
        )
    raise UnsupportedIntegration(conn.integration_key)


def gsc_token_source() -> TokenSource:  # pragma: no cover - needs real Google credentials
    return adc_token_source()


def shopify_tokens(conn: IntegrationConnection, secrets: SecretStore) -> TokenProvider:
    """Dev Dashboard apps store their client ID in config and the client secret behind secret_ref;
    legacy custom apps store a long-lived Admin API token behind secret_ref."""
    client_id = (conn.config or {}).get("client_id")
    if client_id:
        return ClientCredentialsToken(
            shop_domain=conn.external_account_id,
            client_id=str(client_id),
            client_secret=secrets.get(conn.secret_ref),
        )
    return StaticToken(secrets.get(conn.secret_ref))


_memory_sink = MemorySink()


def build_sink() -> Sink:
    settings = get_settings()
    if settings.sink == "bigquery":
        return BigQuerySink(project=settings.gcp_project, location=settings.bigquery_location)
    return _memory_sink
