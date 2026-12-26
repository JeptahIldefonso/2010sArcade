"""Read-only static neighbors/quests + SaveManager delegation for social_wars.

Single-user global save preloading and container disk writes have been removed.
All player state lives in `SaveManager`.
"""

from __future__ import annotations

import copy
import json
import os
import re
import threading
import urllib.error
import urllib.request
import uuid
from typing import Any

from bundle import QUESTS_DIR, VILLAGES_DIR
from save_manager import SaveManager, is_guest_id

_GAME_SLUG = "social_wars"
_QUEST_ID_RE = re.compile(r"^100000\d{3}$")
_MAX_REMOTE_QUESTS = 128

__villages: dict[str, dict[str, Any]] = {}
__quests: dict[str, dict[str, Any]] = {}
__missing_quests: set[str] = set()
_quest_lock = threading.RLock()
__initial_village: dict[str, Any] = {}
__manager: SaveManager | None = None


def is_valid_village(save: dict[str, Any]) -> bool:
    if "playerInfo" not in save or "maps" not in save or "privateState" not in save:
        return False
    for game_map in save["maps"]:
        if "oil" not in game_map or "steel" not in game_map:
            return False
        if "stone" in game_map or "food" in game_map:
            return False
        if "items" not in game_map or not isinstance(game_map["items"], dict):
            return False
    return True


def _load_static_read_only_data() -> None:
    global __initial_village, __villages, __quests
    with open(os.path.join(VILLAGES_DIR, "initial.json"), encoding="utf-8") as fh:
        __initial_village = json.load(fh)

    loaded_villages: dict[str, dict[str, Any]] = {}
    for filename in sorted(os.listdir(VILLAGES_DIR)):
        if filename == "initial.json" or not filename.endswith(".json"):
            continue
        with open(os.path.join(VILLAGES_DIR, filename), encoding="utf-8") as fh:
            village = json.load(fh)
        if not is_valid_village(village):
            continue
        uid = str(village["playerInfo"]["pid"])
        if uid not in loaded_villages:
            loaded_villages[uid] = village
    __villages = loaded_villages

    loaded_quests: dict[str, dict[str, Any]] = {}
    if os.path.isdir(QUESTS_DIR):
        for filename in sorted(os.listdir(QUESTS_DIR)):
            if not filename.endswith(".json"):
                continue
            with open(os.path.join(QUESTS_DIR, filename), encoding="utf-8") as fh:
                quest = json.load(fh)
            if not is_valid_village(quest):
                continue
            qid = str(quest["playerInfo"]["pid"])
            loaded_quests[qid] = quest
    __quests = loaded_quests


_load_static_read_only_data()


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


def _fetch_remote_quest(quest_id: str) -> dict[str, Any] | None:
    """Fetch a validated quest village map from STATIC_ASSETS_BASE_URL into memory (zero disk writes)."""
    base_url = os.environ.get("STATIC_ASSETS_BASE_URL", "").strip().rstrip("/")
    if not base_url or not _QUEST_ID_RE.fullmatch(quest_id):
        return None
    with _quest_lock:
        if quest_id in __quests:
            return __quests[quest_id]
        if quest_id in __missing_quests or len(__missing_quests) >= _MAX_REMOTE_QUESTS:
            return None

    url = f"{base_url}/{_GAME_SLUG}/villages/quest/{quest_id}.json"
    try:
        timeout = float(os.environ.get("CONFIG_FETCH_TIMEOUT_SECONDS", "15"))
    except ValueError:
        timeout = 15.0
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "2010s-arcade-backend/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError, ValueError):
        with _quest_lock:
            if len(__missing_quests) < _MAX_REMOTE_QUESTS:
                __missing_quests.add(quest_id)
        return None

    if not isinstance(data, dict) or not is_valid_village(data):
        with _quest_lock:
            if len(__missing_quests) < _MAX_REMOTE_QUESTS:
                __missing_quests.add(quest_id)
        return None
    if str(data["playerInfo"].get("pid", "")) != quest_id:
        with _quest_lock:
            if len(__missing_quests) < _MAX_REMOTE_QUESTS:
                __missing_quests.add(quest_id)
        return None

    with _quest_lock:
        if len(__quests) < _MAX_REMOTE_QUESTS:
            __quests[quest_id] = data
    return data


def neighbor_session(USERID: str) -> dict[str, Any] | None:
    assert isinstance(USERID, str)
    # Only static read-only quests and neighbors may be inspected; never expose
    # another active user's or guest's live session from SaveManager.
    with _quest_lock:
        if USERID in __quests:
            return __quests[USERID]
    if USERID in __villages:
        return __villages[USERID]
    if _QUEST_ID_RE.fullmatch(USERID):
        return _fetch_remote_quest(USERID)
    return None


def save_info(USERID: str) -> dict[str, Any]:
    save = session(USERID)
    if save is None:
        raise KeyError(f"Unknown active session: {USERID}")
    default_map = save["playerInfo"]["default_map"]
    empire_name = str(save["playerInfo"]["name"])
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
        if pid in ("100000030", "100000031"):
            continue
        pic = vill["playerInfo"].get("pic") or "/games/social_wars/avatars/avatar_basic.png"
        friends.append({"uid": pid, "pic_square": pic})
    return friends


def neighbors(USERID: str) -> list[dict[str, Any]]:
    _ = USERID
    result: list[dict[str, Any]] = []
    for vill in __villages.values():
        pid = vill["playerInfo"]["pid"]
        if pid in ("100000030", "100000031"):
            continue
        neigh = copy.deepcopy(vill["playerInfo"])
        m0 = vill["maps"][0]
        neigh["xp"] = m0["xp"]
        neigh["level"] = m0["level"]
        neigh["gold"] = m0["gold"]
        neigh["wood"] = m0["wood"]
        neigh["oil"] = m0["oil"]
        neigh["steel"] = m0["steel"]
        result.append(neigh)
    return result


def save_session(USERID: str) -> None:
    """Marks the user's cached base dirty for write-behind flush (zero disk writes)."""
    get_save_manager().mark_dirty(USERID)
