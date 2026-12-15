"""The panel reports the add-on version that is actually installed."""

from __future__ import annotations

from fastapi.testclient import TestClient

from panel import config, hassio, main

INGRESS = (main.INGRESS_PROXY_IP, 50000)


def _reset_cache(monkeypatch) -> None:
    monkeypatch.setattr(config, "_addon_version", None)


def test_version_comes_from_the_supervisor(monkeypatch) -> None:
    _reset_cache(monkeypatch)
    monkeypatch.setenv("HLE_ADDON_VERSION", "2612.4.0")
    monkeypatch.setattr(hassio, "addon_info", lambda slug: {"version": "2612.5.0"})

    assert config.addon_version() == "2612.5.0"


def test_version_falls_back_to_the_build_arg(monkeypatch) -> None:
    _reset_cache(monkeypatch)
    monkeypatch.setenv("HLE_ADDON_VERSION", "2612.4.0")

    def unavailable(slug):
        raise hassio.HassioError("Supervisor is not reachable")

    monkeypatch.setattr(hassio, "addon_info", unavailable)

    assert config.addon_version() == "2612.4.0"


def test_version_falls_back_to_unknown(monkeypatch) -> None:
    _reset_cache(monkeypatch)
    monkeypatch.delenv("HLE_ADDON_VERSION", raising=False)
    monkeypatch.setattr(hassio, "addon_info", lambda slug: {})

    assert config.addon_version() == "unknown"


def test_version_is_cached_for_the_process(monkeypatch) -> None:
    _reset_cache(monkeypatch)
    calls = []

    def addon_info(slug):
        calls.append(slug)
        return {"version": "2612.5.0"}

    monkeypatch.setattr(hassio, "addon_info", addon_info)

    assert config.addon_version() == "2612.5.0"
    assert config.addon_version() == "2612.5.0"
    assert calls == ["self"]


def test_state_reports_the_runtime_version(monkeypatch) -> None:
    _reset_cache(monkeypatch)
    monkeypatch.setattr(hassio, "addon_info", lambda slug: {"version": "2612.5.0"})
    monkeypatch.setattr(main.ha_proxy, "find_config", lambda: None)
    client = TestClient(main.app, client=INGRESS)

    assert client.get("/api/state").json()["version"] == "2612.5.0"
