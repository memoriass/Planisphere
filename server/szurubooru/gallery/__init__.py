"""Compatibility package for the former Gallery command entry."""
import sys
from pathlib import Path

_root = str(Path(__file__).resolve().parents[3])
if _root not in sys.path:
    sys.path.insert(0, _root)

import config.runtime  # noqa: E402,F401
