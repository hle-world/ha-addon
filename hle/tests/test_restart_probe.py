"""The restart banner clears itself once Home Assistant runs the new settings."""

from __future__ import annotations

import urllib.error

import pytest

from panel import config, main


class _Response:
    def __init__(self, status: int) -> None:
        self.status = status

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *exc) -> bool:
        return False


@pytest.fixture(autouse=True)
def _pending(tmp_path, monkeypatch):
    config_file = tmp_path / "configuration.yaml"
    config_file.write_text("http:\n  use_x_forwarded_for: true\n")
    monkeypatch.setattr(config, "RESTART_SENTINEL", tmp_path / "restart_needed")
    monkeypatch.setattr(main.ha_proxy, "find_config", lambda: config_file)
    monkeypatch.setattr(
        main.ha_proxy, "status", lambda path, current: {"status": "configured"}
    )
    monkeypatch.setattr(
        main.ha_proxy, "detect_trusted_proxy", lambda: "172.30.32.42/32"
    )
    monkeypatch.setattr(main, "_probe_at", None)
    monkeypatch.setattr(main, "_probe_result", None)
    config.mark_restart_needed()
    return tmp_path


def _urlopen(monkeypatch, *, status=None, error=None) -> None:
    def fake(request, timeout=None):
        if error is not None:
            raise error
        return _Response(status)

    monkeypatch.setattr(main.urllib.request, "urlopen", fake)


def test_200_clears_the_sentinel(_pending, monkeypatch) -> None:
    _urlopen(monkeypatch, status=200)

    state = main._proxy_state()

    assert state["restart_pending"] is False
    assert not config.restart_pending()


def test_400_keeps_the_sentinel(_pending, monkeypatch) -> None:
    _urlopen(
        monkeypatch,
        error=urllib.error.HTTPError(
            "http://homeassistant/manifest.json", 400, "Bad Request", None, None
        ),
    )

    state = main._proxy_state()

    assert state["restart_pending"] is True
    assert config.restart_pending()


def test_an_error_keeps_the_sentinel(_pending, monkeypatch) -> None:
    _urlopen(monkeypatch, error=urllib.error.URLError("unreachable"))

    state = main._proxy_state()

    assert state["restart_pending"] is True
    assert config.restart_pending()


def test_probe_sends_an_untrusted_forwarded_address(_pending, monkeypatch) -> None:
    seen = {}

    def fake(request, timeout=None):
        seen["forwarded"] = request.get_header("X-forwarded-for")
        seen["timeout"] = timeout
        return _Response(200)

    monkeypatch.setattr(main.urllib.request, "urlopen", fake)

    assert main._probe_trusted_proxy() is True
    assert seen == {
        "forwarded": main.PROBE_FORWARDED_FOR,
        "timeout": main.PROBE_TIMEOUT,
    }


def test_probe_runs_at_most_once_per_30_seconds(_pending, monkeypatch) -> None:
    calls = []

    def probe():
        calls.append(1)
        return False

    monkeypatch.setattr(main, "_probe_trusted_proxy", probe)

    main._proxy_state()
    main._proxy_state()

    assert calls == [1]
