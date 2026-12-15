"""The panel lists the add-ons the agent can reach, at addresses that work."""

from __future__ import annotations

import pytest

from panel import hassio, main

ADDONS = [
    {"slug": "local_hle", "name": "HLE", "state": "started"},
    {"slug": "a0d7b954_jellyfin", "name": "Jellyfin", "state": "started"},
    {"slug": "core_mosquitto", "name": "Mosquitto broker", "state": "started"},
    {"slug": "core_ingress_only", "name": "Ingress Only", "state": "started"},
    {"slug": "core_udp_only", "name": "UDP Only", "state": "started"},
    {"slug": "local_node_red", "name": "Node-RED", "state": "started"},
    {"slug": "core_stopped", "name": "Stopped", "state": "stopped"},
    {"slug": "core_broken", "name": "Broken", "state": "started"},
]

INFOS = {
    "self": {"slug": "local_hle"},
    "a0d7b954_jellyfin": {
        "hostname": "a0d7b954-jellyfin",
        "ingress": True,
        "ingress_port": 8099,
        "webui": "http://[HOST]:[PORT:8096]/",
        "network": {"8096/tcp": 8096},
    },
    "core_mosquitto": {"hostname": "core-mosquitto", "network": {"1883/tcp": 1883}},
    "core_ingress_only": {
        "hostname": "core-ingress-only",
        "ingress": True,
        "ingress_port": 8099,
        "network": {},
    },
    "core_udp_only": {"hostname": "core-udp-only", "network": {"9000/udp": 9000}},
    "local_node_red": {"network": {"1880/tcp": 1880}},
}


@pytest.fixture
def supervisor(monkeypatch):
    def addon_info(slug: str) -> dict:
        if slug == "core_broken":
            raise hassio.HassioError("boom")
        return INFOS.get(slug, {})

    monkeypatch.setattr(hassio, "list_addons", lambda: ADDONS)
    monkeypatch.setattr(hassio, "addon_info", addon_info)
    monkeypatch.setattr(
        main, "_exposed_addresses", lambda: {"http://core-mosquitto:1883"}
    )


def test_lists_reachable_addons_with_working_addresses(supervisor) -> None:
    rows = {row["slug"]: row for row in main._reachable_addons()}

    # Self, stopped, UDP-only and a failing info lookup are all left out.
    assert set(rows) == {
        "a0d7b954_jellyfin",
        "core_mosquitto",
        "core_ingress_only",
        "local_node_red",
    }
    # webui's [PORT:8096] wins over the ingress port.
    assert rows["a0d7b954_jellyfin"]["address"] == "http://a0d7b954-jellyfin:8096"
    # A non-HTTP port from the `network` fallback is not a web UI.
    assert rows["core_mosquitto"]["address"] == "tcp://core-mosquitto:1883"
    assert rows["core_ingress_only"]["address"] == "http://core-ingress-only:8099"
    # No hostname: the slug with dashes, as the Supervisor names add-on hosts.
    assert rows["local_node_red"]["address"] == "http://local-node-red:1880"


def test_marks_already_exposed_addons(supervisor) -> None:
    rows = {row["slug"]: row for row in main._reachable_addons()}

    assert rows["core_mosquitto"]["exposed"] is True
    assert rows["a0d7b954_jellyfin"]["exposed"] is False
