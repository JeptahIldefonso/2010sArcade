"""Regression tests for FarmVille 1 preloader redirect & swfLocation FlashVars."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
FV_DIR = Path(__file__).resolve().parents[1]
CLOUD_SAVE_DIR = REPO_ROOT / "packages" / "cloud-save-py"

for p in (str(FV_DIR), str(CLOUD_SAVE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from test_slice3d import TEST_SECRET_HEX, FakeCloudSaveStore, _make_guest_cookie


def test_preloader_redirect_preserves_swf_location_query_and_flashvars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_SECRET_KEY", TEST_SECRET_HEX)
    monkeypatch.setenv("STATIC_ASSETS_BASE_URL", "https://cdn.arcade.example")

    import player
    import server
    from save_manager import SaveManager

    store = FakeCloudSaveStore()
    manager = SaveManager(
        store=store,
        initial_village=player.get_initial_village(),
        game_slug="farmville_1",
        start_flusher=False,
    )
    player.configure_save_manager(manager)

    client = server.app.test_client()
    swf_loc = "https%3A%2F%2Farcade.example%2Fgames%2Ffarmville_1%2Fembeds%2FFlash%2Fv855097-855094%2FFarmGame.swf"
    resp = client.get(f"/embeds/Flash/v855097-855094/FV_Preloader.swf?swfLocation={swf_loc}")
    assert resp.status_code == 302
    assert resp.headers["Location"] == (
        "https://cdn.arcade.example/farmville_1/patched/FV_Preloader_mod.swf"
        f"?swfLocation={swf_loc}"
    )

    _, token = _make_guest_cookie(f"guest_{uuid.uuid4().hex}")
    client.set_cookie("arcade_session", token)
    shell = client.get("/")
    assert shell.status_code == 200
    html = shell.get_data(as_text=True)
    assert '"swfLocation=" + encodeURIComponent(farmGameUrl)' in html
    assert '"fv_enchanted_waterfall": 0' in html


def test_curated_items_opt_served_locally_even_with_cdn_base(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_SECRET_KEY", TEST_SECRET_HEX)
    monkeypatch.setenv("STATIC_ASSETS_BASE_URL", "https://cdn.arcade.example")

    import server

    client = server.app.test_client()
    resp = client.get("/xml/gz/v855038/items_opt.amf")
    assert resp.status_code == 200
    assert resp.headers.get("Location") is None
    assert len(resp.data) > 1000
    assert len(resp.data) < 500_000
