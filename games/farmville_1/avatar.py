"""In-memory avatar config loader for farmville_1 (zero disk writes)."""

from __future__ import annotations

import math
import os
import zlib
from typing import Any

import xmltodict
from bundle import XML_DIR
from game_settings import get_farming_number

AVATAR_XML = os.path.join(XML_DIR, "gz", "v855098", "avatar.xml.gz")

_cached_items: dict[str, dict[str, Any]] = {}
_xp_per_cash: int = 0

MARKET_FREE: str = "free"


def load_avatar() -> None:
    global _cached_items, _xp_per_cash
    if not os.path.isfile(AVATAR_XML):
        print(f" * avatar.xml.gz not found at {AVATAR_XML}; running with empty avatar config.")
        _cached_items = {}
        _xp_per_cash = 0
        return
    with open(AVATAR_XML, "rb") as fh:
        raw = fh.read()
    arr = xmltodict.parse(zlib.decompress(raw))
    items: dict[str, dict[str, Any]] = {}
    for item in arr["avatar"]["appearanceItems"]["appearanceItem"]:
        market = item.get("market") or {}
        items[item["@itemId"]] = {
            "itemId": item["@itemId"],
            "name": item.get("@name"),
            "category": item.get("@category"),
            "market": market.get("@type") or "",
            "cost": int(market.get("@cost") or 0),
            "buyable": item.get("@buyable") != "false",
        }
    _cached_items = items
    _xp_per_cash = int(arr["avatar"]["featureConfig"]["xpPerCash"])


def get_item_by_id(item_id: Any) -> dict[str, Any] | None:
    return _cached_items.get(str(item_id))


def item_is_free(item: dict[str, Any]) -> bool:
    return item["market"] == MARKET_FREE


def get_item_xp(item: dict[str, Any]) -> int:
    if item["market"] == "cash":
        xp = item["cost"] * _xp_per_cash
    else:
        xp = math.floor(item["cost"] * get_farming_number("buyXpGainRatio"))
    return int(max(xp, get_farming_number("buyXpGainMin")))
