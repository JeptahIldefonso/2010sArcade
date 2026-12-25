"""Read-only static allies + SaveManager delegation for empires_and_allies.

Replaces upstream local embedded database persistence, global `get_saves()` scans,
and cross-user `store_session()` mutations.
"""

from __future__ import annotations

import copy
import json
import os
import threading
import uuid
from datetime import datetime, timezone
from functools import reduce
from typing import Any

from bundle import ALLIES_DIR
from save_manager import SaveManager, is_guest_id

__initial_island: dict[str, Any] = {"objects": [], "roads": []}
__allies: dict[str, dict[str, Any]] = {}
__manager: SaveManager | None = None


class InvalidSaveException(Exception):
    """Raised when a loaded save fails basic structural validation."""


def _load_static_read_only_data() -> None:
    global __initial_island, __allies
    initial_path = os.path.join(ALLIES_DIR, "initial-island.json")
    if os.path.isfile(initial_path):
        with open(initial_path, encoding="utf-8") as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            __initial_island = loaded

    loaded_allies: dict[str, dict[str, Any]] = {}
    if os.path.isdir(ALLIES_DIR):
        for filename in sorted(os.listdir(ALLIES_DIR)):
            if filename == "initial-island.json" or not filename.endswith("island.json"):
                continue
            with open(os.path.join(ALLIES_DIR, filename), encoding="utf-8") as fh:
                ally = json.load(fh)
            if not isinstance(ally, dict):
                continue
            info = ally.get("info")
            friend = ally.get("friend")
            raw_uid = (info or {}).get("uid") if isinstance(info, dict) else None
            if raw_uid is None and isinstance(friend, dict):
                raw_uid = friend.get("uid")
            if raw_uid is not None:
                loaded_allies[str(raw_uid)] = ally
    __allies = loaded_allies


_load_static_read_only_data()


def get_initial_island() -> dict[str, Any]:
    return copy.deepcopy(__initial_island)


def get_allies() -> dict[str, dict[str, Any]]:
    return __allies


def get_allies_friend() -> list[dict[str, Any]]:
    return [
        copy.deepcopy(ally["friend"])
        for ally in __allies.values()
        if isinstance(ally.get("friend"), dict) and ally.get("neighbor")
    ]


def get_suggested_friends() -> list[dict[str, Any]]:
    return [
        copy.deepcopy(ally["friend"])
        for ally in __allies.values()
        if isinstance(ally.get("friend"), dict) and not ally.get("neighbor")
    ]


def get_allies_id() -> list[Any]:
    return [
        ally["appFriendId"]
        for ally in __allies.values()
        if ally.get("appFriendId") is not None
    ]


def get_allies_info() -> list[dict[str, Any]]:
    return [
        copy.deepcopy(ally["info"])
        for ally in __allies.values()
        if isinstance(ally.get("info"), dict) and ally.get("neighbor")
    ]


def configure_save_manager(manager: SaveManager) -> None:
    global __manager
    __manager = manager


def get_save_manager() -> SaveManager:
    global __manager
    if __manager is None:
        __manager = SaveManager(
            store=None,
            initial_island=__initial_island,
            start_flusher=False,
        )
    return __manager


def user_lock(userid: str) -> threading.RLock:
    return get_save_manager().user_lock(userid)


def open_user_session(
    user_id: uuid.UUID,
    lease_id: uuid.UUID,
    *,
    claim_lease: bool = True,
) -> dict[str, Any]:
    return get_save_manager().open_user_session(user_id, lease_id, claim_lease=claim_lease)


def open_guest_session(guest_id: str) -> dict[str, Any]:
    return get_save_manager().open_guest_session(guest_id)


def session(user_key: str) -> dict[str, Any] | None:
    return get_save_manager().get_session(user_key)


def save_session(user_key: str) -> None:
    """Marks the user's cached empire dirty for write-behind flush (zero disk writes)."""
    get_save_manager().mark_dirty(user_key)


def get_saves() -> list[dict[str, Any]]:
    """Multi-user invariant: never scan or expose other players' live saves."""
    return []


def store_session(_save: dict[str, Any]) -> None:
    """Multi-user invariant: cross-user save mutation is disabled."""
    return


def get_dict(*args: Any) -> dict[str, Any]:
    return reduce(
        lambda a, b: a.get(b, {}) if isinstance(a.get(b, {}), dict) else {},
        args,
    )


def validate_save(save: dict[str, Any], blank_allowed: bool = False) -> bool:
    player = get_dict(save, "user_object", "userInfo", "player")
    return (
        isinstance(player.get("level"), int)
        and isinstance(player.get("uid", {}), int)
        and isinstance(get_dict(save, "user_object", "userInfo").get("worldName"), str)
        and isinstance(player.get("xp", {}), (int, float))
        and isinstance(player.get("playerResourceType", {}), int)
        and isinstance(
            get_dict(save, "user_object", "userInfo", "world", "resources").get("coins"),
            (int, float),
        )
        and isinstance(player.get("socialXpGood", {}), (int, float))
        and isinstance(player.get("socialLevelGood", {}), int)
        and isinstance(player.get("socialXpBad", {}), (int, float))
        and isinstance(player.get("socialLevelBad", {}), int)
    ) or (blank_allowed and "user_object" not in save)


def save_info(user_key: str) -> dict[str, Any]:
    save = session(user_key)
    if save is None:
        raise KeyError(f"Unknown active session: {user_key}")
    user_info = save["user_object"]["userInfo"]
    player = user_info["player"]
    return {
        "uid": int(player["uid"]),
        "worldName": str(user_info["worldName"]),
        "level": int(player["level"]),
        "xp": player["xp"],
        "is_guest": is_guest_id(user_key),
    }


def touch_saved_on(save: dict[str, Any]) -> None:
    save["saved_on"] = datetime.now(timezone.utc).timestamp()
