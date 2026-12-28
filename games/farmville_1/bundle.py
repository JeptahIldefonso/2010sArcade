"""Bundled read-only directory paths resolved relative to this module (zero disk writes)."""

from __future__ import annotations

import os
import sys

TMP_BUNDLED_DIR = (
    sys._MEIPASS  # type: ignore[attr-defined]
    if getattr(sys, "frozen", None)
    else os.path.dirname(os.path.abspath(__file__))
)

BASE_DIR = TMP_BUNDLED_DIR
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
PATCHED_ASSETS_DIR = os.path.join(BASE_DIR, "patched")
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
VILLAGES_DIR = os.path.join(BASE_DIR, "villages")
XML_DIR = os.path.join(BASE_DIR, "xml")
CURATED_DIR = os.path.join(BASE_DIR, "curated")
EMBEDS_DIR = os.path.join(BASE_DIR, "embeds")
ASSETHASH_DIR = os.path.join(BASE_DIR, "assethash")
