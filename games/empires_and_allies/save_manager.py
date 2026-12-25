"""Bounded LRU write-behind cache + ephemeral guest store for empires_and_allies.

Replaces upstream local embedded database sessions and msgpack serialization with
PostgreSQL JSONB via `cloud-save-py`. Guest IDs (`guest_*`) remain strictly in-memory.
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
from datetime import datetime, timezone
from typing import Any, Protocol

from cloud_save_py.store import LeaseConflictError

DEFAULT_SAVE_VERSION = "0.08a.2026_12_20"
COMBAT_DAMAGE_VARIANT = 2
_RAND_SEED_W = 5445
_RAND_SEED_Z = 844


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
class BattleContext:
    """JSONB-serializable battle context (replaces upstream msgspec msgpack hook)."""

    map_name: str | None = None
    island: int | None = None
    replaying: bool = False
    kind: str | None = None
    player_fleet: Any = None
    enemy_fleet: Any = None


def encode_for_jsonb(obj: Any) -> Any:
    """Recursively convert custom runtime objects into PostgreSQL JSONB-safe structures."""
    if isinstance(obj, BattleContext):
        return {
            "__type__": "BattleContext",
            "__v__": 1,
            "map_name": obj.map_name,
            "island": obj.island,
            "replaying": obj.replaying,
            "kind": obj.kind,
            "player_fleet": encode_for_jsonb(obj.player_fleet),
            "enemy_fleet": encode_for_jsonb(obj.enemy_fleet),
        }
    if isinstance(obj, dict):
        return {str(k): encode_for_jsonb(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [encode_for_jsonb(item) for item in obj]
    if isinstance(obj, tuple):
        return [encode_for_jsonb(item) for item in obj]
    return obj


def _decode_battle_context(obj: Any) -> Any:
    if isinstance(obj, dict) and obj.get("__type__") == "BattleContext":
        return BattleContext(
            map_name=obj.get("map_name"),
            island=obj.get("island"),
            replaying=bool(obj.get("replaying", False)),
            kind=obj.get("kind"),
            player_fleet=obj.get("player_fleet"),
            enemy_fleet=obj.get("enemy_fleet"),
        )
    return obj


def decode_from_jsonb(obj: Any) -> Any:
    """Restore BattleContext strictly on top-level `battle` / `paused_battles` fields."""
    if not isinstance(obj, dict):
        return obj
    result = dict(obj)
    if "battle" in result:
        result["battle"] = _decode_battle_context(result["battle"])
    paused = result.get("paused_battles")
    if isinstance(paused, dict):
        result["paused_battles"] = {
            k: _decode_battle_context(v) for k, v in paused.items()
        }
    return result


def _guest_legacy_uid(guest_id: str) -> int:
    # Deterministic negative int outside user_profiles.legacy_uid (>= 10_000_000)
    return -(1 + (zlib.crc32(guest_id.encode("utf-8")) & 0x3FFFFFFF))


def build_starter_save(
    initial_island: dict[str, Any],
    *,
    legacy_uid: int,
    neighbors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a fresh Empires & Allies player save matching AcidCaos/raisetheempires schema."""
    now_ts = datetime.now(timezone.utc).timestamp()
    resources = {
        "energy": 25,
        "coins": 5000,
        "oil": 25,
        "wood": 150,
        "aluminum": 1000,
        "copper": 0,
        "gold": 0,
        "iron": 0,
        "uranium": 0,
    }
    user_object: dict[str, Any] = {
        "userInfo": {
            "player": {
                "uid": int(legacy_uid),
                "lastTrackingTimestamp": 0,
                "viralSurfacing": {"seen": [], "counts": {}},
                "crewNeighbors": [],
                "dm_band": None,
                "dm_endTS": None,
                "tutorialProgress": "",
                "xp_multiplier": 1,
                "cp_static": 1,
                "lightningDeals": {},
                "friendFlashSessionInfo": {},
                "m_friendFlashEPBank": 1000,
                "playerResourceType": 3,
                "meetsCriteriaLowWalletOnly": False,
                "newInstallExperiments": None,
                "staticWorkers": 20,
                "staticWorkersCap": 100,
                "expansions": {"data": [0, 0, 0, 0, 805306368, 6291456, 49152, 0, 0, 0, 0]},
                "questTrees": {},
                "questTreeUnlocks": {},
                "questTreeData": {},
                "starredQuests": [],
                "seenQuests": [],
                "megaseriesList": {},
                "questGatesComplete": False,
                "warpSeconds": 0,
                "worldGamesOver": 0,
                "lastLoginTimestamp": 0,
                "RUXStatus": False,
                "RUXQuest": False,
                "RUXDay": 0,
                "RUXInitShow": False,
                "RUXDelta": 0,
                "MFSRewardPoints": 0,
                "MFSRewardClaimed": False,
                "MFSRewardLap": 0,
                "mana": {"value": 100},
                "cash": 15,
                "level": 1,
                "xp": 0,
                "numCashTransactions": 100,
                "cashPurchasedTotal": 1000,
                "transactionLog": [],
                "combatSpecialBits": None,
                "promos": None,
                "autopromo": None,
                "motdMerchHistory": None,
                "motdMerchUnlockHistory": None,
                "lufCodes": None,
                "lufEndDate": 0,
                "lufZRTData": None,
                "lufCodesLevelUnlocked": None,
                "miniGamePlayedTS": 0,
                "bomberFuel": 1000,
                "bombTierReached": 0,
                "miniGameRewardTier": 0,
                "miniGameRewards": [],
                "miniGameTotalFuel": 1500,
                "mgrsData": "",
                "seenFlags": {},
                "motdsViewed": [],
                "motdsAccepted": [],
                "m_mayhemEvents": None,
                "bountyCenter": {"lastActivated": 0, "bountyBonds": 0},
                "energizerRefill": 1000,
                "energiserEventFinished": False,
                "energiserAnimationInitTime": 0,
                "energyDeduct": 0,
                "energizerMax": 1000,
                "energy": 25,
                "energyMax": 25,
                "unlimitedEnergyTS": 0,
                "unlimitedEnergyIndex": 0,
                "lastEnergyCheck": now_ts,
                "ammo": 1234,
                "ammoMax": 2000,
                "options": {"musicDisabled": False, "sfxDisabled": False},
                "socialLevelGood": 100,
                "socialXpGood": 10000,
                "socialLevelBad": 0,
                "socialXpBad": 0,
                "scrap": None,
                "enableIdlePopup": False,
                "enableInterPage": False,
                "enableOnetimePopup": False,
                "alliesUsed": None,
                "storageData": {},
                "inventory": {"items": {"B01": 20}},
                "neighborVisits": {},
                "unlockedUnits": [],
                "unlockedItems": [],
                "unlockedContracts": [],
                "tags": {},
                "consumableUsedByCode": None,
                "treasureVaultOpenTS": 0,
                "watchToEarn": {"dailyWatchCount": 0, "dailyWatchStartTime": 0},
                "userGroups": None,
                "flashFeedTokens": None,
                "lastSurvialModeToaster": 0,
                "clanStatus": None,
                "allianceStorage": None,
                "acceptedAllianceQuests": None,
                "isCIP": False,
                "acceptedGDP": True,
                "acceptedTOS": True,
                "fightMeter": {"lastActivated": 0, "lastInitWeek": 0, "weekInitTarget": 0},
                "fightsPerDay": 1,
                "activeVirals": {},
                "sequentialLogins": 1,
                "mechDailyRewardOffset": 0,
                "world": {"deathMatch": None},
            },
            "worldName": "Rising Empire",
            "titanName": "Titan",
            "isCIP": False,
            "dominanceDefaultFleets": [],
            "bookmarkReward": 0,
            "iconCodes": None,
            "world": {
                "fleets": [],
                "enemies": [],
                "globalFleetId": 0,
                "battleStatus": {},
                "research": {},
                "research2": {"buildingTypesUpgraded": None, "treesUnlocked": None},
                "resourceOrder": ["aluminum", "copper", "gold", "iron", "uranium"],
                "globalObjectId": 10000,
                "sizeX": 200,
                "sizeY": 200,
                "ownerId": 0,
                "randSeedW": _RAND_SEED_W,
                "randSeedZ": _RAND_SEED_Z,
                "unitDropData": {"unclaimedUnits": []},
                "islands": 1,
                "roadData": copy.deepcopy(initial_island.get("roads", [])),
                "objects": copy.deepcopy(initial_island.get("objects", [])),
                "rewardRandSeedW": 484584,
                "rewardRandSeedZ": 7549,
                "ransomRandSeedW": 456647,
                "ransomRandSeedZ": 4546,
                "scrapRandSeedW": 5646,
                "scrapRandSeedZ": 3567,
                "resources": resources,
                "campaign": {"current": "camp001", "active": {}, "mastery": {}},
            },
        },
        "neighbors": copy.deepcopy(neighbors or []),
        "unlockedResource": {"aluminum": 3, "copper": 4, "gold": 5, "iron": 6},
        "showBookmark": True,
        "firstDay": True,
        "survivalMode": None,
        "prisonerInfo": [],
        "pvp": {
            "invaders": {"pve": {"quest": True}},
            "gpInv": None,
            "nAssists": None,
            "immunity": [],
            "notifications": None,
            "pcCapturedNotify": None,
            "pcEscapedNotify": None,
        },
        "autoFilledCrewBuildings": None,
        "numCrewNeighborsDirty": 0,
        "ineligibleGiftRecipients": [],
        "priceTestSettings": {},
        "buyBackSettings": {},
        "DEATHMATCH_FRAG_LIMITS": None,
        "DEATHMATCH_CACHE_TTL": None,
        "DEATHMATCH_OPP_COOLDOWN": None,
        "DEATHMATCH_STANDARD_REWARDS": None,
        "DEATHMATCH_GRAND_REWARDS": None,
        "DEATHMATCH_START_TIME": None,
        "DEATHMATCH_DURATION": None,
        "clansInfo": None,
        "immunityTimeVariant": 0,
        "experiments": {
            "empire_combataicancritical": 2,
            "empire_combat_damage": COMBAT_DAMAGE_VARIANT,
            "empire_decorations_master": 2,
            "empire_doober_pickup": 3,
            "empires_consumable_2": 3,
            "empire_research_shield_upgrade": 2,
            "empires_support_units": 5,
            "empire_buildable_zrig_master": 3,
            "empire_request2_master": 2,
            "empire_mfs_uili": 4,
            "empire_survivalmode3_master": 3,
            "empire_survivalMode_master": 2,
            "empire_survivalmode_enhancements": 2,
            "empire_mech_fight_master": 3,
            "empire_mech_fight_gate_flat": 5,
            "empire_mech_lab_master": 3,
            "empire_titanresearch_master": 2,
            "empire_tier_8": 4,
            "empire_campv2_enabled": 2,
            "empire_campaign_mastery": 2,
            "empire_campaign_2_5": 3,
            "empire_bombingrun_master": 1,
        },
        "completedQuests": [],
        "decorationsInfo": None,
        "treasureVaultHighlights": None,
        "crewSlotCostExperiment": 0,
        "combatAllyGatingVarient": 0,
        "cashOnLevelUpVarient": 0,
        "immunityViralVarient": 0,
        "autopublishFeedVarient": 0,
        "autopublishFeedMessageVarient": 0,
        "publishFeedPermissionVarient": 0,
        "autopublishAllFeedVarient": 0,
        "researchPartsVariantArmy": 0,
        "researchPartsVariantNavy": 0,
        "researchPartsVariantAir": 0,
        "noIntroCineVariant": 2,
        "energyRewardVariant_v2": 0,
        "energyRewardVariant_v3": 0,
        "allyTimeoutVariant": 0,
        "speedUpViralVarient": 0,
        "pricetestEarlyUnitUnlockVariant": 0,
        "starterBundleVariant": 0,
        "meetsCriteriaStarterPack": False,
        "energyRewardModVariant": 0,
        "enhancedProgressBarVariant": 0,
        "epSpendConfirmation": 0,
        "leaderboardsVariant": 0,
        "survivalModeMaster": 0,
        "survivalModeContinueCost": 0,
        "survivalModeCardAccess": 0,
        "INTERSTITIAL_GIFTING_REWARDS": "",
        "FREE_GIFT_PARTS_BUILDING_DATA": "",
        "snid": 0,
        "snuid": 0,
        "visitorHelpRequests": {},
        "LE_DISCOUNT_SALE": 0,
        "LOW_EP_POPUP": None,
        "COMBAT_NO_ENERGY": 0,
        "COMBAT_DOUBLE_XP": 2,
        "COMBAT_HALF_RANSOM": 1,
        "overlaySurveyURL": None,
        "friendBarVarient": 0,
        "requestTracker": {
            "giftRequestSent": {},
            "helpRequestSent": {},
            "crewRequestSent": {},
            "neighborRequestSent": {},
            "repelInvasionRequestSent": {},
            "allianceInviteRequestSent": {},
        },
        "activeRequests": {
            "request_speedup": None,
            "request_buildingpart_send": None,
            "request_crew": None,
            "request_gift_request": None,
            "request_gift_send": None,
            "request_neighbor": None,
            "request_repel_invasion": None,
            "request_alliance_invite": None,
        },
        "activeGiftRequests": [],
        "activeHelpRequests": [],
        "allPendingNeighbors": [],
        "playerAsn": 1,
        "questInitAsn": 1,
        "partsGatherInitAsn": 1,
        "blackmarketItems": None,
        "worldEvents": None,
        "FLASHFEED_EXPIRE_TIME": 0,
        "FB_REQ_PERMS": "gdpr",
    }
    return {
        "user_object": user_object,
        "quests": [],
        "battle": None,
        "paused_battles": {},
        "survival": None,
        "fleets": {},
        "population": 0,
        "market": {},
        "profilePic": None,
        "save_version": DEFAULT_SAVE_VERSION,
        "original_save_version": DEFAULT_SAVE_VERSION,
        "saved_on": now_ts,
    }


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


class SaveManager:
    """Coordinates per-user LRU write-behind caching, lease fencing, and guest TTL memory."""

    def __init__(
        self,
        *,
        store: SaveStoreProtocol | None,
        initial_island: dict[str, Any],
        game_slug: str = "empires_and_allies",
        max_users: int = 256,
        max_guests: int = 512,
        flush_interval_s: float = 30.0,
        guest_ttl_s: float = 1800.0,
        start_flusher: bool = True,
    ) -> None:
        self._store = store
        self._initial_island = initial_island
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
                name="ea-save-flusher",
                daemon=True,
            )
            self._flusher_thread.start()

    def user_lock(self, key: str) -> threading.RLock:
        with self._meta_lock:
            lock = self._user_locks.get(key)
            if lock is None:
                lock = threading.RLock()
                self._user_locks[key] = lock
            return lock

    def _prune_lock_if_idle_unlocked(self, key: str) -> None:
        if (
            self._active_holders.get(key, 0) == 0
            and key not in self._cloud_cache
            and key not in self._guest_cache
        ):
            self._active_holders.pop(key, None)
            self._user_locks.pop(key, None)

    @contextmanager
    def acquire_user_lock(self, key: str) -> Iterator[None]:
        """Acquire a refcounted per-user lock and prune it once idle and uncached."""
        with self._meta_lock:
            lock = self._user_locks.get(key)
            if lock is None:
                lock = threading.RLock()
                self._user_locks[key] = lock
            self._active_holders[key] = self._active_holders.get(key, 0) + 1
        lock.acquire()
        try:
            yield
        finally:
            lock.release()
            with self._meta_lock:
                remaining = self._active_holders.get(key, 1) - 1
                if remaining <= 0:
                    self._active_holders.pop(key, None)
                    self._prune_lock_if_idle_unlocked(key)
                else:
                    self._active_holders[key] = remaining

    def _collect_evictions_unlocked(self) -> list[tuple[str, _CloudEntry]]:
        evictions: list[tuple[str, _CloudEntry]] = []
        if len(self._cloud_cache) <= self._max_users:
            return evictions
        for candidate_key in list(self._cloud_cache.keys()):
            if len(self._cloud_cache) <= self._max_users:
                break
            if self._active_holders.get(candidate_key, 0) > 0:
                continue
            entry = self._cloud_cache.pop(candidate_key)
            evictions.append((candidate_key, entry))
        return evictions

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
        evicted: list[tuple[str, _CloudEntry]] = []
        stale_dirty: _CloudEntry | None = None
        with self.acquire_user_lock(key):
            with self._meta_lock:
                existing = self._cloud_cache.get(key)
                if existing is not None and existing.lease_id == lease_id:
                    existing.last_access = time.monotonic()
                    self._cloud_cache.move_to_end(key)
                    cached_hit = existing
                else:
                    cached_hit = None
                    if existing is not None and existing.dirty:
                        stale_dirty = existing

            if cached_hit is not None:
                if claim_lease:
                    self._store.claim_lease(user_id, self._game_slug, lease_id)
                return cached_hit.data

            if stale_dirty is not None:
                self._flush_entry_unlocked(stale_dirty, raise_on_conflict=False)

            legacy_uid = self._store.get_or_create_profile(user_id)
            record = self._store.load_save(user_id, self._game_slug)
            if record is None:
                save_data = build_starter_save(self._initial_island, legacy_uid=legacy_uid)
                encoded = encode_for_jsonb(save_data)
                try:
                    self._store.write_save(user_id, self._game_slug, encoded, lease_id=lease_id)
                except LeaseConflictError:
                    if not claim_lease:
                        raise
                    reloaded = self._store.load_save(user_id, self._game_slug)
                    if reloaded is None:
                        raise
                    save_data = decode_from_jsonb(copy.deepcopy(reloaded.save_data))
                    self._store.claim_lease(user_id, self._game_slug, lease_id)
                else:
                    self._store.maybe_backup_save(
                        user_id,
                        self._game_slug,
                        encoded,
                        is_session_start=True,
                    )
            else:
                if (
                    not claim_lease
                    and record.active_lease_id is not None
                    and record.active_lease_id != lease_id
                ):
                    raise LeaseConflictError("Active tab lease mismatch")
                save_data = decode_from_jsonb(copy.deepcopy(record.save_data))
                player = (
                    save_data.setdefault("user_object", {})
                    .setdefault("userInfo", {})
                    .setdefault("player", {})
                )
                player["uid"] = int(legacy_uid)
                if claim_lease:
                    self._store.claim_lease(user_id, self._game_slug, lease_id)
                    self._store.maybe_backup_save(
                        user_id,
                        self._game_slug,
                        encode_for_jsonb(save_data),
                        is_session_start=True,
                    )

            with self._meta_lock:
                self._cloud_cache[key] = _CloudEntry(
                    user_id=user_id,
                    lease_id=lease_id,
                    legacy_uid=legacy_uid,
                    data=save_data,
                    dirty=False,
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
                save_data = build_starter_save(self._initial_island, legacy_uid=legacy_uid)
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
        snapshot = encode_for_jsonb(copy.deepcopy(entry.data))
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
                print(f"[empires_and_allies] background flush error: {exc}", file=sys.stderr)

    def shutdown(self) -> None:
        self._stop_event.set()
        if self._flusher_thread is not None and self._flusher_thread.is_alive():
            self._flusher_thread.join(timeout=5.0)
        self.flush_all()
