"""Read-only static neighbors + SaveManager delegation for social_empires.

Single-user global save preloading (`load_saved_villages`) and container disk writes
have been removed in Slice 1C. All player state lives in `SaveManager`.
"""

from __future__ import annotations

import copy
import json
import os
import threading
import uuid
from typing import Any

from bundle import VILLAGES_DIR
from constants import Constant
from save_manager import SaveManager, is_guest_id

__villages: dict[str, dict[str, Any]] = {}
__neighbors: list[dict[str, Any]] = []
__initial_village: dict[str, Any] = {}
__manager: SaveManager | None = None


def is_valid_village(save: dict[str, Any]) -> bool:
    if "playerInfo" not in save or "maps" not in save or "privateState" not in save:
        return False
    for game_map in save["maps"]:
        if "oil" in game_map or "steel" in game_map:
            return False
        if "stone" not in game_map or "food" not in game_map:
            return False
        if "items" not in game_map or not isinstance(game_map["items"], list):
            return False
    return True


def _load_static_read_only_villages() -> None:
    global __initial_village, __villages, __neighbors
    with open(os.path.join(VILLAGES_DIR, "initial.json"), encoding="utf-8") as fh:
        __initial_village = json.load(fh)

    loaded: dict[str, dict[str, Any]] = {}
    for filename in sorted(os.listdir(VILLAGES_DIR)):
        if filename == "initial.json" or not filename.endswith(".json"):
            continue
        with open(os.path.join(VILLAGES_DIR, filename), encoding="utf-8") as fh:
            village = json.load(fh)
        if not is_valid_village(village):
            continue
        uid = str(village["playerInfo"]["pid"])
        if uid not in loaded:
            loaded[uid] = village
    __villages = loaded

    cached_neighbors: list[dict[str, Any]] = []
    for vill in loaded.values():
        pid = vill["playerInfo"]["pid"]
        if pid in (
            Constant.NEIGHBOUR_ARTHUR_GUINEVERE_1,
            Constant.NEIGHBOUR_ARTHUR_GUINEVERE_2,
            Constant.NEIGHBOUR_ARTHUR_GUINEVERE_3,
        ):
            continue
        neigh = copy.deepcopy(vill["playerInfo"])
        m0 = vill["maps"][0]
        neigh["coins"] = m0["coins"]
        neigh["xp"] = m0["xp"]
        neigh["level"] = m0["level"]
        neigh["stone"] = m0["stone"]
        neigh["wood"] = m0["wood"]
        neigh["food"] = m0["food"]
        cached_neighbors.append(neigh)
    __neighbors = cached_neighbors


_load_static_read_only_villages()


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


def session(USERID: str) -> dict[str, Any] | None:
    assert isinstance(USERID, str)
    return get_save_manager().get_session(USERID)


def neighbor_session(USERID: str) -> dict[str, Any] | None:
    assert isinstance(USERID, str)
    # Only static read-only neighbor villages may be inspected; never expose
    # another active user's or guest's live session from SaveManager.
    return __villages.get(USERID)


def save_info(USERID: str) -> dict[str, Any]:
    save = session(USERID)
    if save is None:
        raise KeyError(f"Unknown active session: {USERID}")
    default_map = save["playerInfo"]["default_map"]
    empire_name = str(save["playerInfo"]["map_names"][default_map])
    xp = save["maps"][default_map]["xp"]
    level = save["maps"][default_map]["level"]
    return {
        "userid": USERID,
        "name": empire_name,
        "xp": xp,
        "level": level,
        "is_guest": is_guest_id(USERID),
    }


def fb_friends_str(USERID: str) -> list[dict[str, Any]]:
    _ = USERID
    friends: list[dict[str, Any]] = []
    for vill in __villages.values():
        pid = vill["playerInfo"]["pid"]
        if pid in (
            Constant.NEIGHBOUR_ARTHUR_GUINEVERE_1,
            Constant.NEIGHBOUR_ARTHUR_GUINEVERE_2,
            Constant.NEIGHBOUR_ARTHUR_GUINEVERE_3,
        ):
            continue
        pic = vill["playerInfo"].get("pic") or "/games/social_empires/img/profile/1025.png"
        friends.append({"uid": pid, "pic_square": pic})
    return friends


def neighbors(USERID: str) -> list[dict[str, Any]]:
    _ = USERID
    return __neighbors


def save_session(USERID: str) -> None:
    """Marks the user's cached village dirty for write-behind flush (zero disk writes)."""
    manager = get_save_manager()
    manager.mark_dirty(USERID)
