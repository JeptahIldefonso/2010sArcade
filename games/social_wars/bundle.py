"""Bundled read-only directory paths resolved relative to this module (no SAVES_DIR)."""

import os
import sys

TMP_BUNDLED_DIR = (
    sys._MEIPASS
    if getattr(sys, "frozen", None)
    else os.path.dirname(os.path.abspath(__file__))
)

ASSETS_DIR = os.path.join(TMP_BUNDLED_DIR, "assets")
STUB_DIR = os.path.join(TMP_BUNDLED_DIR, "stub")
TEMPLATES_DIR = os.path.join(TMP_BUNDLED_DIR, "templates")
VILLAGES_DIR = os.path.join(TMP_BUNDLED_DIR, "villages")
QUESTS_DIR = os.path.join(VILLAGES_DIR, "quest")
CONFIG_DIR = os.path.join(TMP_BUNDLED_DIR, "config")
CONFIG_PATCH_DIR = os.path.join(CONFIG_DIR, "patch")

BASE_DIR = TMP_BUNDLED_DIR
MODS_DIR = os.path.join(BASE_DIR, "mods")
