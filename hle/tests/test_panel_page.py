"""The panel page must not be cached, so an upgrade is picked up at once."""

from __future__ import annotations

from fastapi.testclient import TestClient

from panel import main

INGRESS = (main.INGRESS_PROXY_IP, 50000)


def test_panel_page_is_not_cached() -> None:
    client = TestClient(main.app, client=INGRESS)

    assert client.get("/").headers["cache-control"] == "no-store"
    assert client.get("/index.html").headers["cache-control"] == "no-store"
