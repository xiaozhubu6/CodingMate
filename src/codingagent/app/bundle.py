"""Resolve resource paths for both editable installs and frozen .app bundles."""

from __future__ import annotations

import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    """PyInstaller extracts to ``sys._MEIPASS``; otherwise use package layout."""
    meipass = getattr(sys, "_MEIPASS", None)
    if is_frozen() and meipass:
        return Path(meipass)
    # src/codingagent/app/bundle.py → …/codingagent
    return Path(__file__).resolve().parents[1]


def web_static_dir() -> Path:
    """Frontend assets served by the local FastAPI bridge."""
    root = bundle_root()
    candidates = [
        root / "server" / "web",
        root / "codingagent" / "server" / "web",
        root / "web",
    ]
    if not is_frozen():
        candidates.insert(0, Path(__file__).resolve().parents[1] / "server" / "web")
    for path in candidates:
        if (path / "index.html").is_file():
            return path
    return candidates[0]
