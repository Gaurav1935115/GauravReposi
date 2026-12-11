"""Build a connector and sink for a stored connection."""

from mos.config import get_settings
from mos.connectors.base import BaseConnector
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
            shop_domain=conn.external_account_id, access_token=secrets.get(conn.secret_ref)
        )
        return ShopifyConnector(client, pii_key=settings.pii_hash_key.get_secret_value().encode())
    raise UnsupportedIntegration(conn.integration_key)


_memory_sink = MemorySink()


def build_sink() -> Sink:
    settings = get_settings()
    if settings.sink == "bigquery":
        return BigQuerySink(project=settings.gcp_project, location=settings.bigquery_location)
    return _memory_sink
