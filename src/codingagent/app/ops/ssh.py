"""SSH 会话：paramiko 封装，命令式执行（与本地终端一致，不支持交互式程序）。"""

from __future__ import annotations

import os
import shlex

from codingagent.app import ops
from codingagent.app.ops.store import ConnectionProfile

CONNECT_TIMEOUT = 10
EXEC_TIMEOUT = 60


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

    def exec(self, command: str, timeout: int = EXEC_TIMEOUT) -> tuple[int, str, str]:
        if self._client is None:
            raise RuntimeError("SSH 未连接")
        _stdin, stdout, stderr = self._client.exec_command(command, timeout=timeout)
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        code = stdout.channel.recv_exit_status()
        return code, out, err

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