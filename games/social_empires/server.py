"""Multi-user, read-only-root Flask backend for Social Empires (2010s Arcade Slice 1C)."""

from __future__ import annotations

import atexit
import json
import os
import signal
import sys
from typing import Any

from arcade_auth import (
    SESSION_COOKIE_NAME,
    SessionAuthError,
    VerifiedSession,
    build_session_cookie_header,
    sign_session_token,
    verify_session_token,
)
from bundle import ASSETS_DIR, STUB_DIR, TEMPLATES_DIR
from cloud_save_py.store import CloudSaveStore, LeaseConflictError
from command import command
from constants import Constant
from engine import timestamp_now
from flask import (
    Flask,
    Response,
    g,
    has_request_context,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
)
from get_game_config import get_game_config_json_bytes
from get_player_info import get_neighbor_info, get_player_info
from quests import get_quest_map
from save_manager import SaveManager
from sessions import (
    configure_save_manager,
    fb_friends_str,
    get_initial_village,
    get_save_manager,
    neighbor_session,
    open_guest_session,
    open_user_session,
    save_info,
    user_lock,
)
from version import version_name

DEFAULT_GAME_VERSION = "SocialEmpires1.0.2sec.swf"
DEFAULT_PORT = 5055
GAME_SLUG = "social_empires"
DEFAULT_RUFFLE_JS_URL = (
    "https://unpkg.com/@ruffle-rs/ruffle@0.9.0-nightly.2026.12.24/ruffle.js"
)
RUFFLE_JS_URL = os.environ.get("RUFFLE_JS_URL", DEFAULT_RUFFLE_JS_URL)


def _normalize_asset_rel_path(path: str) -> str:
    """Validate and normalize a relative POSIX asset path."""
    if "\\" in path:
        raise ValueError(f"Invalid path separator in asset path: {path!r}")
    parts = [part for part in path.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise ValueError(f"Invalid asset path: {path!r}")
    return "/".join(parts)


def build_static_asset_url(path: str, base_url: str | None = None) -> str | None:
    """Return `${STATIC_ASSETS_BASE_URL}/social_empires/<path>` when configured, else None."""
    raw_base = os.environ.get("STATIC_ASSETS_BASE_URL", "") if base_url is None else base_url
    resolved_base = raw_base.strip().rstrip("/")
    if not resolved_base:
        return None
    rel_path = _normalize_asset_rel_path(path)
    return f"{resolved_base}/{GAME_SLUG}/{rel_path}"


def _serve_static_asset(rel_path: str) -> Any:
    """Redirect to Cloudflare R2 when configured, otherwise serve read-only from ASSETS_DIR."""
    g._skip_cookie_slide = True
    try:
        normalized = _normalize_asset_rel_path(rel_path)
    except ValueError:
        return ("", 400)
    remote_url = build_static_asset_url(normalized)
    if remote_url is not None:
        if has_request_context() and request.query_string:
            qs = request.query_string.decode("utf-8", errors="ignore")
            if qs:
                remote_url = f"{remote_url}?{qs}"
        response = redirect(remote_url, code=302)
        response.headers["Cache-Control"] = "public, max-age=86400"
        return response
    return send_from_directory(ASSETS_DIR, normalized)

app = Flask(__name__, template_folder=TEMPLATES_DIR)


def _init_runtime_manager() -> None:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        return
    import psycopg  # type: ignore[import-not-found]

    conn = psycopg.connect(database_url, autocommit=True)
    store = CloudSaveStore(conn)
    flush_interval = float(os.environ.get("SAVE_FLUSH_INTERVAL_SECONDS", "30"))
    guest_ttl = float(os.environ.get("GUEST_SESSION_TTL_SECONDS", "1800"))
    max_users = int(os.environ.get("SAVE_CACHE_MAX_USERS", "256"))
    manager = SaveManager(
        store=store,
        initial_village=get_initial_village(),
        game_slug="social_empires",
        max_users=max_users,
        flush_interval_s=flush_interval,
        guest_ttl_s=guest_ttl,
        start_flusher=True,
    )
    configure_save_manager(manager)


def _graceful_shutdown(*_args: object) -> None:
    try:
        get_save_manager().shutdown()
    except Exception as exc:  # noqa: BLE001  # pragma: no cover - best-effort shutdown log
        print(f"[social_empires] shutdown flush error: {exc}", file=sys.stderr)


atexit.register(_graceful_shutdown)
for _sig_name in ("SIGTERM", "SIGINT"):
    _sig = getattr(signal, _sig_name, None)
    if _sig is not None:
        signal.signal(_sig, _graceful_shutdown)


def _authenticate(*, claim_lease: bool = False) -> tuple[VerifiedSession, str]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    verified = verify_session_token(token)
    if verified.mode == "user":
        open_user_session(verified.user_id, verified.lease_id, claim_lease=claim_lease)
        g._arcade_session = verified
        return verified, str(verified.user_id)
    open_guest_session(verified.guest_id)
    g._arcade_session = verified
    return verified, verified.guest_id


@app.after_request
def _slide_session_cookie(response: Any) -> Any:
    if getattr(g, "_skip_cookie_slide", False):
        return response
    verified = getattr(g, "_arcade_session", None)
    if verified is not None and response.status_code < 400:
        try:
            refreshed = sign_session_token(verified)
            response.headers.add("Set-Cookie", build_session_cookie_header(refreshed))
        except SessionAuthError:
            pass
    return response


def _auth_error(exc: SessionAuthError) -> tuple[Any, int]:
    return (jsonify({"result": "error", "error": str(exc)}), 401)


def _lease_conflict_error(exc: LeaseConflictError) -> tuple[Any, int]:
    return (jsonify({"result": "error", "error": "lease_conflict", "detail": str(exc)}), 409)


##########
# ROUTES #
##########


@app.route("/healthz", methods=["GET"])
def healthz() -> tuple[Any, int]:
    g._skip_cookie_slide = True
    return (jsonify({"status": "ok", "game": "social_empires"}), 200)


@app.route("/", methods=["GET"])
@app.route("/ruffle.html", methods=["GET"])
def ruffle() -> Any:
    try:
        verified, active_uid = _authenticate(claim_lease=True)
    except SessionAuthError as exc:
        return _auth_error(exc)
    except LeaseConflictError as exc:
        return _lease_conflict_error(exc)

    game_version = os.environ.get("GAME_VERSION", DEFAULT_GAME_VERSION)
    static_assets_base = os.environ.get("STATIC_ASSETS_BASE_URL", "").strip().rstrip("/")
    with user_lock(active_uid):
        info = save_info(active_uid)
    return render_template(
        "ruffle.html",
        save_info=info,
        friendsInfo=fb_friends_str(active_uid),
        serverTime=timestamp_now(),
        version=version_name,
        GAMEVERSION=game_version,
        RUFFLE_JS_URL=RUFFLE_JS_URL,
        STATIC_ASSETS_BASE=static_assets_base,
        IS_GUEST=(verified.mode == "guest"),
    )


@app.route("/crossdomain.xml")
def crossdomain() -> Any:
    g._skip_cookie_slide = True
    return send_from_directory(STUB_DIR, "crossdomain.xml")


@app.route("/img/<path:path>")
def images(path: str) -> Any:
    g._skip_cookie_slide = True
    return send_from_directory(os.path.join(TEMPLATES_DIR, "img"), path)


@app.route("/css/<path:path>")
def css(path: str) -> Any:
    g._skip_cookie_slide = True
    return send_from_directory(os.path.join(TEMPLATES_DIR, "css"), path)


## GAME STATIC (read-only local assets or Cloudflare R2 redirect — zero disk writes)


@app.route("/default01.static.socialpointgames.com/static/socialempires/swf/03122012_projectiles.swf")
def similar_03122012_projectiles() -> Any:
    return _serve_static_asset("swf/20130417_projectiles.swf")


@app.route(
    "/default01.static.socialpointgames.com/static/socialempires/swf/30112012_magicParticles.swf"
)
def similar_30112012_magicParticles() -> Any:
    return _serve_static_asset("swf/121009_magicParticles.swf")


@app.route("/default01.static.socialpointgames.com/static/socialempires/swf/05122012_projectiles.swf")
def similar_05122012_projectiles() -> Any:
    return _serve_static_asset("swf/20130417_projectiles.swf")


@app.route(
    "/default01.static.socialpointgames.com/static/socialempires/swf/05122012_magicParticles.swf"
)
def similar_05122012_magicParticles() -> Any:
    return _serve_static_asset("swf/20131010_magicParticles.swf")


@app.route("/default01.static.socialpointgames.com/static/socialempires/swf/05122012_dynamic.swf")
def similar_05122012_dynamic() -> Any:
    return _serve_static_asset("swf/120608_dynamic.swf")


@app.route("/default01.static.socialpointgames.com/static/socialempires/<path:path>")
def static_assets_loader(path: str) -> Any:
    return _serve_static_asset(path)


## GAME DYNAMIC (cookie-authenticated; raw browser USERID is never trusted)


@app.route(
    "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/track_game_status.php",
    methods=["POST"],
)
def track_game_status_response() -> tuple[str, int]:
    g._skip_cookie_slide = True
    try:
        _authenticate()
    except SessionAuthError as exc:
        return (str(exc), 401)
    return ("", 200)


@app.route(
    "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/get_game_config.php",
    methods=["GET", "POST"],
)
def get_game_config_response() -> Any:
    try:
        _authenticate()
    except SessionAuthError as exc:
        return _auth_error(exc)
    payload, etag = get_game_config_json_bytes()
    cache_headers = {
        "ETag": etag,
        "Cache-Control": "private, max-age=300",
    }
    inm = request.headers.get("If-None-Match", "")
    if inm and any(tag.strip() in (etag, "*") for tag in inm.split(",")):
        return Response(b"", status=304, headers=cache_headers)
    return Response(payload, status=200, mimetype="application/json", headers=cache_headers)


@app.route(
    "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/get_player_info.php",
    methods=["POST"],
)
def get_player_info_response() -> tuple[Any, int]:
    try:
        _verified, active_uid = _authenticate(claim_lease=True)
    except SessionAuthError as exc:
        return _auth_error(exc)
    except LeaseConflictError as exc:
        return _lease_conflict_error(exc)

    target_user = request.values.get("user")
    map_num = int(request.values["map"]) if "map" in request.values else 0

    with user_lock(active_uid):
        if target_user is None or target_user == active_uid:
            return (get_player_info(active_uid), 200)
        if target_user in (
            Constant.NEIGHBOUR_ARTHUR_GUINEVERE_1,
            Constant.NEIGHBOUR_ARTHUR_GUINEVERE_2,
            Constant.NEIGHBOUR_ARTHUR_GUINEVERE_3,
        ):
            return (get_neighbor_info(target_user, map_num), 200)
        if target_user.startswith("100000"):
            return get_quest_map(target_user)
        if neighbor_session(target_user) is None:
            return (jsonify({"result": "error", "error": "neighbor_not_found"}), 404)
        return (get_neighbor_info(target_user, map_num), 200)


@app.route(
    "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/sync_error_track.php",
    methods=["POST"],
)
def sync_error_track_response() -> tuple[str, int]:
    g._skip_cookie_slide = True
    try:
        _authenticate()
    except SessionAuthError as exc:
        return (str(exc), 401)
    return ("", 200)


@app.route("/null")
def flash_sync_error_response() -> Any:
    return redirect("/games/social_empires/ruffle.html")


@app.route(
    "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/command.php",
    methods=["POST"],
)
def command_response() -> tuple[Any, int]:
    try:
        verified, active_uid = _authenticate(claim_lease=False)
    except SessionAuthError as exc:
        return _auth_error(exc)
    except LeaseConflictError as exc:
        return _lease_conflict_error(exc)

    data_str = request.values.get("data", "")
    if len(data_str) < 65 or data_str[64] != ";":
        return (jsonify({"result": "error", "error": "invalid_payload"}), 400)
    try:
        data = json.loads(data_str[65:])
    except json.JSONDecodeError:
        return (jsonify({"result": "error", "error": "invalid_json"}), 400)

    manager = get_save_manager()
    try:
        with user_lock(active_uid):
            command(active_uid, data)
            if verified.mode == "user":
                # Validate active tab lease fencing against backing store on write
                # while leaving periodic checkpoint backups to the background flusher.
                manager.flush_user(active_uid, backup=False, copy_snapshot=False)
    except LeaseConflictError as exc:
        return _lease_conflict_error(exc)

    return ({"result": "success"}, 200)


@app.route(
    "/dynamic.flash1.dev.socialpoint.es/appsfb/socialempiresdev/srvempires/get_continent_ranking.php"
)
def get_continent_ranking_response() -> Any:
    try:
        _authenticate()
    except SessionAuthError as exc:
        return _auth_error(exc)

    return {
        "world_id": 0,
        "continent": [
            {"posicion": 0, "nivel": 1, "user_id": 1111},
            {"posicion": 1, "nivel": 0},
            {"posicion": 2, "nivel": 0},
            {"posicion": 3, "nivel": 0},
            {"posicion": 4, "nivel": 0},
            {"posicion": 5, "nivel": 0},
            {"posicion": 6, "nivel": 0},
            {"posicion": 7, "nivel": 0},
        ],
    }


########
# MAIN #
########

if __name__ == "__main__":
    _init_runtime_manager()
    bind_host = os.environ.get("HOST", "0.0.0.0")
    bind_port = int(os.environ.get("PORT", str(DEFAULT_PORT)))
    app.run(host=bind_host, port=bind_port, debug=False, threaded=True)
