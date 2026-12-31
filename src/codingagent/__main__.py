"""CLI entry point for the desktop shell."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from codingagent.app.settings import Settings


def _ensure_ca_bundle() -> None:
    """python.org macOS builds ship without a CA bundle, so httpx TLS
    verification to the model gateway fails unless one is provided."""
    if sys.platform != "darwin" or "SSL_CERT_FILE" in os.environ:
        return
    try:
        import certifi
    except ImportError:
        return
    os.environ["SSL_CERT_FILE"] = certifi.where()


def _sanitize_proxy_env() -> None:
    # httpx 解析 NO_PROXY 里的 IPv6 字面量（如 [::1]）会抛 InvalidURL
    # 导致启动崩溃；剔除含冒号的条目，保留主机名/IPv4 绕过规则。
    for name in ("NO_PROXY", "no_proxy"):
        value = os.environ.get(name)
        if not value:
            continue
        kept = [item.strip() for item in value.split(",") if item.strip() and ":" not in item]
        os.environ[name] = ",".join(kept)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="codingagent")
    parser.add_argument("--workspace", "-w", help="启动时打开的工作区")
    parser.add_argument("--config", help="配置文件路径（默认 ~/.codingagent/config.json）")
    parser.add_argument("--model", help="覆盖模型")
    parser.add_argument(
        "--check", action="store_true", help="只做环境检查，不打开窗口"
    )
    parser.add_argument(
        "--ui",
        choices=("auto", "desktop", "window", "web"),
        default="auto",
        help="界面形态：desktop 原生客户端 / window 轻量窗口 / web 浏览器（auto 自动选择）",
    )
    args = parser.parse_args(argv)
    _ensure_ca_bundle()
    _sanitize_proxy_env()

    config_path = Path(args.config).expanduser() if args.config else None
    settings = Settings.load(config_path)
    if args.workspace:
        settings.workspace = str(Path(args.workspace).expanduser().resolve())
        settings.workspace_selected = True
        settings.save()
    if args.model:
        settings.model = args.model

    if args.check:
        from codingagent.app.diagnostics import doctor
        from codingagent.app.workspace import open_workspace

        print(doctor(settings, open_workspace(settings.workspace)))
        return 0

    from codingagent.server.runner import run

    run(settings, mode="browser" if args.ui == "web" else "window")
    return 0


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()
    sys.exit(main())
