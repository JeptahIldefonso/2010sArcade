#!/usr/bin/env python3
"""Offline stdlib-only RFC 6902 mod pre-patcher for 2010s Arcade.

Pre-applies allowlisted JSON Patch mods to game_config offline and writes the
result to a gitignored staging directory (default: download_assets/patched_configs/)
ready for upload to Cloudflare R2 via scripts/upload_r2_assets.py.

Never runs inside production containers and enforces strict save-safety denylists.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STAGING_ROOT = REPO_ROOT / "download_assets" / "patched_configs"

SE_CORE_ALLOWLIST: tuple[str, ...] = (
    "mod_social_buildings.json",
    "mod_land_expansion.json",
    "viral_icons.json",
    "level_up_tips.json",
    "mod_time_machine.json",
)

# Optional faction shop packs with 100% locally verified sprites (Phase 1 audit).
SE_VERIFIED_FACTION_ALLOWLIST: tuple[str, ...] = (
    "Atlantis_mod.json",
    "Aztec_Mod.json",
    "Celestial_mod.json",
    "Chinese_Mod.json",
    "Egyptian_Mod.json",
    "Elf_Mod.json",
    "Gladiator_Mod.json",
    "Imperial_Elf_Mod.json",
    "Infernal_mod.json",
    "Mythological_mod.json",
    "Vikings_Mod.json",
    "mod_trolls_shop.json",
)

# Extended SE packs filtered by local buildingsprites/*.swf when --sprites-dir is set.
# Applied before core/faction/economy/CashWonder overrides so dedup keeps the latest IDs.
SE_EXTENDED_ALLOWLIST: tuple[str, ...] = (
    "Master_Builder_Mod3.0.json",
    "Dark_orc.json",
    "Hallowen_mod.json",
    "Necro_Mod.Json",
    "More_Decorations_Mod.json",
    "mod_venzkaizer.json",
)

SE_ECONOMY_OVERRIDES: tuple[str, ...] = (
    "farms.json",
    "CashWonder_Mod.json",
)

SE_DENYLIST: frozenset[str] = frozenset(
    {
        "sw_soldiers.json",
        "se_sw.json",
        "mod_troll_civilization.json",
        "troll_civilization.save.json",
        "mod_extremedragons.json",
        "mod_epicdragons.json",
        "mod_savagedragons.json",
        "mod_ancientdragons.json",
        "mod_armoreddragons.json",
        "mod_riders.json",
    }
)

SW_CORE_ALLOWLIST: tuple[str, ...] = ("no_hiring_needed.json",)
_SW_QUEST_FILENAME_RE = re.compile(r"^100000\d{3}\.json$", re.IGNORECASE)

GAME_SPECS: dict[str, dict[str, Any]] = {
    "social_empires": {
        "config_filename": "game_config_20120826.json",
        "default_base_candidates": (
            REPO_ROOT / "games" / "social_empires" / "mods" / "mod_saves & legacy config" / "game_config_20120826.json",
            REPO_ROOT / "games" / "social_empires" / "config" / "game_config_20120826.json",
        ),
        "default_mods_dir": REPO_ROOT / "games" / "social_empires" / "mods",
        "default_sprites_dir": REPO_ROOT / "games" / "social_empires" / "assets" / "buildingsprites",
        "allowlist": SE_CORE_ALLOWLIST,
        "optional_factions": SE_VERIFIED_FACTION_ALLOWLIST,
        "extended_mods": SE_EXTENDED_ALLOWLIST,
        "economy_overrides": SE_ECONOMY_OVERRIDES,
        "denylist": SE_DENYLIST,
    },
    "social_wars": {
        "config_filename": "main.json",
        "default_base_candidates": (
            REPO_ROOT / "games" / "social_wars" / "config" / "main.json",
        ),
        "default_mods_dir": REPO_ROOT / "games" / "social_wars" / "mods",
        "default_sprites_dir": None,
        "allowlist": SW_CORE_ALLOWLIST,
        "optional_factions": (),
        "extended_mods": (),
        "economy_overrides": (),
        "denylist": frozenset(),
    },
}


class ModPatchError(ValueError):
    """Raised when a mod is denylisted, missing, malformed, or fails patching."""


def _unescape_pointer_token(token: str) -> str:
    return token.replace("~1", "/").replace("~0", "~")


def _parse_json_pointer(path: Any) -> list[str]:
    if not isinstance(path, str) or not path.startswith("/"):
        raise ModPatchError(f"Invalid JSON Pointer path (must start with '/'): {path!r}")
    return [_unescape_pointer_token(part) for part in path[1:].split("/")]


def _parse_list_index(token: str, length: int, *, allow_append: bool) -> int:
    if token == "-":
        if allow_append:
            return length
        raise ModPatchError("List append token '-' is only valid for 'add' operations.")
    if not token.isdigit() or (len(token) > 1 and token.startswith("0")):
        raise ModPatchError(f"Invalid array index token: {token!r}")
    idx = int(token)
    upper = length if allow_append else length - 1
    if idx < 0 or idx > upper:
        raise ModPatchError(f"Array index out of bounds: {idx} (length {length})")
    return idx


def _resolve_parent(doc: Any, tokens: list[str]) -> Any:
    current = doc
    for token in tokens[:-1]:
        if isinstance(current, dict):
            if token not in current:
                raise ModPatchError(f"Missing object key in patch path: {token!r}")
            current = current[token]
        elif isinstance(current, list):
            idx = _parse_list_index(token, len(current), allow_append=False)
            current = current[idx]
        else:
            raise ModPatchError(f"Cannot traverse into non-container {type(current).__name__} at {token!r}")
    return current


def apply_json_patch(document: dict[str, Any], patch_ops: Any) -> dict[str, Any]:
    """Apply an RFC 6902 JSON Patch list (add, replace, remove) to a deep copy of document."""
    if not isinstance(patch_ops, list):
        raise ModPatchError(
            f"Patch must be a JSON Patch array (list of ops), got {type(patch_ops).__name__}"
        )

    result = copy.deepcopy(document)
    for index, raw_op in enumerate(patch_ops):
        if not isinstance(raw_op, dict):
            raise ModPatchError(f"Patch op #{index} must be an object, got {type(raw_op).__name__}")
        op = raw_op.get("op")
        if op not in {"add", "replace", "remove"}:
            raise ModPatchError(f"Patch op #{index} uses unsupported op: {op!r}")

        tokens = _parse_json_pointer(raw_op.get("path"))
        parent = _resolve_parent(result, tokens)
        leaf = tokens[-1]

        if op == "add":
            if "value" not in raw_op:
                raise ModPatchError(f"Patch op #{index} ('add') is missing 'value'")
            value = copy.deepcopy(raw_op["value"])
            if isinstance(parent, dict):
                parent[leaf] = value
            elif isinstance(parent, list):
                idx = _parse_list_index(leaf, len(parent), allow_append=True)
                parent.insert(idx, value)
            else:
                raise ModPatchError(f"Patch op #{index} cannot 'add' to {type(parent).__name__}")

        elif op == "replace":
            if "value" not in raw_op:
                raise ModPatchError(f"Patch op #{index} ('replace') is missing 'value'")
            value = copy.deepcopy(raw_op["value"])
            if isinstance(parent, dict):
                if leaf not in parent:
                    raise ModPatchError(f"Patch op #{index} ('replace') target key missing: {leaf!r}")
                parent[leaf] = value
            elif isinstance(parent, list):
                idx = _parse_list_index(leaf, len(parent), allow_append=False)
                parent[idx] = value
            else:
                raise ModPatchError(f"Patch op #{index} cannot 'replace' in {type(parent).__name__}")

        elif op == "remove":
            if isinstance(parent, dict):
                if leaf not in parent:
                    raise ModPatchError(f"Patch op #{index} ('remove') target key missing: {leaf!r}")
                del parent[leaf]
            elif isinstance(parent, list):
                idx = _parse_list_index(leaf, len(parent), allow_append=False)
                del parent[idx]
            else:
                raise ModPatchError(f"Patch op #{index} cannot 'remove' from {type(parent).__name__}")

    return result


def resolve_mod_file(mods_dir: Path, mod_name: str) -> Path:
    """Resolve a mod filename inside mods_dir case-insensitively (Linux-safe)."""
    normalized = mod_name.strip()
    if not normalized:
        raise ModPatchError("Empty mod name")
    if not normalized.lower().endswith(".json"):
        normalized = f"{normalized}.json"

    direct = mods_dir / normalized
    if direct.is_file():
        return direct

    target_lower = normalized.lower()
    if mods_dir.is_dir():
        for entry in mods_dir.iterdir():
            if entry.is_file() and entry.name.lower() == target_lower:
                return entry

    raise ModPatchError(f"Mod file not found in {mods_dir}: {normalized}")


def _remove_duplicate_items(config: dict[str, Any]) -> int:
    """Deduplicate config['items'] by 'id', keeping the latest entry (matches runtime loader)."""
    items = config.get("items")
    if not isinstance(items, list):
        return 0

    seen: set[Any] = set()
    deduped_reversed: list[Any] = []
    removed = 0
    for item in reversed(items):
        if isinstance(item, dict) and "id" in item:
            item_id = item["id"]
            if item_id in seen:
                removed += 1
                continue
            seen.add(item_id)
        deduped_reversed.append(item)

    if removed:
        config["items"] = list(reversed(deduped_reversed))
    return removed


def _canonical_mod_key(name: str) -> str:
    cleaned = Path(name.strip()).name.lower()
    if not cleaned.endswith(".json"):
        cleaned = f"{cleaned}.json"
    return cleaned


def _load_sprite_stems(sprites_dir: Path) -> set[str]:
    if not sprites_dir.is_dir():
        raise ModPatchError(f"Sprites directory not found: {sprites_dir}")
    return {
        entry.stem.lower()
        for entry in sprites_dir.iterdir()
        if entry.is_file() and entry.suffix.lower() == ".swf"
    }


def _filter_ops_by_sprites(patch_ops: list[Any], sprite_stems: set[str]) -> tuple[list[Any], int]:
    """Drop /items add ops whose value.img_name lacks a matching .swf sprite."""
    filtered: list[Any] = []
    skipped = 0
    for op in patch_ops:
        if isinstance(op, dict) and op.get("op") == "add":
            path = op.get("path")
            value = op.get("value")
            if (
                isinstance(path, str)
                and (path == "/items/-" or path.startswith("/items/"))
                and isinstance(value, dict)
            ):
                img_name = value.get("img_name")
                if (
                    isinstance(img_name, str)
                    and img_name.strip()
                    and img_name.strip().lower() not in sprite_stems
                ):
                    skipped += 1
                    continue
        filtered.append(op)
    return filtered, skipped


def _apply_cash_wonder_instant(config: dict[str, Any]) -> bool:
    """Tune Social Empires Cash Wonder (id 1299) so Level 1 players can buy and collect immediately."""
    items = config.get("items")
    if not isinstance(items, list):
        return False
    updated = False
    for item in items:
        if isinstance(item, dict) and str(item.get("id")) == "1299":
            item["in_store"] = "1"
            item["cost"] = "100"
            item["cost_type"] = "g"
            item["collect"] = "1000"
            item["collect_type"] = "c"
            item["activation"] = "5"
            item["min_level"] = "1"
            updated = True
    return updated


def _is_valid_sw_quest(data: Any) -> bool:
    if not isinstance(data, dict):
        return False
    player_info = data.get("playerInfo")
    maps = data.get("maps")
    if not isinstance(player_info, dict) or not isinstance(maps, list) or "privateState" not in data:
        return False
    pid = str(player_info.get("pid", ""))
    if not re.fullmatch(r"100000\d{3}", pid):
        return False
    if not maps:
        return False
    for game_map in maps:
        if not isinstance(game_map, dict):
            return False
        if "oil" not in game_map or "steel" not in game_map:
            return False
        if "stone" in game_map or "food" in game_map:
            return False
        if not isinstance(game_map.get("items"), dict):
            return False
    return True


def stage_quest_maps(
    *,
    game: str,
    mods_dir: Path,
    output_dir: Path,
) -> dict[str, Any]:
    """Validate and stage Social Wars quest village dicts (100000xxx.json) for R2/B2 upload."""
    if game != "social_wars":
        raise ModPatchError(f"Quest staging is only supported for social_wars, got {game!r}")
    if not mods_dir.is_dir():
        raise ModPatchError(f"Mods directory not found: {mods_dir}")

    quest_out_dir = output_dir / game / "villages" / "quest"
    staged: list[str] = []
    skipped_invalid: list[str] = []

    for entry in sorted(mods_dir.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_file() or not _SW_QUEST_FILENAME_RE.fullmatch(entry.name):
            continue
        try:
            payload = json.loads(entry.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            skipped_invalid.append(entry.name)
            continue
        if not _is_valid_sw_quest(payload):
            skipped_invalid.append(entry.name)
            continue
        pid = str(payload["playerInfo"]["pid"])
        quest_out_dir.mkdir(parents=True, exist_ok=True)
        target = quest_out_dir / f"{pid}.json"
        target.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        staged.append(entry.name)

    return {
        "game": game,
        "output_dir": str(quest_out_dir),
        "staged": staged,
        "skipped_invalid": skipped_invalid,
    }


def build_patched_config(
    *,
    game: str,
    base_config_path: Path,
    mods_dir: Path,
    output_path: Path,
    mod_names: list[str],
    skip_missing: bool = False,
    sprites_dir: Path | None = None,
    cash_wonder_instant: bool = False,
) -> dict[str, Any]:
    """Load base config, enforce denylist, apply RFC 6902 mods, dedupe, and write output JSON."""
    if game not in GAME_SPECS:
        raise ModPatchError(f"Unsupported game: {game!r} (expected one of {sorted(GAME_SPECS)})")
    denylist: frozenset[str] = GAME_SPECS[game]["denylist"]
    sprite_stems = _load_sprite_stems(sprites_dir) if sprites_dir is not None else None

    if not base_config_path.is_file():
        raise ModPatchError(f"Base config not found: {base_config_path}")

    try:
        config = json.loads(base_config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ModPatchError(f"Malformed base config JSON {base_config_path}: {exc}") from exc

    if not isinstance(config, dict):
        raise ModPatchError(f"Base config must be a JSON object, got {type(config).__name__}")

    applied: list[str] = []
    skipped: list[str] = []
    skipped_missing_sprites = 0

    for mod_name in mod_names:
        key = _canonical_mod_key(mod_name)
        if key in denylist:
            raise ModPatchError(f"Refusing to apply denylisted/blocked mod for {game}: {mod_name}")

        try:
            mod_path = resolve_mod_file(mods_dir, mod_name)
        except ModPatchError:
            if skip_missing:
                skipped.append(mod_name)
                continue
            raise

        try:
            patch_ops = json.loads(mod_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ModPatchError(f"Malformed mod JSON {mod_path}: {exc}") from exc

        if not isinstance(patch_ops, list):
            raise ModPatchError(
                f"Mod {mod_path.name} is not a JSON Patch array (got {type(patch_ops).__name__}); "
                "mission/save JSON dicts cannot be applied to game_config."
            )

        if sprite_stems is not None:
            patch_ops, dropped = _filter_ops_by_sprites(patch_ops, sprite_stems)
            skipped_missing_sprites += dropped

        config = apply_json_patch(config, patch_ops)
        applied.append(mod_path.name)

    duplicates_removed = _remove_duplicate_items(config)
    cash_wonder_tuned = False
    if cash_wonder_instant and game == "social_empires":
        cash_wonder_tuned = _apply_cash_wonder_instant(config)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(config, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    return {
        "game": game,
        "base_config": str(base_config_path),
        "output": str(output_path),
        "applied": applied,
        "skipped": skipped,
        "skipped_missing_sprites": skipped_missing_sprites,
        "duplicates_removed": duplicates_removed,
        "cash_wonder_instant": cash_wonder_tuned,
        "items_count": len(config.get("items", [])) if isinstance(config.get("items"), list) else 0,
    }


def _find_default_base_config(game: str) -> Path:
    candidates: tuple[Path, ...] = GAME_SPECS[game]["default_base_candidates"]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--game",
        choices=sorted(GAME_SPECS),
        required=True,
        help="Target game slug to pre-patch.",
    )
    parser.add_argument(
        "--base-config",
        type=Path,
        default=None,
        help="Path to the base game_config JSON (defaults to extracted legacy/local config).",
    )
    parser.add_argument(
        "--mods-dir",
        type=Path,
        default=None,
        help="Directory containing extracted mod JSON files.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output path for pre-patched config JSON (default: download_assets/patched_configs/<game>/config/<file>).",
    )
    parser.add_argument(
        "--mods",
        nargs="*",
        default=None,
        help="Explicit mod filenames to apply (still enforced against denylist).",
    )
    parser.add_argument(
        "--no-factions",
        action="store_true",
        help="For social_empires, apply only core allowlist mods and skip optional verified faction packs.",
    )
    parser.add_argument(
        "--skip-missing",
        action="store_true",
        help="Skip allowlisted mod files that are absent from --mods-dir instead of failing.",
    )
    parser.add_argument(
        "--sprites-dir",
        type=Path,
        default=None,
        help="Optional directory of *.swf building sprites; skips add /items ops with missing sprites.",
    )
    parser.add_argument(
        "--cash-wonder-instant",
        action="store_true",
        help="For social_empires, tune Cash Wonder (1299) to 100 coins cost, 1000 cash every 5s, min_level 1.",
    )
    parser.add_argument(
        "--stage-quests",
        action="store_true",
        help="For social_wars, validate and stage 100000xxx.json quest maps into <staging>/<game>/villages/quest/.",
    )
    parser.add_argument(
        "--quests-only",
        action="store_true",
        help="For social_wars, only stage 100000xxx.json quest maps (skip main.json config patching).",
    )
    args = parser.parse_args(argv)

    spec = GAME_SPECS[args.game]
    base_config_path = args.base_config or _find_default_base_config(args.game)
    mods_dir = args.mods_dir or spec["default_mods_dir"]
    output_path = args.output or (DEFAULT_STAGING_ROOT / args.game / "config" / spec["config_filename"])
    sprites_dir: Path | None = args.sprites_dir
    if sprites_dir is None and spec["default_sprites_dir"] is not None:
        candidate_sprites: Path = spec["default_sprites_dir"]
        if candidate_sprites.is_dir():
            sprites_dir = candidate_sprites

    if args.mods is not None:
        mod_names = list(args.mods)
    elif args.no_factions:
        mod_names = list(spec["allowlist"])
    else:
        mod_names = [
            *spec["extended_mods"],
            *spec["optional_factions"],
            *spec["allowlist"],
            *spec["economy_overrides"],
        ]

    try:
        combined: dict[str, Any] = {}
        if not args.quests_only:
            combined = build_patched_config(
                game=args.game,
                base_config_path=base_config_path,
                mods_dir=mods_dir,
                output_path=output_path,
                mod_names=mod_names,
                skip_missing=args.skip_missing,
                sprites_dir=sprites_dir,
                cash_wonder_instant=args.cash_wonder_instant,
            )
        if args.stage_quests or args.quests_only:
            quest_report = stage_quest_maps(
                game=args.game,
                mods_dir=mods_dir,
                output_dir=DEFAULT_STAGING_ROOT,
            )
            combined["quests"] = quest_report
    except ModPatchError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    print(json.dumps(combined, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
