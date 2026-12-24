"""Asymmetric JWKS verification for Supabase Auth JWTs."""

from __future__ import annotations

import json
import time
import urllib.request
import uuid
from collections.abc import Callable
from typing import Any

import jwt
from jwt.algorithms import ECAlgorithm, RSAAlgorithm

ALLOWED_ALGORITHMS: tuple[str, ...] = ("RS256", "ES256")
JWKSFetcher = Callable[[str], dict[str, Any]]


class AuthError(Exception):
    """Raised when a Supabase JWT fails verification."""


def _default_jwks_fetcher(url: str) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=5) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise AuthError("JWKS response must be a JSON object")
    return payload


def _parse_jwk(jwk: dict[str, Any]) -> Any:
    kty = jwk.get("kty")
    raw = json.dumps(jwk)
    if kty == "RSA":
        return RSAAlgorithm.from_jwk(raw)
    if kty == "EC":
        return ECAlgorithm.from_jwk(raw)
    return None


class JWKSVerifier:
    """Verify Supabase JWTs against `<SUPABASE_URL>/auth/v1/.well-known/jwks.json`.

    Only asymmetric algorithms (RS256, ES256) are accepted. Symmetric HS256 and
    `none` tokens are always rejected.
    """

    def __init__(
        self,
        supabase_url: str,
        *,
        audience: str = "authenticated",
        cache_ttl: float = 300.0,
        fetcher: JWKSFetcher | None = None,
    ) -> None:
        base = supabase_url.rstrip("/")
        self._issuer = f"{base}/auth/v1"
        self._jwks_url = f"{self._issuer}/.well-known/jwks.json"
        self._audience = audience
        self._cache_ttl = cache_ttl
        self._fetcher = fetcher or _default_jwks_fetcher
        self._keys_by_kid: dict[str, Any] = {}
        self._fetched_at: float | None = None

    def _refresh_jwks(self) -> None:
        try:
            jwks = self._fetcher(self._jwks_url)
        except Exception as exc:
            raise AuthError(f"Failed to fetch JWKS: {exc}") from exc

        raw_keys = jwks.get("keys")
        if not isinstance(raw_keys, list):
            raise AuthError("JWKS payload missing 'keys' list")

        parsed: dict[str, Any] = {}
        for entry in raw_keys:
            if not isinstance(entry, dict):
                continue
            kid = entry.get("kid")
            if not isinstance(kid, str) or not kid:
                continue
            key_obj = _parse_jwk(entry)
            if key_obj is not None:
                parsed[kid] = key_obj

        self._keys_by_kid = parsed
        self._fetched_at = time.monotonic()

    def _get_signing_key(self, kid: str) -> Any:
        now = time.monotonic()
        cache_expired = self._fetched_at is None or (now - self._fetched_at) >= self._cache_ttl
        if cache_expired or kid not in self._keys_by_kid:
            self._refresh_jwks()

        key = self._keys_by_kid.get(kid)
        if key is None:
            raise AuthError(f"Unknown signing key id: {kid!r}")
        return key

    def verify(self, token: str) -> uuid.UUID:
        """Verify a JWT and return its authenticated user `sub` UUID."""
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise AuthError(f"Malformed JWT header: {exc}") from exc

        alg = header.get("alg")
        if alg not in ALLOWED_ALGORITHMS:
            raise AuthError(f"Disallowed JWT algorithm: {alg!r}")

        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise AuthError("JWT header missing 'kid'")

        key = self._get_signing_key(kid)

        try:
            claims = jwt.decode(
                token,
                key=key,
                algorithms=list(ALLOWED_ALGORITHMS),
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["sub", "exp", "aud", "iss"]},
            )
        except jwt.PyJWTError as exc:
            raise AuthError(f"JWT verification failed: {exc}") from exc

        sub = claims.get("sub")
        if not isinstance(sub, str):
            raise AuthError("JWT 'sub' claim must be a string")

        try:
            return uuid.UUID(sub)
        except ValueError as exc:
            raise AuthError(f"JWT 'sub' claim is not a valid UUID: {sub!r}") from exc
