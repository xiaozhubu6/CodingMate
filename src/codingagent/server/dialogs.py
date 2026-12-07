"""Native folder picker. The browser cannot get absolute paths, so the
local backend opens the OS dialog and returns the chosen POSIX path."""

from __future__ import annotations

import subprocess
import sys


def _osascript_pick(prompt: str) -> str | None:
    try:
        proc = subprocess.run(
            [
                "osascript",
                "-e",
                f'POSIX path of (choose folder with prompt "{prompt}")',
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:  # user canceled
        return None
    return proc.stdout.strip().rstrip("/") or None


def _tkinter_pick() -> str | None:
    # Tk must own the main thread of its process, so run it in a subprocess.
    code = (
        "import tkinter as tk\n"
        "from tkinter import filedialog\n"
        "r=tk.Tk();r.withdraw();print(filedialog.askdirectory())"
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=300,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    path = proc.stdout.strip()
    return path or None


def pick_native_folder(prompt: str = "选择工作区文件夹") -> str | None:
    """Return the chosen directory, or None when the user cancels."""
    if sys.platform == "darwin":
        path = _osascript_pick(prompt)
        if path is not None:
            return path
    return _tkinter_pick()
