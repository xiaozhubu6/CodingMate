"""Frozen .app entry: open CodingMate in a native window."""

from __future__ import annotations

import multiprocessing
import sys


def main() -> int:
    multiprocessing.freeze_support()
    # Double-click / Dock launch: always native window (not browser).
    argv = list(sys.argv[1:])
    if "--ui" not in argv:
        argv = ["--ui", "desktop", *argv]
    from codingagent.__main__ import main as cli_main

    return cli_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
