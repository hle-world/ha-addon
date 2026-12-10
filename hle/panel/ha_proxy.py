"""Home Assistant reverse-proxy setup for configuration.yaml (stdlib only).

Home Assistant refuses requests that arrive through a reverse proxy unless the
proxy address is trusted (``use_x_forwarded_for`` + ``trusted_proxies``).  The
HLE agent forwards ``X-Forwarded-For``, so the add-on records exactly its own
address in ``configuration.yaml``.  Trusting only that address keeps other
add-ons on the hassio network from spoofing proxy headers.
"""

from __future__ import annotations

import ipaddress
import os
import re
import socket
from pathlib import Path

HA_HOST = "homeassistant.local.hass.io"
HA_PORT = 8123

# HA mounts its config folder at /homeassistant for the `homeassistant_config`
# map; alternate layouts use /config.
HA_CONFIG_PATHS = (
    Path("/homeassistant/configuration.yaml"),
    Path("/config/configuration.yaml"),
)

# Older versions trusted the whole hassio /23, which let any other add-on on
# that network spoof X-Forwarded-For.  Entries this add-on writes carry a
# marker so they can be refreshed when the container's IP changes.
_LEGACY_TRUSTED_PROXY = "172.30.32.0/23"
_HLE_PROXY_MARKER = "# Added by HLE addon"
# Older versions that created the whole `http:` block wrote this comment above
# it and left the single trusted_proxies entry unmarked.
_LEGACY_BLOCK_HEADER = "# Added by HLE addon —"
_BACKUP_SUFFIX = ".hle-backup"
_TMP_SUFFIX = ".tmp"


class ConfigError(Exception):
    """configuration.yaml cannot be edited automatically."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


def find_config() -> Path | None:
    """Return the first existing HA configuration.yaml, or None."""
    for path in HA_CONFIG_PATHS:
        if path.exists():
            return path
    return None


def detect_trusted_proxy() -> str | None:
    """Return this add-on's own address as a single-host network.

    For IPv4 that is e.g. ``172.30.32.5/32``.  Returns None when the address
    cannot be determined.
    """
    try:
        with socket.create_connection((HA_HOST, HA_PORT), timeout=2) as sock:
            addon_ip = ipaddress.ip_address(sock.getsockname()[0])
        return f"{addon_ip}/{addon_ip.max_prefixlen}"
    except Exception:
        return None


def trusted_proxy_bounds(lines: list[str]) -> tuple[int, int] | None:
    """Return the line range holding the trusted_proxies list entries."""
    for i, line in enumerate(lines):
        if re.match(r"[ \t]*trusted_proxies\s*:", line):
            end = len(lines)
            for j in range(i + 1, len(lines)):
                stripped = lines[j].strip()
                if not stripped or stripped.startswith("#"):
                    continue
                if stripped.startswith("-"):
                    continue
                end = j
                break
            return i + 1, end
    return None


def rewrite_trusted_proxies(text: str, current: str) -> str:
    """Replace add-on-managed trusted_proxies entries with ``current``.

    An entry counts as add-on-written only if it carries the
    "Added by HLE addon" marker, or is the first, unmarked entry of the block
    older versions created whole (recognised by its "Added by HLE addon —"
    header comment).  Any other entry, including a hand-written
    ``172.30.32.0/23`` that other proxy add-ons rely on, is never touched.
    """
    lines = text.splitlines(keepends=True)
    bounds = trusted_proxy_bounds(lines)
    if bounds is None:
        return text
    start, end = bounds
    kept: list[str] = []
    replaced = False
    found_managed = False
    first_entry = True
    legacy_block = _LEGACY_BLOCK_HEADER in text
    for line in lines[start:end]:
        match = re.match(r"([ \t]*)-\s+(\S+)(.*)$", line)
        managed = match is not None and (
            _HLE_PROXY_MARKER in match.group(3)
            or (first_entry and legacy_block and match.group(2).endswith("/23"))
        )
        if match is not None:
            first_entry = False
        if not managed:
            kept.append(line)
            continue
        found_managed = True
        if match.group(2) == current:
            kept.append(line)
            replaced = True
        elif not replaced:
            kept.append(f"{match.group(1)}- {current}  {_HLE_PROXY_MARKER}\n")
            replaced = True
    if not found_managed:
        return text
    return "".join(lines[:start] + kept + lines[end:])


def snippet(current: str | None) -> str:
    """The exact ``http:`` block to paste when the add-on cannot edit the file."""
    address = current or "<the HLE add-on's IP>/32"
    return (
        "http:\n"
        "  use_x_forwarded_for: true\n"
        "  trusted_proxies:\n"
        f"    - {address}  {_HLE_PROXY_MARKER}\n"
    )


def _http_include(text: str) -> str | None:
    """Return the ``http:`` value when it is a YAML include tag."""
    for line in text.splitlines():
        match = re.match(r"^http\s*:\s*(!include\S*|!include_dir\S*)\s*(.*)$", line)
        if match:
            value = match.group(1)
            extra = match.group(2).strip()
            return f"{value} {extra}".strip()
    return None


_HTTP_KEY_RE = re.compile(r"^http\s*:\s*(#.*)?$")
_XFF_RE = re.compile(r"^([ \t]+)use_x_forwarded_for\s*:\s*(\S*)")
_TP_RE = re.compile(r"^([ \t]+)trusted_proxies\s*:\s*(.*?)\s*(#.*)?$")


def _http_block(lines: list[str]) -> tuple[int, int] | None:
    """Return (index of the top-level ``http:`` line, end of its block)."""
    for i, line in enumerate(lines):
        if _HTTP_KEY_RE.match(line.rstrip("\n")):
            end = len(lines)
            for j in range(i + 1, len(lines)):
                raw = lines[j]
                if (
                    raw.strip()
                    and not raw[0].isspace()
                    and not raw.lstrip().startswith("#")
                ):
                    end = j
                    break
            return i, end
    return None


def _child_indent(lines: list[str], start: int, end: int) -> str:
    """Indentation of the http block's keys (two spaces when it is empty)."""
    for line in lines[start + 1 : end]:
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return line[: len(line) - len(line.lstrip())]
    return "  "


def _inline_items(value: str) -> list[str] | None:
    """Items of a scalar or simple flow-list ``trusted_proxies`` value."""
    if not value:
        return []
    if value.startswith("["):
        if not value.endswith("]") or value.count("[") != 1 or value.count("]") != 1:
            return None
        inner = value[1:-1]
        items = [item.strip().strip("'\"") for item in inner.split(",")]
        return [item for item in items if item]
    if value.startswith(("{", "&", "*", "!", "|", ">")):
        return None
    return [value.strip("'\"")]


def render(text: str, current: str) -> str:
    """Return ``text`` with the reverse-proxy settings in place.

    Pure: no I/O. The result equals ``text`` when nothing needs to change, so
    ``status`` and ``apply`` cannot disagree. Lines outside the ones this
    function adds or rewrites are kept byte for byte. Raises ConfigError when
    the file cannot be edited safely (``http:`` comes from an include, or
    ``trusted_proxies`` has a shape this editor does not rewrite).
    """
    if _http_include(text) is not None:
        raise ConfigError(
            "http_include", "http: is defined via an include; add the snippet manually."
        )

    if not text.endswith("\n") and text:
        text_nl = text + "\n"
    else:
        text_nl = text
    lines = text_nl.splitlines(keepends=True)
    block = _http_block(lines)
    if block is None:
        return text_nl + (
            "\n# Added by HLE addon — required for tunnel reverse-proxy support\n"
            "http:\n"
            "  use_x_forwarded_for: true\n"
            "  trusted_proxies:\n"
            f"    - {current}  {_HLE_PROXY_MARKER}\n"
        )

    start, end = block
    indent = _child_indent(lines, start, end)

    # 1. use_x_forwarded_for must be true.
    xff_idx = next((i for i in range(start + 1, end) if _XFF_RE.match(lines[i])), None)
    if xff_idx is None:
        lines.insert(
            start + 1, f"{indent}use_x_forwarded_for: true  {_HLE_PROXY_MARKER}\n"
        )
        end += 1
    else:
        value = _XFF_RE.match(lines[xff_idx]).group(2).lower()  # type: ignore[union-attr]
        if value not in ("true", "yes", "on"):
            lines[xff_idx] = f"{indent}use_x_forwarded_for: true  {_HLE_PROXY_MARKER}\n"

    # 2. trusted_proxies must list this add-on.
    tp_idx = next((i for i in range(start + 1, end) if _TP_RE.match(lines[i])), None)
    if tp_idx is None:
        insert_at = end
        while insert_at > start + 1 and not lines[insert_at - 1].strip():
            insert_at -= 1
        lines[insert_at:insert_at] = [
            f"{indent}trusted_proxies:\n",
            f"{indent}  - {current}  {_HLE_PROXY_MARKER}\n",
        ]
        return "".join(lines)

    match = _TP_RE.match(lines[tp_idx])
    assert match is not None
    value = match.group(2)
    if value:
        # A scalar or flow list: rewrite as a block list, entries kept in order.
        items = _inline_items(value)
        if items is None:
            raise ConfigError(
                "trusted_proxies_shape",
                "trusted_proxies has a form the add-on does not rewrite; add the entry manually.",
            )
        tp_indent = match.group(1)
        entries = [f"{tp_indent}  - {item}\n" for item in items if item != current]
        entries.append(f"{tp_indent}  - {current}  {_HLE_PROXY_MARKER}\n")
        lines[tp_idx : tp_idx + 1] = [f"{tp_indent}trusted_proxies:\n", *entries]
        return "".join(lines)

    updated = rewrite_trusted_proxies("".join(lines), current)
    if not re.search(rf"^[ \t]*-\s+{re.escape(current)}(\s|$)", updated, re.MULTILINE):
        updated = _insert_trusted_proxy(updated, current)
    return updated


def status(config_path: Path, current: str | None) -> dict:
    """Report whether the reverse-proxy settings are present (no writes)."""
    if not config_path.exists():
        return {"status": "no_file", "subnet": current, "snippet": snippet(current)}
    text = config_path.read_text(errors="replace")
    if current is None:
        return {"status": "no_ip", "subnet": None, "snippet": snippet(None)}
    try:
        rendered = render(text, current)
    except ConfigError as exc:
        return {"status": exc.code, "subnet": current, "snippet": snippet(current)}
    if rendered == text or rendered == text + "\n":
        return {"status": "configured", "subnet": current}
    return {"status": "needs_setup", "subnet": current}


def refresh(config_path: Path, current: str | None) -> bool:
    """Refresh the managed trusted_proxies entry; True when the file changed."""
    if current is None or not config_path.exists():
        return False
    text = config_path.read_text(errors="replace")
    if "use_x_forwarded_for" not in text:
        return False
    updated = rewrite_trusted_proxies(text, current)
    if re.search(
        rf"^[ \t]*-\s+{re.escape(_LEGACY_TRUSTED_PROXY)}\s*$", updated, re.MULTILINE
    ):
        print(
            f"[hle] WARNING: configuration.yaml trusts {_LEGACY_TRUSTED_PROXY} "
            "as a reverse proxy; consider narrowing it, since every add-on on "
            "that network can then spoof X-Forwarded-For.",
            flush=True,
        )
    if updated == text:
        return False
    _write_atomic(config_path, updated)
    return True


def _insert_trusted_proxy(text: str, current: str) -> str:
    """Add ``current`` to an existing, already-trusted trusted_proxies list."""
    lines = text.splitlines(keepends=True)
    tp_idx = None
    for i, line in enumerate(lines):
        if re.match(r"[ \t]*trusted_proxies\s*:", line):
            tp_idx = i
            break
    if tp_idx is None:
        raise ConfigError(
            "no_trusted_proxies",
            "Could not locate trusted_proxies in configuration.yaml.",
        )
    entry_indent = "    "
    for i in range(tp_idx + 1, min(tp_idx + 10, len(lines))):
        indent = re.match(r"([ \t]*)-\s+", lines[i])
        if indent:
            entry_indent = indent.group(1)
            break
    last_entry_idx = tp_idx
    for i in range(tp_idx + 1, len(lines)):
        stripped = lines[i].strip()
        if re.match(r"-\s+", stripped):
            last_entry_idx = i
        elif stripped and not stripped.startswith("#"):
            break
    new_line = f"{entry_indent}- {current}  {_HLE_PROXY_MARKER}\n"
    lines.insert(last_entry_idx + 1, new_line)
    return "".join(lines)


def apply(config_path: Path, current: str | None) -> dict:
    """Add or refresh the reverse-proxy settings.

    Returns ``{"status": ..., "subnet": ..., "changed": bool}``.  Raises
    ConfigError when the file cannot be edited automatically.
    """
    if not config_path.exists():
        raise ConfigError("no_file", "configuration.yaml not found")
    if current is None:
        raise ConfigError("no_ip", "Could not determine the add-on's IP address.")
    text = config_path.read_text(errors="replace")
    updated = render(text, current)
    if updated == text or updated == text + "\n":
        return {"status": "already_configured", "subnet": current, "changed": False}
    _write_atomic(config_path, updated)
    return {"status": "applied", "subnet": current, "changed": True}


def _write_atomic(config_path: Path, text: str) -> None:
    """Write ``text`` atomically, backing the original up once."""
    backup = config_path.with_name(config_path.name + _BACKUP_SUFFIX)
    if not backup.exists():
        try:
            backup.write_bytes(config_path.read_bytes())
        except OSError:
            pass
    tmp = config_path.with_name(config_path.name + _TMP_SUFFIX)
    tmp.write_text(text)
    os.replace(tmp, config_path)


def configure_on_startup(
    config_path: Path | None, current: str | None, enabled: bool
) -> dict:
    """Apply the reverse-proxy settings on start when the option is on."""
    if not enabled:
        return {"status": "disabled", "subnet": current, "changed": False}
    if config_path is None:
        return {"status": "no_file", "subnet": current, "changed": False}
    return apply(config_path, current)
