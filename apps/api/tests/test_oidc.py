import time
from types import SimpleNamespace
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from mos.auth.oidc import IdTokenVerifier, InvalidToken

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
CLIENT = "test-client.apps.googleusercontent.com"


def make_verifier() -> IdTokenVerifier:
    v = IdTokenVerifier(
        client_id=CLIENT, jwks_url="https://example.invalid/jwks", allowed_domains=["matrix.in"]
    )
    v._jwks = SimpleNamespace(get_signing_key_from_jwt=lambda _t: SimpleNamespace(key=KEY.public_key()))  # type: ignore[assignment]
    return v


def token(key: Any = KEY, **over: Any) -> str:
    now = int(time.time())
    claims = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT,
        "sub": "123",
        "email": "ana@matrix.in",
        "email_verified": True,
        "hd": "matrix.in",
        "iat": now,
        "exp": now + 600,
        "name": "Ana",
    }
    claims.update(over)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})


def test_valid_token() -> None:
    ident = make_verifier().verify(token())
    assert ident.email == "ana@matrix.in" and ident.subject == "123"


@pytest.mark.parametrize(
    "bad",
    [
        {"aud": "someone-else"},
        {"iss": "https://evil.example"},
        {"exp": int(time.time()) - 3600},
        {"email_verified": False},
        {"hd": None, "email": "ana@gmail.com"},
        {"hd": "evil.com", "email": "x@evil.com"},
        {"hd": "matrix.in", "email": "x@evil.com"},
    ],
)
def test_rejected_claims(bad: dict[str, Any]) -> None:
    with pytest.raises(InvalidToken):
        make_verifier().verify(token(**bad))


def test_wrong_signature_rejected() -> None:
    with pytest.raises(InvalidToken):
        make_verifier().verify(token(key=OTHER))


def test_unconfigured_client_refused() -> None:
    with pytest.raises(InvalidToken):
        IdTokenVerifier(client_id="", jwks_url="x", allowed_domains=["matrix.in"])
