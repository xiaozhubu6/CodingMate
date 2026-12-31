"""集中管理全局配置目录（默认 ~/.codingagent）。

测试可通过 CODINGAGENT_HOME 环境变量重定向到临时目录，避免用例读到
开发者本机真实的 mcp.json / skills / 连接凭据，也避免测试写脏用户目录。
所有默认路径都应从这里取，不要在各模块再写 Path.home() 字面量。
"""

from __future__ import annotations

import os
from pathlib import Path


def config_dir() -> Path:
    override = os.environ.get("CODINGAGENT_HOME", "").strip()
    return Path(override) if override else Path.home() / ".codingagent"


def config_path() -> Path:
    return config_dir() / "config.json"


def projects_dir() -> Path:
    return config_dir() / "projects"


def mcp_config_path() -> Path:
    return config_dir() / "mcp.json"


def skills_root() -> Path:
    return config_dir() / "skills"


def plugins_dir() -> Path:
    return config_dir() / "plugins"


def connections_path() -> Path:
    return config_dir() / "connections.json"


def approvals_path() -> Path:
    return config_dir() / "approvals.json"


def telemetry_path() -> Path:
    return config_dir() / "telemetry" / "events.jsonl"


def attachments_dir() -> Path:
    return config_dir() / "attachments"


def webview_storage_dir() -> Path:
    return config_dir() / "webview-data"
