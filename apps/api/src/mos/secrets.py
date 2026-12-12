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
    from google.api_core import exceptions
    from google.cloud import secretmanager  # imported lazily: only staging/prod need it

    client = secretmanager.SecretManagerServiceClient()
    try:
        return str(client.access_secret_version(name=name).payload.data.decode())
    except (exceptions.NotFound, exceptions.PermissionDenied, exceptions.FailedPrecondition) as e:
        # No version yet, no access, or the version is disabled: say which secret, never its value.
        secret = name.split("/versions/")[0]
        raise SecretNotFound(f"secret {secret} has no readable version") from e


class TokenVault(Protocol):
    """Stores a credential the app obtained itself (e.g. an OAuth refresh token); returns its reference."""

    def add(self, value: str) -> str: ...


class GsmTokenVault:  # pragma: no cover - needs GCP credentials
    def __init__(self, secret: str) -> None:
        self.secret = secret  # projects/<p>/secrets/<id>

    def add(self, value: str) -> str:
        from google.cloud import secretmanager

        client = secretmanager.SecretManagerServiceClient()
        version = client.add_secret_version(
            parent=self.secret, payload=secretmanager.SecretPayload(data=value.encode())
        )
        return f"gsm:{version.name}"


class EnvTokenVault:
    """Dev/test only: keeps values in this process's environment and returns env: references."""

    def add(self, value: str) -> str:
        name = f"MOS_TOKEN_{len([k for k in os.environ if k.startswith('MOS_TOKEN_')]) + 1}"
        os.environ[name] = value
        return f"env:{name}"


def get_token_vault() -> TokenVault:
    s = get_settings()
    if s.gsc_token_secret:
        return GsmTokenVault(s.gsc_token_secret)
    if s.env in ("staging", "prod"):
        raise SecretNotFound("MOS_GSC_TOKEN_SECRET is not configured")
    return EnvTokenVault()


def get_secret_store() -> SecretStore:
    return DefaultSecretStore()
