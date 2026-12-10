"""Make the ``panel`` package importable when pytest is run from ``hle/``."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
