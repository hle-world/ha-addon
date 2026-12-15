"""The panel proxies the agent's live stats from its tmpfs Unix socket."""

from __future__ import annotations

import contextlib
import json
import shutil
import socketserver
import tempfile
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from panel import config, main

INGRESS = (main.INGRESS_PROXY_IP, 50000)
STATS = {"requests_total": 7, "bytes_out": 1024, "bytes_in": 512}


class _StatsHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        payload = json.dumps(STATS).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args) -> None:
        pass


@contextlib.contextmanager
def _stats_server(path: Path):
    server = socketserver.UnixStreamServer(str(path), _StatsHandler)
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    try:
        yield
    finally:
        server.server_close()


@pytest.fixture
def _short_socket(monkeypatch):
    # A Unix socket path is limited to ~104 bytes; pytest's tmp_path can be
    # longer than that on macOS.
    directory = Path(tempfile.mkdtemp(prefix="hle-stats-"))
    monkeypatch.setattr(config, "STATS_SOCKET", directory / "s.sock")
    try:
        yield directory / "s.sock"
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def _client() -> TestClient:
    return TestClient(main.app, client=INGRESS)


def test_live_proxies_the_stats_socket(_short_socket) -> None:
    with _stats_server(_short_socket):
        response = _client().get("/api/live")

    assert response.status_code == 200
    assert response.json() == {**STATS, "available": True}


def test_live_is_unavailable_without_the_socket(_short_socket, monkeypatch) -> None:
    monkeypatch.setattr(config, "STATS_SOCKET", _short_socket.with_name("missing.sock"))

    response = _client().get("/api/live")

    assert response.status_code == 200
    assert response.json() == {"available": False}
