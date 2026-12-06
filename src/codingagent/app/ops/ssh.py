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
        "uptime", "uname", "hostname", "hostnamectl", "id", "who", "w", "users",
        "date", "env", "printenv", "which", "whereis", "ldd", "lsof", "findmnt",
        "ip", "ss", "netstat", "ping", "ping6", "traceroute", "dig", "nslookup",
        "host", "ps", "pgrep", "pidof", "top", "htop", "nproc", "sensors",
        "timedatectl", "lsblk", "lsusb", "lspci", "md5sum", "sha1sum",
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
        "port", "network", "volume", "diff",
    },
    "kubectl": {"get", "describe", "logs", "top", "version", "explain"},
    "git": {
        "status", "log", "diff", "show", "blame", "branch", "remote", "ls-files",
        "tag",
    },
}

# 名单内仍需排除的破坏性参数。
BLOCKED_FLAGS = {"journalctl": ("--vacuum",)}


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


def command_kind(command: str) -> str:
    """``"read"`` only when every segment is a known look-only command."""
    stripped = command.strip()
    if not stripped:
        raise ValueError("命令不能为空")
    if any(token in stripped for token in (">", ">>", "<")):
        return "write"
    segments = _segments(stripped)
    if not segments:
        return "write"
    for words in segments:
        head = os.path.basename(words[0])
        rest = words[1:]
        if head in READ_SUBCOMMANDS:
            allowed = READ_SUBCOMMANDS[head]
            if not rest or rest[0].startswith("-"):
                return "write"
            if rest[0] not in allowed:
                return "write"
        elif head not in READ_HEADS:
            return "write"
        for flag in BLOCKED_FLAGS.get(head, ()):
            if any(token.startswith(flag) for token in rest):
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