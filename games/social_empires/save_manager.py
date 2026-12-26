"""Bounded LRU write-behind cache + ephemeral guest store for social_empires.

Zero container disk writes. Guest IDs (`guest_*`) never touch PostgreSQL / CloudSaveStore.
"""

from __future__ import annotations

import copy
import random
import sys
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Protocol

from cloud_save_py.store import LeaseConflictError
from engine import timestamp_now
from version import version_code


class SaveStoreProtocol(Protocol):
    def get_or_create_profile(self, user_id: uuid.UUID) -> int: ...
    def load_save(self, user_id: uuid.UUID, game_slug: str) -> Any: ...
    def claim_lease(
        self,
        user_id: uuid.UUID,
        game_slug: str,
        lease_id: uuid.UUID,
    ) -> uuid.UUID: ...
    def write_save(
        self,
        user_id: uuid.UUID,
        game_slug: str,
        save_data: dict[str, Any],
        *,
        lease_id: uuid.UUID | None = None,
    ) -> Any: ...
    def maybe_backup_save(
        self,
        user_id: uuid.UUID,
        game_slug: str,
        save_data: dict[str, Any],
        *,
        is_session_start: bool = False,
    ) -> bool: ...


@dataclass
class _CloudEntry:
    user_id: uuid.UUID
    lease_id: uuid.UUID
    data: dict[str, Any]
    dirty: bool = False
    last_access: float = field(default_factory=time.monotonic)


@dataclass
class _GuestEntry:
    guest_id: str
    data: dict[str, Any]
    last_access: float = field(default_factory=time.monotonic)


def is_guest_id(user_id: str) -> bool:
    return user_id.startswith("guest_")


class SaveManager:
    """Coordinates per-user LRU write-behind caching, lease fencing, and guest TTL memory."""

    def __init__(
        self,
        *,
        store: SaveStoreProtocol | None,
        initial_village: dict[str, Any],
        game_slug: str = "social_empires",
        max_users: int = 256,
        max_guests: int = 512,
        flush_interval_s: float = 30.0,
        guest_ttl_s: float = 1800.0,
        start_flusher: bool = True,
    ) -> None:
        self._store = store
        self._initial_village = initial_village
        self._game_slug = game_slug
        self._max_users = max_users
        self._max_guests = max_guests
        self._flush_interval_s = flush_interval_s
        self._guest_ttl_s = guest_ttl_s

        self._meta_lock = threading.Lock()
        self._user_locks: dict[str, threading.RLock] = {}
        self._cloud_cache: OrderedDict[str, _CloudEntry] = OrderedDict()
        self._guest_cache: OrderedDict[str, _GuestEntry] = OrderedDict()

        self._stop_event = threading.Event()
        self._flusher_thread: threading.Thread | None = None
        if start_flusher:
            self._flusher_thread = threading.Thread(
                target=self._flush_loop,
                name="se-save-flusher",
                daemon=True,
            )
            self._flusher_thread.start()

    def _clone_starter_village(self, pid: str) -> dict[str, Any]:
        village: dict[str, Any] = copy.deepcopy(self._initial_village)
        village["version"] = version_code
        village["playerInfo"]["pid"] = pid
        village["maps"][0]["timestamp"] = timestamp_now()
        village["privateState"]["dartsRandomSeed"] = abs(int((2**16 - 1) * random.random()))
        return village

    def user_lock(self, key: str) -> threading.RLock:
        with self._meta_lock:
            lock = self._user_locks.get(key)
            if lock is None:
                lock = threading.RLock()
                self._user_locks[key] = lock
            return lock

    # ------------------------------------------------------------------
    # Cloud User Sessions (PostgreSQL via CloudSaveStore + LRU cache)
    # ------------------------------------------------------------------

    def open_user_session(
        self,
        user_id: uuid.UUID,
        lease_id: uuid.UUID,
        *,
        claim_lease: bool = True,
    ) -> dict[str, Any]:
        if self._store is None:
            raise RuntimeError("CloudSaveStore is not configured for authenticated sessions")

        key = str(user_id)
        evicted: tuple[str, _CloudEntry] | None = None
        with self.user_lock(key):
            with self._meta_lock:
                existing = self._cloud_cache.get(key)
                if existing is not None and existing.lease_id == lease_id:
                    existing.last_access = time.monotonic()
                    self._cloud_cache.move_to_end(key)
                    return existing.data

            # Load from PostgreSQL (or initialize starter village on first login)
            self._store.get_or_create_profile(user_id)
            record = self._store.load_save(user_id, self._game_slug)
            if record is None:
                village = self._clone_starter_village(key)
                self._store.write_save(user_id, self._game_slug, village, lease_id=lease_id)
                self._store.maybe_backup_save(
                    user_id,
                    self._game_slug,
                    village,
                    is_session_start=True,
                )
            else:
                if (
                    not claim_lease
                    and record.active_lease_id is not None
                    and record.active_lease_id != lease_id
                ):
                    raise LeaseConflictError(
                        f"Stale lease {lease_id} for user {user_id}; "
                        f"active is {record.active_lease_id}"
                    )
                village = copy.deepcopy(record.save_data)
                village.setdefault("playerInfo", {})["pid"] = key
                if claim_lease:
                    self._store.claim_lease(user_id, self._game_slug, lease_id)
                    self._store.maybe_backup_save(
                        user_id,
                        self._game_slug,
                        village,
                        is_session_start=True,
                    )

            with self._meta_lock:
                self._cloud_cache[key] = _CloudEntry(
                    user_id=user_id,
                    lease_id=lease_id,
                    data=village,
                    dirty=False,
                )
                self._cloud_cache.move_to_end(key)
                if len(self._cloud_cache) > self._max_users:
                    evicted = self._cloud_cache.popitem(last=False)

        if evicted is not None:
            # Flush outside `key`'s lock to avoid deadlock while serializing on `evicted[0]`.
            with self.user_lock(evicted[0]):
                self._flush_entry_unlocked(evicted[1], raise_on_conflict=False)

        return village

    # ------------------------------------------------------------------
    # Guest Sessions (Strictly In-Memory, TTL-Evicted, ZERO DB calls)
    # ------------------------------------------------------------------

    def open_guest_session(self, guest_id: str) -> dict[str, Any]:
        if not is_guest_id(guest_id):
            raise ValueError(f"Guest ID must start with 'guest_', got {guest_id!r}")

        with self.user_lock(guest_id):
            self.evict_expired_guests()
            with self._meta_lock:
                entry = self._guest_cache.get(guest_id)
                if entry is not None:
                    entry.last_access = time.monotonic()
                    self._guest_cache.move_to_end(guest_id)
                    return entry.data

                village = self._clone_starter_village(guest_id)
                self._guest_cache[guest_id] = _GuestEntry(guest_id=guest_id, data=village)
                self._guest_cache.move_to_end(guest_id)
                while len(self._guest_cache) > self._max_guests:
                    self._guest_cache.popitem(last=False)
                return village

    def evict_expired_guests(self) -> int:
        now = time.monotonic()
        removed = 0
        with self._meta_lock:
            expired = [
                gid
                for gid, entry in self._guest_cache.items()
                if (now - entry.last_access) >= self._guest_ttl_s
            ]
            for gid in expired:
                self._guest_cache.pop(gid, None)
                removed += 1
        return removed

    # ------------------------------------------------------------------
    # Shared Cache Accessors & Write-Behind Flush
    # ------------------------------------------------------------------

    def get_session(self, key: str) -> dict[str, Any] | None:
        if is_guest_id(key):
            self.evict_expired_guests()
            with self._meta_lock:
                entry = self._guest_cache.get(key)
                if entry is None:
                    return None
                entry.last_access = time.monotonic()
                self._guest_cache.move_to_end(key)
                return entry.data

        with self._meta_lock:
            cloud_entry = self._cloud_cache.get(key)
            if cloud_entry is None:
                return None
            cloud_entry.last_access = time.monotonic()
            self._cloud_cache.move_to_end(key)
            return cloud_entry.data

    def mark_dirty(self, key: str) -> None:
        if is_guest_id(key):
            with self._meta_lock:
                guest_entry = self._guest_cache.get(key)
                if guest_entry is not None:
                    guest_entry.last_access = time.monotonic()
            return

        with self._meta_lock:
            cloud_entry = self._cloud_cache.get(key)
            if cloud_entry is not None:
                cloud_entry.dirty = True
                cloud_entry.last_access = time.monotonic()

    def _flush_entry_unlocked(
        self,
        entry: _CloudEntry,
        *,
        raise_on_conflict: bool = True,
        backup: bool = True,
        copy_snapshot: bool = True,
    ) -> bool:
        if not entry.dirty or self._store is None:
            return False
        snapshot = copy.deepcopy(entry.data) if copy_snapshot else entry.data
        try:
            self._store.write_save(
                entry.user_id,
                self._game_slug,
                snapshot,
                lease_id=entry.lease_id,
            )
            if backup:
                self._store.maybe_backup_save(
                    entry.user_id,
                    self._game_slug,
                    snapshot,
                    is_session_start=False,
                )
        except LeaseConflictError:
            with self._meta_lock:
                cache_key = str(entry.user_id)
                if self._cloud_cache.get(cache_key) is entry:
                    self._cloud_cache.pop(cache_key, None)
            if raise_on_conflict:
                raise
            return False
        entry.dirty = False
        return True

    def flush_user(
        self,
        key: str,
        *,
        backup: bool = True,
        copy_snapshot: bool = True,
    ) -> bool:
        if is_guest_id(key):
            return False
        with self.user_lock(key):
            with self._meta_lock:
                entry = self._cloud_cache.get(key)
            if entry is None:
                return False
            return self._flush_entry_unlocked(
                entry,
                raise_on_conflict=True,
                backup=backup,
                copy_snapshot=copy_snapshot,
            )

    def flush_all(self) -> int:
        with self._meta_lock:
            keys = list(self._cloud_cache.keys())
        flushed = 0
        for key in keys:
            try:
                if self.flush_user(key):
                    flushed += 1
            except LeaseConflictError:
                # Stale tab entry was already evicted inside _flush_entry_unlocked
                continue
        return flushed

    def _flush_loop(self) -> None:
        while not self._stop_event.wait(self._flush_interval_s):
            try:
                self.evict_expired_guests()
                self.flush_all()
            except Exception as exc:  # noqa: BLE001 - keep flusher thread alive on transient errors
                print(f"[social_empires] background flush error: {exc}", file=sys.stderr)

    def shutdown(self) -> None:
        self._stop_event.set()
        if self._flusher_thread is not None and self._flusher_thread.is_alive():
            self._flusher_thread.join(timeout=5.0)
        self.flush_all()
