"""Heuristic review of shell commands.

Six validation domains, mirroring the upstream matrix:
read-only gating, git read-only gating, destructive commands, mode validation,
sed in-place edits, and path/semantics checks.

shortcut: this is heuristics over a command string, not a sandbox. The sandbox
(security/sandbox.py) is the actual write boundary; this module only refuses
obvious disasters and warns about risky shapes.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field

DENY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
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

# Commands that change the filesystem or process table.
MUTATING_FIRST_WORDS = {
    "rm", "mv", "cp", "mkdir", "rmdir", "touch", "ln", "chmod", "chown",
    "tee", "truncate", "kill", "killall", "pkill", "shred", "mv", "tar",
    "pip", "pip3", "npm", "yarn", "pnpm", "brew", "apt", "apt-get", "yum",
    "dnf", "make", "cargo", "docker", "podman", "kubectl",
}

# git subcommands that mutate state.
GIT_MUTATIONS = {
    "commit", "push", "pull", "merge", "rebase", "reset", "revert", "checkout",
    "switch", "branch", "tag", "stash", "clean", "apply", "cherry-pick", "init",
    "clone", "restore", "rm", "mv", "add", "worktree",
}

DESTRUCTIVE_WARNING = re.compile(r"\brm\s+(-[a-zA-Z]*[rf][a-zA-Z]*\s+)+\S+")
FORCE_PUSH = re.compile(r"\bgit\s+push\b.*--force(?!-with-lease)")
SED_INPLACE = re.compile(r"\bsed\s+(-\S*\s)*-i(?!\.)")
SHRED = re.compile(r"\bshred\b")
KILL_9 = re.compile(r"\b(kill|pkill|killall)\b.*-9\b")
TRAVERSAL = re.compile(r"(\.\./|\.\.\\|~/|\$HOME/)")
CHMOD_MODE = re.compile(r"\bchmod\b(?:\s+-\S+)*\s+(\d{3,4})\b")


@dataclass
class BashReview:
    deny: str | None = None
    warnings: list[str] = field(default_factory=list)


def _first_words(command: str) -> list[list[str]]:
    """Split on shell operators so pipelines/loops are reviewed segment by segment."""
    segments = re.split(r"\|\|?|&&|;|\n", command)
    words: list[list[str]] = []
    for segment in segments:
        segment = segment.strip()
        if not segment:
            continue
        try:
            words.append(shlex.split(segment))
        except ValueError:
            words.append(segment.split())
    return words


def _is_mutation(words: list[str]) -> bool:
    if not words:
        return False
    head = words[0]
    if head in MUTATING_FIRST_WORDS:
        return True
    if head == "git" and len(words) > 1 and words[1] in GIT_MUTATIONS:
        return True
    # Redirects truncate the target file.
    return any(token in (">", ">|") for token in words)


def review_command(command: str, *, read_only: bool = False) -> BashReview:
    """Return a denial reason (hard block) and non-blocking warnings."""
    review = BashReview()
    stripped = command.strip()
    if not stripped:
        return BashReview(deny="空命令")

    for pattern, reason in DENY_PATTERNS:
        if pattern.search(stripped):
            return BashReview(deny=f"命令被安全策略拒绝：{reason}")

    try:
        shlex.split(stripped)
    except ValueError:
        review.warnings.append("引号可能未闭合，shell 解析存在歧义")

    segments = _first_words(stripped)
    if read_only:
        for words in segments:
            if _is_mutation(words):
                review.deny = (
                    "只读模式不允许修改文件或进程状态：" + " ".join(words[:2])
                )
                return review
            if words and words[0] == "git" and len(words) > 1 and words[1] in GIT_MUTATIONS:
                review.deny = f"只读模式不允许 git {words[1]}"
                return review

    if DESTRUCTIVE_WARNING.search(stripped):
        review.warnings.append("递归强制删除（rm -rf），请确认路径无误")
    if SHRED.search(stripped):
        review.warnings.append("shred 会不可恢复地销毁文件内容")
    if SED_INPLACE.search(stripped):
        review.warnings.append("sed -i 原地修改文件，无备份时不可撤销")
    if FORCE_PUSH.search(stripped):
        review.warnings.append("强制推送会覆盖远端历史，优先用 --force-with-lease")
    if KILL_9.search(stripped):
        review.warnings.append("kill -9 不给进程清理机会，优先普通终止")
    if TRAVERSAL.search(stripped):
        review.warnings.append("引用了上级目录或家目录（..、~、$HOME），注意越界")

    for match in CHMOD_MODE.finditer(stripped):
        mode = match.group(1)
        if any(digit > "7" for digit in mode):
            review.warnings.append(f"chmod 模式 {mode} 不是合法的八进制权限")

    return review


def check_command(command: str) -> str | None:
    """Return a denial reason, or ``None`` when the command may run."""
    return review_command(command).deny


def split_command(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()
