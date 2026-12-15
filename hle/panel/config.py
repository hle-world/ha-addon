"""Add-on options, the token saved by the panel, and runtime paths."""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import hassio

DATA_DIR = Path(os.environ.get("HLE_DATA_DIR", "/data"))
CONFIG_FILE = DATA_DIR / "hle_config.json"
OPTIONS_FILE = DATA_DIR / "options.json"
LOG_DIR = DATA_DIR / "logs"
AGENT_LOG = LOG_DIR / "agent.log"
RESTART_SENTINEL = DATA_DIR / "restart_needed"

# Container tmpfs, never /data: stats are rewritten constantly and must not
# wear the flash.
STATS_SOCKET = Path("/tmp/hle-agent-stats.sock")

_addon_version: str | None = None


def addon_version() -> str:
    """The installed add-on version, cached for the process lifetime.

    The Supervisor knows what is installed; the image's ``BUILD_VERSION`` build
    arg is only the fallback (an add-on update restarts the panel anyway).
    """
    global _addon_version
    if _addon_version is None:
        _addon_version = _detect_version()
    return _addon_version


def _detect_version() -> str:
    try:
        version = str(hassio.addon_info("self").get("version") or "").strip()
    except hassio.HassioError:
        version = ""
    return version or os.environ.get("HLE_ADDON_VERSION", "").strip() or "unknown"


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def option_token() -> str:
    """The token from the add-on option (env or /data/options.json)."""
    token = os.environ.get("HLE_AGENT_TOKEN", "").strip()
    if token:
        return token
    return str(_read_json(OPTIONS_FILE).get("agent_token") or "").strip()


def saved_token() -> str:
    """The token saved by the panel in /data/hle_config.json."""
    return str(_read_json(CONFIG_FILE).get("agent_token") or "").strip()


def effective_token() -> str:
    """The token to run the agent with; the option wins over the saved one."""
    return option_token() or saved_token()


def save_token(token: str) -> None:
    """Persist ``token`` to /data/hle_config.json with owner-only permissions."""
    data = _read_json(CONFIG_FILE)
    data["agent_token"] = token
    _write_config(data)


def clear_token() -> None:
    """Remove the token saved by the panel."""
    data = _read_json(CONFIG_FILE)
    data.pop("agent_token", None)
    _write_config(data)


def _write_config(data: dict) -> None:
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(CONFIG_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as handle:
            fd = -1
            handle.write(json.dumps(data, indent=2))
    finally:
        if fd >= 0:
            os.close(fd)


def configure_ha_proxy() -> bool:
    """Whether to set up Home Assistant's reverse-proxy settings on start."""
    raw = os.environ.get("HLE_CONFIGURE_HA_PROXY")
    if raw is None:
        raw = _read_json(OPTIONS_FILE).get("configure_home_assistant_proxy", True)
    if isinstance(raw, bool):
        return raw
    return str(raw).strip().lower() not in {"0", "false", "no", "off"}


def mask_token(token: str) -> str:
    """A non-reversible hint of ``token`` for display; never the token itself."""
    if not token:
        return ""
    if len(token) <= 9:
        return "[set]"
    return f"{token[:5]}…{token[-4:]}"


def mark_restart_needed() -> None:
    RESTART_SENTINEL.parent.mkdir(parents=True, exist_ok=True)
    RESTART_SENTINEL.write_text("1")


def clear_restart_needed() -> None:
    try:
        RESTART_SENTINEL.unlink()
    except FileNotFoundError:
        pass


def restart_pending() -> bool:
    return RESTART_SENTINEL.exists()
