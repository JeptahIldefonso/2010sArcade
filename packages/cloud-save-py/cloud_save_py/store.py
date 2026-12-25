"""PostgreSQL cloud-save adapter with lease fencing and checkpoint backups."""

from __future__ import annotations

import json
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

BACKUP_INTERVAL = timedelta(minutes=15)


class LeaseConflictError(RuntimeError):
    """Raised when a save write is fenced by a newer active tab lease."""


class CursorProtocol(Protocol):
    def __enter__(self) -> CursorProtocol: ...
    def __exit__(self, *args: object) -> Any: ...
    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> Any: ...
    def fetchone(self) -> tuple[Any, ...] | None: ...


class ConnectionProtocol(Protocol):
    def cursor(self) -> CursorProtocol: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...


@dataclass(frozen=True)
class SaveRecord:
    user_id: uuid.UUID
    game_slug: str
    save_data: dict[str, Any]
    active_lease_id: uuid.UUID | None
    updated_at: datetime


def _require_user_uuid(user_id: uuid.UUID | str) -> uuid.UUID:
    if isinstance(user_id, str):
        if user_id.startswith("guest_"):
            raise ValueError("Guest IDs are strictly ephemeral and cannot access PostgreSQL")
        return uuid.UUID(user_id)
    return user_id


def _utc_now(now: datetime | None) -> datetime:
    return now if now is not None else datetime.now(timezone.utc)


def _decode_json(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        decoded = json.loads(raw)
        if isinstance(decoded, dict):
            return decoded
    raise TypeError(f"Expected JSON object for save_data, got {type(raw).__name__}")


class CloudSaveStore:
    """Thin DB-API 2.0 adapter for `user_profiles`, `game_saves`, and `game_save_backups`."""

    def __init__(self, conn: ConnectionProtocol) -> None:
        self._conn = conn
        self._conn_lock = threading.RLock()

    def get_or_create_profile(self, user_id: uuid.UUID) -> int:
        uid = _require_user_uuid(user_id)
        with self._conn_lock:
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.user_profiles (user_id)
                    VALUES (%s)
                    ON CONFLICT (user_id) DO NOTHING
                    RETURNING legacy_uid
                    """,
                    (str(uid),),
                )
                row = cur.fetchone()
                if row is None:
                    cur.execute(
                        """
                        SELECT legacy_uid FROM public.user_profiles
                        WHERE user_id = %s
                        """,
                        (str(uid),),
                    )
                    row = cur.fetchone()
            self._conn.commit()
        if row is None:
            raise RuntimeError(f"Failed to load or create profile for user {uid}")
        return int(row[0])

    def load_save(self, user_id: uuid.UUID, game_slug: str) -> SaveRecord | None:
        uid = _require_user_uuid(user_id)
        with self._conn_lock:
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT save_data, active_lease_id, updated_at
                    FROM public.game_saves
                    WHERE user_id = %s AND game_slug = %s
                    """,
                    (str(uid), game_slug),
                )
                row = cur.fetchone()
            self._conn.commit()
        if row is None:
            return None
        lease_raw = row[1]
        lease = uuid.UUID(str(lease_raw)) if lease_raw is not None else None
        return SaveRecord(
            user_id=uid,
            game_slug=game_slug,
            save_data=_decode_json(row[0]),
            active_lease_id=lease,
            updated_at=row[2],
        )

    def claim_lease(
        self,
        user_id: uuid.UUID,
        game_slug: str,
        lease_id: uuid.UUID,
        *,
        now: datetime | None = None,
    ) -> uuid.UUID:
        """Atomically claim `active_lease_id` for a newly opened tab, fencing stale tabs."""
        uid = _require_user_uuid(user_id)
        timestamp = _utc_now(now)
        with self._conn_lock:
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE public.game_saves
                    SET active_lease_id = %s,
                        updated_at = %s
                    WHERE user_id = %s AND game_slug = %s
                    RETURNING active_lease_id
                    """,
                    (lease_id, timestamp, str(uid), game_slug),
                )
                cur.fetchone()
            self._conn.commit()
        return lease_id

    def write_save(
        self,
        user_id: uuid.UUID,
        game_slug: str,
        save_data: dict[str, Any],
        *,
        lease_id: uuid.UUID | None = None,
        now: datetime | None = None,
    ) -> SaveRecord:
        uid = _require_user_uuid(user_id)
        timestamp = _utc_now(now)
        payload = json.dumps(save_data, allow_nan=False)
        with self._conn_lock:
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.game_saves
                        (user_id, game_slug, save_data, active_lease_id, updated_at)
                    VALUES (%s, %s, %s::jsonb, %s, %s)
                    ON CONFLICT (user_id, game_slug) DO UPDATE
                    SET save_data = EXCLUDED.save_data,
                        active_lease_id = EXCLUDED.active_lease_id,
                        updated_at = EXCLUDED.updated_at
                    WHERE public.game_saves.active_lease_id IS NULL
                       OR public.game_saves.active_lease_id = EXCLUDED.active_lease_id
                    RETURNING save_data, active_lease_id, updated_at
                    """,
                    (str(uid), game_slug, payload, lease_id, timestamp),
                )
                row = cur.fetchone()
            if row is None:
                self._conn.rollback()
                raise LeaseConflictError(
                    f"Stale lease for user {uid} on game {game_slug!r}"
                )
            self._conn.commit()
        lease_raw = row[1]
        active_lease = uuid.UUID(str(lease_raw)) if lease_raw is not None else None
        return SaveRecord(
            user_id=uid,
            game_slug=game_slug,
            save_data=_decode_json(row[0]),
            active_lease_id=active_lease,
            updated_at=row[2],
        )

    def maybe_backup_save(
        self,
        user_id: uuid.UUID,
        game_slug: str,
        save_data: dict[str, Any],
        *,
        is_session_start: bool = False,
        now: datetime | None = None,
    ) -> bool:
        uid = _require_user_uuid(user_id)
        timestamp = _utc_now(now)
        with self._conn_lock:
            with self._conn.cursor() as cur:
                if not is_session_start:
                    cur.execute(
                        """
                        SELECT created_at FROM public.game_save_backups
                        WHERE user_id = %s AND game_slug = %s
                        ORDER BY created_at DESC
                        LIMIT 1
                        """,
                        (str(uid), game_slug),
                    )
                    row = cur.fetchone()
                    if row is not None and (timestamp - row[0]) < BACKUP_INTERVAL:
                        return False

                cur.execute(
                    """
                    INSERT INTO public.game_save_backups (user_id, game_slug, save_data, created_at)
                    VALUES (%s, %s, %s::jsonb, %s)
                    """,
                    (str(uid), game_slug, json.dumps(save_data, allow_nan=False), timestamp),
                )
            self._conn.commit()
        return True
