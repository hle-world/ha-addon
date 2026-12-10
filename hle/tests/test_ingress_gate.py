"""The add-on panel answers the Supervisor's ingress proxy only.

Any other container on the hassio network must be refused, whatever headers it
sends.  Proxy headers are ignored so a forwarded-for value cannot impersonate
the ingress proxy.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from panel import main

INGRESS = (main.INGRESS_PROXY_IP, 50000)
OTHER_ADDON = ("172.30.33.5", 50000)


def _fixed_subnet() -> str:
    return "172.30.32.42/32"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    monkeypatch.setattr(main.ha_proxy, "find_config", lambda: None)
    monkeypatch.setattr(main.ha_proxy, "detect_trusted_proxy", _fixed_subnet)


def test_ingress_proxy_allowed() -> None:
    client = TestClient(main.app, client=INGRESS)
    assert client.get("/api/state").status_code == 200


def test_loopback_allowed() -> None:
    client = TestClient(main.app, client=("127.0.0.1", 50000))
    assert client.get("/api/state").status_code == 200


@pytest.mark.parametrize(
    "peer", [OTHER_ADDON, ("172.30.32.1", 50000), ("192.0.2.7", 50000)]
)
def test_other_peers_refused(peer) -> None:
    client = TestClient(main.app, client=peer)
    assert client.get("/api/state").status_code == 403
    assert client.get("/").status_code == 403
    assert client.get("/api/addons").status_code == 403


def test_spoofed_ingress_headers_refused() -> None:
    client = TestClient(main.app, client=OTHER_ADDON)
    resp = client.get(
        "/api/state",
        headers={
            "X-Ingress-Path": "/api/hassio_ingress/abc",
            "X-Forwarded-For": main.INGRESS_PROXY_IP,
            "X-Hass-Source": "core.ingress",
        },
    )
    assert resp.status_code == 403
