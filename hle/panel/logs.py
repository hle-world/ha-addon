"""Agent log tailing, rotation and secret redaction."""

from __future__ import annotations

import os
import re
from pathlib import Path

# Agent tokens (`hlea_…`) and tunnel keys (`hle_…`) are a prefix followed by a
# long opaque value.  Redact everything after the prefix in log output.
_TOKEN_PATTERN = re.compile(r"(hlea_|hle_)[A-Za-z0-9]{8,}")
_REDACTED = "[redacted]"


def redact(text: str) -> str:
    """Replace agent tokens and tunnel keys in ``text``."""
    return _TOKEN_PATTERN.sub(lambda match: f"{match.group(1)}{_REDACTED}", text)


def tail(path: Path, lines: int) -> list[str]:
    """Return the last ``lines`` lines of ``path``, redacted."""
    if lines <= 0 or not path.exists():
        return []
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return []
    return [redact(line) for line in text.splitlines()[-lines:]]


def rotate(path: Path, max_bytes: int, keep: int) -> None:
    """Rotate ``path`` when it exceeds ``max_bytes``, keeping ``keep`` backups."""
    if keep <= 0:
        return
    try:
        size = path.stat().st_size
    except OSError:
        return
    if size < max_bytes:
        return
    for index in range(keep - 1, 0, -1):
        source = path.with_name(f"{path.name}.{index}")
        target = path.with_name(f"{path.name}.{index + 1}")
        if source.exists():
            os.replace(source, target)
    os.replace(path, path.with_name(f"{path.name}.1"))
