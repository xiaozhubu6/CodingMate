"""SSH 会话：paramiko 封装，命令式执行（与本地终端一致，不支持交互式程序）。"""

from __future__ import annotations

import os
import re
import shlex

from codingagent.app import ops
from codingagent.app.ops.store import ConnectionProfile
from codingagent.security.bash_check import check_command, review_command

CONNECT_TIMEOUT = 10
EXEC_TIMEOUT = 60

# 远程主机上只有这份名单里的命令算「看一眼」，其他都要批准。
# 有意不含 find/sed/awk（能写文件）、curl/wget（能改远端状态）、crontab/sysctl/mount（默认写）。
READ_HEADS = frozenset(
    {
        "ls", "cat", "head", "tail", "less", "more", "stat", "file", "wc",
        "df", "du", "free", "vmstat", "iostat", "mpstat", "pidstat", "sar",
        "uptime", "uname", "hostname", "id", "who", "w", "users",
        "date", "env", "printenv", "which", "whereis", "ldd", "lsof", "findmnt",
        "ip", "ss", "netstat", "ping", "ping6", "traceroute", "dig", "nslookup",
        "host", "ps", "pgrep", "pidof", "top", "htop", "nproc", "sensors",
        "lsblk", "lsusb", "lspci", "md5sum", "sha1sum",
        "sha256sum", "zcat", "bzcat", "tree", "realpath", "readlink",
        "basename", "dirname", "grep", "egrep", "fgrep", "rg", "jq", "pwd",
        "echo", "printf", "test", "journalctl", "cd",
    }
)

# 命令头本身不决定读写，看第二段。
READ_SUBCOMMANDS = {
    "systemctl": {
        "status", "is-active", "is-enabled", "is-failed", "show", "cat",
        "list-units", "list-timers", "list-services", "list-sockets",
    },
    "service": {"status"},
    "docker": {
        "ps", "images", "inspect", "logs", "version", "info", "stats", "top",
        "port", "diff",
    },
    "kubectl": {"get", "describe", "logs", "top", "version", "explain"},
    "git": {
        "status", "log", "diff", "show", "blame", "ls-files",
    },
    "timedatectl": {"status", "show", "list-timezones"},
    "hostnamectl": {"status", "show"},
}

# 第二段仍可能写：需再核对第三段或标志（如 docker network rm、git branch -D）。
NESTED_READ = {
    "docker": {
        "network": frozenset({"ls", "inspect"}),
        "volume": frozenset({"ls", "inspect"}),
    },
    "git": {
        "branch": frozenset(),
        "remote": frozenset(),
        "tag": frozenset(),
    },
}

GIT_WRITE_SUBS = frozenset(
    {
        "add", "remove", "rm", "set-url", "rename", "prune", "update",
        "set-head", "set-branches",
    }
)
GIT_WRITE_FLAGS = frozenset(
    {"-d", "-D", "-m", "-M", "-c", "-C", "-f", "--delete", "--force"}
)

# 名单内仍需排除的破坏性参数。
BLOCKED_FLAGS = {
    "journalctl": ("--vacuum",),
    "date": ("-s", "--set"),
}

# 命令替换 / 进程替换会嵌套任意 shell，只看命令头不够。
SUBSTITUTION = re.compile(r"`|\$\(|\$\{|<\(|>\(")
IP_OBJECTS = frozenset(
    {"a", "addr", "address", "l", "link", "r", "route", "rule", "n", "neigh"}
)
IP_READ_VERBS = frozenset({"show", "list", "get", "help", "brief"})


def _segments(command: str) -> list[list[str]]:
    words: list[list[str]] = []
    for segment in re.split(r"\|\|?|&&|;|\n", command):
        segment = segment.strip()
        if not segment:
            continue
        try:
            words.append(shlex.split(segment))
        except ValueError:
            words.append(segment.split())
    return words


def _is_option(token: str) -> bool:
    return token.startswith("-")


def _git_mutates(rest: list[str]) -> bool:
    for token in rest:
        if token in GIT_WRITE_SUBS or token in GIT_WRITE_FLAGS:
            return True
        if any(token.startswith(f"{flag}=") for flag in GIT_WRITE_FLAGS):
            return True
    return False


def _git_branch_or_tag_read(rest: list[str]) -> bool:
    """``git branch`` / ``git tag``：只允许列出；带分支名/标签名即创建，算写。"""
    if _git_mutates(rest):
        return False
    listing = any(
        token in {"-l", "--list"} or token.startswith("--list=") for token in rest
    )
    positionals = [token for token in rest if not _is_option(token)]
    if listing:
        return True
    return not positionals


def _docker_or_git_read(head: str, rest: list[str]) -> bool:
    nested = NESTED_READ[head]
    plain = READ_SUBCOMMANDS[head]
    if not rest:
        return head == "git"  # 裸 `git` 只是用法说明
    sub = rest[0]
    if _is_option(sub):
        return False
    if sub in nested:
        allowed = nested[sub]
        if allowed:
            return len(rest) >= 2 and rest[1] in allowed
        if sub in {"branch", "tag"}:
            return _git_branch_or_tag_read(rest[1:])
        return not _git_mutates(rest[1:])
    return sub in plain


def _ip_is_read(rest: list[str]) -> bool:
    if not rest:
        return False
    if rest[0] in IP_READ_VERBS:
        return True
    if rest[0] not in IP_OBJECTS:
        return False
    if len(rest) == 1 or _is_option(rest[1]) or rest[1] in IP_READ_VERBS:
        return True
    return False


def _segment_is_read(words: list[str]) -> bool:
    head = os.path.basename(words[0])
    rest = words[1:]

    if head in NESTED_READ:
        return _docker_or_git_read(head, rest)

    if head in READ_SUBCOMMANDS:
        if not rest or _is_option(rest[0]):
            return False
        return rest[0] in READ_SUBCOMMANDS[head]

    if head not in READ_HEADS:
        return False

    if head == "hostname":
        return all(_is_option(token) for token in rest)
    if head == "ip":
        return _ip_is_read(rest)

    for flag in BLOCKED_FLAGS.get(head, ()):
        # 长选项允许前缀（--vacuum-time）；短选项只精确匹配，避免 -s 误伤 -something
        if any(
            token == flag
            or token.startswith(f"{flag}=")
            or (flag.startswith("--") and token.startswith(flag))
            for token in rest
        ):
            return False
    return True


def command_kind(command: str) -> str:
    """``"read"`` only when every segment is a known look-only command."""
    stripped = command.strip()
    if not stripped:
        raise ValueError("命令不能为空")
    if any(token in stripped for token in (">", ">>", "<")):
        return "write"
    if SUBSTITUTION.search(stripped):
        return "write"
    segments = _segments(stripped)
    if not segments:
        return "write"
    for words in segments:
        if not words or not _segment_is_read(words):
            return "write"
    return "read"


class SshSession:
    def __init__(self, profile: ConnectionProfile):
        self.profile = profile
        self._client = None
        self.cwd = "~"

    @property
    def connected(self) -> bool:
        return self._client is not None

    def connect(self) -> None:
        try:
            import paramiko
        except ImportError as exc:
            raise RuntimeError("缺少 paramiko，请先安装：pip install paramiko") from exc

        client = paramiko.SSHClient()
        # 首次连接接受主机密钥（等价于 ssh 的 accept-new），已知密钥变更仍会拒绝。
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kwargs: dict = {
            "hostname": self.profile.host,
            "port": self.profile.effective_port,
            "username": self.profile.username or None,
            "timeout": CONNECT_TIMEOUT,
            "banner_timeout": CONNECT_TIMEOUT,
            "auth_timeout": CONNECT_TIMEOUT,
        }
        key_path = str(self.profile.extra.get("key_path") or "").strip()
        if key_path:
            kwargs["key_filename"] = os.path.expanduser(key_path)
        if self.profile.password:
            kwargs["password"] = self.profile.password
            kwargs["look_for_keys"] = False
            kwargs["allow_agent"] = False
        try:
            client.connect(**kwargs)
        except Exception:
            client.close()
            raise
        self._client = client
        code, out, _err = self.exec("pwd")
        if code == 0 and out.strip():
            self.cwd = out.strip()
        ops.track(self)

    def exec(self, command: str, timeout: int = EXEC_TIMEOUT, *, allow_write: bool = False) -> tuple[int, str, str]:
        """Run a remote command.

        ``allow_write=False`` (the read-only agent path) additionally requires
        every segment to be on the look-only list; the local hard deny list
        applies either way.
        """
        if self._client is None:
            raise RuntimeError("SSH 未连接")
        deny = check_command(command)
        if deny:
            raise RuntimeError(deny)
        if not allow_write and command_kind(command) == "write":
            raise RuntimeError("该命令可能改动远程主机，需先经批准再以 allow_write 执行")
        _stdin, stdout, stderr = self._client.exec_command(command, timeout=timeout)
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        code = stdout.channel.recv_exit_status()
        return code, out, err

    def warnings(self, command: str) -> list[str]:
        """Non-blocking risks worth surfacing before a remote run."""
        return review_command(command).warnings

    def run_in_cwd(self, command: str, timeout: int = EXEC_TIMEOUT) -> tuple[int, str, str]:
        wrapped = f"cd {shlex.quote(self.cwd)} && {command}"
        return self.exec(wrapped, timeout=timeout)

    def change_dir(self, target: str) -> tuple[bool, str]:
        target = os.path.expanduser(target.strip().strip('"').strip("'"))
        if not target:
            return False, "目录不能为空"
        candidate = target if target.startswith("/") else f"{self.cwd.rstrip('/')}/{target}"
        code, out, err = self.exec(f"cd {shlex.quote(candidate)} && pwd")
        if code != 0:
            return False, (err or out).strip() or f"cd: 无法进入 {target}"
        self.cwd = out.strip() or candidate
        return True, self.cwd

    def close(self) -> None:
        ops.untrack(self)
        if self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None