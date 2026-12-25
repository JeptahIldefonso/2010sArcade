"""Frozen Slice 3D tests for farmville_1 multi-user PyAMF backend.

Verifies:
- Removal of runtime WARC download/extract, CACHE_DIR writes, SAVES_DIR writes,
  unhandled.log writes, and SSRF /proxy fetches
- normalize_ruffle_amf shim (AMF0 MixedArray -> Python list, whole-number float -> int)
- Cookie zero-trust auth (missing/tampered/expired -> 401, spoofed AMF uid ignored, sliding cookie)
- Authenticated save/load round-trip, tempId stripping, and 2-account isolation across LRU flush/reload
- In-place save migration (`migrate_loaded_save`) executed on loaded legacy saves
- Cross-user neighbor mutation blocked (`neighbor_act` never mutates another player's session)
- Active lease fencing (`active_lease_id` HTTP 409) on stale-tab gateway.php writes
- Guest mode (`guest_<random_id>`) strictly in-memory, TTL-evicted, zero DB calls, caution banner
- Static asset routes redirect to `${STATIC_ASSETS_BASE_URL}/farmville_1/<path>` or fall back read-only
- Asset measurement script (`scripts/measure_farmville_assets.py`) counts deduplicated entries
- Health check `/healthz`
"""

from __future__ import annotations

import ast
import base64
import copy
import hashlib
import hmac
import json
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyamf
import pytest
from pyamf import remoting

REPO_ROOT = Path(__file__).resolve().parents[3]
FV_DIR = Path(__file__).resolve().parents[1]
CLOUD_SAVE_DIR = REPO_ROOT / "packages" / "cloud-save-py"
SCRIPTS_DIR = REPO_ROOT / "scripts"

for p in (str(FV_DIR), str(CLOUD_SAVE_DIR), str(SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

TEST_SECRET_HEX = "ab" * 32  # 256-bit test secret (64 hex chars)
GAME_SLUG = "farmville_1"
GATEWAY_PATH = "/flashservices/gateway.php"
GUEST_BANNER_TEXT = (
    "Playing as Guest — progress will not be saved. "
    "Sign in with Google to save your progress to the cloud."
)


def _sign_session(payload: dict[str, Any], secret_hex: str = TEST_SECRET_HEX) -> str:
    encoded = (
        base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8"))
        .rstrip(b"=")
        .decode("ascii")
    )
    sig = (
        base64.urlsafe_b64encode(
            hmac.new(bytes.fromhex(secret_hex), encoded.encode("utf-8"), hashlib.sha256).digest()
        )
        .rstrip(b"=")
        .decode("ascii")
    )
    return f"{encoded}.{sig}"


def _make_user_cookie(user_id: uuid.UUID, lease_id: uuid.UUID, exp_offset: int = 3600) -> str:
    return _sign_session(
        {
            "mode": "user",
            "userId": str(user_id),
            "leaseId": str(lease_id),
            "exp": int(time.time()) + exp_offset,
        }
    )


def _make_guest_cookie(guest_id: str | None = None, exp_offset: int = 3600) -> tuple[str, str]:
    gid = guest_id or f"guest_{uuid.uuid4().hex}"
    token = _sign_session(
        {
            "mode": "guest",
            "guestId": gid,
            "exp": int(time.time()) + exp_offset,
        }
    )
    return gid, token


def _encode_fv_amf_batch(
    calls: list[tuple[str, list[Any]]],
    *,
    spoofed_uid: str = "99999999",
    target: str = "/1",
) -> bytes:
    """Build an AMF0 remoting envelope matching FarmVille 1 Flash/Ruffle requests."""
    requests = [
        pyamf.ASObject(functionName=fn, sequence=idx + 1, params=params)
        for idx, (fn, params) in enumerate(calls)
    ]
    envelope = remoting.Envelope(pyamf.AMF0)
    envelope[target] = remoting.Request("null", [pyamf.ASObject(uid=spoofed_uid), requests])
    return remoting.encode(envelope, strict=True).getvalue()


def _decode_fv_amf_response(data: bytes, *, target: str = "/1") -> dict[str, Any]:
    envelope = remoting.decode(data)
    body = envelope[target].body
    assert isinstance(body, dict)
    return body


class FakeCloudSaveStore:
    """Thread-safe in-memory stand-in for CloudSaveStore that records every call."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.profiles: dict[uuid.UUID, int] = {}
        self.saves: dict[tuple[uuid.UUID, str], dict[str, Any]] = {}
        self.leases: dict[tuple[uuid.UUID, str], uuid.UUID | None] = {}
        self.backups: list[tuple[uuid.UUID, str, dict[str, Any], bool]] = []
        self.call_log: list[tuple[str, str]] = []
        self._next_legacy = 10_000_000

    def get_or_create_profile(self, user_id: uuid.UUID) -> int:
        with self._lock:
            self.call_log.append(("get_or_create_profile", str(user_id)))
            if user_id not in self.profiles:
                self.profiles[user_id] = self._next_legacy
                self._next_legacy += 1
            return self.profiles[user_id]

    def load_save(self, user_id: uuid.UUID, game_slug: str) -> Any:
        from cloud_save_py.store import SaveRecord

        with self._lock:
            self.call_log.append(("load_save", str(user_id)))
            key = (user_id, game_slug)
            if key not in self.saves:
                return None
            return SaveRecord(
                user_id=user_id,
                game_slug=game_slug,
                save_data=copy.deepcopy(self.saves[key]),
                active_lease_id=self.leases.get(key),
                updated_at=datetime.now(timezone.utc),
            )

    def claim_lease(
        self,
        user_id: uuid.UUID,
        game_slug: str,
        lease_id: uuid.UUID,
    ) -> uuid.UUID:
        with self._lock:
            self.call_log.append(("claim_lease", str(user_id)))
            self.leases[(user_id, game_slug)] = lease_id
            return lease_id

    def write_save(
        self,
        user_id: uuid.UUID,
        game_slug: str,
        save_data: dict[str, Any],
        *,
        lease_id: uuid.UUID | None = None,
    ) -> Any:
        from cloud_save_py.store import LeaseConflictError, SaveRecord

        with self._lock:
            self.call_log.append(("write_save", str(user_id)))
            key = (user_id, game_slug)
            active_lease = self.leases.get(key)
            if active_lease is not None and active_lease != lease_id:
                raise LeaseConflictError(
                    f"Stale lease {lease_id} for user {user_id}; active is {active_lease}"
                )
            self.saves[key] = copy.deepcopy(save_data)
            self.leases[key] = lease_id
            return SaveRecord(
                user_id=user_id,
                game_slug=game_slug,
                save_data=copy.deepcopy(save_data),
                active_lease_id=lease_id,
                updated_at=datetime.now(timezone.utc),
            )

    def maybe_backup_save(
        self,
        user_id: uuid.UUID,
        game_slug: str,
        save_data: dict[str, Any],
        *,
        is_session_start: bool = False,
    ) -> bool:
        with self._lock:
            self.call_log.append(("maybe_backup_save", str(user_id)))
            self.backups.append((user_id, game_slug, copy.deepcopy(save_data), is_session_start))
            return True


@pytest.fixture
def fv_env(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setenv("APP_SECRET_KEY", TEST_SECRET_HEX)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STATIC_ASSETS_BASE_URL", raising=False)

    import player
    import server
    from save_manager import SaveManager

    store = FakeCloudSaveStore()
    manager = SaveManager(
        store=store,
        initial_village=player.get_initial_village(),
        game_slug=GAME_SLUG,
        max_users=4,
        max_guests=4,
        flush_interval_s=3600.0,
        guest_ttl_s=60.0,
        start_flusher=False,
    )
    player.configure_save_manager(manager)
    server.app.config["TESTING"] = True
    return {
        "app": server.app,
        "client": server.app.test_client(use_cookies=False),
        "store": store,
        "manager": manager,
        "player": player,
        "server": server,
    }


def test_no_disk_writes_warc_downloads_or_ssrf_proxy() -> None:
    """Backend source files must never download WARCs, write cache/saves/logs, or proxy URLs."""
    assert not (FV_DIR / "assets.py").exists()
    assert not (FV_DIR / "warc_extractor").exists()

    banned_substrings = (
        "archive.org/download/original-farmville",
        "warc_extractor",
        "requests.get(",
        "urlretrieve",
        "SAVES_DIR",
        "CACHE_DIR",
        "UNHANDLED_LOG",
        "os.mkdir(",
        "os.makedirs(",
        "os.replace(",
        "shutil.rmtree(",
    )
    for py_file in sorted(FV_DIR.glob("*.py")):
        source = py_file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(py_file))
        for token in banned_substrings:
            assert token not in source, f"Forbidden token {token!r} found in {py_file.name}"
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open":
                for arg in node.args[1:2]:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        assert not any(m in arg.value for m in ("w", "a", "+")), (
                            f"Writable open() mode {arg.value!r} in {py_file.name}"
                        )
                for kw in node.keywords:
                    if kw.arg == "mode" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        assert not any(m in kw.value.value for m in ("w", "a", "+")), (
                            f"Writable open() mode {kw.value.value!r} in {py_file.name}"
                        )


def test_normalize_ruffle_amf_converts_mixed_array_and_whole_floats() -> None:
    from amf_shim import normalize_ruffle_amf

    mixed = pyamf.MixedArray({0: "first", 1: 42.0, 2: 3.5})
    assert normalize_ruffle_amf(mixed) == ["first", 42, 3.5]

    str_mixed = pyamf.MixedArray({"0": "a", "1": "b"})
    assert normalize_ruffle_amf(str_mixed) == ["a", "b"]

    sparse = pyamf.MixedArray({"foo": 1.0, "bar": True, "nan": float("nan")})
    out = normalize_ruffle_amf(sparse)
    assert isinstance(out, dict)
    assert out["foo"] == 1 and type(out["foo"]) is int
    assert out["bar"] is True


def test_auth_rejects_missing_tampered_expired_and_ignores_spoofed_uid(fv_env: dict[str, Any]) -> None:
    client = fv_env["client"]
    store: FakeCloudSaveStore = fv_env["store"]
    payload = _encode_fv_amf_batch([("UserService.initUser", ["Alice", 0, True, True])])

    assert client.get("/healthz").status_code == 200
    assert client.get("/").status_code == 401
    assert client.post(GATEWAY_PATH, data=payload, content_type="application/x-amf").status_code == 401
    assert client.get("/", headers={"Cookie": "arcade_session=bad.sig"}).status_code == 401

    user_a = uuid.uuid4()
    lease_a = uuid.uuid4()
    expired = _make_user_cookie(user_a, lease_a, exp_offset=-10)
    assert client.get("/", headers={"Cookie": f"arcade_session={expired}"}).status_code == 401

    # Valid cookie ignores spoofed AMF uid="99999999" and uses legacy_uid from store
    cookie = _make_user_cookie(user_a, lease_a)
    res = client.post(
        GATEWAY_PATH,
        data=payload,
        content_type="application/x-amf",
        headers={"Cookie": f"arcade_session={cookie}"},
    )
    assert res.status_code == 200
    assert res.mimetype == "application/x-amf"
    set_cookie = res.headers.get("Set-Cookie", "")
    assert "arcade_session=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=Lax" in set_cookie
    assert "Secure" in set_cookie

    decoded = _decode_fv_amf_response(res.data)
    init_data = decoded["data"][0]["data"]
    assert init_data["userInfo"]["player"]["userId"] == str(store.profiles[user_a])
    assert init_data["userInfo"]["player"]["userId"] != "99999999"


def test_two_account_isolation_tempid_stripping_and_migrate_loaded_save(fv_env: dict[str, Any]) -> None:
    client = fv_env["client"]
    store: FakeCloudSaveStore = fv_env["store"]
    manager = fv_env["manager"]
    player = fv_env["player"]

    user_a = uuid.uuid4()
    lease_a = uuid.uuid4()
    user_b = uuid.uuid4()
    lease_b = uuid.uuid4()

    # Seed user A with an unmigrated legacy save shape (verifies migrate_loaded_save runs in-place)
    legacy_save = copy.deepcopy(player.get_initial_village())
    legacy_save["version"] = "0.01a"
    legacy_save["userInfo"]["player"]["lonelyAnimalCode"] = 0
    legacy_save["snExtendedPermissions"] = ["publish_actions"]
    legacy_save["witherOn"] = True
    legacy_save["motdSeenFlags"] = 0
    legacy_save["userInfo"]["avatar"] = {}
    legacy_save["world"]["objectsArray"].append(
        {
            "id": 999,
            "tempId": 63000,
            "className": "Plot",
            "state": "plowed",
            "itemName": None,
            "position": {"x": 10, "y": 10, "z": 0},
            "deleted": False,
        }
    )
    store.saves[(user_a, GAME_SLUG)] = legacy_save
    store.leases[(user_a, GAME_SLUG)] = lease_a

    # Open user A and verify migration + set seen flag
    cookie_a = _make_user_cookie(user_a, lease_a)
    res_a = client.post(
        GATEWAY_PATH,
        data=_encode_fv_amf_batch(
            [
                ("UserService.initUser", ["Alice", 0, True, True]),
                ("UserService.setSeenFlag", ["slice3d_alice_flag"]),
            ]
        ),
        content_type="application/x-amf",
        headers={"Cookie": f"arcade_session={cookie_a}"},
    )
    assert res_a.status_code == 200
    assert manager.flush_all() == 1

    persisted_a = store.saves[(user_a, GAME_SLUG)]
    assert persisted_a["userInfo"]["player"]["lonelyAnimalCode"] == ""
    assert persisted_a["snExtendedPermissions"] == {"publish_actions": True}
    assert isinstance(persisted_a["witherOn"], dict)
    assert isinstance(persisted_a["motdSeenFlags"], dict)
    assert persisted_a["userInfo"]["avatar"] is None
    assert persisted_a["userInfo"]["player"]["seenFlags"]["slice3d_alice_flag"] is True
    assert all("tempId" not in obj for obj in persisted_a["world"]["objectsArray"])

    # Open user B and confirm total isolation + static neighbors only (no user A in neighbors)
    cookie_b = _make_user_cookie(user_b, lease_b)
    res_b = client.post(
        GATEWAY_PATH,
        data=_encode_fv_amf_batch([("UserService.initUser", ["Bob", 0, True, True])]),
        content_type="application/x-amf",
        headers={"Cookie": f"arcade_session={cookie_b}"},
    )
    assert res_b.status_code == 200
    init_b = _decode_fv_amf_response(res_b.data)["data"][0]["data"]
    assert "slice3d_alice_flag" not in init_b["userInfo"]["player"]["seenFlags"]
    assert str(user_a) not in init_b["userInfo"]["player"]["neighbors"]
    assert str(store.profiles[user_a]) not in init_b["userInfo"]["player"]["neighbors"]


def test_neighbor_act_cannot_mutate_another_player(fv_env: dict[str, Any]) -> None:
    client = fv_env["client"]
    manager = fv_env["manager"]

    user_a = uuid.uuid4()
    lease_a = uuid.uuid4()
    user_b = uuid.uuid4()
    lease_b = uuid.uuid4()

    cookie_a = _make_user_cookie(user_a, lease_a)
    cookie_b = _make_user_cookie(user_b, lease_b)

    assert (
        client.post(
            GATEWAY_PATH,
            data=_encode_fv_amf_batch([("UserService.initUser", ["Alice", 0, True, True])]),
            content_type="application/x-amf",
            headers={"Cookie": f"arcade_session={cookie_a}"},
        ).status_code
        == 200
    )
    before_count = len(manager.get_session(str(user_a))["world"]["objectsArray"])

    evil_obj = {"id": 424242, "className": "Plot", "state": "plowed", "itemName": None}
    res_b = client.post(
        GATEWAY_PATH,
        data=_encode_fv_amf_batch(
            [
                ("UserService.initUser", ["Bob", 0, True, True]),
                (
                    "WorldService.performAction",
                    ["neighborAct", evil_obj, [{"hostId": str(user_a), "actionType": "plow"}]],
                ),
            ]
        ),
        content_type="application/x-amf",
        headers={"Cookie": f"arcade_session={cookie_b}"},
    )
    assert res_b.status_code == 200
    after_objects = manager.get_session(str(user_a))["world"]["objectsArray"]
    assert len(after_objects) == before_count
    assert all(obj.get("id") != 424242 for obj in after_objects)


def test_active_lease_fencing_returns_409_on_stale_tab(fv_env: dict[str, Any]) -> None:
    client = fv_env["client"]
    store: FakeCloudSaveStore = fv_env["store"]

    user_a = uuid.uuid4()
    lease_1 = uuid.uuid4()
    lease_2 = uuid.uuid4()
    cookie_1 = _make_user_cookie(user_a, lease_1)
    cookie_2 = _make_user_cookie(user_a, lease_2)

    r1 = client.post(
        GATEWAY_PATH,
        data=_encode_fv_amf_batch(
            [
                ("UserService.initUser", ["Tab1", 0, True, True]),
                ("UserService.setSeenFlag", ["from_tab_1"]),
            ]
        ),
        content_type="application/x-amf",
        headers={"Cookie": f"arcade_session={cookie_1}"},
    )
    assert r1.status_code == 200

    # Tab 2 opens and claims the active lease
    r2 = client.get("/", headers={"Cookie": f"arcade_session={cookie_2}"})
    assert r2.status_code == 200
    assert store.leases[(user_a, GAME_SLUG)] == lease_2

    # Stale tab 1 attempts to write -> 409 conflict without leaking lease IDs
    stale = client.post(
        GATEWAY_PATH,
        data=_encode_fv_amf_batch([("UserService.setSeenFlag", ["stale_overwrite"])]),
        content_type="application/x-amf",
        headers={"Cookie": f"arcade_session={cookie_1}"},
    )
    assert stale.status_code == 409
    assert str(lease_2) not in stale.get_data(as_text=True)
    assert str(user_a) not in stale.get_data(as_text=True)


def test_guest_mode_strictly_in_memory_zero_db_and_banner(fv_env: dict[str, Any]) -> None:
    client = fv_env["client"]
    store: FakeCloudSaveStore = fv_env["store"]
    manager = fv_env["manager"]

    guest_id, guest_token = _make_guest_cookie()
    page = client.get("/", headers={"Cookie": f"arcade_session={guest_token}"})
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert GUEST_BANNER_TEXT in html
    assert "/games/farmville_1" in html

    gw = client.post(
        GATEWAY_PATH,
        data=_encode_fv_amf_batch(
            [
                ("UserService.initUser", ["Guest", 0, True, True]),
                ("UserService.setSeenFlag", ["guest_flag"]),
            ],
            spoofed_uid="10000000",
        ),
        content_type="application/x-amf",
        headers={"Cookie": f"arcade_session={guest_token}"},
    )
    assert gw.status_code == 200
    assert store.call_log == []
    assert store.saves == {}
    assert manager.get_session(guest_id)["userInfo"]["player"]["seenFlags"]["guest_flag"] is True

    # Guest TTL eviction cleans up memory
    manager._guest_cache[guest_id].last_access -= 120.0
    assert manager.evict_expired_guests() == 1
    assert manager.get_session(guest_id) is None


def test_static_assets_redirect_to_r2_and_block_traversal_and_proxy(
    fv_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = fv_env["client"]

    # /proxy SSRF endpoint is disabled
    assert client.get("/proxy?url=http://169.254.169.254/latest/meta-data/").status_code in (
        403,
        404,
        410,
    )

    monkeypatch.setenv("STATIC_ASSETS_BASE_URL", "https://cdn.arcade.example")
    r_asset = client.get("/assets/Environment/test.swf")
    assert r_asset.status_code == 302
    assert r_asset.headers["Location"] == (
        "https://cdn.arcade.example/farmville_1/assets/Environment/test.swf"
    )

    r_xml = client.get("/xml/gz/v855098/gameSettings.xml.gz")
    assert r_xml.status_code == 302
    assert r_xml.headers["Location"] == (
        "https://cdn.arcade.example/farmville_1/xml/gz/v855098/gameSettings.xml.gz"
    )

    r_embed = client.get("/embeds/Flash/v855097-855094/FarmGame.swf")
    assert r_embed.status_code == 302
    assert r_embed.headers["Location"] == (
        "https://cdn.arcade.example/farmville_1/embeds/Flash/v855097-855094/FarmGame.swf"
    )

    # Path traversal blocked
    assert client.get("/assets/..%2f..%2fetc/passwd").status_code in (400, 404)

    # Mastery signs stub remains valid gzipped empty AMF response
    r_ms = client.get("/masterysigns/v1/masterysign_items.amf.gz")
    assert r_ms.status_code == 200
    assert r_ms.headers.get("Content-Encoding") == "gzip"


def test_measure_farmville_assets_script_deduplicates_manifest(tmp_path: Path) -> None:
    import measure_farmville_assets

    asset_root = tmp_path / "assets"
    (asset_root / "crops").mkdir(parents=True)
    (asset_root / "crops" / "wheat_a.png").write_bytes(b"same-bytes-1234")
    (asset_root / "crops" / "wheat_b.png").write_bytes(b"same-bytes-1234")
    (asset_root / "crops" / "tractor.swf").write_bytes(b"swf-unique-data")
    (asset_root / "crops" / "source.fla").write_bytes(b"should-be-pruned")

    report = measure_farmville_assets.measure_extracted_assets(asset_root)
    assert report["total_files"] == 4
    assert report["runtime_files"] == 3
    assert report["pruned_files"] == 1
    assert report["unique_runtime_files"] == 2
    assert report["unique_runtime_bytes"] == len(b"same-bytes-1234") + len(b"swf-unique-data")
    assert report["duplicate_bytes_saved"] == len(b"same-bytes-1234")
