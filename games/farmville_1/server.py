"""Multi-user, read-only-root Flask PyAMF backend for FarmVille 1 (2010s Arcade Slice 3D).

Replaces upstream local JSON file persistence, runtime WARC downloads (~17.81 GiB),
disk cache writes, unhandled.log writes, and SSRF `/proxy` fetching with:
- Same-origin `arcade_session` cookie zero-trust auth (256-bit `APP_SECRET_KEY`)
- PostgreSQL cloud saves via `cloud-save-py` with LRU write-behind & `active_lease_id` fencing
- Strictly in-memory ephemeral Guest sessions (`guest_*`) with zero DB calls
- `STATIC_ASSETS_BASE_URL` Cloudflare R2 302 redirects with read-only local fallback
"""

from __future__ import annotations

import atexit
import gzip
import io
import json
import os
import re
import signal
import sys
from typing import Any

import commands
import player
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
from avatar import load_avatar
from bundle import (
    ASSETHASH_DIR,
    ASSETS_DIR,
    CURATED_DIR,
    EMBEDS_DIR,
    PATCHED_ASSETS_DIR,
    TEMPLATES_DIR,
    XML_DIR,
)
from cloud_save_py.store import CloudSaveStore, LeaseConflictError
from engine import timestamp_now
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
from game_settings import load_game_settings
from items import load_items
from pyamf import remoting
from quests import load_quests
from save_manager import SaveManager
from version import version_name

DEFAULT_PORT = 5057
GAME_SLUG = "farmville_1"
RUFFLE_JS_URL = os.environ.get("RUFFLE_JS_URL", "https://unpkg.com/@ruffle-rs/ruffle/ruffle.js")
_MAX_AMF_BATCH_SIZE = 64
_ASSET_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")

# Load static game configs into memory at startup (zero disk writes)
load_game_settings()
load_items()
load_quests()
load_avatar()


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
    """Return `${STATIC_ASSETS_BASE_URL}/farmville_1/<path>` when configured, else None."""
    raw_base = os.environ.get("STATIC_ASSETS_BASE_URL", "") if base_url is None else base_url
    resolved_base = raw_base.strip().rstrip("/")
    if not resolved_base:
        return None
    if not resolved_base.startswith(("https://", "http://")):
        raise ValueError(
            f"STATIC_ASSETS_BASE_URL must use http:// or https://, got {resolved_base!r}"
        )
    rel_path = _normalize_asset_rel_path(path)
    return f"{resolved_base}/{GAME_SLUG}/{rel_path}"


def _redirect_with_query(remote_url: str) -> Any:
    query = request.query_string.decode("utf-8", errors="ignore")
    target = f"{remote_url}?{query}" if query else remote_url
    return redirect(target, code=302)


def _serve_prefixed_asset(
    prefix: str,
    local_dir: str,
    rel_path: str,
    *,
    mimetype: str | None = None,
) -> Any:
    """Redirect to Cloudflare R2 when configured, otherwise serve read-only from `local_dir`."""
    try:
        normalized = _normalize_asset_rel_path(rel_path)
        remote_url = build_static_asset_url(f"{prefix}/{normalized}")
    except ValueError:
        return ("", 400)
    if remote_url is not None:
        return _redirect_with_query(remote_url)
    full_path = os.path.join(local_dir, normalized)
    if os.path.isfile(full_path):
        return send_from_directory(local_dir, normalized, mimetype=mimetype)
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
        initial_village=player.get_initial_village(),
        game_slug=GAME_SLUG,
        max_users=max_users,
        flush_interval_s=flush_interval,
        guest_ttl_s=guest_ttl,
        start_flusher=True,
    )
    player.configure_save_manager(manager)


def _graceful_shutdown(*_args: object) -> None:
    try:
        player.get_save_manager().shutdown()
    except Exception as exc:  # noqa: BLE001 - best-effort shutdown log
        print(f"[farmville_1] shutdown flush error: {exc}", file=sys.stderr)


atexit.register(_graceful_shutdown)
for _sig in (signal.SIGTERM, signal.SIGINT):
    try:
        signal.signal(_sig, _graceful_shutdown)
    except (ValueError, OSError):  # pragma: no cover - non-main thread
        pass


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


def _open_verified_session(verified: VerifiedSession, *, claim_lease: bool) -> dict[str, Any]:
    if verified.mode == "user":
        return player.open_user_session(
            verified.user_id,
            verified.lease_id,
            claim_lease=claim_lease,
        )
    return player.open_guest_session(verified.guest_id)


def _render_game_shell() -> Any:
    try:
        verified, active_key = _verify_cookie()
    except SessionAuthError as exc:
        return _auth_error(exc)

    g._arcade_session = verified
    try:
        _open_verified_session(verified, claim_lease=True)
    except LeaseConflictError as exc:
        return _lease_conflict_error(exc)

    info = player.save_info(active_key)
    is_guest = verified.mode == "guest"
    return render_template(
        "ruffle.html",
        version=version_name,
        server_time=timestamp_now(),
        RUFFLE_JS_URL=RUFFLE_JS_URL,
        IS_GUEST=is_guest,
        user={
            "uid": info["uid"],
            "name": info["name"],
            "profilePic": info["profilePic"],
        },
        save_info=info,
        friends=player.social_network_friends(active_key),
    )


@app.route("/healthz", methods=["GET"])
@app.route("/health", methods=["GET"])
def healthz() -> Any:
    return jsonify({"status": "ok", "game": GAME_SLUG, "version": version_name})


@app.route("/", methods=["GET"])
@app.route("/play.html", methods=["GET"])
@app.route("/ruffle.html", methods=["GET"])
def play_root() -> Any:
    return _render_game_shell()


@app.route("/proxy", methods=["GET"])
def disabled_proxy() -> Any:
    """SSRF hardening: remote URL proxying is disabled in multi-user deployment."""
    return (jsonify({"result": "error", "error": "proxy_disabled"}), 403)


@app.route("/img/<path:path>", methods=["GET"])
def img(path: str) -> Any:
    return _serve_prefixed_asset("templates/img", os.path.join(TEMPLATES_DIR, "img"), path)


@app.route("/css/<path:path>", methods=["GET"])
def css(path: str) -> Any:
    return _serve_prefixed_asset("templates/css", os.path.join(TEMPLATES_DIR, "css"), path)


@app.route("/crossdomain.xml", methods=["GET"])
def crossdomain() -> Any:
    policy = (
        '<?xml version="1.0"?>'
        '<cross-domain-policy><allow-access-from domain="*"/></cross-domain-policy>'
    )
    return Response(policy, mimetype="application/xml")


@app.route("/embeds/Flash/v855097-855094/FV_Preloader.swf", methods=["GET"])
def patched_preloader() -> Any:
    try:
        remote_url = build_static_asset_url("patched/FV_Preloader_mod.swf")
    except ValueError:
        return ("", 400)
    if remote_url is not None:
        return _redirect_with_query(remote_url)
    full_path = os.path.join(PATCHED_ASSETS_DIR, "FV_Preloader_mod.swf")
    if os.path.isfile(full_path):
        return send_from_directory(PATCHED_ASSETS_DIR, "FV_Preloader_mod.swf")
    return ("", 404)


@app.route("/embeds/<path:path>", methods=["GET"])
def embeds(path: str) -> Any:
    return _serve_prefixed_asset("embeds", EMBEDS_DIR, path)


@app.route("/assethash/<path:path>", methods=["GET"])
def assethash_path(path: str) -> Any:
    return _serve_prefixed_asset("assethash", ASSETHASH_DIR, path, mimetype="application/x-amf")


@app.route("/xml/gz/v855038/items_opt.amf", methods=["GET"])
def curated_items_opt() -> Any:
    """Serve the committed curated items catalog so Ruffle doesn't freeze on all 111k items."""
    curated_path = os.path.join(CURATED_DIR, "items_opt.amf")
    if os.path.isfile(curated_path):
        return send_from_directory(CURATED_DIR, "items_opt.amf", mimetype="application/x-amf")
    return _serve_prefixed_asset("xml", XML_DIR, "gz/v855038/items_opt.amf", mimetype="application/x-amf")


@app.route("/xml/<path:path>", methods=["GET"])
def xml(path: str) -> Any:
    return _serve_prefixed_asset("xml", XML_DIR, path, mimetype="text/xml")


@app.route("/assets/Environment/grass_themeBackground_7.swf", methods=["GET"])
@app.route("/assets/Environment/grass_themeBackground_8.25.swf", methods=["GET"])
def stub_grass_theme_background() -> Any:
    return _serve_prefixed_asset(
        "assets",
        ASSETS_DIR,
        "Environment/df0a488eac94bee5d6eca26fd6114603.swf",
    )


@app.route("/assets/decorations/toolbar32x32.png", methods=["GET"])
def toolbar32x32() -> Any:
    return _serve_prefixed_asset(
        "assets",
        ASSETS_DIR,
        "promo_bar/8c22dd1b08e3909a073485e7fa956758.png",
        mimetype="image/png",
    )


@app.route("/assets/<path:path>", methods=["GET"])
def assets(path: str) -> Any:
    return _serve_prefixed_asset("assets", ASSETS_DIR, path)


@app.route("/masterysigns/v1/masterysign_items.amf.gz", methods=["GET"])
def stub_masterysign_items() -> Any:
    # Valid empty AMF3 dynamic object (0x0A = object marker, 0x0B = inline
    # object traits, 0x01 = empty class name, 0x01 = end of dynamic members),
    # gzipped behind Content-Encoding: gzip like the original CDN asset. The
    # client's URLLoader receives the decoded bytes and calls readObject()
    # without a try/catch, so empty bytes stall FarmGameSettingsInit.
    gzipped = io.BytesIO()
    with gzip.GzipFile(fileobj=gzipped, mode="wb") as gz:
        gz.write(b"\x0a\x0b\x01\x01")
    return Response(
        gzipped.getvalue(),
        mimetype="application/x-amf",
        headers={"Content-Encoding": "gzip"},
    )


@app.route("/report_exception.php", methods=["POST"])
@app.route("/record_stats.php", methods=["POST"])
@app.route("/report_log.php", methods=["POST"])
@app.route("/cb.php", methods=["POST"])
def telemetry_noop() -> Any:
    return Response("{}", mimetype="application/json")


@app.route("/sn_app_url/index.php", methods=["GET"])
@app.route("/sn_app_url/gifts.php", methods=["GET"])
def sn_app_url_noop() -> Any:
    return redirect("/")


def _dispatch_amf_call(
    active_key: str,
    fn_name: str,
    params: list[Any],
    response: dict[str, Any],
) -> None:
    if fn_name == "UserService.initUser":
        response["data"] = commands.init_user(active_key)
    elif fn_name == "UserService.postInit":
        response["data"] = commands.post_init_user(active_key)
    elif fn_name == "UserService.getMOTD":
        response["data"] = commands.get_motd(active_key, params[0] if params else None)
    elif fn_name == "FriendSetService.getBatchFriendSetData":
        response["data"] = {}
    elif fn_name == "UserService.r2InterstitialPostInit":
        response["data"] = {
            "r2InterstitialItems": [],
            "r2InterstitialFeedItems": [],
            "r2InterstitialMinigameIndex": [],
            "r2InterstitialTypeIndex": None,
            "r2InterstitialFriendCount": None,
        }
    elif fn_name == "FriendListService.getFriendsForR2FlashNeighborFlow":
        response["data"] = {
            "requestedFriends": {
                "GhostNeighbor": [],
                "FarmVille": [],
                "Facebook": [],
                "PossibleCommunity": [],
                "CurrentAllNeighbor": [],
            }
        }
    elif fn_name == "UserService.incrementActionCount":
        commands.increment_action_count(active_key, params[0])
    elif fn_name == "UserService.setActionCount":
        commands.set_action_count(active_key, params[0], params[1])
    elif fn_name == "UserService.resetActionCount":
        commands.reset_action_count(active_key, params[0])
    elif fn_name == "UserService.setSeenFlag":
        commands.set_seen_flag(active_key, params[0])
    elif fn_name == "UserService.setItemFlag":
        commands.set_item_flag(active_key, params[0], params[1])
    elif fn_name == "SNPermissionsService.setSNExtendedPermissions":
        commands.set_sn_extended_permissions(active_key, params[0])
    elif fn_name == "UserService.resetSystemNotifications":
        commands.reset_system_notifications(active_key)
    elif fn_name == "UserContentService.onCreateImage":
        if len(params) >= 3 and params[0] == "avatar_appearance":
            commands.set_avatar_appearance(active_key, params[0], params[1], params[2])
    elif fn_name == "AvatarService.saveAvatar":
        commands.save_avatar(active_key, params[0], params[1])
    elif fn_name == "AvatarService.buyAvatarItem":
        commands.buy_avatar_item(active_key, params[0])
    elif fn_name == "UserService.saveOptions":
        commands.save_options(active_key, params[0])
    elif fn_name == "WorldService.performAction":
        object_id = commands.world_perform_action(active_key, params[0], params[1], params[2])
        response["id"] = object_id
        response["data"] = {"id": object_id}
    elif fn_name == "EquipmentWorldService.onUseEquipment":
        response["data"] = commands.equipment_use(
            active_key, params[0], params[2], params[3], response["metadata"]
        )
    elif fn_name == "WorldService.loadOwnWorld":
        response["data"] = commands.load_own_world(active_key, params[0])
    elif fn_name == "UserService.getGifts":
        response["data"] = commands.get_gifts(active_key)
    elif fn_name == "WorldService.loadNeighborWorld":
        response["data"] = commands.load_neighbor_world(active_key, params[0])
    elif fn_name == "UserService.updateFeatureFrequencyTimestamp":
        commands.update_feature_frequency_timestamp(active_key, params[0])
    elif fn_name == "UserService.updateFeatureFrequencyWithBackoff":
        commands.update_feature_frequency_with_backoff(active_key, params[0], params[1])
    elif fn_name == "UserService.publishUserAction":
        commands.publish_user_actions(active_key, params[0], params[1])
    elif fn_name == "SlotService.spin":
        response["data"] = commands.slot_spin(active_key)
    elif fn_name == "ScratchCardService.getScratchCardData":
        response["data"] = commands.scratch_card_get_data(active_key, params[0])
    elif fn_name in ("ScratchCardService.clearCard", "ScratchCardService.grantReward"):
        pass
    elif fn_name == "PigoService.getGameSettings":
        response["data"] = commands.pigo_get_game_settings(active_key, params[0])
    elif fn_name == "PigoService.buyToken":
        response["data"] = commands.pigo_buy_token(active_key, params[0])
    elif fn_name == "PigoService.buyTokenPackage":
        response["data"] = commands.pigo_buy_token_package(active_key, params[0])
    elif fn_name == "PigoService.grantReward":
        response["data"] = commands.pigo_grant_reward(active_key, params[0], params[1])
    elif fn_name == "FarmService.expandFarm":
        response["data"] = commands.expand_farm(active_key, params[0], params[1])
    elif fn_name == "UserService.setSeenExpandFarm":
        commands.set_seen_expand_farm(active_key, params[0])
    elif fn_name in (
        "ZAPIClientService.grantEmailPermissionWithGift",
        "ZAPIClientService.grantEmailPermission",
    ):
        response["data"] = commands.grant_email_permission(active_key)
    elif fn_name == "FarmService.buyConsumablePackage":
        response["data"] = commands.buy_consumable_package(active_key, params[0])
    elif fn_name == "IrrigationService.consumeIrrigationPackages":
        response["data"] = commands.consume_water_packages(active_key, params[0], params[1])
    elif fn_name == "WatchToEarnRewardGrantService.getUserZid":
        response["data"] = commands.w2e_get_user_zid(active_key)
    elif fn_name == "WatchToEarnRewardGrantService.generateDailyTokens":
        response["data"] = commands.w2e_generate_daily_tokens()
    elif fn_name == "FarmQuestService.fullQuestRefresh":
        commands.full_quest_refresh(active_key)
    elif fn_name == "FarmQuestService.interactedWithQuest":
        commands.interacted_with_quest(active_key, params[0])
    elif fn_name == "FarmQuestService.updateRecentlyCompletedQuests":
        response["data"] = commands.update_recently_completed_quests(
            active_key, params[0], params[1]
        )
    elif fn_name in ("FarmQuestService.userKillQuest", "FarmQuestService.userPauseQuest"):
        commands.retire_quest(active_key, params[0])
    elif fn_name == "FarmQuestService.markViewDialogTaskDone":
        commands.mark_view_dialog_task_done(active_key, params[0])
    elif fn_name in (
        "FarmQuestService.skipTask",
        "FarmQuestService.skipConstructionBuildingTask",
        "FarmQuestService.skipExpandStorageBuildingTask",
        "FarmQuestService.skipRewardCreditsTask",
        "FarmQuestService.skipGetBushelsTask",
        "FarmQuestService.skipCompleteFriendSetTask",
    ):
        commands.skip_quest_task(active_key, params[0], params[1])
    elif fn_name in (
        "FarmQuestService.askForQuestItem",
        "FarmQuestService.recordQuestItemRequest",
    ):
        pass
    elif fn_name == "FarmQuestService.incrementGenericFarmTask":
        commands.increment_generic_farm_task(active_key, params[0])
    elif fn_name == "FarmQuestService.questManagerStartReplayableQuestChain":
        commands.start_replayable_quest_chain(active_key, params[0])
    elif fn_name == "FarmQuestService.skipEntireQuest":
        commands.skip_entire_quest(active_key, params[0])
    elif fn_name == "FarmQuestService.questManagerEndReplayableQuestChain":
        commands.end_replayable_quest_chain(active_key, params[0])
    elif commands.is_feature_end_call(fn_name):
        method = fn_name.split(".", 1)[1]
        commands.feature_end_call(active_key, method, params[0])
    else:
        print(f"[farmville_1] unhandled AMF call: {json.dumps(fn_name)}", file=sys.stderr)


@app.route("/flashservices/gateway.php", methods=["POST"])
def flashservices_gateway() -> Any:
    try:
        verified, active_key = _verify_cookie()
    except SessionAuthError as exc:
        return _auth_error(exc)

    g._arcade_session = verified

    try:
        resp_msg = remoting.decode(request.data)
    except Exception:  # noqa: BLE001 - malformed AMF payload
        return (jsonify({"result": "error", "error": "invalid_amf"}), 400)

    if not resp_msg.bodies:
        return (jsonify({"result": "error", "error": "empty_amf_body"}), 400)

    body_target, body_envelope = resp_msg.bodies[0]
    try:
        raw_reqs = normalize_ruffle_amf(body_envelope.body[1])
    except (IndexError, TypeError, ValueError):
        return (jsonify({"result": "error", "error": "invalid_amf_batch"}), 400)

    if isinstance(raw_reqs, dict):
        reqs = [raw_reqs[k] for k in sorted(raw_reqs.keys(), key=int)]
    elif isinstance(raw_reqs, list):
        reqs = raw_reqs
    else:
        return (jsonify({"result": "error", "error": "invalid_amf_requests"}), 400)

    if len(reqs) > _MAX_AMF_BATCH_SIZE:
        return (jsonify({"result": "error", "error": "amf_batch_too_large"}), 400)

    # Zero-trust: always derive identity from verified cookie; ignore body_envelope.body[0]["uid"].
    expected_lease = verified.lease_id if verified.mode == "user" else None
    manager = player.get_save_manager()
    resps: list[dict[str, Any]] = []

    try:
        with manager.acquire_user_lock(active_key):
            _open_verified_session(verified, claim_lease=False)
            for reqq in reqs:
                fn_name = str(
                    reqq.functionName if hasattr(reqq, "functionName") else reqq["functionName"]
                )
                params = reqq.get("params", []) if isinstance(reqq, dict) else []
                if not isinstance(params, list):
                    params = [params]
                seq = reqq.get("sequence", 0) if isinstance(reqq, dict) else 0
                response: dict[str, Any] = {
                    "errorType": 0,
                    "errorData": None,
                    "isDST": 0,
                    "sequenceNumber": seq,
                    "worldTime": timestamp_now(),
                    "metadata": {"QuestComponent": []},
                    "data": None,
                }
                _dispatch_amf_call(active_key, fn_name, params, response)
                response["metadata"]["QuestComponent"] = commands.quest_component(
                    active_key, fn_name
                )
                resps.append(response)

            manager.mark_dirty(active_key, expected_lease_id=expected_lease)
    except LeaseConflictError as exc:
        return _lease_conflict_error(exc)

    emsg = {
        "serverTime": timestamp_now(),
        "errorType": 0,
        "data": resps,
    }
    envelope = remoting.Envelope(pyamf.AMF0)
    envelope[body_target] = remoting.Response(emsg)
    ret_body = remoting.encode(envelope, strict=True, logger=True).getvalue()
    return Response(ret_body, mimetype="application/x-amf")


if __name__ == "__main__":
    _init_runtime_manager()
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", str(DEFAULT_PORT)))
    app.run(host=host, port=port, debug=False, threaded=True)
