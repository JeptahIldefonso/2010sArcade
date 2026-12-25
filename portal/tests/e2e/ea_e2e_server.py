"""Test-only HTTP harness serving the real empires_and_allies Flask app for Playwright E2E."""

from __future__ import annotations

import copy
import os
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import jsonify

REPO_ROOT = Path(__file__).resolve().parents[3]
EA_DIR = REPO_ROOT / "games" / "empires_and_allies"
CLOUD_SAVE_DIR = REPO_ROOT / "packages" / "cloud-save-py"

for path in (str(EA_DIR), str(CLOUD_SAVE_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ.setdefault(
    "APP_SECRET_KEY",
    "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
)
os.environ.setdefault("RUFFLE_JS_URL", "about:blank")

import server  # noqa: E402
import sessions  # noqa: E402
from cloud_save_py.store import LeaseConflictError, SaveRecord  # noqa: E402
from save_manager import SaveManager  # noqa: E402


class InMemoryE2EStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.profiles: dict[uuid.UUID, int] = {}
        self.saves: dict[tuple[uuid.UUID, str], dict[str, Any]] = {}
        self.leases: dict[tuple[uuid.UUID, str], uuid.UUID | None] = {}
        self.call_log: list[dict[str, str]] = []
        self._next_legacy = 10_000_000

    def get_or_create_profile(self, user_id: uuid.UUID) -> int:
        with self._lock:
            self.call_log.append({"op": "get_or_create_profile", "user_id": str(user_id)})
            if user_id not in self.profiles:
                self.profiles[user_id] = self._next_legacy
                self._next_legacy += 1
            return self.profiles[user_id]

    def load_save(self, user_id: uuid.UUID, game_slug: str) -> SaveRecord | None:
        with self._lock:
            self.call_log.append({"op": "load_save", "user_id": str(user_id)})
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
            self.call_log.append({"op": "claim_lease", "user_id": str(user_id)})
            self.leases[(user_id, game_slug)] = lease_id
            return lease_id

    def write_save(
        self,
        user_id: uuid.UUID,
        game_slug: str,
        save_data: dict[str, Any],
        *,
        lease_id: uuid.UUID | None = None,
    ) -> SaveRecord:
        with self._lock:
            self.call_log.append({"op": "write_save", "user_id": str(user_id)})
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
        _ = (game_slug, save_data, is_session_start)
        with self._lock:
            self.call_log.append({"op": "maybe_backup_save", "user_id": str(user_id)})
        return True

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "profile_count": len(self.profiles),
                "save_keys": [f"{uid}:{slug}" for uid, slug in self.saves],
                "saves": {
                    str(uid): {
                        "worldName": data.get("user_object", {})
                        .get("userInfo", {})
                        .get("worldName"),
                        "level": data.get("user_object", {})
                        .get("userInfo", {})
                        .get("player", {})
                        .get("level"),
                        "active_lease_id": str(self.leases.get((uid, slug)))
                        if self.leases.get((uid, slug))
                        else None,
                    }
                    for (uid, slug), data in self.saves.items()
                },
                "call_log": list(self.call_log),
            }


_store = InMemoryE2EStore()
_manager = SaveManager(
    store=_store,
    initial_island=sessions.get_initial_island(),
    game_slug="empires_and_allies",
    max_users=64,
    flush_interval_s=60.0,
    guest_ttl_s=60.0,
    start_flusher=False,
)
sessions.configure_save_manager(_manager)


@server.app.route("/__test__/db-state", methods=["GET"])
def test_db_state() -> Any:
    return jsonify(_store.snapshot()), 200


if __name__ == "__main__":
    port = int(os.environ.get("E2E_EA_PORT", "5059"))
    server.app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
