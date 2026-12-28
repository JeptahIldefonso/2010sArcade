"""In-memory items loader for farmville_1 (zero disk writes)."""

from __future__ import annotations

import os
import zlib
from typing import Any

import pyamf
from bundle import CURATED_DIR, XML_DIR
from pyamf.amf3 import TYPE_OBJECT

CURATED_ITEMS_AMF = os.path.join(CURATED_DIR, "items_opt.amf")
ITEMS_AMF = os.path.join(XML_DIR, "gz", "v855038", "items_opt.amf")

_cached_items: dict[str, Any] = {"settings": {"items": {"item": []}}}


def load_items() -> None:
    global _cached_items
    path = CURATED_ITEMS_AMF if os.path.isfile(CURATED_ITEMS_AMF) else ITEMS_AMF
    if not os.path.isfile(path):
        print(f" * items_opt.amf not found at {path}; running with empty item catalog.")
        _cached_items = {"settings": {"items": {"item": []}}}
        return
    with open(path, "rb") as fh:
        raw = fh.read()
    decompressed = zlib.decompress(raw)
    assert decompressed[:1] == TYPE_OBJECT
    dec = pyamf.get_decoder(pyamf.AMF3, decompressed)
    decoded = dec.readElement()
    if isinstance(decoded, dict):
        _cached_items = decoded


def get_items() -> list[dict[str, Any]]:
    return _cached_items.get("settings", {}).get("items", {}).get("item", [])


def get_item_by_code(code: str) -> dict[str, Any] | None:
    for item in get_items():
        if item.get("code") == code:
            return item
    return None


def get_item_by_name(name: str) -> dict[str, Any] | None:
    for item in get_items():
        if item.get("name") == name:
            return item
    return None


def item_has_feature(item_data: dict[str, Any], feature_name: str) -> bool:
    features = (item_data.get("features") or {}).get("feature")
    if features is None:
        return False
    if isinstance(features, dict):
        features = [features]
    return any(feature.get("name") == feature_name for feature in features)
