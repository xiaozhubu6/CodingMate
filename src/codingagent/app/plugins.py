"""Plugins: local directories with a plugin.json manifest.

A plugin currently contributes skills (and, through hooks.json, hooks). It does
not ship arbitrary code: enabling a plugin only makes its skill directory
discoverable.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from codingagent.app.paths import plugins_dir

PLUGINS_DIR = plugins_dir()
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


def install(source: str, root: Path | None = None) -> Plugin:
    """Install a plugin from a local directory or a git URL."""
    root = root or PLUGINS_DIR
    root.mkdir(parents=True, exist_ok=True)
    if "://" in source or source.startswith("git@"):
        return _install_git(source, root)
    return _install_local(Path(source).expanduser().resolve(), root)


def _safe_name(name: str) -> bool:
    return bool(name) and all(ch.isalnum() or ch in "._-" for ch in name) and ".." not in name


def _install_local(source: Path, root: Path) -> Plugin:
    manifest = source / MANIFEST
    if not manifest.is_file():
        raise ValueError(f"{source} 里没有 {MANIFEST}")
    plugin = load_manifest(manifest)
    if plugin is None or not _safe_name(plugin.name):
        raise ValueError(f"{manifest} 无法解析或插件名不合法")
    target = root / plugin.name
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    return plugin


def _install_git(url: str, root: Path) -> Plugin:
    name = url.rstrip("/").split("/")[-1].removesuffix(".git")
    if not _safe_name(name):
        raise ValueError(f"无法从地址推断合法插件名：{url}")
    target = root / name
    if target.exists():
        shutil.rmtree(target)
    try:
        subprocess.run(
            ["git", "clone", "--depth", "1", url, str(target)],
            check=True,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        shutil.rmtree(target, ignore_errors=True)
        raise ValueError(f"git clone 失败：{exc}") from exc
    plugin = load_manifest(target / MANIFEST)
    if plugin is None:
        shutil.rmtree(target, ignore_errors=True)
        raise ValueError(f"克隆下来的仓库缺少有效的 {MANIFEST}")
    return plugin


def uninstall(name: str, root: Path | None = None) -> bool:
    if not _safe_name(name):
        raise ValueError(f"插件名不合法：{name}")
    root = root or PLUGINS_DIR
    target = root / name
    if not target.is_dir():
        return False
    shutil.rmtree(target)
    return True
