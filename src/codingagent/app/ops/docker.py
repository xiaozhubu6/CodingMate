"""Docker 管理：通过 docker CLI（``--format {{json .}}`` 拿结构化输出）。"""

from __future__ import annotations

import json
import os
import subprocess

TIMEOUT = 20
CONTAINER_ACTIONS = ("start", "stop", "restart")


class DockerError(RuntimeError):
    pass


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

    def logs(self, name: str, tail: int = 200) -> str:
        env = os.environ.copy()
        if self.host:
            env["DOCKER_HOST"] = self.host
        try:
            result = subprocess.run(
                ["docker", "logs", "--tail", str(tail), name],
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
        self._run([action, name])

    def remove_container(self, name: str, force: bool = False) -> None:
        args = ["rm"]
        if force:
            args.append("-f")
        self._run([*args, name])

    def remove_image(self, ref: str, force: bool = False) -> None:
        args = ["rmi"]
        if force:
            args.append("-f")
        self._run([*args, ref])