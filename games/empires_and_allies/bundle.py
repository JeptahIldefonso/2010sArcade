"""Bundled read-only directory paths resolved relative to this module (zero disk writes)."""

import os
import sys

TMP_BUNDLED_DIR = (
    sys._MEIPASS
    if getattr(sys, "frozen", None)
    else os.path.dirname(os.path.abspath(__file__))
)

ASSETS_DIR = os.path.join(TMP_BUNDLED_DIR, "assets")
ALLIES_DIR = os.path.join(TMP_BUNDLED_DIR, "allies")
STUB_DIR = os.path.join(TMP_BUNDLED_DIR, "stub")
TEMPLATES_DIR = os.path.join(TMP_BUNDLED_DIR, "templates")
MODS_DIR = os.path.join(TMP_BUNDLED_DIR, "mods")
BASE_DIR = TMP_BUNDLED_DIR
