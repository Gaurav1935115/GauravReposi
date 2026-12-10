"""Google Workspace ID-token verification (decision D5).

The browser obtains an ID token from Google Identity Services and posts it to
/api/v1/auth/google. We verify signature (JWKS), issuer, audience, expiry, verified
email and Workspace domain before any session is created.
"""

from dataclasses import dataclass
from typing import Any

import jwt
from jwt import PyJWKClient

GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")


class InvalidToken(Exception):
    pass


@dataclass(frozen=True)
class Identity:
    subject: str
    email: str
    name: str
    hosted_domain: str


class IdTokenVerifier:
    def __init__(
        self,
        *,
        client_id: str,
        jwks_url: str,
        allowed_domains: list[str],
        issuers: tuple[str, ...] = GOOGLE_ISSUERS,
    ) -> None:
        if not client_id:
            raise InvalidToken("OIDC client id is not configured")
        self.client_id = client_id
        self.allowed_domains = {d.lower() for d in allowed_domains}
        self.issuers = issuers
        self._jwks = PyJWKClient(jwks_url, cache_keys=True, lifespan=3600)

    def verify(self, token: str) -> Identity:
        try:
            key = self._jwks.get_signing_key_from_jwt(token).key
            claims: dict[str, Any] = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                audience=self.client_id,
                options={"require": ["exp", "iat", "iss", "sub", "aud"]},
                leeway=30,
            )
        except jwt.PyJWTError as e:
            raise InvalidToken(str(e)) from e
        if claims.get("iss") not in self.issuers:
            raise InvalidToken("issuer not allowed")
        if claims.get("email_verified") is not True:
            raise InvalidToken("email not verified")
        email = str(claims.get("email", "")).lower()
        hd = str(claims.get("hd", "")).lower()
        # `hd` is only present for Workspace accounts; consumer Gmail accounts are refused.
        if not self.allowed_domains or hd not in self.allowed_domains or not email.endswith("@" + hd):
            raise InvalidToken("account domain not allowed")
        return Identity(
            subject=str(claims["sub"]), email=email, name=str(claims.get("name", "")), hosted_domain=hd
        )
