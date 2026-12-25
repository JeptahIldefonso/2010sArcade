"""Bounded LRU write-behind cache + ephemeral guest store for farmville_1.

Zero container disk writes. Guest IDs (`guest_*`) never touch PostgreSQL / CloudSaveStore.
Runs `version.migrate_loaded_save` on every loaded/created save and strips ephemeral `tempId`
fields before persisting JSONB snapshots.
"""

from __future__ import annotations

import copy
import sys
import threading
import time
import uuid
import zlib
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Protocol

from cloud_save_py.store import LeaseConflictError
from engine import timestamp_now
from game_settings import get_farming_number
from items import get_item_by_name
from version import migrate_loaded_save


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
    legacy_uid: int
    data: dict[str, Any]
    dirty: bool = False
    last_access: float = field(default_factory=time.monotonic)


@dataclass
class _GuestEntry:
    guest_id: str
    legacy_uid: int
    data: dict[str, Any]
    last_access: float = field(default_factory=time.monotonic)


def is_guest_id(user_id: str) -> bool:
    return user_id.startswith("guest_")


def _guest_legacy_uid(guest_id: str) -> int:
    return -(1 + (zlib.crc32(guest_id.encode("utf-8")) & 0x3FFFFFFF))


def _strip_temp_ids(save: dict[str, Any]) -> dict[str, Any]:
    """Return a deep copy safe for JSONB persistence without ephemeral client tempIds."""
    snapshot = copy.deepcopy(save)
    objects = snapshot.get("world", {}).get("objectsArray")
    if isinstance(objects, list):
        for obj in objects:
            if isinstance(obj, dict):
                obj.pop("tempId", None)
    return snapshot


def build_starter_village(
    initial_village: dict[str, Any],
    *,
    legacy_uid: int | str,
) -> dict[str, Any]:
    ts_now = timestamp_now()
    uid_str = str(legacy_uid)
    village = copy.deepcopy(initial_village)
    village["version"] = None
    user_info = village.setdefault("userInfo", {})
    player_obj = user_info.setdefault("player", {})
    player_obj["userId"] = uid_str
    village.setdefault("flashHotParams", {})["ZYNGA_USER_ID"] = uid_str
    world = village.setdefault("world", {})
    world["id"] = 1
    world["uid"] = str(uuid.uuid4())
    farm_summary = user_info.setdefault("worldSummaryData", {}).setdefault("farm", {})
    farm_summary["firstLoaded"] = ts_now
    farm_summary["lastLoaded"] = ts_now
    user_info["is_new"] = True
    user_info["firstDay"] = True
    user_info["firstDayTimestamp"] = ts_now

    objects = world.get("objectsArray")
    if isinstance(objects, list):
        for obj in objects:
            if (
                isinstance(obj, dict)
                and obj.get("className") == "Plot"
                and obj.get("state") == "grown"
                and obj.get("itemName")
            ):
                item = get_item_by_name(obj["itemName"])
                if item and item.get("growTime") is not None:
                    grow_days = float(item["growTime"])
                    grow_seconds = (
                        grow_days
                        * get_farming_number("inGameDaySeconds", 86400.0)
                        * get_farming_number("growMultiplier", 1.0)
                    )
                    obj["plantTime"] = int((ts_now - grow_seconds) * 1000)

    migrate_loaded_save(village)
    return village


class SaveManager:
    """Coordinates per-user LRU write-behind caching, lease fencing, and guest TTL memory."""

    def __init__(
        self,
        *,
        store: SaveStoreProtocol | None,
        initial_village: dict[str, Any],
        game_slug: str = "farmville_1",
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
        self._active_holders: dict[str, int] = {}
        self._cloud_cache: OrderedDict[str, _CloudEntry] = OrderedDict()
        self._guest_cache: OrderedDict[str, _GuestEntry] = OrderedDict()

        self._stop_event = threading.Event()
        self._flusher_thread: threading.Thread | None = None
        if start_flusher:
            self._flusher_thread = threading.Thread(
                target=self._flush_loop,
                name=f"{game_slug}-save-flusher",
                daemon=True,
            )
            self._flusher_thread.start()

    @contextmanager
    def acquire_user_lock(self, key: str) -> Iterator[threading.RLock]:
        with self._meta_lock:
            lock = self._user_locks.setdefault(key, threading.RLock())
            self._active_holders[key] = self._active_holders.get(key, 0) + 1
        lock.acquire()
        try:
            yield lock
        finally:
            lock.release()
            with self._meta_lock:
                remaining = self._active_holders.get(key, 1) - 1
                if remaining <= 0:
                    self._active_holders.pop(key, None)
                    self._prune_lock_if_idle_unlocked(key)
                else:
                    self._active_holders[key] = remaining

    def _prune_lock_if_idle_unlocked(self, key: str) -> None:
        if (
            self._active_holders.get(key, 0) == 0
            and key not in self._cloud_cache
            and key not in self._guest_cache
        ):
            self._user_locks.pop(key, None)

    def _collect_evictions_unlocked(self) -> list[tuple[str, _CloudEntry]]:
        evicted: list[tuple[str, _CloudEntry]] = []
        while len(self._cloud_cache) > self._max_users:
            victim_key, victim_entry = self._cloud_cache.popitem(last=False)
            evicted.append((victim_key, victim_entry))
        return evicted

    def _ensure_identity_fields(self, save: dict[str, Any], legacy_uid: int) -> None:
        uid_str = str(legacy_uid)
        save.setdefault("userInfo", {}).setdefault("player", {})["userId"] = uid_str
        save.setdefault("flashHotParams", {})["ZYNGA_USER_ID"] = uid_str

    def open_user_session(
        self,
        user_id: uuid.UUID,
        lease_id: uuid.UUID,
        *,
        claim_lease: bool = True,
    ) -> dict[str, Any]:
        key = str(user_id)
        if self._store is None:
            raise RuntimeError("CloudSaveStore is not configured for authenticated sessions")

        evicted: list[tuple[str, _CloudEntry]] = []
        with self.acquire_user_lock(key):
            with self._meta_lock:
                existing = self._cloud_cache.get(key)
            if existing is not None:
                if existing.lease_id == lease_id:
                    existing.last_access = time.monotonic()
                    with self._meta_lock:
                        self._cloud_cache.move_to_end(key)
                    return existing.data
                if not claim_lease:
                    raise LeaseConflictError("Active tab lease mismatch")
                self._flush_entry_unlocked(existing, raise_on_conflict=False)

            legacy_uid = self._store.get_or_create_profile(user_id)
            record = self._store.load_save(user_id, self._game_slug)
            if record is None:
                save_data = build_starter_village(self._initial_village, legacy_uid=legacy_uid)
                snapshot = _strip_temp_ids(save_data)
                try:
                    self._store.write_save(user_id, self._game_slug, snapshot, lease_id=lease_id)
                except LeaseConflictError:
                    if not claim_lease:
                        raise
                    reloaded = self._store.load_save(user_id, self._game_slug)
                    if reloaded is None:
                        raise
                    save_data = copy.deepcopy(reloaded.save_data)
                    migrate_loaded_save(save_data)
                    self._ensure_identity_fields(save_data, legacy_uid)
                    self._store.claim_lease(user_id, self._game_slug, lease_id)
                else:
                    self._store.maybe_backup_save(
                        user_id,
                        self._game_slug,
                        snapshot,
                        is_session_start=True,
                    )
                dirty = False
            else:
                if (
                    not claim_lease
                    and record.active_lease_id is not None
                    and record.active_lease_id != lease_id
                ):
                    raise LeaseConflictError("Active tab lease mismatch")
                save_data = copy.deepcopy(record.save_data)
                dirty = bool(migrate_loaded_save(save_data))
                self._ensure_identity_fields(save_data, legacy_uid)
                if claim_lease:
                    self._store.claim_lease(user_id, self._game_slug, lease_id)
                    self._store.maybe_backup_save(
                        user_id,
                        self._game_slug,
                        _strip_temp_ids(save_data),
                        is_session_start=True,
                    )

            with self._meta_lock:
                self._cloud_cache[key] = _CloudEntry(
                    user_id=user_id,
                    lease_id=lease_id,
                    legacy_uid=legacy_uid,
                    data=save_data,
                    dirty=dirty,
                )
                self._cloud_cache.move_to_end(key)
                evicted = self._collect_evictions_unlocked()

        for evicted_key, evicted_entry in evicted:
            with self.acquire_user_lock(evicted_key):
                self._flush_entry_unlocked(evicted_entry, raise_on_conflict=False)

        return save_data

    def open_guest_session(self, guest_id: str) -> dict[str, Any]:
        if not is_guest_id(guest_id):
            raise ValueError(f"Guest ID must start with 'guest_', got {guest_id!r}")

        with self.acquire_user_lock(guest_id):
            self.evict_expired_guests()
            with self._meta_lock:
                entry = self._guest_cache.get(guest_id)
                if entry is not None:
                    entry.last_access = time.monotonic()
                    self._guest_cache.move_to_end(guest_id)
                    return entry.data

                legacy_uid = _guest_legacy_uid(guest_id)
                save_data = build_starter_village(self._initial_village, legacy_uid=guest_id)
                self._guest_cache[guest_id] = _GuestEntry(
                    guest_id=guest_id,
                    legacy_uid=legacy_uid,
                    data=save_data,
                )
                self._guest_cache.move_to_end(guest_id)
                while len(self._guest_cache) > self._max_guests:
                    evicted_gid, _ = self._guest_cache.popitem(last=False)
                    self._prune_lock_if_idle_unlocked(evicted_gid)
                return save_data

    def get_legacy_uid(self, key: str) -> int:
        if is_guest_id(key):
            return _guest_legacy_uid(key)
        with self._meta_lock:
            entry = self._cloud_cache.get(key)
            if entry is not None:
                return entry.legacy_uid
        raise KeyError(f"Unknown active session: {key}")

    def evict_expired_guests(self) -> int:
        now = time.monotonic()
        removed = 0
        with self._meta_lock:
            expired = [
                gid
                for gid, entry in self._guest_cache.items()
                if (now - entry.last_access) >= self._guest_ttl_s
                and self._active_holders.get(gid, 0) == 0
            ]
            for gid in expired:
                self._guest_cache.pop(gid, None)
                self._prune_lock_if_idle_unlocked(gid)
                removed += 1
        return removed

    def get_session(
        self,
        key: str,
        *,
        expected_lease_id: uuid.UUID | None = None,
    ) -> dict[str, Any] | None:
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
            if expected_lease_id is not None and cloud_entry.lease_id != expected_lease_id:
                raise LeaseConflictError("Active tab lease mismatch")
            cloud_entry.last_access = time.monotonic()
            self._cloud_cache.move_to_end(key)
            return cloud_entry.data

    def mark_dirty(
        self,
        key: str,
        *,
        expected_lease_id: uuid.UUID | None = None,
    ) -> None:
        if is_guest_id(key):
            with self._meta_lock:
                guest_entry = self._guest_cache.get(key)
                if guest_entry is not None:
                    guest_entry.last_access = time.monotonic()
            return

        with self._meta_lock:
            cloud_entry = self._cloud_cache.get(key)
            if cloud_entry is None:
                raise LeaseConflictError("Active session evicted before flush")
            if expected_lease_id is not None and cloud_entry.lease_id != expected_lease_id:
                raise LeaseConflictError("Active tab lease mismatch")
            cloud_entry.dirty = True
            cloud_entry.last_access = time.monotonic()

    def _flush_entry_unlocked(
        self,
        entry: _CloudEntry,
        *,
        raise_on_conflict: bool = True,
    ) -> bool:
        if not entry.dirty or self._store is None:
            return False
        snapshot = _strip_temp_ids(entry.data)
        try:
            self._store.write_save(
                entry.user_id,
                self._game_slug,
                snapshot,
                lease_id=entry.lease_id,
            )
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
                    self._prune_lock_if_idle_unlocked(cache_key)
            if raise_on_conflict:
                raise
            return False
        entry.dirty = False
        return True

    def flush_user(
        self,
        key: str,
        *,
        expected_lease_id: uuid.UUID | None = None,
    ) -> bool:
        if is_guest_id(key):
            return False
        with self.acquire_user_lock(key):
            with self._meta_lock:
                entry = self._cloud_cache.get(key)
            if entry is None:
                return False
            if expected_lease_id is not None and entry.lease_id != expected_lease_id:
                raise LeaseConflictError("Active tab lease mismatch")
            return self._flush_entry_unlocked(entry, raise_on_conflict=True)

    def flush_all(self) -> int:
        with self._meta_lock:
            keys = list(self._cloud_cache.keys())
        flushed = 0
        for key in keys:
            try:
                if self.flush_user(key):
                    flushed += 1
            except LeaseConflictError:
                continue
        return flushed

    def _flush_loop(self) -> None:
        while not self._stop_event.wait(self._flush_interval_s):
            try:
                self.evict_expired_guests()
                self.flush_all()
            except Exception as exc:  # noqa: BLE001 - keep flusher thread alive
                print(f"[farmville_1] background flush error: {exc}", file=sys.stderr)

    def shutdown(self) -> None:
        self._stop_event.set()
        if self._flusher_thread is not None and self._flusher_thread.is_alive():
            self._flusher_thread.join(timeout=5.0)
        self.flush_all()
