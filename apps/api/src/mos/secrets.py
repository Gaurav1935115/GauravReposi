"""Secret resolution. The database stores only a `secret_ref`; this module turns it into a value.

- `env:NAME`  → environment variable (local dev and CI only; refused in staging/prod)
- `gsm:projects/<p>/secrets/<name>/versions/<v>` → Google Secret Manager
"""

import os
import time
from typing import Protocol

from mos.config import get_settings


class SecretNotFound(Exception):
    pass


class SecretStore(Protocol):
    def get(self, ref: str) -> str: ...


class DefaultSecretStore:
    def get(self, ref: str) -> str:
        scheme, _, name = ref.partition(":")
        if scheme == "env":
            if get_settings().env in ("staging", "prod"):
                raise SecretNotFound("env: secrets are not allowed in staging/prod")
            value = os.environ.get(name)
            if not value:
                raise SecretNotFound(f"env secret {name} not set")
            return value
        if scheme == "gsm":
            return _gsm_access(name)
        raise SecretNotFound(f"unsupported secret scheme {scheme!r}")


CACHE_SECONDS = 300  # a new secret version (e.g. a rotated password) is picked up within 5 minutes
_cache: dict[str, tuple[float, str]] = {}


def _gsm_access(name: str) -> str:
    hit = _cache.get(name)
    now = time.monotonic()
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = _gsm_fetch(name)
    _cache[name] = (now, value)
    return value


def _gsm_fetch(name: str) -> str:  # pragma: no cover - needs GCP credentials
    from google.cloud import secretmanager  # imported lazily: only staging/prod need it

    client = secretmanager.SecretManagerServiceClient()
    return str(client.access_secret_version(name=name).payload.data.decode())


def get_secret_store() -> SecretStore:
    return DefaultSecretStore()
