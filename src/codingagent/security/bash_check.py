"""Heuristic review of shell commands.

shortcut: this is a deny-list, not a sandbox. It catches the obvious
destructive shapes and nothing else. Keep it only until a real sandbox
(macOS sandbox-exec / container) is wired in.
"""

from __future__ import annotations

import re
import shlex

DANGEROUS = [
    (re.compile(r"\brm\s+(-[a-zA-Z]*[rf][a-zA-Z]*\s+)+(/|~|\$HOME)(\s|$)"), "删除根目录或家目录"),
    (re.compile(r"\bmkfs(\.\w+)?\b"), "格式化文件系统"),
    (re.compile(r"\bdd\b.*\bof=/dev/"), "直接写块设备"),
    (re.compile(r"\b(shutdown|reboot|halt|poweroff)\b"), "关机/重启"),
    (re.compile(r"\bsudo\b"), "提权执行"),
    (re.compile(r"\bchmod\s+-R\s+777\s+/"), "开放根目录权限"),
    (re.compile(r":\(\)\s*\{\s*:\|:&\s*\};:"), "fork 炸弹"),
    (re.compile(r"\b(curl|wget)\b[^|]*\|\s*(sudo\s+)?(ba|z|d)?sh\b"), "下载后直接执行"),
    (re.compile(r">\s*/dev/sd[a-z]"), "覆盖磁盘设备"),
]


def check_command(command: str) -> str | None:
    """Return a denial reason, or ``None`` when the command looks acceptable."""
    stripped = command.strip()
    if not stripped:
        return "空命令"
    for pattern, reason in DANGEROUS:
        if pattern.search(stripped):
            return f"命令被安全策略拒绝：{reason}"
    return None


def split_command(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()
