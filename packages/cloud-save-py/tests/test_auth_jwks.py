"""Frozen tests for Supabase asymmetric JWKS verification (Slice 1A)."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt.algorithms import ECAlgorithm, RSAAlgorithm

from cloud_save_py.auth import AuthError, JWKSVerifier

SUPABASE_URL = "https://example.supabase.co"
ISSUER = f"{SUPABASE_URL}/auth/v1"
AUDIENCE = "authenticated"


def _make_rsa_key(kid: str = "rsa-key-1") -> tuple[Any, dict[str, Any]]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    jwk["kid"] = kid
    jwk["use"] = "sig"
    jwk["alg"] = "RS256"
    return private_key, jwk


def _make_ec_key(kid: str = "ec-key-1") -> tuple[Any, dict[str, Any]]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwk = json.loads(ECAlgorithm.to_jwk(private_key.public_key()))
    jwk["kid"] = kid
    jwk["use"] = "sig"
    jwk["alg"] = "ES256"
    return private_key, jwk


def _sign_token(
    key: Any,
    alg: str,
    kid: str | None = None,
    sub: str | None = None,
    aud: str = AUDIENCE,
    iss: str = ISSUER,
    exp_offset: int = 3600,
) -> str:
    now = int(time.time())
    payload = {
        "sub": sub or str(uuid.uuid4()),
        "aud": aud,
        "iss": iss,
        "iat": now,
        "exp": now + exp_offset,
    }
    headers: dict[str, str] = {}
    if kid is not None:
        headers["kid"] = kid
    return jwt.encode(payload, key, algorithm=alg, headers=headers)


class _FakeJWKSFetcher:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = responses
        self.calls = 0

    def __call__(self, url: str) -> dict[str, Any]:
        assert url == f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json"
        idx = min(self.calls, len(self._responses) - 1)
        self.calls += 1
        return self._responses[idx]


def test_valid_rs256_token_returns_sub_uuid() -> None:
    priv, jwk = _make_rsa_key("rsa-1")
    user_id = str(uuid.uuid4())
    fetcher = _FakeJWKSFetcher([{"keys": [jwk]}])
    verifier = JWKSVerifier(SUPABASE_URL, fetcher=fetcher)

    token = _sign_token(priv, "RS256", kid="rsa-1", sub=user_id)
    assert verifier.verify(token) == uuid.UUID(user_id)
    assert fetcher.calls == 1


def test_valid_es256_token_returns_sub_uuid() -> None:
    priv, jwk = _make_ec_key("ec-1")
    user_id = str(uuid.uuid4())
    fetcher = _FakeJWKSFetcher([{"keys": [jwk]}])
    verifier = JWKSVerifier(SUPABASE_URL, fetcher=fetcher)

    token = _sign_token(priv, "ES256", kid="ec-1", sub=user_id)
    assert verifier.verify(token) == uuid.UUID(user_id)
    assert fetcher.calls == 1


def test_rejects_hs256_symmetric_token() -> None:
    _, jwk = _make_rsa_key("rsa-1")
    fetcher = _FakeJWKSFetcher([{"keys": [jwk]}])
    verifier = JWKSVerifier(SUPABASE_URL, fetcher=fetcher)

    token = _sign_token("super-secret-symmetric-key-1234567890", "HS256", kid="rsa-1")
    with pytest.raises(AuthError):
        verifier.verify(token)


def test_rejects_alg_none_token() -> None:
    _, jwk = _make_rsa_key("rsa-1")
    fetcher = _FakeJWKSFetcher([{"keys": [jwk]}])
    verifier = JWKSVerifier(SUPABASE_URL, fetcher=fetcher)

    payload = {
        "sub": str(uuid.uuid4()),
        "aud": AUDIENCE,
        "iss": ISSUER,
        "exp": int(time.time()) + 3600,
    }
    token = jwt.encode(payload, None, algorithm="none")
    with pytest.raises(AuthError):
        verifier.verify(token)


def test_rejects_expired_token() -> None:
    priv, jwk = _make_rsa_key("rsa-1")
    fetcher = _FakeJWKSFetcher([{"keys": [jwk]}])
    verifier = JWKSVerifier(SUPABASE_URL, fetcher=fetcher)

    token = _sign_token(priv, "RS256", kid="rsa-1", exp_offset=-60)
    with pytest.raises(AuthError):
        verifier.verify(token)


def test_rejects_wrong_audience() -> None:
    priv, jwk = _make_rsa_key("rsa-1")
    fetcher = _FakeJWKSFetcher([{"keys": [jwk]}])
    verifier = JWKSVerifier(SUPABASE_URL, fetcher=fetcher)

    token = _sign_token(priv, "RS256", kid="rsa-1", aud="wrong-aud")
    with pytest.raises(AuthError):
        verifier.verify(token)


def test_rejects_wrong_issuer() -> None:
    priv, jwk = _make_rsa_key("rsa-1")
    fetcher = _FakeJWKSFetcher([{"keys": [jwk]}])
    verifier = JWKSVerifier(SUPABASE_URL, fetcher=fetcher)

    token = _sign_token(priv, "RS256", kid="rsa-1", iss="https://evil.example/auth/v1")
    with pytest.raises(AuthError):
        verifier.verify(token)


def test_rejects_bad_signature() -> None:
    _, jwk = _make_rsa_key("rsa-1")
    other_priv, _ = _make_rsa_key("rsa-1")
    fetcher = _FakeJWKSFetcher([{"keys": [jwk]}])
    verifier = JWKSVerifier(SUPABASE_URL, fetcher=fetcher)

    token = _sign_token(other_priv, "RS256", kid="rsa-1")
    with pytest.raises(AuthError):
        verifier.verify(token)


def test_unknown_kid_triggers_jwks_refresh() -> None:
    priv1, jwk1 = _make_rsa_key("kid-old")
    priv2, jwk2 = _make_rsa_key("kid-new")
    fetcher = _FakeJWKSFetcher([{"keys": [jwk1]}, {"keys": [jwk1, jwk2]}])
    verifier = JWKSVerifier(SUPABASE_URL, fetcher=fetcher)

    user1 = str(uuid.uuid4())
    user2 = str(uuid.uuid4())
    assert verifier.verify(_sign_token(priv1, "RS256", kid="kid-old", sub=user1)) == uuid.UUID(user1)
    assert fetcher.calls == 1

    # Second token uses a rotated key -> triggers refresh once
    assert verifier.verify(_sign_token(priv2, "RS256", kid="kid-new", sub=user2)) == uuid.UUID(user2)
    assert fetcher.calls == 2


def test_caches_jwks_for_known_kid() -> None:
    priv, jwk = _make_rsa_key("kid-1")
    fetcher = _FakeJWKSFetcher([{"keys": [jwk]}])
    verifier = JWKSVerifier(SUPABASE_URL, fetcher=fetcher)

    token = _sign_token(priv, "RS256", kid="kid-1")
    verifier.verify(token)
    verifier.verify(token)
    assert fetcher.calls == 1


def test_rejects_non_uuid_sub() -> None:
    priv, jwk = _make_rsa_key("rsa-1")
    fetcher = _FakeJWKSFetcher([{"keys": [jwk]}])
    verifier = JWKSVerifier(SUPABASE_URL, fetcher=fetcher)

    token = _sign_token(priv, "RS256", kid="rsa-1", sub="guest_12345")
    with pytest.raises(AuthError):
        verifier.verify(token)
