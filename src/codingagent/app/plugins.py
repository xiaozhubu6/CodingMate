"""Plugins: local directories with a plugin.json manifest.

A plugin currently contributes skills (and, through hooks.json, hooks). It does
not ship arbitrary code: enabling a plugin only makes its skill directory
discoverable.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

PLUGINS_DIR = Path.home() / ".codingagent" / "plugins"
MANIFEST = "plugin.json"


@dataclass(frozen=True)
class Plugin:
    name: str
    description: str
    path: Path
    skills_dir: Path | None
    commands: dict[str, dict] = field(default_factory=dict)
    hooks: dict[str, list] = field(default_factory=dict)
    tools: list[dict] = field(default_factory=list)


def load_manifest(path: Path) -> Plugin | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or not data.get("name"):
        return None
    root = path.parent
    skills = data.get("skills_dir")
    skills_dir = root / str(skills) if skills else None

    commands = data.get("commands")
    hooks = data.get("hooks")
    tools = data.get("tools")
    return Plugin(
        name=str(data["name"]),
        description=str(data.get("description", "")),
        path=root,
        skills_dir=skills_dir if skills_dir and skills_dir.is_dir() else None,
        commands=(
            {str(k): v for k, v in commands.items() if isinstance(v, dict)}
            if isinstance(commands, dict)
            else {}
        ),
        hooks=(
            {str(k): v for k, v in hooks.items() if isinstance(v, list)}
            if isinstance(hooks, dict)
            else {}
        ),
        tools=(
            [t for t in tools if isinstance(t, dict) and t.get("name") and t.get("command")]
            if isinstance(tools, list)
            else []
        ),
    )


def discover(root: Path | None = None) -> list[Plugin]:
    root = root or PLUGINS_DIR
    if not root.is_dir():
        return []
    plugins = []
    for directory in sorted(root.iterdir()):
        manifest = directory / MANIFEST
        if manifest.is_file():
            plugin = load_manifest(manifest)
            if plugin is not None:
                plugins.append(plugin)
    return plugins


def enabled_skill_dirs(plugins: list[Plugin], enabled: list[str]) -> tuple[Path, ...]:
    return tuple(
        plugin.skills_dir
        for plugin in plugins
        if plugin.name in enabled and plugin.skills_dir is not None
    )


def list_lines(plugins: list[Plugin], enabled: list[str]) -> list[str]:
    if not plugins:
        return [f"没有插件。把插件放到 {PLUGINS_DIR}/<name>/plugin.json"]
    lines = []
    for plugin in plugins:
        state = "已启用" if plugin.name in enabled else "未启用"
        counts = (
            f"命令 {len(plugin.commands)} · hooks {sum(len(v) for v in plugin.hooks.values())}"
            f" · 工具 {len(plugin.tools)}"
        )
        lines.append(
            f"[{state}] {plugin.name} — {plugin.description or '（无描述）'}"
            f"（{counts}）({plugin.path})"
        )
    return lines
