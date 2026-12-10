"""The Supervisor client reads the add-on list from a role-permitted endpoint."""

from __future__ import annotations

from panel import hassio

ADDONS = [
    {"name": "HLE", "slug": "local_hle", "state": "started"},
    {"name": "Jellyfin", "slug": "a0d7b954_jellyfin", "state": "started"},
]


def test_list_addons_reads_supervisor_info(monkeypatch) -> None:
    calls = []

    def fake_request(method, path, payload=None, timeout=15):
        calls.append((method, path))
        return {"data": {"addons": ADDONS}}

    monkeypatch.setattr(hassio, "_request", fake_request)

    assert hassio.list_addons() == ADDONS
    # `hassio_role: homeassistant` may not read the bare `/addons` list.
    assert calls == [("GET", "/supervisor/info")]


def test_list_addons_ignores_bad_shapes(monkeypatch) -> None:
    def fake_request(method, path, payload=None, timeout=15):
        return {"data": {"addons": ["not-a-dict", {"name": "ok"}]}}

    monkeypatch.setattr(hassio, "_request", fake_request)

    assert hassio.list_addons() == [{"name": "ok"}]
