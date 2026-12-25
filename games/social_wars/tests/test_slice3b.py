"""Frozen Slice 3B tests for social_wars multi-user backend.

Verifies:
- Removal of single-user hazards (load_saves, SAVES_DIR, secret_key, 127.0.0.1, requests.get, os.makedirs)
- Authenticated save/load round-trip & 2-account isolation across LRU cache flush/reload
- Active lease fencing (`active_lease_id` HTTP 409) on stale-tab `command.php` writes
- Guest mode (`guest_<random_id>`) strictly in-memory, TTL-evicted, zero DB calls
- Static asset route redirects to `${STATIC_ASSETS_BASE_URL}/social_wars/<path>` or falls back read-only
- Health check `/healthz` and `alliance/` endpoint behavior under cookie auth
"""

from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import json
import os
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SW_DIR = Path(__file__).resolve().parents[1]
CLOUD_SAVE_DIR = REPO_ROOT / "packages" / "cloud-save-py"

for p in (str(SW_DIR), str(CLOUD_SAVE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

TEST_SECRET_HEX = "cd" * 32  # 256-bit test secret (64 hex chars)
GAME_SLUG = "social_wars"
DYNAMIC_PREFIX = "/dynamic/menvswomen/srvsexwars"
STATIC_PREFIX = "/static/socialwars"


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


def _sw_command_data(commands: list[list[Any]]) -> str:
    """Format Social Wars command.php payload: `<64-char-hash>;<json>` with list commands."""
    payload = json.dumps(
        {
            "ts": int(time.time()),
            "first_number": 0,
            "accessToken": "",
            "tries": 0,
            "publishActions": 0,
            "commands": commands,
        }
    )
    return f"{'0' * 64};{payload}"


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
        *,
        now: datetime | None = None,
    ) -> uuid.UUID:
        _ = now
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
        now: datetime | None = None,
    ) -> Any:
        from cloud_save_py.store import LeaseConflictError, SaveRecord

        _ = now
        with self._lock:
            self.call_log.append(("write_save", str(user_id)))
            key = (user_id, game_slug)
            current_lease = self.leases.get(key)
            if current_lease is not None and current_lease != lease_id:
                raise LeaseConflictError(
                    f"Stale lease {lease_id} for user {user_id}; active is {current_lease}"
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
        now: datetime | None = None,
    ) -> bool:
        _ = now
        with self._lock:
            self.call_log.append(("maybe_backup_save", str(user_id)))
            self.backups.append((user_id, game_slug, copy.deepcopy(save_data), is_session_start))
            return True


def _load_initial_village() -> dict[str, Any]:
    with (SW_DIR / "villages" / "initial.json").open("r", encoding="utf-8") as fh:
        data: dict[str, Any] = json.load(fh)
    return data


def test_no_single_user_hazards_in_source() -> None:
    server_src = (SW_DIR / "server.py").read_text(encoding="utf-8")
    sessions_src = (SW_DIR / "sessions.py").read_text(encoding="utf-8")

    assert "load_saves" not in server_src
    assert "all_saves_info" not in server_src
    assert "app.secret_key" not in server_src
    assert "'SECRET_KEY'" not in server_src
    assert '"SECRET_KEY"' not in server_src
    assert "127.0.0.1" not in server_src
    assert "requests.get" not in server_src
    assert "urlretrieve" not in server_src
    assert "os.makedirs" not in server_src
    assert "raw.githubusercontent.com" not in server_src

    assert "127.0.0.1" not in sessions_src
    assert "SAVES_DIR" not in sessions_src
    assert "os.mkdir" not in sessions_src
    assert "open(os.path.join(SAVES_DIR" not in sessions_src


def test_authenticated_save_load_round_trip_and_isolation() -> None:
    from save_manager import SaveManager

    store = FakeCloudSaveStore()
    initial = _load_initial_village()
    manager = SaveManager(
        store=store,
        initial_village=initial,
        game_slug=GAME_SLUG,
        max_users=16,
        flush_interval_s=60.0,
        guest_ttl_s=60.0,
        start_flusher=False,
    )

    user_a = uuid.uuid4()
    user_b = uuid.uuid4()

    save_a = manager.open_user_session(user_a, uuid.uuid4())
    save_b = manager.open_user_session(user_b, uuid.uuid4())
    assert save_a is not save_b
    assert isinstance(save_a["maps"][0]["items"], dict)

    base_gold_a = save_a["maps"][0]["gold"]
    base_oil_b = save_b["maps"][0]["oil"]

    with manager.user_lock(str(user_a)):
        save_a["maps"][0]["gold"] = base_gold_a + 1500
        save_a["maps"][0]["level"] = 4
        manager.mark_dirty(str(user_a))

    with manager.user_lock(str(user_b)):
        save_b["maps"][0]["oil"] = base_oil_b + 777
        manager.mark_dirty(str(user_b))

    manager.flush_all()
    manager.shutdown()

    assert (user_a, GAME_SLUG) in store.saves
    assert (user_b, GAME_SLUG) in store.saves

    reloaded = SaveManager(
        store=store,
        initial_village=initial,
        game_slug=GAME_SLUG,
        max_users=16,
        flush_interval_s=60.0,
        guest_ttl_s=60.0,
        start_flusher=False,
    )
    loaded_a = reloaded.open_user_session(user_a, uuid.uuid4())
    loaded_b = reloaded.open_user_session(user_b, uuid.uuid4())

    assert loaded_a["maps"][0]["gold"] == base_gold_a + 1500
    assert loaded_a["maps"][0]["level"] == 4
    assert loaded_b["maps"][0]["oil"] == base_oil_b + 777
    assert loaded_b["maps"][0]["level"] == 1
    reloaded.shutdown()


def test_guest_mode_is_ephemeral_ttl_evicted_and_zero_db_calls() -> None:
    from save_manager import SaveManager

    store = FakeCloudSaveStore()
    initial = _load_initial_village()
    manager = SaveManager(
        store=store,
        initial_village=initial,
        game_slug=GAME_SLUG,
        max_users=16,
        flush_interval_s=0.05,
        guest_ttl_s=0.2,
        start_flusher=False,
    )

    guest_id = f"guest_{uuid.uuid4().hex}"
    guest_save = manager.open_guest_session(guest_id)
    guest_save["maps"][0]["gold"] += 900
    manager.mark_dirty(guest_id)
    manager.flush_all()

    assert store.call_log == []
    assert store.saves == {}
    assert store.profiles == {}
    assert store.backups == []

    time.sleep(0.25)
    manager.evict_expired_guests()
    assert manager.get_session(guest_id) is None
    assert store.call_log == []
    manager.shutdown()


def test_flask_routes_enforce_auth_round_trip_lease_409_and_guest_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_SECRET_KEY", TEST_SECRET_HEX)
    import server
    import sessions
    from save_manager import SaveManager

    store = FakeCloudSaveStore()
    initial = _load_initial_village()
    manager = SaveManager(
        store=store,
        initial_village=initial,
        game_slug=GAME_SLUG,
        max_users=16,
        flush_interval_s=60.0,
        guest_ttl_s=60.0,
        start_flusher=False,
    )
    sessions.configure_save_manager(manager)

    client = server.app.test_client()

    # Health endpoint requires no auth and reports social_wars
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.get_json()["game"] == GAME_SLUG

    # Unauthenticated request rejected even with spoofed USERID
    unauth = client.post(
        f"{DYNAMIC_PREFIX}/get_player_info.php",
        data={"USERID": str(uuid.uuid4()), "user_key": "x", "language": "en", "client_id": "1"},
    )
    assert unauth.status_code == 401

    # Guest cookie works with zero DB calls
    guest_id, guest_token = _make_guest_cookie()
    client.set_cookie("arcade_session", guest_token)
    guest_resp = client.post(
        f"{DYNAMIC_PREFIX}/get_player_info.php",
        data={"USERID": "spoofed_id", "user_key": "x", "language": "en", "client_id": "1"},
    )
    assert guest_resp.status_code == 200
    assert guest_resp.get_json()["playerInfo"]["pid"] == guest_id

    guest_cmd = client.post(
        f"{DYNAMIC_PREFIX}/command.php",
        data={
            "USERID": "spoofed_id",
            "user_key": "x",
            "language": "en",
            "data": _sw_command_data([[0, "level_up", [2], [0, 10, 50, 0, 0, 0, 0, 0]]]),
        },
    )
    assert guest_cmd.status_code == 200
    assert store.call_log == []
    assert store.saves == {}

    # Authenticated user round-trip save/load
    user_a = uuid.uuid4()
    lease_1 = uuid.uuid4()
    lease_2 = uuid.uuid4()

    client.set_cookie("arcade_session", _make_user_cookie(user_a, lease_1))
    info_resp = client.post(
        f"{DYNAMIC_PREFIX}/get_player_info.php",
        data={"USERID": "ignored", "user_key": "x", "language": "en", "client_id": "1"},
    )
    assert info_resp.status_code == 200
    assert info_resp.get_json()["playerInfo"]["pid"] == str(user_a)

    cmd_resp = client.post(
        f"{DYNAMIC_PREFIX}/command.php",
        data={
            "USERID": "ignored",
            "user_key": "x",
            "language": "en",
            "data": _sw_command_data([[0, "level_up", [5], [0, 100, 250, 0, 0, 0, 0, 0]]]),
        },
    )
    assert cmd_resp.status_code == 200
    assert cmd_resp.get_json() == {"result": "success"}
    assert store.saves[(user_a, GAME_SLUG)]["maps"][0]["level"] == 5

    # Reload via new lease verifies persisted state from store
    client.set_cookie("arcade_session", _make_user_cookie(user_a, lease_2))
    reload_resp = client.post(
        f"{DYNAMIC_PREFIX}/get_player_info.php",
        data={"USERID": "ignored", "user_key": "x", "language": "en", "client_id": "1"},
    )
    assert reload_resp.status_code == 200
    assert reload_resp.get_json()["map"]["level"] == 5

    # Stale lease_1 tab attempting to write MUST be fenced with HTTP 409
    client.set_cookie("arcade_session", _make_user_cookie(user_a, lease_1))
    stale_resp = client.post(
        f"{DYNAMIC_PREFIX}/command.php",
        data={
            "USERID": str(user_a),
            "user_key": "x",
            "language": "en",
            "data": _sw_command_data([[0, "level_up", [99], [0, 0, 0, 0, 0, 0, 0, 0]]]),
        },
    )
    assert stale_resp.status_code == 409
    assert store.saves[(user_a, GAME_SLUG)]["maps"][0]["level"] == 5

    # Alliance stub requires auth and returns {}
    client.set_cookie("arcade_session", guest_token)
    alliance_resp = client.post(
        f"{DYNAMIC_PREFIX}/alliance/",
        data={"USERID": "ignored", "user_key": "x", "language": "en", "method": "get"},
    )
    assert alliance_resp.status_code == 200
    assert alliance_resp.get_json() == {}

    manager.shutdown()
    os.environ.pop("APP_SECRET_KEY", None)


def test_static_asset_redirect_and_local_fallback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import server

    client = server.app.test_client()

    # Redirects to Cloudflare R2 prefix when configured
    monkeypatch.setenv("STATIC_ASSETS_BASE_URL", "https://assets.example.com/")
    redirect_resp = client.get(f"{STATIC_PREFIX}/flash/SWLoader.swf", follow_redirects=False)
    assert redirect_resp.status_code == 302
    assert (
        redirect_resp.headers["Location"]
        == "https://assets.example.com/social_wars/flash/SWLoader.swf"
    )

    # Path traversal rejected
    with pytest.raises(ValueError):
        server.build_static_asset_url("../secret.env")

    # Local read-only fallback when STATIC_ASSETS_BASE_URL is unset
    monkeypatch.delenv("STATIC_ASSETS_BASE_URL", raising=False)
    monkeypatch.setattr(server, "ASSETS_DIR", os.fspath(tmp_path))
    flash_dir = tmp_path / "flash"
    flash_dir.mkdir(parents=True)
    (flash_dir / "SWLoader.swf").write_bytes(b"FWS\x0asw-loader")

    local_resp = client.get(f"{STATIC_PREFIX}/flash/SWLoader.swf")
    assert local_resp.status_code == 200
    assert local_resp.data == b"FWS\x0asw-loader"
