"""Read-only static neighbor villages + SaveManager delegation for farmville_1.

Replaces upstream local JSON file persistence and cross-user neighbor scans.
Other players' live saves are never exposed or mutated.
"""

from __future__ import annotations

import copy
import json
import os
import uuid
from typing import Any

from bundle import VILLAGES_DIR
from engine import timestamp_now
from game_settings import xp_to_level
from save_manager import SaveManager, is_guest_id

__villages: dict[str, dict[str, Any]] = {}
__initial_village: dict[str, Any] = {}
__manager: SaveManager | None = None


def _load_static_data() -> None:
    global __initial_village, __villages
    initial_path = os.path.join(VILLAGES_DIR, "initial.json")
    if os.path.isfile(initial_path):
        with open(initial_path, encoding="utf-8") as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            __initial_village = loaded

    static_neighbors: dict[str, dict[str, Any]] = {}
    if os.path.isdir(VILLAGES_DIR):
        for filename in sorted(os.listdir(VILLAGES_DIR)):
            if filename == "initial.json" or not filename.endswith(".json"):
                continue
            with open(os.path.join(VILLAGES_DIR, filename), encoding="utf-8") as fh:
                loaded_neighbor = json.load(fh)
            if not isinstance(loaded_neighbor, dict):
                continue
            uid = (
                loaded_neighbor.get("userInfo", {})
                .get("player", {})
                .get("userId")
            )
            if uid is not None:
                static_neighbors[str(uid)] = loaded_neighbor
    __villages = static_neighbors


_load_static_data()


def get_initial_village() -> dict[str, Any]:
    return copy.deepcopy(__initial_village)


def configure_save_manager(manager: SaveManager) -> None:
    global __manager
    __manager = manager


def get_save_manager() -> SaveManager:
    global __manager
    if __manager is None:
        __manager = SaveManager(
            store=None,
            initial_village=__initial_village,
            start_flusher=False,
        )
    return __manager


def open_user_session(
    user_id: uuid.UUID,
    lease_id: uuid.UUID,
    *,
    claim_lease: bool = True,
) -> dict[str, Any]:
    return get_save_manager().open_user_session(user_id, lease_id, claim_lease=claim_lease)


def open_guest_session(guest_id: str) -> dict[str, Any]:
    return get_save_manager().open_guest_session(guest_id)


def session(uid: str) -> dict[str, Any] | None:
    assert isinstance(uid, str)
    return get_save_manager().get_session(uid)


def village(uid: str) -> dict[str, Any] | None:
    """Return a read-only static neighbor template (never another player's live save)."""
    assert isinstance(uid, str)
    return __villages.get(uid)


def neighbor_uids(uid: str) -> list[str]:
    """Multi-user invariant: expose only static read-only neighbors from villages/."""
    return [nid for nid in __villages if nid != uid]


def profile_pic(uid: str) -> str:
    """Return only same-origin relative avatar paths (never proxy remote URLs)."""
    save = __villages.get(uid) or session(uid)
    if save is None:
        return ""
    pic = str(save.get("userInfo", {}).get("attr", {}).get("profilePic") or "")
    if pic.startswith(("http://", "https://")):
        return ""
    return pic


def neighbor_metadata(uid: str) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for nid in neighbor_uids(uid):
        neighbor = __villages.get(nid)
        if neighbor is None:
            continue
        player_data = neighbor.get("userInfo", {}).get("player", {})
        xp = player_data.get("xp") or 0
        level = xp_to_level(xp)
        result.append(
            {
                "uid": nid,
                "name": neighbor.get("userInfo", {}).get("attr", {}).get("name", "Farmer"),
                "gold": player_data.get("gold") or 0,
                "xp": xp,
                "level": level if level is not None else 1,
                "worldScores": player_data.get("worldScores"),
                "avatar": neighbor.get("userInfo", {}).get("avatar"),
                "profilePic": profile_pic(nid),
                "worldName": "farm",
                "isNeighbor": True,
                "community": 0,
                "hasEmailPermission": False,
                "usedPhotoContest": False,
                "unlockedWorldTypes": None,
                "featureCredits": None,
                "questIds": None,
                "breedingStats": None,
                "stats": None,
            }
        )
    return result


def get_player(uid: str) -> dict[str, Any] | None:
    player_info = session(uid)
    if player_info is None:
        return None
    player_info.setdefault("userInfo", {}).setdefault("worldSummaryData", {}).setdefault(
        "farm", {}
    )["lastLoaded"] = timestamp_now()
    player_info.setdefault("userInfo", {}).setdefault("player", {})["neighbors"] = neighbor_uids(
        uid
    )
    return player_info


def save_info(uid: str) -> dict[str, Any]:
    save = session(uid)
    if save is None:
        raise KeyError(f"Unknown active session: {uid}")
    user_info = save.get("userInfo", {})
    attr = user_info.get("attr", {})
    player_data = user_info.get("player", {})
    display_uid = str(player_data.get("userId") or uid)
    return {
        "uid": display_uid,
        "name": "Guest" if is_guest_id(uid) else str(attr.get("name", "Farmer")),
        "xp": int(player_data.get("xp") or 0),
        "profilePic": profile_pic(uid),
        "is_guest": is_guest_id(uid),
    }


def social_network_friends(uid: str) -> list[dict[str, Any]]:
    friends: list[dict[str, Any]] = []
    for nid in neighbor_uids(uid):
        neighbor = __villages.get(nid)
        if neighbor is None:
            continue
        name = neighbor.get("userInfo", {}).get("attr", {}).get("name", "Farmer")
        friends.append(
            {
                "uid": nid,
                "first_name": name,
                "name": name,
                "pic_square": profile_pic(nid),
                "sex": "",
            }
        )
    return friends


def save_session(uid: str) -> None:
    """Marks the user's cached farm dirty for write-behind flush (zero disk writes)."""
    get_save_manager().mark_dirty(uid)
