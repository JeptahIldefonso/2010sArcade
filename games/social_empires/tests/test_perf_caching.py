"""Frozen tests for Social Empires runtime lag & caching optimizations."""

from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SE_DIR = Path(__file__).resolve().parents[1]
CLOUD_SAVE_DIR = REPO_ROOT / "packages" / "cloud-save-py"

for p in (str(SE_DIR), str(CLOUD_SAVE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from test_slice1c import (
    TEST_SECRET_HEX,
    FakeCloudSaveStore,
    _load_initial_village,
    _make_guest_cookie,
    _make_user_cookie,
)


def test_static_asset_redirect_is_cacheable_without_cookie_slide(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_SECRET_KEY", TEST_SECRET_HEX)
    monkeypatch.setenv("STATIC_ASSETS_BASE_URL", "https://assets.example.com")
    import server

    client = server.app.test_client()
    _gid, token = _make_guest_cookie()
    client.set_cookie("arcade_session", token)

    # Static asset 302 redirects should be cacheable and avoid Set-Cookie churn.
    asset_resp = client.get(
        "/default01.static.socialpointgames.com/static/socialempires/buildingsprites/jabali.swf",
        follow_redirects=False,
    )
    assert asset_resp.status_code == 302
    assert asset_resp.headers["Location"] == (
        "https://assets.example.com/social_empires/buildingsprites/jabali.swf"
    )
    cache_control = asset_resp.headers.get("Cache-Control", "")
    assert "public" in cache_control
    assert "max-age=" in cache_control
    assert "Set-Cookie" not in asset_resp.headers

    # High-frequency telemetry pings should also skip redundant Set-Cookie re-signing.
    track_resp = client.post(
        "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/track_game_status.php",
        data={"user_key": "session"},
    )
    assert track_resp.status_code == 200
    assert "Set-Cookie" not in track_resp.headers


def test_command_skips_backup_query_while_periodic_flush_still_backs_up(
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

    user_a = uuid.uuid4()
    lease_1 = uuid.uuid4()
    client = server.app.test_client()
    client.set_cookie("arcade_session", _make_user_cookie(user_a, lease_1))

    info_resp = client.post(
        "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/get_player_info.php",
        data={"user_key": "session", "language": "en", "client_id": "1"},
    )
    assert info_resp.status_code == 200
    assert "Set-Cookie" in info_resp.headers

    store.call_log.clear()
    payload = json.dumps(
        {
            "ts": int(time.time()),
            "first_number": 0,
            "accessToken": "",
            "tries": 0,
            "publishActions": 0,
            "commands": [{"cmd": "game_status", "args": ["ok"]}],
        }
    )
    cmd_resp = client.post(
        "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/command.php",
        data={"data": f"{'0' * 64};{payload}"},
    )
    assert cmd_resp.status_code == 200
    assert "Set-Cookie" in cmd_resp.headers
    # Interactive command flushes write_save for lease fencing without running maybe_backup_save.
    assert [op for op, _ in store.call_log] == ["write_save"]

    # Background/explicit flush_all still invokes maybe_backup_save by default.
    store.call_log.clear()
    with manager.user_lock(str(user_a)):
        save = manager.get_session(str(user_a))
        assert save is not None
        save["maps"][0]["coins"] += 10
        manager.mark_dirty(str(user_a))
    manager.flush_all()
    assert [op for op, _ in store.call_log] == ["write_save", "maybe_backup_save"]

    manager.shutdown()


def test_ruffle_template_suppresses_warn_log_spam_and_contains_stage() -> None:
    html = (SE_DIR / "templates" / "ruffle.html").read_text(encoding="utf-8")
    assert 'logLevel: "error"' in html
    assert 'logLevel: "warn"' not in html
    assert "contain: layout paint;" in html


def test_quest_map_route_returns_clean_404_and_200_without_double_tuple(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("APP_SECRET_KEY", TEST_SECRET_HEX)
    import quests
    import server

    monkeypatch.setattr(quests, "QUESTS_DIR", str(tmp_path))
    client = server.app.test_client()
    _gid, token = _make_guest_cookie()
    client.set_cookie("arcade_session", token)

    missing = client.post(
        "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/get_player_info.php",
        data={"user": "10000099", "user_key": "session", "language": "en", "client_id": "1"},
    )
    assert missing.status_code == 404

    traversal = client.post(
        "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/get_player_info.php",
        data={"user": "100000/../secret", "user_key": "session", "language": "en", "client_id": "1"},
    )
    assert traversal.status_code == 404

    quest_payload = {"result": "ok", "map": {"id": 10000001}}
    (tmp_path / "10000001.json").write_text(json.dumps(quest_payload), encoding="utf-8")
    found = client.post(
        "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/get_player_info.php",
        data={"user": "10000001", "user_key": "session", "language": "en", "client_id": "1"},
    )
    assert found.status_code == 200
    assert found.get_json() == quest_payload


def test_get_game_config_serves_cached_bytes_with_etag_and_304(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_SECRET_KEY", TEST_SECRET_HEX)
    import server

    client = server.app.test_client()
    _gid, token = _make_guest_cookie()
    client.set_cookie("arcade_session", token)

    first = client.get(
        "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/get_game_config.php"
    )
    assert first.status_code == 200
    etag = first.headers.get("ETag")
    assert etag
    assert "max-age=" in first.headers.get("Cache-Control", "")
    assert isinstance(first.get_json(), dict)

    second = client.get(
        "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/get_game_config.php",
        headers={"If-None-Match": etag},
    )
    assert second.status_code == 304
    assert second.data == b""


def test_save_manager_flush_user_supports_zero_copy_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import copy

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
    lease_1 = uuid.uuid4()
    manager.open_user_session(user_a, lease_1)
    with manager.user_lock(str(user_a)):
        save = manager.get_session(str(user_a))
        assert save is not None
        save["maps"][0]["coins"] += 50
        manager.mark_dirty(str(user_a))

    deepcopy_calls = 0
    real_deepcopy = copy.deepcopy

    def counting_deepcopy(obj: Any, memo: Any = None) -> Any:
        nonlocal deepcopy_calls
        deepcopy_calls += 1
        return real_deepcopy(obj, memo)

    monkeypatch.setattr(copy, "deepcopy", counting_deepcopy)
    # Note: FakeCloudSaveStore.write_save deep-copies internally; verify SaveManager itself
    # passes the live dict without copying by swapping in an identity-recording spy.
    captured: list[Any] = []
    orig_write = store.write_save

    def spy_write(
        uid: uuid.UUID,
        slug: str,
        save_data: dict[str, Any],
        *,
        lease_id: uuid.UUID | None = None,
    ) -> Any:
        captured.append(save_data)
        store.saves[(uid, slug)] = save_data
        store.leases[(uid, slug)] = lease_id
        return None

    monkeypatch.setattr(store, "write_save", spy_write)
    assert manager.flush_user(str(user_a), backup=False, copy_snapshot=False) is True
    assert deepcopy_calls == 0
    assert captured[0] is save
    assert store.saves[(user_a, "social_empires")]["maps"][0]["coins"] == (
        initial["maps"][0]["coins"] + 50
    )
    monkeypatch.setattr(store, "write_save", orig_write)
    manager.shutdown()


def test_start_python_games_threads_and_autocommit_and_cached_neighbors() -> None:
    import re

    import sessions

    supervisor_src = (REPO_ROOT / "games" / "start_python_games.py").read_text(encoding="utf-8")
    match = re.search(r'env\.get\("GUNICORN_THREADS",\s*"(\d+)"\)', supervisor_src)
    assert match is not None
    assert int(match.group(1)) >= 12

    server_src = (SE_DIR / "server.py").read_text(encoding="utf-8")
    assert "autocommit=True" in server_src

    n1 = sessions.neighbors("guest_a")
    n2 = sessions.neighbors("guest_b")
    assert n1 is n2
