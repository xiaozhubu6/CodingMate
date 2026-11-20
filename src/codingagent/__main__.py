"""CLI entry point for the desktop shell."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from codingagent.app.settings import Settings


def _ensure_ca_bundle() -> None:
    """python.org macOS builds ship without a CA bundle; Flet's first-run
    client download uses urllib and fails TLS verification without one."""
    if sys.platform != "darwin" or "SSL_CERT_FILE" in os.environ:
        return
    try:
        import certifi
    except ImportError:
        return
    os.environ["SSL_CERT_FILE"] = certifi.where()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="codingagent")
    parser.add_argument("--workspace", "-w", help="启动时打开的工作区")
    parser.add_argument("--config", help="配置文件路径（默认 ~/.codingagent/config.json）")
    parser.add_argument("--model", help="覆盖模型")
    parser.add_argument(
        "--check", action="store_true", help="只做环境检查，不打开窗口"
    )
    args = parser.parse_args(argv)
    _ensure_ca_bundle()

    config_path = Path(args.config).expanduser() if args.config else None
    settings = Settings.load(config_path)
    if args.workspace:
        settings.workspace = str(Path(args.workspace).expanduser())
    if args.model:
        settings.model = args.model

    if args.check:
        from codingagent.app.diagnostics import doctor
        from codingagent.app.workspace import open_workspace

        print(doctor(settings, open_workspace(settings.workspace)))
        return 0

    from codingagent.ui.app import run

    run(settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
