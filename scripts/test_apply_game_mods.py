"""Frozen unit tests for offline mod pre-patching and in-memory R2 config fallback."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import types
import urllib.error
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _load_patcher() -> Any:
    import apply_game_mods  # type: ignore[import-not-found]

    return apply_game_mods


def _load_game_config_module(slug: str, fake_config_dir: Path, fake_mods_dir: Path) -> Any:
    game_dir = REPO_ROOT / "games" / slug
    if str(game_dir) not in sys.path:
        sys.path.insert(0, str(game_dir))

    fake_bundle = types.ModuleType("bundle")
    fake_bundle.CONFIG_DIR = str(fake_config_dir)  # type: ignore[attr-defined]
    fake_bundle.CONFIG_PATCH_DIR = str(fake_config_dir / "patch")  # type: ignore[attr-defined]
    fake_bundle.MODS_DIR = str(fake_mods_dir)  # type: ignore[attr-defined]

    spec = importlib.util.spec_from_file_location(
        f"_test_{slug}_get_game_config",
        game_dir / "get_game_config.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"bundle": fake_bundle}):
        spec.loader.exec_module(module)
    return module


class _FakeHttpResponse(io.BytesIO):
    def __init__(self, body: bytes, status: int = 200) -> None:
        super().__init__(body)
        self.status = status

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, *args: object) -> bool:
        self.close()
        return False


def test_rfc6902_add_replace_remove_and_escaping() -> None:
    patcher = _load_patcher()
    doc: dict[str, Any] = {
        "items": [{"id": "1", "name": "Farm"}, {"id": "2", "name": "Tower"}],
        "social_items": [{"id": 10, "worker_cost": 5}],
        "expansion_prices": [100, 200],
        "meta": {"a/b": "old", "c~d": "tilde"},
    }
    ops = [
        {"op": "add", "path": "/items/-", "value": {"id": "3", "name": "Time Machine"}},
        {"op": "add", "path": "/items/1", "value": {"id": "4", "name": "Inserted"}},
        {"op": "replace", "path": "/expansion_prices", "value": [0, 0]},
        {"op": "replace", "path": "/meta/a~1b", "value": "new"},
        {"op": "replace", "path": "/meta/c~0d", "value": "updated"},
        {"op": "remove", "path": "/social_items/0"},
        {"op": "add", "path": "/viral_icons", "value": ["icon_1"]},
    ]
    result = patcher.apply_json_patch(doc, ops)
    assert [item["id"] for item in result["items"]] == ["1", "4", "2", "3"]
    assert result["social_items"] == []
    assert result["expansion_prices"] == [0, 0]
    assert result["meta"] == {"a/b": "new", "c~d": "updated"}
    assert result["viral_icons"] == ["icon_1"]


def test_invalid_patch_path_and_malformed_ops_fail_fast() -> None:
    patcher = _load_patcher()
    doc: dict[str, Any] = {"items": []}

    with pytest.raises(patcher.ModPatchError):
        patcher.apply_json_patch(doc, [{"op": "replace", "path": "/missing", "value": 1}])

    with pytest.raises(patcher.ModPatchError):
        patcher.apply_json_patch(doc, [{"op": "remove", "path": "/items/5"}])

    with pytest.raises(patcher.ModPatchError):
        patcher.apply_json_patch(doc, [{"op": "move", "path": "/items", "from": "/items"}])

    with pytest.raises(patcher.ModPatchError):
        patcher.apply_json_patch(doc, [{"op": "add", "path": "no_leading_slash", "value": 1}])


@pytest.mark.parametrize(
    "blocked_name",
    [
        "SW_soldiers.json",
        "sw_soldiers.json",
        "SE_SW.json",
        "mod_troll_civilization.json",
        "troll_civilization.save.json",
        "mod_extremedragons.json",
        "mod_epicdragons.json",
        "mod_savagedragons.json",
        "mod_ancientdragons.json",
        "mod_armoreddragons.json",
        "mod_riders.json",
    ],
)
def test_denylist_rejects_blocked_mods_case_insensitively(tmp_path: Path, blocked_name: str) -> None:
    patcher = _load_patcher()
    base_cfg = tmp_path / "game_config_20120826.json"
    base_cfg.write_text(json.dumps({"items": [], "levels": [], "missions": []}), encoding="utf-8")
    mods_dir = tmp_path / "mods"
    mods_dir.mkdir()
    (mods_dir / blocked_name).write_text("[]", encoding="utf-8")

    with pytest.raises(patcher.ModPatchError, match="denylist|blocked"):
        patcher.build_patched_config(
            game="social_empires",
            base_config_path=base_cfg,
            mods_dir=mods_dir,
            output_path=tmp_path / "out.json",
            mod_names=[blocked_name],
        )


def test_case_insensitive_filename_resolution(tmp_path: Path) -> None:
    patcher = _load_patcher()
    mods_dir = tmp_path / "mods"
    mods_dir.mkdir()
    target = mods_dir / "Necro_Mod.Json"
    target.write_text("[]", encoding="utf-8")

    resolved = patcher.resolve_mod_file(mods_dir, "necro_mod.json")
    assert resolved == target

    resolved_upper = patcher.resolve_mod_file(mods_dir, "NECRO_MOD.JSON")
    assert resolved_upper == target


def test_build_patched_config_dedupes_and_rejects_non_patch_dicts(tmp_path: Path) -> None:
    patcher = _load_patcher()
    base_cfg = tmp_path / "main.json"
    base_cfg.write_text(
        json.dumps(
            {
                "items": [{"id": "6", "name": "Old Wood Factory"}],
                "social_items": [{"id": 61, "worker_cost": 5}],
            }
        ),
        encoding="utf-8",
    )
    mods_dir = tmp_path / "mods"
    mods_dir.mkdir()
    (mods_dir / "no_hiring_needed.json").write_text(
        json.dumps(
            [
                {"op": "replace", "path": "/social_items", "value": [{"id": 61, "worker_cost": 0}]},
                {"op": "add", "path": "/items/-", "value": {"id": "6", "name": "New Wood Factory"}},
                {"op": "add", "path": "/items/-", "value": {"id": "8", "name": "Steel Factory II"}},
            ]
        ),
        encoding="utf-8",
    )
    (mods_dir / "100000001.json").write_text(
        json.dumps({"playerInfo": {"pid": 100000001}, "maps": []}),
        encoding="utf-8",
    )

    out_path = tmp_path / "staged" / "social_wars" / "config" / "main.json"
    report = patcher.build_patched_config(
        game="social_wars",
        base_config_path=base_cfg,
        mods_dir=mods_dir,
        output_path=out_path,
        mod_names=["no_hiring_needed.json"],
    )
    assert report["applied"] == ["no_hiring_needed.json"]
    assert report["duplicates_removed"] == 1
    assert out_path.exists()
    written = json.loads(out_path.read_text(encoding="utf-8"))
    assert written["social_items"] == [{"id": 61, "worker_cost": 0}]
    assert [i["id"] for i in written["items"]] == ["6", "8"]
    assert written["items"][0]["name"] == "New Wood Factory"

    with pytest.raises(patcher.ModPatchError, match="JSON Patch array"):
        patcher.build_patched_config(
            game="social_wars",
            base_config_path=base_cfg,
            mods_dir=mods_dir,
            output_path=tmp_path / "bad.json",
            mod_names=["100000001.json"],
        )


def test_social_empires_in_memory_r2_config_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty_cfg = tmp_path / "missing_config"
    empty_mods = tmp_path / "missing_mods"
    payload = {
        "items": [{"id": "99", "name": "Time Machine", "subcat_functional": "1"}],
        "levels": [{"exp_required": 0}, {"exp_required": 100}],
        "missions": [{"id": "1", "name": "Intro"}],
    }
    captured_urls: list[str] = []

    def fake_urlopen(req: Any, timeout: float = 0) -> _FakeHttpResponse:
        url = req.full_url if hasattr(req, "full_url") else str(req)
        captured_urls.append(url)
        assert timeout > 0
        return _FakeHttpResponse(json.dumps(payload).encode("utf-8"))

    monkeypatch.setenv("STATIC_ASSETS_BASE_URL", "https://assets.example.test")
    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        mod = _load_game_config_module("social_empires", empty_cfg, empty_mods)

    assert captured_urls == ["https://assets.example.test/social_empires/config/game_config_20120826.json"]
    assert mod.get_game_config()["items"][0]["name"] == "Time Machine"
    assert not empty_cfg.exists()
    assert not empty_mods.exists()


def test_social_wars_in_memory_r2_config_fallback_and_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty_cfg = tmp_path / "missing_config"
    empty_mods = tmp_path / "missing_mods"
    payload = {
        "items": [{"id": "6", "name": "Wood Factory II", "subcat_functional": "129"}],
        "levels": [{"exp_required": 0}],
        "goals": [{"id": "1", "name": "Build"}],
        "inventory_items": {},
        "collections": [],
        "globals": {"PREMIUM_ACCOUNTS": [], "MONDAY_BONUS_REWARDS": []},
    }
    captured_urls: list[str] = []

    def fake_urlopen(req: Any, timeout: float = 0) -> _FakeHttpResponse:
        url = req.full_url if hasattr(req, "full_url") else str(req)
        captured_urls.append(url)
        assert timeout > 0
        return _FakeHttpResponse(json.dumps(payload).encode("utf-8"))

    monkeypatch.setenv("STATIC_ASSETS_BASE_URL", "https://assets.example.test/")
    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        mod = _load_game_config_module("social_wars", empty_cfg, empty_mods)

    assert captured_urls == ["https://assets.example.test/social_wars/config/main.json"]
    assert mod.get_game_config()["items"][0]["name"] == "Wood Factory II"
    assert not empty_cfg.exists()

    # Network error must fail soft to default empty config without disk writes
    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
        fallback_mod = _load_game_config_module("social_wars", empty_cfg, empty_mods)

    assert fallback_mod.get_game_config()["items"] == []
    assert not empty_cfg.exists()


def test_sprite_filtering_and_cash_wonder_instant_override(tmp_path: Path) -> None:
    patcher = _load_patcher()
    base_cfg = tmp_path / "game_config_20120826.json"
    base_cfg.write_text(
        json.dumps(
            {
                "items": [
                    {"id": "1299", "name": "Cash Wonder", "cost": "50", "cost_type": "c", "collect": "1", "collect_type": "c", "activation": "86400", "img_name": "1299_cash_wonder", "subcat_functional": "139"}
                ],
                "levels": [],
                "missions": [],
            }
        ),
        encoding="utf-8",
    )
    mods_dir = tmp_path / "mods"
    mods_dir.mkdir()
    sprites_dir = tmp_path / "sprites"
    sprites_dir.mkdir()
    (sprites_dir / "1299_cash_wonder.swf").write_bytes(b"FWS")
    (sprites_dir / "100_existing.SWF").write_bytes(b"FWS")

    (mods_dir / "mixed_pack.json").write_text(
        json.dumps(
            [
                {"op": "add", "path": "/items/-", "value": {"id": "100", "name": "Present", "img_name": "100_existing", "subcat_functional": "1"}},
                {"op": "add", "path": "/items/-", "value": {"id": "101", "name": "Missing", "img_name": "101_missing", "subcat_functional": "1"}},
            ]
        ),
        encoding="utf-8",
    )
    (mods_dir / "CashWonder_Mod.json").write_text(
        json.dumps(
            [
                {
                    "op": "add",
                    "path": "/items/-",
                    "value": {
                        "id": "1299",
                        "name": "Cash Wonder",
                        "cost": "5",
                        "cost_type": "c",
                        "collect": "1000",
                        "collect_type": "c",
                        "activation": "30",
                        "min_level": "1",
                        "img_name": "1299_cash_wonder",
                        "subcat_functional": "139",
                    },
                }
            ]
        ),
        encoding="utf-8",
    )

    out_path = tmp_path / "patched.json"
    report = patcher.build_patched_config(
        game="social_empires",
        base_config_path=base_cfg,
        mods_dir=mods_dir,
        output_path=out_path,
        mod_names=["mixed_pack.json", "CashWonder_Mod.json"],
        sprites_dir=sprites_dir,
        cash_wonder_instant=True,
    )

    assert report["skipped_missing_sprites"] == 1
    assert report["duplicates_removed"] == 1
    written = json.loads(out_path.read_text(encoding="utf-8"))
    by_id = {i["id"]: i for i in written["items"]}
    assert "100" in by_id
    assert "101" not in by_id
    assert by_id["1299"]["cost"] == "100"
    assert by_id["1299"]["cost_type"] == "g"
    assert by_id["1299"]["activation"] == "5"
    assert by_id["1299"]["collect"] == "1000"
    assert by_id["1299"]["collect_type"] == "c"
    assert by_id["1299"]["min_level"] == "1"


def test_stage_sw_quest_maps_validates_and_writes_minified(tmp_path: Path) -> None:
    patcher = _load_patcher()
    mods_dir = tmp_path / "sw_mods"
    mods_dir.mkdir()
    out_dir = tmp_path / "staged"

    valid_quest = {
        "playerInfo": {"pid": "100000001", "name": "Mission"},
        "maps": [{"oil": 100, "steel": 200, "items": {"1": [1, 0, 0]}}],
        "privateState": {},
        "version": "1.5.4",
    }
    (mods_dir / "100000001.json").write_text(json.dumps(valid_quest), encoding="utf-8")
    (mods_dir / "no_hiring_needed.json").write_text("[]", encoding="utf-8")
    invalid_quest = {
        "playerInfo": {"pid": "100000002", "name": "BadSE"},
        "maps": [{"stone": 10, "food": 20, "items": []}],
        "privateState": {},
    }
    (mods_dir / "100000002.json").write_text(json.dumps(invalid_quest), encoding="utf-8")

    report = patcher.stage_quest_maps(
        game="social_wars",
        mods_dir=mods_dir,
        output_dir=out_dir,
    )
    assert report["staged"] == ["100000001.json"]
    assert report["skipped_invalid"] == ["100000002.json"]
    staged_file = out_dir / "social_wars" / "villages" / "quest" / "100000001.json"
    assert staged_file.is_file()
    assert json.loads(staged_file.read_text(encoding="utf-8"))["playerInfo"]["pid"] == "100000001"
    assert not (out_dir / "social_wars" / "villages" / "quest" / "100000002.json").exists()


def test_social_wars_in_memory_remote_quest_loader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sw_dir = REPO_ROOT / "games" / "social_wars"
    cloud_dir = REPO_ROOT / "packages" / "cloud-save-py"
    for p in (str(sw_dir), str(cloud_dir)):
        if p not in sys.path:
            sys.path.insert(0, p)

    import sessions as sw_sessions  # type: ignore[import-not-found]

    empty_quests = tmp_path / "missing_quests"
    monkeypatch.setattr(sw_sessions, "QUESTS_DIR", str(empty_quests))
    monkeypatch.setattr(sw_sessions, "__quests", {})
    monkeypatch.setattr(sw_sessions, "__missing_quests", set())
    monkeypatch.setenv("STATIC_ASSETS_BASE_URL", "https://assets.example.test/")

    quest_payload = {
        "playerInfo": {"pid": "100000001", "name": "Mission"},
        "maps": [{"oil": 500, "steel": 300, "items": {"1": [10, 0, 0]}}],
        "privateState": {},
        "version": "1.5.4",
    }
    captured_urls: list[str] = []
    captured_agents: list[str] = []

    def fake_urlopen(req: Any, timeout: float = 0) -> _FakeHttpResponse:
        url = req.full_url if hasattr(req, "full_url") else str(req)
        captured_urls.append(url)
        captured_agents.append(req.get_header("User-agent") or "")
        assert timeout > 0
        if url.endswith("/100000001.json"):
            return _FakeHttpResponse(json.dumps(quest_payload).encode("utf-8"))
        raise urllib.error.HTTPError(url, 404, "Not Found", None, None)  # type: ignore[arg-type]

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        assert sw_sessions.neighbor_session("not-a-quest") is None
        assert sw_sessions.neighbor_session("999999999") is None
        assert captured_urls == []

        loaded = sw_sessions.neighbor_session("100000001")
        assert loaded is not None
        assert loaded["playerInfo"]["pid"] == "100000001"
        assert captured_urls == ["https://assets.example.test/social_wars/villages/quest/100000001.json"]
        assert captured_agents == ["2010s-arcade-backend/1.0"]

        # Second call hits memory cache (no second HTTP call)
        assert sw_sessions.neighbor_session("100000001") is loaded
        assert len(captured_urls) == 1

        # Missing quest negative-caches 404 (no repeated HTTP calls)
        assert sw_sessions.neighbor_session("100000099") is None
        assert sw_sessions.neighbor_session("100000099") is None
        assert len(captured_urls) == 2

    assert not empty_quests.exists()
