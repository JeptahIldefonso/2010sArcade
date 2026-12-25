"""Same-origin `arcade_session` cookie verification for 2010s Arcade backends."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any, Literal

SESSION_COOKIE_NAME = "arcade_session"
SESSION_TTL_SECONDS = 60 * 60 * 24  # 24h sliding window

_HEX_64_RE = re.compile(r"^[0-9a-f]{64}\Z", re.IGNORECASE)
_GUEST_ID_RE = re.compile(r"^guest_[0-9a-f]{24,}\Z")


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Disallowed JSON constant: {token}")


class SessionAuthError(PermissionError):
    """Raised when the `arcade_session` cookie is missing, malformed, tampered, or expired."""


@dataclass(frozen=True)
class UserSession:
    mode: Literal["user"]
    user_id: uuid.UUID
    lease_id: uuid.UUID
    exp: int


@dataclass(frozen=True)
class GuestSession:
    mode: Literal["guest"]
    guest_id: str
    exp: int


VerifiedSession = UserSession | GuestSession


def _parse_secret_key(secret_key_hex: str | None = None) -> bytes:
    raw = secret_key_hex if secret_key_hex is not None else os.environ.get("APP_SECRET_KEY", "")
    if not _HEX_64_RE.fullmatch(raw):
        raise SessionAuthError("APP_SECRET_KEY must be a 64-character hex string (256-bit key)")
    return bytes.fromhex(raw)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def verify_session_token(
    token: str | None,
    *,
    secret_key_hex: str | None = None,
    at_seconds: int | None = None,
) -> VerifiedSession:
    if not token or not isinstance(token, str):
        raise SessionAuthError("Missing session cookie")

    parts = token.split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise SessionAuthError("Malformed session token")

    encoded_payload, provided_sig = parts
    key = _parse_secret_key(secret_key_hex)
    expected_sig = _b64url_encode(
        hmac.new(key, encoded_payload.encode("utf-8"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise SessionAuthError("Invalid session signature")

    try:
        parsed = json.loads(
            _b64url_decode(encoded_payload).decode("utf-8"),
            parse_constant=_reject_json_constant,
        )
    except (ValueError, UnicodeDecodeError) as exc:
        raise SessionAuthError("Invalid session payload") from exc

    if not isinstance(parsed, dict):
        raise SessionAuthError("Session payload must be an object")

    exp = parsed.get("exp")
    now = int(time.time()) if at_seconds is None else at_seconds
    if not isinstance(exp, int) or isinstance(exp, bool) or exp < now:
        raise SessionAuthError("Session expired")

    mode = parsed.get("mode")
    if mode == "user":
        raw_user_id = parsed.get("userId")
        raw_lease_id = parsed.get("leaseId")
        if not isinstance(raw_user_id, str) or not isinstance(raw_lease_id, str):
            raise SessionAuthError("Missing userId or leaseId")
        try:
            user_uuid = uuid.UUID(raw_user_id)
            lease_uuid = uuid.UUID(raw_lease_id)
        except ValueError as exc:
            raise SessionAuthError("Invalid UUID in session token") from exc
        return UserSession(mode="user", user_id=user_uuid, lease_id=lease_uuid, exp=int(exp))

    if mode == "guest":
        guest_id = parsed.get("guestId")
        if not isinstance(guest_id, str) or not _GUEST_ID_RE.fullmatch(guest_id):
            raise SessionAuthError("Invalid guestId in session token")
        return GuestSession(mode="guest", guest_id=guest_id, exp=int(exp))

    raise SessionAuthError("Unknown session mode")


def sign_session_token(
    session: VerifiedSession,
    *,
    secret_key_hex: str | None = None,
    at_seconds: int | None = None,
) -> str:
    now = int(time.time()) if at_seconds is None else at_seconds
    exp = now + SESSION_TTL_SECONDS
    payload: dict[str, object]
    if session.mode == "user":
        payload = {
            "mode": "user",
            "userId": str(session.user_id),
            "leaseId": str(session.lease_id),
            "exp": exp,
        }
    else:
        payload = {
            "mode": "guest",
            "guestId": session.guest_id,
            "exp": exp,
        }
    key = _parse_secret_key(secret_key_hex)
    encoded_payload = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = _b64url_encode(
        hmac.new(key, encoded_payload.encode("utf-8"), hashlib.sha256).digest()
    )
    return f"{encoded_payload}.{signature}"


def build_session_cookie_header(
    signed_token: str,
    max_age_seconds: int = SESSION_TTL_SECONDS,
) -> str:
    return "; ".join(
        [
            f"{SESSION_COOKIE_NAME}={signed_token}",
            "HttpOnly",
            "SameSite=Lax",
            "Secure",
            "Path=/",
            f"Max-Age={max_age_seconds}",
        ]
    )
