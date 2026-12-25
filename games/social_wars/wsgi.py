"""WSGI entrypoint for gunicorn (single worker, threaded for LRU cache coherence)."""

from __future__ import annotations

import server

server._init_runtime_manager()
app = server.app
