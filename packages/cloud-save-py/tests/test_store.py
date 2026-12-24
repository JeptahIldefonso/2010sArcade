"""Frozen tests for CloudSaveStore (Slice 1A)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from cloud_save_py.store import (
    BACKUP_INTERVAL,
    CloudSaveStore,
    LeaseConflictError,
    SaveRecord,
)


class _FakeCursor:
    def __init__(self, db: _FakeConnection) -> None:
        self._db = db
        self._fetchone_result: tuple[Any, ...] | None = None
        self.rowcount = 0

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> None:
        self._db.queries.append((sql, params))
        norm = " ".join(sql.split()).lower()
        assert params is not None

        if norm.startswith("insert into public.user_profiles"):
            user_id = str(params[0])
            if user_id not in self._db.profiles:
                self._db.profiles[user_id] = self._db.next_legacy_uid
                self._db.next_legacy_uid += 1
            self._fetchone_result = (self._db.profiles[user_id],)
            self.rowcount = 1
        elif norm.startswith("select legacy_uid from public.user_profiles"):
            user_id = str(params[0])
            uid = self._db.profiles.get(user_id)
            self._fetchone_result = (uid,) if uid is not None else None
        elif norm.startswith("select save_data, active_lease_id, updated_at from public.game_saves"):
            key = (str(params[0]), str(params[1]))
            row = self._db.saves.get(key)
            self._fetchone_result = row if row is not None else None
        elif norm.startswith("insert into public.game_saves"):
            user_id, game_slug, raw_json, lease_id, now = (
                str(params[0]),
                str(params[1]),
                params[2],
                params[3],
                params[4],
            )
            data = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
            key = (user_id, game_slug)
            existing = self._db.saves.get(key)
            if existing is None:
                self._db.saves[key] = (data, lease_id, now)
                self._fetchone_result = (data, lease_id, now)
                self.rowcount = 1
            else:
                _, current_lease, _ = existing
                # Enforce atomic lease fencing matching SQL WHERE clause
                if current_lease is None or current_lease == lease_id:
                    self._db.saves[key] = (data, lease_id, now)
                    self._fetchone_result = (data, lease_id, now)
                    self.rowcount = 1
                else:
                    self._fetchone_result = None
                    self.rowcount = 0
        elif norm.startswith("select created_at from public.game_save_backups"):
            key = (str(params[0]), str(params[1]))
            matching = [b[2] for b in self._db.backups if (b[0], b[1]) == key]
            self._fetchone_result = (max(matching),) if matching else None
        elif norm.startswith("insert into public.game_save_backups"):
            user_id, game_slug, raw_json, created_at = (
                str(params[0]),
                str(params[1]),
                params[2],
                params[3],
            )
            data = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
            self._db.backups.append((user_id, game_slug, created_at, data))
            self.rowcount = 1
        else:
            raise AssertionError(f"Unexpected SQL: {sql}")

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._fetchone_result


class _FakeConnection:
    def __init__(self) -> None:
        self.profiles: dict[str, int] = {}
        self.next_legacy_uid = 10_000_000
        self.saves: dict[tuple[str, str], tuple[dict[str, Any], uuid.UUID | None, datetime]] = {}
        self.backups: list[tuple[str, str, datetime, dict[str, Any]]] = []
        self.queries: list[tuple[str, tuple[Any, ...] | None]] = []
        self.commits = 0

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self)

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        pass


def test_legacy_uid_starts_at_10m_and_is_stable_and_unique() -> None:
    conn = _FakeConnection()
    store = CloudSaveStore(conn)
    u1, u2 = uuid.uuid4(), uuid.uuid4()

    l1 = store.get_or_create_profile(u1)
    l1_again = store.get_or_create_profile(u1)
    l2 = store.get_or_create_profile(u2)

    assert l1 >= 10_000_000
    assert l1 == l1_again
    assert l2 != l1
    assert l2 >= 10_000_000


def test_load_save_returns_none_when_absent() -> None:
    conn = _FakeConnection()
    store = CloudSaveStore(conn)

    assert store.load_save(uuid.uuid4(), "social_empires") is None


def test_atomic_upsert_creates_and_updates_with_matching_lease() -> None:
    conn = _FakeConnection()
    store = CloudSaveStore(conn)
    user_id = uuid.uuid4()
    lease = uuid.uuid4()

    rec1 = store.write_save(user_id, "social_empires", {"food": 700}, lease_id=lease)
    assert isinstance(rec1, SaveRecord)
    assert rec1.save_data == {"food": 700}
    assert rec1.active_lease_id == lease

    rec2 = store.write_save(user_id, "social_empires", {"food": 650}, lease_id=lease)
    assert rec2.save_data == {"food": 650}

    loaded = store.load_save(user_id, "social_empires")
    assert loaded is not None
    assert loaded.save_data == {"food": 650}
    assert loaded.active_lease_id == lease


def test_atomic_upsert_fences_stale_lease() -> None:
    conn = _FakeConnection()
    store = CloudSaveStore(conn)
    user_id = uuid.uuid4()
    active_lease = uuid.uuid4()
    stale_lease = uuid.uuid4()

    store.write_save(user_id, "social_empires", {"coins": 5000}, lease_id=active_lease)

    with pytest.raises(LeaseConflictError):
        store.write_save(user_id, "social_empires", {"coins": 1}, lease_id=stale_lease)

    loaded = store.load_save(user_id, "social_empires")
    assert loaded is not None
    assert loaded.save_data == {"coins": 5000}
    assert loaded.active_lease_id == active_lease


def test_checkpoint_backup_on_session_start_and_after_interval() -> None:
    conn = _FakeConnection()
    store = CloudSaveStore(conn)
    user_id = uuid.uuid4()
    t0 = datetime(2026, 12, 25, 1, 0, 0, tzinfo=timezone.utc)

    # First backup always created (session start)
    assert store.maybe_backup_save(user_id, "social_empires", {"v": 1}, is_session_start=True, now=t0) is True
    assert len(conn.backups) == 1

    # Within 15-min interval, non-session-start skips backup
    t1 = t0 + timedelta(minutes=5)
    assert store.maybe_backup_save(user_id, "social_empires", {"v": 2}, is_session_start=False, now=t1) is False
    assert len(conn.backups) == 1

    # At or after 15-min interval, backup is written
    t2 = t0 + BACKUP_INTERVAL
    assert store.maybe_backup_save(user_id, "social_empires", {"v": 3}, is_session_start=False, now=t2) is True
    assert len(conn.backups) == 2

    # Session start forces backup even within interval
    t3 = t2 + timedelta(seconds=30)
    assert store.maybe_backup_save(user_id, "social_empires", {"v": 4}, is_session_start=True, now=t3) is True
    assert len(conn.backups) == 3


def test_guest_id_rejected_with_zero_db_calls() -> None:
    conn = _FakeConnection()
    store = CloudSaveStore(conn)

    with pytest.raises(ValueError, match="(?i)guest"):
        store.get_or_create_profile("guest_abc123")  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="(?i)guest"):
        store.load_save("guest_abc123", "social_empires")  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="(?i)guest"):
        store.write_save("guest_abc123", "social_empires", {"food": 100}, lease_id=uuid.uuid4())  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="(?i)guest"):
        store.maybe_backup_save("guest_abc123", "social_empires", {"food": 100})  # type: ignore[arg-type]

    assert conn.queries == []
