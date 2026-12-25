"""Test-only HTTP harness serving the real farmville_1 Flask app for Playwright E2E."""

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
FV_DIR = REPO_ROOT / "games" / "farmville_1"
CLOUD_SAVE_DIR = REPO_ROOT / "packages" / "cloud-save-py"

for path in (str(FV_DIR), str(CLOUD_SAVE_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ.setdefault(
    "APP_SECRET_KEY",
    "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
)
os.environ.setdefault("RUFFLE_JS_URL", "about:blank")

import player  # noqa: E402
import server  # noqa: E402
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
        with self._lock:
            self.call_log.append({"op": "maybe_backup_save", "user_id": str(user_id)})
            return True


store = InMemoryE2EStore()
manager = SaveManager(
    store=store,
    initial_village=player.get_initial_village(),
    game_slug="farmville_1",
    max_users=32,
    max_guests=32,
    flush_interval_s=3600.0,
    guest_ttl_s=1800.0,
    start_flusher=False,
)
player.configure_save_manager(manager)


@server.app.route("/__test__/db-state", methods=["GET"])
def test_db_state() -> Any:
    with store._lock:
        return jsonify(
            {
                "save_keys": [f"{uid}:{slug}" for (uid, slug) in store.saves],
                "call_log": list(store.call_log),
                "saves": {
                    str(uid): {
                        "seenFlags": (
                            data.get("userInfo", {}).get("player", {}).get("seenFlags", {})
                        ),
                        "active_lease_id": (
                            str(store.leases[(uid, slug)])
                            if store.leases.get((uid, slug)) is not None
                            else None
                        ),
                    }
                    for (uid, slug), data in store.saves.items()
                },
            }
        )


if __name__ == "__main__":
    port = int(os.environ.get("E2E_FV_PORT", "5060"))
    server.app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
