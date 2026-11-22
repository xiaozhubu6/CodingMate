from __future__ import annotations

import subprocess

import pytest

from codingagent.app.ops import docker as docker_mod
from codingagent.app.ops.docker import DockerClient, DockerError


def fake_run(monkeypatch, outputs: dict, returncode: int = 0, stderr: str = ""):
    calls: list[list[str]] = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        key = cmd[1]
        stdout = outputs.get(key, "")
        return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)

    monkeypatch.setattr(docker_mod.subprocess, "run", run)
    return calls


def test_version_containers_images(monkeypatch) -> None:
    outputs = {
        "version": "27.1.0\n",
        "ps": '{"ID":"abc","Names":"web","Image":"nginx","State":"running","Status":"Up 2h","Ports":"80/tcp"}\n',
        "images": '{"ID":"sha256:1234567890","Repository":"nginx","Tag":"latest","Size":"190MB"}\n',
    }
    calls = fake_run(monkeypatch, outputs)
    client = DockerClient()
    assert client.version() == "27.1.0"
    containers = client.containers()
    assert containers[0]["Names"] == "web"
    assert "-a" in calls[1]
    assert client.images()[0]["Repository"] == "nginx"


def test_error_and_timeout(monkeypatch) -> None:
    fake_run(monkeypatch, {}, returncode=1, stderr="Cannot connect to the Docker daemon")
    with pytest.raises(DockerError, match="daemon"):
        DockerClient().version()

    def timeout(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, 20)

    monkeypatch.setattr(docker_mod.subprocess, "run", timeout)
    with pytest.raises(DockerError, match="超时"):
        DockerClient().containers()


def test_missing_cli(monkeypatch) -> None:
    def missing(cmd, **kwargs):
        raise FileNotFoundError()

    monkeypatch.setattr(docker_mod.subprocess, "run", missing)
    with pytest.raises(DockerError, match="docker CLI"):
        DockerClient().version()


def test_actions_and_logs(monkeypatch) -> None:
    calls = fake_run(monkeypatch, {"logs": "line1\n"})
    client = DockerClient(host="tcp://remote:2375")
    client.container_action("web", "restart")
    assert calls[-1] == ["docker", "restart", "web"]
    with pytest.raises(DockerError):
        client.container_action("web", "pause")
    client.remove_container("web", force=True)
    assert calls[-1] == ["docker", "rm", "-f", "web"]
    client.remove_image("nginx:latest")
    assert calls[-1] == ["docker", "rmi", "nginx:latest"]
    assert client.logs("web", tail=50) == "line1"
    assert calls[-1] == ["docker", "logs", "--tail", "50", "web"]