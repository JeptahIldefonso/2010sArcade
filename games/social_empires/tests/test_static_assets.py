"""Frozen Slice 3A tests for optional Cloudflare R2 static asset offload."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SE_DIR = Path(__file__).resolve().parents[1]
CLOUD_SAVE_DIR = REPO_ROOT / "packages" / "cloud-save-py"

for p in (str(SE_DIR), str(CLOUD_SAVE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)


def test_build_static_asset_url_with_base_url_set(monkeypatch: pytest.MonkeyPatch) -> None:
    import server

    monkeypatch.setenv("STATIC_ASSETS_BASE_URL", "https://assets.example.com/")
    assert (
        server.build_static_asset_url("swf/SocialEmpires0926bsec.swf")
        == "https://assets.example.com/social_empires/swf/SocialEmpires0926bsec.swf"
    )
    assert (
        server.build_static_asset_url("/buildingthumbs/house.png")
        == "https://assets.example.com/social_empires/buildingthumbs/house.png"
    )
    assert (
        server.build_static_asset_url("xml/items.xml", base_url="https://cdn.arcade.test")
        == "https://cdn.arcade.test/social_empires/xml/items.xml"
    )


def test_build_static_asset_url_when_unset_or_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    import server

    monkeypatch.delenv("STATIC_ASSETS_BASE_URL", raising=False)
    assert server.build_static_asset_url("swf/SocialEmpires0926bsec.swf") is None

    monkeypatch.setenv("STATIC_ASSETS_BASE_URL", "   ")
    assert server.build_static_asset_url("swf/SocialEmpires0926bsec.swf") is None

    assert server.build_static_asset_url("swf/SocialEmpires0926bsec.swf", base_url="") is None


def test_build_static_asset_url_rejects_traversal(monkeypatch: pytest.MonkeyPatch) -> None:
    import server

    monkeypatch.setenv("STATIC_ASSETS_BASE_URL", "https://assets.example.com")
    with pytest.raises(ValueError):
        server.build_static_asset_url("../secrets.env")
    with pytest.raises(ValueError):
        server.build_static_asset_url("swf/../../etc/passwd")
    with pytest.raises(ValueError):
        server.build_static_asset_url("swf\\..\\secret.swf")


def test_static_route_redirects_to_r2_prefix_when_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import server

    monkeypatch.setenv("STATIC_ASSETS_BASE_URL", "https://assets.example.com/")
    client = server.app.test_client()

    resp = client.get(
        "/default01.static.socialpointgames.com/static/socialempires/swf/example.swf",
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"] == "https://assets.example.com/social_empires/swf/example.swf"

    # Query strings (e.g. SELoader.swf?swftoload=...) must survive the 302 redirect.
    loader_resp = client.get(
        "/default01.static.socialpointgames.com/static/socialempires/flash/SELoader.swf"
        "?swftoload=https://arcade.example.com/games/social_empires/flash/Main.swf",
        follow_redirects=False,
    )
    assert loader_resp.status_code == 302
    assert loader_resp.headers["Location"] == (
        "https://assets.example.com/social_empires/flash/SELoader.swf"
        "?swftoload=https://arcade.example.com/games/social_empires/flash/Main.swf"
    )

    # Legacy compatibility SWF aliases also redirect under /social_empires/ when R2 is enabled.
    for alias, target in (
        ("05122012_projectiles.swf", "swf/20130417_projectiles.swf"),
        ("05122012_magicParticles.swf", "swf/20131010_magicParticles.swf"),
        ("05122012_dynamic.swf", "swf/120608_dynamic.swf"),
    ):
        alias_resp = client.get(
            f"/default01.static.socialpointgames.com/static/socialempires/swf/{alias}",
            follow_redirects=False,
        )
        assert alias_resp.status_code == 302
        assert (
            alias_resp.headers["Location"]
            == f"https://assets.example.com/social_empires/{target}"
        )


def test_static_route_falls_back_to_local_disk_when_unset(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import server

    monkeypatch.delenv("STATIC_ASSETS_BASE_URL", raising=False)
    monkeypatch.setattr(server, "ASSETS_DIR", os.fspath(tmp_path))

    swf_dir = tmp_path / "swf"
    swf_dir.mkdir(parents=True)
    (swf_dir / "local_test.swf").write_bytes(b"FWS\x09local-bytes")
    (swf_dir / "20130417_projectiles.swf").write_bytes(b"FWS\x09proj-bytes")

    client = server.app.test_client()

    found = client.get(
        "/default01.static.socialpointgames.com/static/socialempires/swf/local_test.swf"
    )
    assert found.status_code == 200
    assert found.data == b"FWS\x09local-bytes"

    compat = client.get(
        "/default01.static.socialpointgames.com/static/socialempires/swf/05122012_projectiles.swf"
    )
    assert compat.status_code == 200
    assert compat.data == b"FWS\x09proj-bytes"

    missing = client.get(
        "/default01.static.socialpointgames.com/static/socialempires/swf/missing.swf"
    )
    assert missing.status_code == 404
