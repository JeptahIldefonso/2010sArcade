"""Frozen Slice 3C tests for empires_and_allies multi-user PyAMF/AMF3 backend.

Verifies:
- Removal of SQLite / Flask-Session / disk-write / single-user hazards
- normalize_ruffle_amf shim (AMF0 MixedArray -> Python list, whole-number float -> int)
- Cookie zero-trust auth (missing/tampered/expired -> 401, spoofed uid ignored, sliding cookie)
- Authenticated save/load round-trip & 2-account isolation across LRU cache flush/reload
- BattleContext JSON-safe round-trip (no msgpack/SQLite)
- Active lease fencing (`active_lease_id` HTTP 409) on stale-tab gateway.php writes
- Guest mode (`guest_<random_id>`) strictly in-memory, TTL-evicted, zero DB calls
- Static asset route redirects to `${STATIC_ASSETS_BASE_URL}/empires_and_allies/<path>` or falls back read-only
- Health check `/healthz` and all 3 gateway.php route aliases
"""

from __future__ import annotations

import ast
import base64
import copy
import hashlib
import hmac
import json
import math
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
EA_DIR = Path(__file__).resolve().parents[1]
CLOUD_SAVE_DIR = REPO_ROOT / "packages" / "cloud-save-py"

for p in (str(EA_DIR), str(CLOUD_SAVE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

TEST_SECRET_HEX = "ef" * 32  # 256-bit test secret (64 hex chars)
GAME_SLUG = "empires_and_allies"
GATEWAY_PATH = "/127.0.0.1flashservices/gateway.php"
GATEWAY_ALIASES = (
    "/flashservices/gateway.php",
    "/127.0.0.1flashservices/gateway.php",
    "/files/empire-s.assets.zgncdn.com/assets/109338/127.0.0.1flashservices/gateway.php",
)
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


def _encode_amf_batch(calls: list[tuple[str, list[Any]]], *, target: str = "/1") -> bytes:
    """Build an AMF0 remoting envelope matching Empires & Allies Flash/Ruffle requests."""
    requests = [
        pyamf.ASObject(functionName=fn, sequence=idx + 1, params=params)
        for idx, (fn, params) in enumerate(calls)
    ]
    envelope = remoting.Envelope(pyamf.AMF0)
    envelope[target] = remoting.Request("null", [0, requests])
    return remoting.encode(envelope, strict=True).getvalue()


def _decode_amf_response(data: bytes, *, target: str = "/1") -> dict[str, Any]:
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
            key = (user_id, game_slug)
            self.leases[key] = lease_id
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
def ea_env(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setenv("APP_SECRET_KEY", TEST_SECRET_HEX)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STATIC_ASSETS_BASE_URL", raising=False)

    import save_manager
    import server
    import sessions

    fake_store = FakeCloudSaveStore()
    manager = save_manager.SaveManager(
        store=fake_store,
        initial_island=sessions.get_initial_island(),
        game_slug=GAME_SLUG,
        max_users=2,
        max_guests=16,
        flush_interval_s=60.0,
        guest_ttl_s=0.2,
        start_flusher=False,
    )
    sessions.configure_save_manager(manager)
    server.app.config["TESTING"] = True
    return {
        "client": server.app.test_client(use_cookies=False),
        "server": server,
        "sessions": sessions,
        "manager": manager,
        "store": fake_store,
        "save_manager": save_manager,
    }


def test_single_user_and_sqlite_hazards_removed() -> None:
    forbidden_substrings = [
        "save.db",
        "sqlite://",
        "SQLAlchemy",
        "flask_session",
        "SingleInstance",
        "webbrowser",
        "editor.edit",
        "daiquiri",
        "os.mkdir(",
        "os.makedirs(",
        "urlretrieve(",
        "requests.get(",
        "app.secret_key = os.urandom",
    ]
    checked_files = [
        "amf_shim.py",
        "arcade_auth.py",
        "bundle.py",
        "save_manager.py",
        "server.py",
        "sessions.py",
        "wsgi.py",
    ]
    for name in checked_files:
        path = EA_DIR / name
        assert path.exists(), f"Missing expected module: {path}"
        source = path.read_text(encoding="utf-8")
        for token in forbidden_substrings:
            assert token not in source, f"Forbidden hazard {token!r} found in {name}"
        ast.parse(source, filename=name)


def test_normalize_ruffle_amf_mixed_array_and_float_coercion() -> None:
    from amf_shim import normalize_ruffle_amf

    dense_int = pyamf.MixedArray({0: "alpha", 1: 42.0, 2: pyamf.MixedArray({0: 1.0, 1: 2.5})})
    assert normalize_ruffle_amf(dense_int) == ["alpha", 42, [1, 2.5]]

    dense_str = pyamf.MixedArray({"0": "zero", "1": 7.0, "2": True})
    normalized_str = normalize_ruffle_amf(dense_str)
    assert normalized_str == ["zero", 7, True]
    assert type(normalized_str[1]) is int
    assert type(normalized_str[2]) is bool

    assoc = pyamf.MixedArray({"name": "HQ", "count": 3.0, "ratio": 1.25})
    normalized_assoc = normalize_ruffle_amf(assoc)
    assert isinstance(normalized_assoc, dict)
    assert normalized_assoc == {"name": "HQ", "count": 3, "ratio": 1.25}
    assert type(normalized_assoc["count"]) is int
    assert type(normalized_assoc["ratio"]) is float

    nested = pyamf.ASObject(
        {
            "coords": pyamf.MixedArray({0: 10.0, 1: -0.0, 2: -5.0}),
            "flag": False,
            "nan": float("nan"),
            "inf": float("inf"),
        }
    )
    out = normalize_ruffle_amf(nested)
    assert out["coords"] == [10, 0, -5]
    assert all(type(v) is int for v in out["coords"])
    assert type(out["flag"]) is bool
    assert math.isnan(out["nan"])
    assert math.isinf(out["inf"])

    # Full AMF0 wire round-trip
    raw = _encode_amf_batch(
        [
            (
                "WorldService.performAction",
                [
                    "place",
                    pyamf.MixedArray({0: 10001.0, 1: 20.0}),
                ],
            )
        ]
    )
    decoded = remoting.decode(raw)
    body = normalize_ruffle_amf(decoded.bodies[0][1].body)
    assert isinstance(body, list)
    assert body[1][0]["params"] == ["place", [10001, 20]]
    assert all(type(v) is int for v in body[1][0]["params"][1])


def test_healthz_and_gateway_aliases(ea_env: dict[str, Any]) -> None:
    client = ea_env["client"]
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.get_json() == {"status": "ok", "game": GAME_SLUG}

    user_id = uuid.uuid4()
    lease_id = uuid.uuid4()
    cookie = _make_user_cookie(user_id, lease_id)
    payload = _encode_amf_batch([("UserService.initUser", [])])
    for path in GATEWAY_ALIASES:
        res = client.post(
            path,
            data=payload,
            content_type="application/x-amf",
            headers={"Cookie": f"arcade_session={cookie}"},
        )
        assert res.status_code == 200, f"Gateway alias failed: {path}"
        assert res.mimetype == "application/x-amf"
        decoded = _decode_amf_response(res.data)
        assert decoded["errorType"] == 0
        assert len(decoded["data"]) == 1


def test_gateway_rejects_missing_tampered_and_expired_cookies(ea_env: dict[str, Any]) -> None:
    client = ea_env["client"]
    payload = _encode_amf_batch([("UserService.initUser", [])])

    assert client.post(GATEWAY_PATH, data=payload, content_type="application/x-amf").status_code == 401
    assert (
        client.post(
            GATEWAY_PATH,
            data=payload,
            content_type="application/x-amf",
            headers={"Cookie": "arcade_session=tampered.signature"},
        ).status_code
        == 401
    )
    expired = _make_user_cookie(uuid.uuid4(), uuid.uuid4(), exp_offset=-10)
    assert (
        client.post(
            GATEWAY_PATH,
            data=payload,
            content_type="application/x-amf",
            headers={"Cookie": f"arcade_session={expired}"},
        ).status_code
        == 401
    )


def test_authenticated_round_trip_isolation_and_battle_context_json(ea_env: dict[str, Any]) -> None:
    client = ea_env["client"]
    store: FakeCloudSaveStore = ea_env["store"]
    save_manager = ea_env["save_manager"]
    sessions = ea_env["sessions"]

    user_a = uuid.uuid4()
    lease_a = uuid.uuid4()
    cookie_a = _make_user_cookie(user_a, lease_a)

    user_b = uuid.uuid4()
    lease_b = uuid.uuid4()
    cookie_b = _make_user_cookie(user_b, lease_b)

    # Init user A and rename world (spoofed userId ignored)
    init_a = client.post(
        GATEWAY_PATH,
        data=_encode_amf_batch(
            [
                ("UserService.initUser", [{"uid": str(user_b)}]),
                ("UserService.setWorldName", ["Citadel Alpha"]),
            ]
        ),
        content_type="application/x-amf",
        headers={"Cookie": f"arcade_session={cookie_a}"},
    )
    assert init_a.status_code == 200
    set_cookie = init_a.headers.get("Set-Cookie", "")
    assert "HttpOnly" in set_cookie
    assert "SameSite=Lax" in set_cookie
    assert "Secure" in set_cookie

    # Init user B with distinct world name
    init_b = client.post(
        GATEWAY_PATH,
        data=_encode_amf_batch(
            [
                ("UserService.initUser", []),
                ("UserService.setWorldName", ["Bastion Beta"]),
            ]
        ),
        content_type="application/x-amf",
        headers={"Cookie": f"arcade_session={cookie_b}"},
    )
    assert init_b.status_code == 200

    assert (user_a, GAME_SLUG) in store.saves
    assert (user_b, GAME_SLUG) in store.saves
    assert store.saves[(user_a, GAME_SLUG)]["user_object"]["userInfo"]["worldName"] == "Citadel Alpha"
    assert store.saves[(user_b, GAME_SLUG)]["user_object"]["userInfo"]["worldName"] == "Bastion Beta"
    assert store.saves[(user_a, GAME_SLUG)]["user_object"]["userInfo"]["player"]["uid"] != (
        store.saves[(user_b, GAME_SLUG)]["user_object"]["userInfo"]["player"]["uid"]
    )
    # Must be strictly JSON-serializable for PostgreSQL JSONB
    json.dumps(store.saves[(user_a, GAME_SLUG)])

    # BattleContext JSON-safe encoding/decoding round-trip
    ctx = save_manager.BattleContext(
        map_name="camp001",
        island=2,
        replaying=True,
        kind="campaign",
        player_fleet="fleet1_army",
        enemy_fleet="enemy1",
    )
    encoded_ctx = save_manager.encode_for_jsonb({"battle": ctx})
    assert isinstance(encoded_ctx["battle"], dict)
    json.dumps(encoded_ctx)
    decoded_ctx = save_manager.decode_from_jsonb(encoded_ctx)["battle"]
    assert isinstance(decoded_ctx, save_manager.BattleContext)
    assert decoded_ctx.map_name == "camp001"
    assert decoded_ctx.island == 2
    assert decoded_ctx.replaying is True
    assert decoded_ctx.kind == "campaign"

    # Simulate fresh process / cold LRU cache reload from backing store
    fresh_manager = save_manager.SaveManager(
        store=store,
        initial_island=sessions.get_initial_island(),
        game_slug=GAME_SLUG,
        max_users=2,
        flush_interval_s=60.0,
        start_flusher=False,
    )
    reloaded_a = fresh_manager.open_user_session(user_a, uuid.uuid4(), claim_lease=True)
    reloaded_b = fresh_manager.open_user_session(user_b, uuid.uuid4(), claim_lease=True)
    assert reloaded_a["user_object"]["userInfo"]["worldName"] == "Citadel Alpha"
    assert reloaded_b["user_object"]["userInfo"]["worldName"] == "Bastion Beta"
    # Multi-user isolation: get_saves() must NEVER expose other players' saves
    assert sessions.get_saves() == []


def test_active_lease_id_fencing_returns_409_for_stale_tab(ea_env: dict[str, Any]) -> None:
    client = ea_env["client"]
    store: FakeCloudSaveStore = ea_env["store"]

    user_id = uuid.uuid4()
    lease_1 = uuid.uuid4()
    lease_2 = uuid.uuid4()
    cookie_1 = _make_user_cookie(user_id, lease_1)
    cookie_2 = _make_user_cookie(user_id, lease_2)

    open_1 = client.post(
        GATEWAY_PATH,
        data=_encode_amf_batch(
            [
                ("UserService.initUser", []),
                ("UserService.setWorldName", ["Tab One Save"]),
            ]
        ),
        content_type="application/x-amf",
        headers={"Cookie": f"arcade_session={cookie_1}"},
    )
    assert open_1.status_code == 200
    assert store.leases[(user_id, GAME_SLUG)] == lease_1

    # Tab 2 opens ruffle.html, claiming lease_2
    open_2 = client.get("/", headers={"Cookie": f"arcade_session={cookie_2}"})
    assert open_2.status_code == 200
    assert store.leases[(user_id, GAME_SLUG)] == lease_2

    # Stale Tab 1 attempts to mutate via gateway.php -> must return 409
    stale_write = client.post(
        GATEWAY_PATH,
        data=_encode_amf_batch([("UserService.setWorldName", ["Stale Overwrite"])]),
        content_type="application/x-amf",
        headers={"Cookie": f"arcade_session={cookie_1}"},
    )
    assert stale_write.status_code == 409
    assert store.leases[(user_id, GAME_SLUG)] == lease_2
    assert store.saves[(user_id, GAME_SLUG)]["user_object"]["userInfo"]["worldName"] == "Tab One Save"


def test_guest_mode_in_memory_only_ttl_evicted_and_banner(ea_env: dict[str, Any]) -> None:
    client = ea_env["client"]
    store: FakeCloudSaveStore = ea_env["store"]
    manager = ea_env["manager"]

    guest_id, guest_cookie = _make_guest_cookie()

    page = client.get("/", headers={"Cookie": f"arcade_session={guest_cookie}"})
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert GUEST_BANNER_TEXT in html
    assert "rteFixAmf0" in html

    gw = client.post(
        GATEWAY_PATH,
        data=_encode_amf_batch(
            [
                ("UserService.initUser", []),
                ("UserService.setWorldName", ["Guest Ephemeral"]),
            ]
        ),
        content_type="application/x-amf",
        headers={"Cookie": f"arcade_session={guest_cookie}"},
    )
    assert gw.status_code == 200
    decoded = _decode_amf_response(gw.data)
    assert decoded["errorType"] == 0

    assert manager.get_session(guest_id) is not None
    assert manager.get_session(guest_id)["user_object"]["userInfo"]["worldName"] == "Guest Ephemeral"
    assert store.call_log == []
    assert store.saves == {}
    assert store.profiles == {}

    time.sleep(0.25)
    assert manager.evict_expired_guests() == 1
    assert manager.get_session(guest_id) is None


def test_static_asset_redirect_and_traversal_guard(
    ea_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = ea_env["client"]

    # Path traversal blocked even without R2 configured
    assert client.get("/assets/../secret.txt").status_code == 400
    assert client.get("/assets/foo\\bar.swf").status_code == 400

    monkeypatch.setenv("STATIC_ASSETS_BASE_URL", "https://cdn.example.com/")
    res = client.get("/assets/game/buildings/HQ.swf", follow_redirects=False)
    assert res.status_code == 302
    assert res.headers["Location"] == (
        "https://cdn.example.com/empires_and_allies/assets/game/buildings/HQ.swf"
    )

    swf = client.get(
        "/files/empire-s.assets.zgncdn.com/assets/109338/ZGame.109338_ruffle.swf",
        follow_redirects=False,
    )
    assert swf.status_code == 302
    assert swf.headers["Location"] == (
        "https://cdn.example.com/empires_and_allies/assets/ZGame.109338_ruffle.swf"
    )

    settings_xml = client.get("/127.0.0.1gameSettings.xml", follow_redirects=False)
    assert settings_xml.status_code == 302
    assert settings_xml.headers["Location"] == (
        "https://cdn.example.com/empires_and_allies/assets/29oct2012/gameSettings_with_fixes.xml"
    )
