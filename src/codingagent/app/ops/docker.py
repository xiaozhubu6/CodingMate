"""Docker 管理：通过 docker CLI（``--format {{json .}}`` 拿结构化输出）。"""

from __future__ import annotations

import json
import os
import subprocess

TIMEOUT = 20
LOGS_TAIL_MAX = 2000
CONTAINER_ACTIONS = ("start", "stop", "restart")

# 工具层按这份名单决定要不要弹审批：读的直接跑，写的必须批准。
READ_ACTIONS = ("version", "ps", "images", "inspect", "logs")
WRITE_ACTIONS = CONTAINER_ACTIONS + ("rm", "rmi", "kill")


class DockerError(RuntimeError):
    pass


def _target(value: str, label: str) -> str:
    """Container / image reference, checked so it can never read as a CLI flag."""
    name = (value or "").strip()
    if not name:
        raise DockerError(f"{label}不能为空")
    if name.startswith("-"):
        raise DockerError(f"{label}不能以 - 开头：{name!r}")
    if len(name) > 255 or any(ch.isspace() for ch in name):
        raise DockerError(f"{label}不是合法名称：{name!r}")
    return name


def action_kind(action: str) -> str:
    """``read`` / ``write`` / raises for anything the tool must not attempt."""
    verb = (action or "").strip().lower()
    if verb in READ_ACTIONS:
        return "read"
    if verb in WRITE_ACTIONS:
        return "write"
    raise DockerError(f"不支持的 docker 操作：{action}")


class DockerClient:
    def __init__(self, host: str = ""):
        self.host = host.strip()

    def _run(self, args: list[str], timeout: int = TIMEOUT) -> str:
        env = os.environ.copy()
        if self.host:
            env["DOCKER_HOST"] = self.host
        try:
            result = subprocess.run(
                ["docker", *args],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            )
        except FileNotFoundError as exc:
            raise DockerError("未找到 docker CLI，请先安装 Docker") from exc
        except subprocess.TimeoutExpired as exc:
            raise DockerError(f"docker 命令超时（{timeout}s）") from exc
        if result.returncode != 0:
            detail = result.stderr.strip() or result.stdout.strip()
            raise DockerError(detail or f"docker 退出码 {result.returncode}")
        return result.stdout

    @staticmethod
    def _json_lines(output: str) -> list[dict]:
        items = []
        for line in output.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return items

    def version(self) -> str:
        return self._run(["version", "--format", "{{.Server.Version}}"]).strip()

    def containers(self, all: bool = True) -> list[dict]:
        args = ["ps", "--format", "{{json .}}"]
        if all:
            args.append("-a")
        return self._json_lines(self._run(args))

    def images(self) -> list[dict]:
        return self._json_lines(self._run(["images", "--format", "{{json .}}"]))

    def inspect(self, name: str) -> dict:
        first = self._json_lines(self._run(["inspect", "--format", "{{json .}}", _target(name, "容器名")]))
        return first[0] if first else {}

    def logs(self, name: str, tail: int = 200) -> str:
        tail = max(1, min(int(tail), LOGS_TAIL_MAX))
        env = os.environ.copy()
        if self.host:
            env["DOCKER_HOST"] = self.host
        try:
            result = subprocess.run(
                ["docker", "logs", "--tail", str(tail), _target(name, "容器名")],
                capture_output=True,
                text=True,
                timeout=TIMEOUT,
                env=env,
            )
        except FileNotFoundError as exc:
            raise DockerError("未找到 docker CLI，请先安装 Docker") from exc
        except subprocess.TimeoutExpired as exc:
            raise DockerError(f"docker logs 超时（{TIMEOUT}s）") from exc
        if result.returncode != 0:
            raise DockerError(result.stderr.strip() or f"docker 退出码 {result.returncode}")
        return (result.stdout + result.stderr).strip()

    def container_action(self, name: str, action: str) -> None:
        if action not in CONTAINER_ACTIONS:
            raise DockerError(f"不支持的操作：{action}")
        self._run([action, _target(name, "容器名")])

    def remove_container(self, name: str, force: bool = False) -> None:
        args = ["rm"]
        if force:
            args.append("-f")
        self._run([*args, _target(name, "容器名")])

    def remove_image(self, ref: str, force: bool = False) -> None:
        args = ["rmi"]
        if force:
            args.append("-f")
        self._run([*args, _target(ref, "镜像名")])