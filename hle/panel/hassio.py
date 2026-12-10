"""Minimal Home Assistant Supervisor API client (stdlib only)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

SUPERVISOR_API = "http://supervisor"


class HassioError(Exception):
    """The Supervisor API is unreachable or returned an error."""


def _token() -> str:
    return os.environ.get("SUPERVISOR_TOKEN", "")


def _request(method: str, path: str, payload: Any = None, timeout: float = 15) -> Any:
    token = _token()
    if not token:
        raise HassioError("SUPERVISOR_TOKEN is not available")
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(
        f"{SUPERVISOR_API}{path}", data=data, method=method
    )
    request.add_header("Authorization", f"Bearer {token}")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
    except urllib.error.URLError as exc:
        raise HassioError(str(exc)) from exc
    if not body:
        return None
    try:
        return json.loads(body)
    except ValueError:
        return None


def restart_core() -> None:
    """Restart Home Assistant Core via the Supervisor."""
    _request("POST", "/core/restart")


def create_notification(
    title: str, message: str, notification_id: str = "hle_addon"
) -> None:
    """Create a Home Assistant persistent notification."""
    _request(
        "POST",
        "/core/api/services/persistent_notification/create",
        {"title": title, "message": message, "notification_id": notification_id},
    )


def list_addons() -> list[dict]:
    """Return the add-ons known to the Supervisor.

    ``hassio_role: homeassistant`` may read ``/supervisor/info`` but not the
    bare ``/addons`` list, so the add-ons come from that endpoint instead.
    """
    data = _request("GET", "/supervisor/info")
    if isinstance(data, dict):
        addons = data.get("data", {}).get("addons", [])
        if isinstance(addons, list):
            return [addon for addon in addons if isinstance(addon, dict)]
    return []


def self_slug() -> str:
    """This add-on's own slug, or "" when the Supervisor cannot say."""
    try:
        return str(addon_info("self").get("slug") or "")
    except HassioError:
        return ""


def addon_info(slug: str) -> dict:
    """Return the Supervisor's info for one add-on, or an empty dict."""
    data = _request("GET", f"/addons/{slug}/info")
    if isinstance(data, dict):
        info = data.get("data")
        if isinstance(info, dict):
            return info
    return {}
