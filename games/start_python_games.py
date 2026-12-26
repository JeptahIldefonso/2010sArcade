#!/usr/bin/env python3
"""Minimal supervisor running all 4 Python Flash preservation backends in one container.

Keeps Railway Free-tier service count at 4 (caddy, portal, python-games, cityville)
while preserving separate WSGI processes, ports (5055-5058), and clean SIGTERM flushing.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from typing import Dict, List, Tuple

GAMES: List[Tuple[str, str, str]] = [
    ("social_empires", "5055", "SOCIAL_EMPIRES_GAME_VERSION"),
    ("social_wars", "5056", "SOCIAL_WARS_GAME_VERSION"),
    ("farmville_1", "5057", "FARMVILLE_1_GAME_VERSION"),
    ("empires_and_allies", "5058", "EA_GAME_SWF_FILE"),
]

_stopping = False
_procs: Dict[str, subprocess.Popen[bytes]] = {}


def _shutdown(signum: int, _frame: object) -> None:
    global _stopping
    if _stopping:
        return
    _stopping = True
    print(f"[python-games] received signal {signum}; terminating children cleanly...", flush=True)
    for name, proc in _procs.items():
        if proc.poll() is None:
            print(f"[python-games] stopping {name} (pid={proc.pid})", flush=True)
            proc.terminate()
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        if all(p.poll() is not None for p in _procs.values()):
            break
        time.sleep(0.25)
    for name, proc in _procs.items():
        if proc.poll() is None:
            print(f"[python-games] killing {name} (pid={proc.pid})", flush=True)
            proc.kill()


def _spawn_game(slug: str, port: str, version_env_key: str) -> subprocess.Popen[bytes]:
    env = os.environ.copy()
    env["HOST"] = "0.0.0.0"
    env["PORT"] = port
    env.setdefault("HOME", "/tmp")
    env.setdefault("TMPDIR", "/tmp")
    if slug == "social_empires":
        env["GAME_VERSION"] = env.get(version_env_key) or env.get("GAME_VERSION", "SocialEmpires0926bsec.swf")
    elif slug == "social_wars":
        env["GAME_VERSION"] = env.get(version_env_key) or "Basesec_1.5.4.swf"
    elif slug == "empires_and_allies":
        env["GAME_SWF_FILE"] = env.get(version_env_key) or "ZGame.109338_ruffle.swf"

    cmd = [
        sys.executable,
        "-m",
        "gunicorn",
        "--bind",
        f"0.0.0.0:{port}",
        "--workers",
        "1",
        "--threads",
        env.get("GUNICORN_THREADS", "16"),
        "--timeout",
        "60",
        "--worker-tmp-dir",
        "/tmp",
        "--chdir",
        f"/app/{slug}",
        "--access-logfile",
        "-",
        "--error-logfile",
        "-",
        "wsgi:app",
    ]
    print(f"[python-games] starting {slug} on :{port}", flush=True)
    return subprocess.Popen(cmd, env=env)


def main() -> int:
    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    for slug, port, version_key in GAMES:
        _procs[slug] = _spawn_game(slug, port, version_key)

    exit_code = 0
    while not _stopping:
        for slug, proc in _procs.items():
            rc = proc.poll()
            if rc is not None:
                print(f"[python-games] {slug} exited unexpectedly with code {rc}", flush=True)
                exit_code = rc if rc != 0 else 1
                _shutdown(signal.SIGTERM, None)
                break
        if not _stopping:
            time.sleep(0.5)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
