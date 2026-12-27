"""Multi-user, read-only-root Flask PyAMF backend for Empires & Allies (2010s Arcade Slice 3C)."""

from __future__ import annotations

import atexit
import copy
import math
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any

import pyamf
from amf_shim import normalize_ruffle_amf
from arcade_auth import (
    SESSION_COOKIE_NAME,
    SessionAuthError,
    VerifiedSession,
    build_session_cookie_header,
    sign_session_token,
    verify_session_token,
)
from bundle import BASE_DIR, STUB_DIR, TEMPLATES_DIR
from cloud_save_py.store import CloudSaveStore, LeaseConflictError
from flask import (
    Flask,
    Response,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
)
from pyamf import remoting
from save_manager import DEFAULT_SAVE_VERSION, SaveManager
from sessions import (
    configure_save_manager,
    get_allies_friend,
    get_allies_id,
    get_allies_info,
    get_initial_island,
    get_save_manager,
    get_suggested_friends,
    open_guest_session,
    open_user_session,
    save_info,
    touch_saved_on,
    validate_save,
)

DEFAULT_PORT = 5058
GAME_SLUG = "empires_and_allies"
RUFFLE_JS_URL = os.environ.get("RUFFLE_JS_URL", "https://unpkg.com/@ruffle-rs/ruffle/ruffle.js")
GAME_SWF_FILE = os.environ.get("GAME_SWF_FILE", "ZGame.109338_ruffle.swf")
_ENERGY_INTERVAL_SECONDS = 300
_MAX_AMF_BATCH_SIZE = 64
_MAX_OBJECTS_PER_WORLD = 4096
_MAX_ROADS_PER_WORLD = 4096
_MAX_SEEN_FLAGS = 512
_MAX_OPTION_KEYS = 32
_ASSET_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _has_non_finite_float(value: Any) -> bool:
    if isinstance(value, float):
        return not math.isfinite(value)
    if isinstance(value, dict):
        return any(_has_non_finite_float(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_has_non_finite_float(v) for v in value)
    return False


def _is_plain_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _normalize_asset_rel_path(path: str) -> str:
    """Validate and normalize a relative POSIX asset path against an allowlist."""
    if "\\" in path or "\x00" in path or "?" in path or "#" in path or ":" in path:
        raise ValueError(f"Invalid character in asset path: {path!r}")
    if any(ch in path for ch in ("\r", "\n")):
        raise ValueError(f"Control character in asset path: {path!r}")
    parts = [part for part in path.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." or not _ASSET_SEGMENT_RE.fullmatch(part) for part in parts):
        raise ValueError(f"Invalid asset path: {path!r}")
    return "/".join(parts)


def build_static_asset_url(path: str, base_url: str | None = None) -> str | None:
    """Return `${STATIC_ASSETS_BASE_URL}/empires_and_allies/<path>` when configured, else None."""
    raw_base = os.environ.get("STATIC_ASSETS_BASE_URL", "") if base_url is None else base_url
    resolved_base = raw_base.strip().rstrip("/")
    if not resolved_base:
        return None
    if not resolved_base.startswith(("https://", "http://")):
        raise ValueError(f"STATIC_ASSETS_BASE_URL must use http:// or https://, got {resolved_base!r}")
    rel_path = _normalize_asset_rel_path(path)
    return f"{resolved_base}/{GAME_SLUG}/{rel_path}"


def _serve_static_asset(rel_path: str, *, fallback_rel_path: str | None = None) -> Any:
    """Redirect to Cloudflare R2 when configured, otherwise serve read-only from BASE_DIR."""
    try:
        normalized = _normalize_asset_rel_path(rel_path)
        remote_url = build_static_asset_url(normalized)
    except ValueError:
        return ("", 400)
    if remote_url is not None:
        return redirect(remote_url, code=302)

    candidates = [fallback_rel_path, normalized] if fallback_rel_path else [normalized]
    for candidate in candidates:
        if not candidate:
            continue
        try:
            safe_rel = _normalize_asset_rel_path(candidate)
        except ValueError:
            return ("", 400)
        full_path = os.path.join(BASE_DIR, safe_rel)
        if os.path.isfile(full_path):
            return send_from_directory(BASE_DIR, safe_rel)
    return ("", 404)


app = Flask(__name__, template_folder=TEMPLATES_DIR)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024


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
        initial_island=get_initial_island(),
        game_slug=GAME_SLUG,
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
        print(f"[empires_and_allies] shutdown flush error: {exc}", file=sys.stderr)


atexit.register(_graceful_shutdown)


def _verify_cookie() -> tuple[VerifiedSession, str]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    verified = verify_session_token(token)
    active_uid = str(verified.user_id) if verified.mode == "user" else verified.guest_id
    return verified, active_uid


@app.after_request
def _slide_session_cookie(response: Any) -> Any:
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


def _lease_conflict_error(_exc: LeaseConflictError) -> tuple[Any, int]:
    # Never leak the active tab's lease_id or user_id in client-facing error payloads.
    return (jsonify({"result": "error", "error": "lease_conflict"}), 409)


def _dummy_response() -> dict[str, Any]:
    return {"errorType": 0, "userId": 1, "metadata": {"newPVE": 0}, "data": []}


def _replenish_energy(player: dict[str, Any]) -> None:
    current_max = max(int(player.get("energy", 25)), int(player.get("energyMax", 25)))
    now_ts = datetime.now(timezone.utc).timestamp()
    last_check = float(player.get("lastEnergyCheck", now_ts))
    delta = max(0.0, now_ts - last_check)
    replenished = int(delta // _ENERGY_INTERVAL_SECONDS)
    if replenished > 0:
        player["energy"] = min(int(player.get("energy", 0)) + replenished, current_max)
    player["lastEnergyCheck"] = now_ts - ((delta + 1.0) % _ENERGY_INTERVAL_SECONDS)


def _get_param_field(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _handle_init_user(active_uid: str, save: dict[str, Any]) -> dict[str, Any]:
    legacy_uid = get_save_manager().get_legacy_uid(active_uid)
    user = save["user_object"]
    player = user["userInfo"]["player"]
    # Always enforce verified server-assigned uid; never trust client params.
    player["uid"] = int(legacy_uid)
    _replenish_energy(player)
    user["neighbors"] = get_allies_info()
    save["battle"] = None
    save["fleets"] = {}
    save.setdefault("market", {})
    save.setdefault("quests", [])
    quests = save["quests"]
    meta = {
        "newPVE": 0,
        "QuestComponent": [q for q in quests if not q.get("complete")],
    }
    return {"errorType": 0, "userId": 1, "metadata": meta, "data": copy.deepcopy(user)}


def _handle_perform_action(save: dict[str, Any], params: list[Any]) -> tuple[dict[str, Any], bool]:
    if not params:
        return _dummy_response(), False
    action = str(params[0])
    target = params[1] if len(params) > 1 else {}
    world = save["user_object"]["userInfo"]["world"]
    objects: list[dict[str, Any]] = world.setdefault("objects", [])
    dirty = False

    if action == "place":
        if len(objects) >= _MAX_OBJECTS_PER_WORLD:
            return _dummy_response(), False
        next_id = int(world.get("globalObjectId", 10000)) + 1
        world["globalObjectId"] = next_id
        raw_item_name = _get_param_field(target, "itemName", "")
        raw_pos = _get_param_field(target, "position", "0,0")
        raw_state = _get_param_field(target, "state", 0)
        placed: dict[str, Any] = {
            "id": next_id,
            "itemName": raw_item_name[:128] if isinstance(raw_item_name, str) else "",
            "position": raw_pos[:64] if isinstance(raw_pos, str) else "0,0",
            "state": raw_state if _is_plain_int(raw_state) else 0,
        }
        raw_dir = _get_param_field(target, "direction")
        if _is_plain_int(raw_dir):
            placed["direction"] = raw_dir
        raw_ref = _get_param_field(target, "referenceItem")
        if isinstance(raw_ref, str):
            placed["referenceItem"] = raw_ref[:128]
        raw_crew = _get_param_field(target, "crewInfo")
        if isinstance(raw_crew, list):
            placed["crewInfo"] = [str(c)[:64] for c in raw_crew[:32]]
        objects.append(placed)
        dirty = True
        return {"errorType": 0, "userId": 1, "metadata": {"newPVE": 0}, "data": {"id": next_id}}, dirty

    obj_id = _get_param_field(target, "id")
    if not _is_plain_int(obj_id):
        return _dummy_response(), False

    if action == "move":
        new_pos = _get_param_field(target, "position")
        for existing in objects:
            if existing.get("id") == obj_id and isinstance(new_pos, str):
                existing["position"] = new_pos[:64]
                dirty = True
                break
        return _dummy_response(), dirty

    if action in ("sell", "clear"):
        before = len(objects)
        world["objects"] = [existing for existing in objects if existing.get("id") != obj_id]
        dirty = len(world["objects"]) != before
        return _dummy_response(), dirty

    return _dummy_response(), False


def _dispatch_rpc(
    active_uid: str,
    save: dict[str, Any],
    func_name: str,
    params: list[Any],
) -> tuple[dict[str, Any], bool]:
    user_info = save["user_object"]["userInfo"]
    player = user_info["player"]

    if func_name == "UserService.initUser":
        if not validate_save(save):
            return {"errorType": 1, "userId": 1, "metadata": {"newPVE": 0}, "data": {}}, False
        return _handle_init_user(active_uid, save), False

    if func_name == "UserService.setWorldName":
        if params and isinstance(params[0], str):
            user_info["worldName"] = params[0].strip()[:64]
            touch_saved_on(save)
            return _dummy_response(), True
        return _dummy_response(), False

    if func_name == "UserService.tutorialProgress":
        if params and isinstance(params[0], str):
            player["tutorialProgress"] = params[0][:128]
            touch_saved_on(save)
            return _dummy_response(), True
        return _dummy_response(), False

    if func_name == "UserService.setSeenFlag":
        if params and isinstance(params[0], str):
            flags = player.setdefault("seenFlags", {})
            flag_key = params[0][:128]
            if flag_key in flags or len(flags) < _MAX_SEEN_FLAGS:
                flags[flag_key] = True
                return _dummy_response(), True
        return _dummy_response(), False

    if func_name == "UserService.saveOptions":
        if params and isinstance(params[0], dict):
            sanitized: dict[str, Any] = {}
            for k, v in list(params[0].items())[:_MAX_OPTION_KEYS]:
                if isinstance(k, str) and len(k) <= 64 and isinstance(v, (bool, int, float, str)):
                    if isinstance(v, float) and not math.isfinite(v):
                        continue
                    sanitized[k] = v[:128] if isinstance(v, str) else v
            player["options"] = sanitized
            return _dummy_response(), True
        return _dummy_response(), False

    if func_name == "WorldService.updateRoads":
        if params and isinstance(params[0], list) and len(params[0]) <= _MAX_ROADS_PER_WORLD:
            user_info["world"]["roadData"] = copy.deepcopy(params[0])
            return _dummy_response(), True
        return _dummy_response(), False

    if func_name == "WorldService.performAction":
        return _handle_perform_action(save, params)

    if func_name == "DataServicesService.getRequestFriends":
        return {"errorType": 0, "userId": 1, "metadata": {"newPVE": 0}, "data": get_allies_friend()}, False

    if func_name == "DataServicesService.getSuggestedNeighbors":
        return {"errorType": 0, "userId": 1, "metadata": {"newPVE": 0}, "data": get_suggested_friends()}, False

    if func_name == "DataServicesService.getFriendsInfo":
        return {"errorType": 0, "userId": 1, "metadata": {"newPVE": 0}, "data": get_allies_info()}, False

    if func_name == "DataServicesService.getRecentPlayers":
        return {"errorType": 0, "userId": 1, "metadata": {"newPVE": 0}, "data": []}, False

    if func_name == "PVPService.getUsersInvaderChallenges":
        invaders = save["user_object"].get("pvp", {}).get("invaders", {})
        entries = [k[1:] for k in invaders if k != "pve"]
        return {"errorType": 0, "userId": 1, "metadata": {"newPVE": 0}, "data": entries}, False

    return _dummy_response(), False


##########
# ROUTES #
##########


@app.route("/healthz", methods=["GET"])
def healthz() -> tuple[Any, int]:
    return (jsonify({"status": "ok", "game": GAME_SLUG}), 200)


@app.route("/", methods=["GET"])
@app.route("/ruffle.html", methods=["GET"])
def ruffle() -> Any:
    try:
        verified, active_uid = _verify_cookie()
    except SessionAuthError as exc:
        return _auth_error(exc)

    manager = get_save_manager()
    try:
        with manager.acquire_user_lock(active_uid):
            if verified.mode == "user":
                open_user_session(verified.user_id, verified.lease_id, claim_lease=True)
            else:
                open_guest_session(verified.guest_id)
            g._arcade_session = verified
            info = save_info(active_uid)
    except LeaseConflictError as exc:
        return _lease_conflict_error(exc)
    static_base = os.environ.get("STATIC_ASSETS_BASE_URL", "").strip().rstrip("/")
    ea_ruffle_url = os.environ.get("EA_RUFFLE_JS_URL", "").strip()
    if ea_ruffle_url:
        ruffle_js_url = ea_ruffle_url
        ruffle_public_path = ""
    elif static_base:
        ruffle_public_path = f"{static_base}/{GAME_SLUG}/ruffle/"
        ruffle_js_url = f"{ruffle_public_path}ruffle.js"
    else:
        ruffle_js_url = RUFFLE_JS_URL
        ruffle_public_path = ""
    return render_template(
        "ruffle.html",
        time=datetime.now(timezone.utc).timestamp(),
        zid=str(info["uid"]),
        save_info=info,
        worldname=info["worldName"],
        version=DEFAULT_SAVE_VERSION,
        allies=get_allies_friend(),
        app_friends=get_allies_id(),
        picture="img/avatars/blank.png",
        RUFFLE_JS_URL=ruffle_js_url,
        RUFFLE_PUBLIC_PATH=ruffle_public_path,
        GAME_SWF_FILE=GAME_SWF_FILE,
        IS_GUEST=(verified.mode == "guest"),
    )


@app.route("/crossdomain.xml")
def crossdomain() -> Any:
    return send_from_directory(STUB_DIR, "crossdomain.xml")


@app.route("/record_stats.php", methods=["GET", "POST"])
@app.route("/127.0.0.1record_stats.php", methods=["GET", "POST"])
def record_stats() -> tuple[str, int]:
    return ("", 204)


@app.route("/img/<path:path>")
def images(path: str) -> Any:
    return send_from_directory(os.path.join(TEMPLATES_DIR, "img"), path)


@app.route("/js/<path:path>")
def javascript(path: str) -> Any:
    return send_from_directory(os.path.join(TEMPLATES_DIR, "js"), path)


@app.route("/css/<path:path>")
def css(path: str) -> Any:
    return send_from_directory(os.path.join(TEMPLATES_DIR, "css"), path)


## GAME STATIC (read-only local assets or Cloudflare R2 redirect — zero disk writes)


@app.route("/files/empire-s.assets.zgncdn.com/assets/109338/ZGame.109338_ruffle.swf")
def flash_file_ruffle() -> Any:
    return _serve_static_asset("assets/ZGame.109338_ruffle.swf")


@app.route("/files/empire-s.assets.zgncdn.com/assets/109338/ZGame.109338.swf")
def flash_file() -> Any:
    return _serve_static_asset("assets/ZGame.109338_tracer2.swf")


@app.route("/gameSettings.xml")
@app.route("/127.0.0.1gameSettings.xml")
def game_settings_file() -> Any:
    return _serve_static_asset("assets/29oct2012/gameSettings_with_fixes.xml")


@app.route("/127.0.0.1en_US.xml")
def en_us_file() -> Any:
    return _serve_static_asset("assets/29oct2012/en_US.xml")


@app.route("/127.0.0.1questSettings.xml")
def quest_settings_file() -> Any:
    return _serve_static_asset("assets/29oct2012/questSettings_with_fixes.xml")


@app.route("/nullassets/<path:path>")
def null_assets(path: str) -> Any:
    return _serve_static_asset(
        f"assets/{path}",
        fallback_rel_path=f"assets/sol_assets_octdict/assets/{path}",
    )


@app.route("/assets/<path:path>")
def sol_assets(path: str) -> Any:
    return _serve_static_asset(
        f"assets/{path}",
        fallback_rel_path=f"assets/sol_assets_octdict/assets/{path}",
    )


## GAME DYNAMIC AMF GATEWAY (cookie-authenticated; raw browser uid is never trusted)


@app.route("/flashservices/gateway.php", methods=["POST"])
@app.route("/127.0.0.1flashservices/gateway.php", methods=["POST"])
@app.route(
    "/files/empire-s.assets.zgncdn.com/assets/109338/127.0.0.1flashservices/gateway.php",
    methods=["POST"],
)
def post_gateway() -> Any:
    try:
        verified, active_uid = _verify_cookie()
    except SessionAuthError as exc:
        return _auth_error(exc)

    raw_data = request.get_data(cache=False)
    if not raw_data:
        return (jsonify({"result": "error", "error": "empty_amf_body"}), 400)

    try:
        resp_msg = remoting.decode(raw_data)
    except Exception as exc:  # noqa: BLE001
        return (jsonify({"result": "error", "error": "invalid_amf", "detail": str(exc)}), 400)

    if len(resp_msg.bodies) != 1:
        return (jsonify({"result": "error", "error": "invalid_amf_envelope"}), 400)

    try:
        for _, body_request in resp_msg.bodies:
            body_request.body = normalize_ruffle_amf(body_request.body)
    except ValueError as exc:
        return (jsonify({"result": "error", "error": "invalid_amf_payload", "detail": str(exc)}), 400)

    target_name, first_body = resp_msg.bodies[0]
    body_payload = first_body.body
    if (
        not isinstance(body_payload, list)
        or len(body_payload) < 2
        or not isinstance(body_payload[1], list)
        or len(body_payload[1]) > _MAX_AMF_BATCH_SIZE
    ):
        return (jsonify({"result": "error", "error": "invalid_amf_batch"}), 400)
    if _has_non_finite_float(body_payload[1]):
        return (jsonify({"result": "error", "error": "non_finite_number"}), 400)

    responses: list[dict[str, Any]] = []
    any_dirty = False
    manager = get_save_manager()
    expected_lease = verified.lease_id if verified.mode == "user" else None

    try:
        # Hold the refcounted per-user lock continuously across auth, mutation, and flush
        # so a concurrent tab claiming a new lease cannot suffer a TOCTOU overwrite.
        with manager.acquire_user_lock(active_uid):
            if verified.mode == "user":
                open_user_session(verified.user_id, verified.lease_id, claim_lease=False)
            else:
                open_guest_session(verified.guest_id)
            g._arcade_session = verified

            save = manager.get_session(active_uid, expected_lease_id=expected_lease)
            if save is None:
                return _auth_error(SessionAuthError("Active game session not found"))

            for req_item in body_payload[1]:
                func_name = str(_get_param_field(req_item, "functionName", ""))
                raw_params = _get_param_field(req_item, "params", [])
                params = raw_params if isinstance(raw_params, list) else []
                rpc_resp, mutated = _dispatch_rpc(active_uid, save, func_name, params)
                responses.append(rpc_resp)
                if mutated:
                    any_dirty = True

            if any_dirty:
                manager.mark_dirty(active_uid, expected_lease_id=expected_lease)
                if verified.mode == "user":
                    # Validate active tab lease fencing against backing store on write.
                    manager.flush_user(active_uid, expected_lease_id=expected_lease)
    except LeaseConflictError as exc:
        return _lease_conflict_error(exc)

    emsg = {
        "serverTime": datetime.now(timezone.utc).timestamp(),
        "errorType": 0,
        "data": responses,
    }
    envelope = remoting.Envelope(pyamf.AMF0)
    envelope[target_name] = remoting.Response(emsg)
    encoded = remoting.encode(envelope, strict=True).getvalue()
    return Response(encoded, mimetype="application/x-amf")


########
# MAIN #
########

if __name__ == "__main__":
    _init_runtime_manager()
    bind_host = os.environ.get("HOST", "0.0.0.0")
    bind_port = int(os.environ.get("PORT", str(DEFAULT_PORT)))
    app.run(host=bind_host, port=bind_port, debug=False, threaded=True)
