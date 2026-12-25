"""In-memory game settings loader for farmville_1 (zero disk writes)."""

from __future__ import annotations

import os
import zlib
from typing import Any

import xmltodict
from bundle import XML_DIR

CONFIG_XML = os.path.join(XML_DIR, "gz", "v855098", "gameSettings.xml.gz")
CONFIG_CMS_XML = os.path.join(XML_DIR, "gz", "v855098", "gameSettingsCMS.xml.gz")

_cached_game_settings: dict[str, Any] = {"settings": {"levels": {"level": []}}}
_cached_farming: dict[str, Any] = {}
_xp_level_map: dict[str, str] = {}
_level_xp_map: dict[str, str] = {}


def load_game_settings() -> None:
    global _cached_game_settings, _cached_farming
    if os.path.isfile(CONFIG_XML):
        with open(CONFIG_XML, "rb") as fh:
            raw = fh.read()
        _cached_game_settings = xmltodict.parse(zlib.decompress(raw))
    else:
        print(f" * gameSettings.xml.gz not found at {CONFIG_XML}; using empty settings.")
        _cached_game_settings = {"settings": {"levels": {"level": []}}}

    if os.path.isfile(CONFIG_CMS_XML):
        with open(CONFIG_CMS_XML, "rb") as fh:
            raw_cms = fh.read()
        arr = xmltodict.parse(zlib.decompress(raw_cms))
        entries: dict[str, Any] = {}
        for settings in arr.values():
            for entry in (settings.get("farming") or {}).get("farmingEntry") or []:
                entries[entry["@key"]] = entry["@value"]
        _cached_farming = entries
    else:
        print(f" * gameSettingsCMS.xml.gz not found at {CONFIG_CMS_XML}; using empty farming map.")
        _cached_farming = {}

    _xp_level_map_init()


def get_game_settings() -> dict[str, Any]:
    return _cached_game_settings["settings"]


def get_farming_int(key: str, default: int = 0) -> int:
    value = _cached_farming.get(key)
    return default if value is None else int(value)


def get_farming_number(key: str, default: float = 0.0) -> float:
    value = _cached_farming.get(key)
    return default if value is None else float(value)


def _xp_level_map_init() -> None:
    global _xp_level_map, _level_xp_map
    _xp_level_map = {}
    _level_xp_map = {}
    levels = (get_game_settings().get("levels") or {}).get("level") or []
    for level in levels:
        _xp_level_map[level["@requiredXP"]] = level["@num"]
        _level_xp_map[level["@num"]] = level["@requiredXP"]


def xp_to_level(xp: int) -> int | None:
    xp = int(xp)
    for required_xp in sorted(_xp_level_map.keys(), key=int, reverse=True):
        if xp >= int(required_xp):
            return int(_xp_level_map[str(required_xp)])
    return 1 if not _xp_level_map else None


def level_to_xp(level: int) -> int | None:
    level = int(level)
    if str(level) not in _level_xp_map:
        return None
    return int(_level_xp_map[str(level)])
