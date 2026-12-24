"""Frozen Slice 1C tests for social_empires multi-user refactor.

Verifies:
- Same-origin arcade_session cookie auth (no spoofed USERID form field)
- 2-account save isolation across LRU cache flush and reload
- Per-user locking under concurrent command bursts (no lost updates)
- Stale-tab active_lease_id fencing (LeaseConflictError / HTTP 409)
- Guest Mode (guest_<random_id>) strictly in-memory with TTL eviction and 0 DB calls
- Removal of single-user hazards (load_saved_villages, SECRET_KEY, 127.0.0.1, urlretrieve, disk writes)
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
SE_DIR = Path(__file__).resolve().parents[1]
CLOUD_SAVE_DIR = REPO_ROOT / "packages" / "cloud-save-py"

for p in (str(SE_DIR), str(CLOUD_SAVE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

TEST_SECRET_HEX = "ab" * 32  # 256-bit test secret (64 hex chars)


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
        now: datetime | None = None,
    ) -> Any:
        from cloud_save_py.store import LeaseConflictError, SaveRecord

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
        with self._lock:
            self.call_log.append(("maybe_backup_save", str(user_id)))
            self.backups.append((user_id, game_slug, copy.deepcopy(save_data), is_session_start))
            return True


def _load_initial_village() -> dict[str, Any]:
    with (SE_DIR / "villages" / "initial.json").open("r", encoding="utf-8") as fh:
        data: dict[str, Any] = json.load(fh)
    return data


def test_no_single_user_hazards_in_source() -> None:
    server_src = (SE_DIR / "server.py").read_text(encoding="utf-8")
    sessions_src = (SE_DIR / "sessions.py").read_text(encoding="utf-8")

    assert "load_saved_villages" not in server_src
    assert "'SECRET_KEY'" not in server_src
    assert '"SECRET_KEY"' not in server_src
    assert "127.0.0.1" not in server_src
    assert "urlretrieve" not in server_src
    assert "os.makedirs" not in server_src
    assert "download_assets" not in server_src

    assert "127.0.0.1" not in sessions_src
    assert "open(os.path.join(SAVES_DIR" not in sessions_src
    assert "os.mkdir(SAVES_DIR)" not in sessions_src


def test_two_account_isolation_across_flush_and_reload() -> None:
    from save_manager import SaveManager

    store = FakeCloudSaveStore()
    initial = _load_initial_village()
    manager = SaveManager(
        store=store,
        initial_village=initial,
        game_slug="social_empires",
        max_users=16,
        flush_interval_s=60.0,
        guest_ttl_s=60.0,
        start_flusher=False,
    )

    user_a = uuid.uuid4()
    lease_a = uuid.uuid4()
    user_b = uuid.uuid4()
    lease_b = uuid.uuid4()

    save_a = manager.open_user_session(user_a, lease_a)
    save_b = manager.open_user_session(user_b, lease_b)
    assert save_a is not save_b

    base_coins_a = save_a["maps"][0]["coins"]
    base_coins_b = save_b["maps"][0]["coins"]

    with manager.user_lock(str(user_a)):
        save_a["maps"][0]["coins"] = base_coins_a + 1234
        manager.mark_dirty(str(user_a))

    with manager.user_lock(str(user_b)):
        save_b["maps"][0]["coins"] = base_coins_b + 567
        manager.mark_dirty(str(user_b))

    manager.flush_all()
    manager.shutdown()

    # Reload via a brand new SaveManager instance against the same backing store
    reloaded = SaveManager(
        store=store,
        initial_village=initial,
        game_slug="social_empires",
        max_users=16,
        flush_interval_s=60.0,
        guest_ttl_s=60.0,
        start_flusher=False,
    )
    loaded_a = reloaded.open_user_session(user_a, uuid.uuid4())
    loaded_b = reloaded.open_user_session(user_b, uuid.uuid4())

    assert loaded_a["maps"][0]["coins"] == base_coins_a + 1234
    assert loaded_b["maps"][0]["coins"] == base_coins_b + 567
    reloaded.shutdown()


def test_concurrent_command_bursts_serialize_per_user() -> None:
    from save_manager import SaveManager

    store = FakeCloudSaveStore()
    initial = _load_initial_village()
    manager = SaveManager(
        store=store,
        initial_village=initial,
        game_slug="social_empires",
        max_users=16,
        flush_interval_s=60.0,
        guest_ttl_s=60.0,
        start_flusher=False,
    )

    user_a = uuid.uuid4()
    lease_a = uuid.uuid4()
    save_a = manager.open_user_session(user_a, lease_a)
    start_xp = int(save_a["maps"][0]["xp"])

    threads = 10
    iters_per_thread = 50
    barrier = threading.Barrier(threads)

    def worker() -> None:
        barrier.wait()
        for _ in range(iters_per_thread):
            with manager.user_lock(str(user_a)):
                current = manager.get_session(str(user_a))
                assert current is not None
                cur_xp = int(current["maps"][0]["xp"])
                # Yield slightly inside critical section to prove lock holds
                time.sleep(0.0002)
                current["maps"][0]["xp"] = cur_xp + 1
                manager.mark_dirty(str(user_a))

    pool = [threading.Thread(target=worker) for _ in range(threads)]
    for t in pool:
        t.start()
    for t in pool:
        t.join()

    assert manager.get_session(str(user_a))["maps"][0]["xp"] == start_xp + (
        threads * iters_per_thread
    )
    manager.flush_all()
    manager.shutdown()
    assert store.saves[(user_a, "social_empires")]["maps"][0]["xp"] == start_xp + (
        threads * iters_per_thread
    )


def test_stale_tab_lease_fencing_rejects_old_tab_writes() -> None:
    from cloud_save_py.store import LeaseConflictError
    from save_manager import SaveManager

    store = FakeCloudSaveStore()
    initial = _load_initial_village()

    tab1 = SaveManager(
        store=store,
        initial_village=initial,
        game_slug="social_empires",
        max_users=16,
        flush_interval_s=60.0,
        guest_ttl_s=60.0,
        start_flusher=False,
    )
    tab2 = SaveManager(
        store=store,
        initial_village=initial,
        game_slug="social_empires",
        max_users=16,
        flush_interval_s=60.0,
        guest_ttl_s=60.0,
        start_flusher=False,
    )

    user_a = uuid.uuid4()
    lease_1 = uuid.uuid4()
    lease_2 = uuid.uuid4()

    save_tab1 = tab1.open_user_session(user_a, lease_1)
    save_tab1["maps"][0]["coins"] = 999
    tab1.mark_dirty(str(user_a))
    tab1.flush_user(str(user_a))

    # Tab 2 opens and takes over active_lease_id
    save_tab2 = tab2.open_user_session(user_a, lease_2)
    save_tab2["maps"][0]["coins"] = 2000
    tab2.mark_dirty(str(user_a))
    tab2.flush_user(str(user_a))

    # Tab 1 tries to write with stale lease_1 -> MUST be fenced
    save_tab1["maps"][0]["coins"] = 111
    tab1.mark_dirty(str(user_a))
    with pytest.raises(LeaseConflictError):
        tab1.flush_user(str(user_a))

    # Tab 2's save remains intact
    assert store.saves[(user_a, "social_empires")]["maps"][0]["coins"] == 2000
    tab1.shutdown()
    tab2.shutdown()


def test_guest_mode_is_ephemeral_ttl_evicted_and_zero_db_calls() -> None:
    from save_manager import SaveManager

    store = FakeCloudSaveStore()
    initial = _load_initial_village()
    manager = SaveManager(
        store=store,
        initial_village=initial,
        game_slug="social_empires",
        max_users=16,
        flush_interval_s=0.05,
        guest_ttl_s=0.2,
        start_flusher=False,
    )

    guest_id = f"guest_{uuid.uuid4().hex}"
    guest_save = manager.open_guest_session(guest_id)
    guest_save["maps"][0]["coins"] += 500
    manager.mark_dirty(guest_id)
    manager.flush_all()

    # Zero PostgreSQL/store calls for guest mode
    assert store.call_log == []
    assert store.saves == {}
    assert store.profiles == {}
    assert store.backups == []

    # After TTL elapses, guest session is evicted from memory
    time.sleep(0.25)
    manager.evict_expired_guests()
    assert manager.get_session(guest_id) is None
    assert store.call_log == []
    manager.shutdown()


def test_flask_routes_enforce_cookie_auth_and_lease_conflict(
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
        game_slug="social_empires",
        max_users=16,
        flush_interval_s=60.0,
        guest_ttl_s=60.0,
        start_flusher=False,
    )
    sessions.configure_save_manager(manager)

    client = server.app.test_client()

    # Unauthenticated request must be rejected (401) even with spoofed USERID
    unauth = client.post(
        "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/get_player_info.php",
        data={"USERID": str(uuid.uuid4()), "user_key": "x", "language": "en", "client_id": "1"},
    )
    assert unauth.status_code == 401

    # Guest cookie works with zero DB calls
    guest_id, guest_token = _make_guest_cookie()
    client.set_cookie("arcade_session", guest_token)
    guest_resp = client.post(
        "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/get_player_info.php",
        data={"USERID": "spoofed_id", "user_key": "x", "language": "en", "client_id": "1"},
    )
    assert guest_resp.status_code == 200
    assert guest_resp.get_json()["playerInfo"]["pid"] == guest_id
    assert store.call_log == []

    # User cookie binds session; newer lease fences stale tab with 409
    user_a = uuid.uuid4()
    lease_1 = uuid.uuid4()
    lease_2 = uuid.uuid4()

    client.set_cookie("arcade_session", _make_user_cookie(user_a, lease_1))
    ok_resp = client.post(
        "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/get_player_info.php",
        data={"USERID": "ignored", "user_key": "x", "language": "en", "client_id": "1"},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.get_json()["playerInfo"]["pid"] == str(user_a)

    # Simulate another tab claiming lease_2
    store.claim_lease(user_a, "social_empires", lease_2)

    stale_payload = json.dumps(
        {
            "ts": int(time.time()),
            "first_number": 0,
            "accessToken": "",
            "tries": 0,
            "publishActions": 0,
            "commands": [{"cmd": "game_status", "args": ["ok"]}],
        }
    )
    stale_resp = client.post(
        "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/command.php",
        data={
            "USERID": str(user_a),
            "user_key": "x",
            "language": "en",
            "client_id": "1",
            "data": f"{'0' * 64};{stale_payload}",
        },
    )
    assert stale_resp.status_code == 409

    # Read-only health check works without auth
    health = client.get("/healthz")
    assert health.status_code == 200

    manager.shutdown()
    os.environ.pop("APP_SECRET_KEY", None)
