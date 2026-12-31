from __future__ import annotations

import pytest

from codingagent.app.ops.ssh import SshSession, command_kind
from codingagent.app.ops.store import ConnectionProfile


class FakeChannel:
    def __init__(self, code: int):
        self.code = code

    def recv_exit_status(self) -> int:
        return self.code


class FakeStream:
    def __init__(self, data: bytes, code: int = 0):
        self.data = data
        self.channel = FakeChannel(code)

    def read(self) -> bytes:
        return self.data


class FakeSshClient:
    instances: list["FakeSshClient"] = []
    fail = False

    def __init__(self):
        self.kwargs: dict = {}
        self.commands: list[str] = []
        self.closed = False
        FakeSshClient.instances.append(self)

    def set_missing_host_key_policy(self, policy):
        pass

    def connect(self, **kwargs):
        if FakeSshClient.fail:
            raise OSError("auth failed")
        self.kwargs = kwargs

    def exec_command(self, command, timeout=None):
        self.commands.append(command)
        if command.startswith("cd /nope"):
            return None, FakeStream(b"", 1), FakeStream(b"no such dir")
        if command == "pwd" or command.endswith("&& pwd"):
            return None, FakeStream(b"/home/deploy\n"), FakeStream(b"")
        return None, FakeStream(b"out\n"), FakeStream(b"err\n")

    def close(self):
        self.closed = True


@pytest.fixture
def fake_paramiko(monkeypatch):
    FakeSshClient.instances = []
    FakeSshClient.fail = False
    import paramiko

    monkeypatch.setattr(paramiko, "SSHClient", FakeSshClient)
    monkeypatch.setattr(paramiko, "AutoAddPolicy", lambda: object())
    return FakeSshClient


def profile() -> ConnectionProfile:
    return ConnectionProfile(id="t", kind="ssh", name="主机", host="h", username="u", password="p")


def test_connect_exec_and_cwd(fake_paramiko) -> None:
    session = SshSession(profile())
    session.connect()
    assert session.connected
    assert session.cwd == "/home/deploy"
    client = fake_paramiko.instances[-1]
    assert client.kwargs["hostname"] == "h"
    assert client.kwargs["password"] == "p"

    code, out, err = session.run_in_cwd("ls")
    assert (code, out, err) == (0, "out\n", "err\n")
    assert client.commands[-1] == "cd /home/deploy && ls"

    ok, msg = session.change_dir("sub")
    assert ok and session.cwd == "/home/deploy"
    ok, msg = session.change_dir("/nope")
    assert not ok and "no such dir" in msg

    session.close()
    assert not session.connected and client.closed


def test_connect_failure_closes_client(fake_paramiko) -> None:
    fake_paramiko.fail = True
    session = SshSession(profile())
    with pytest.raises(OSError):
        session.connect()
    assert not session.connected
    assert fake_paramiko.instances[-1].closed


def test_key_path_and_exec_requires_connection(fake_paramiko) -> None:
    p = profile()
    p.password = ""
    p.extra = {"key_path": "~/.ssh/id_rsa"}
    session = SshSession(p)
    session.connect()
    kwargs = fake_paramiko.instances[-1].kwargs
    assert kwargs["key_filename"].endswith("/.ssh/id_rsa")
    assert "password" not in kwargs
    session.close()
    with pytest.raises(RuntimeError):
        session.exec("ls")

def test_command_kind_splits_read_from_write() -> None:
    assert command_kind("ls -la /var/log") == "read"
    assert command_kind("ps aux | grep nginx") == "read"
    assert command_kind("systemctl status app") == "read"
    assert command_kind("docker ps -a") == "read"
    assert command_kind("docker network ls") == "read"
    assert command_kind("docker volume inspect data") == "read"
    assert command_kind("git status") == "read"
    assert command_kind("git branch -a") == "read"
    assert command_kind("git branch --list 'feat*'") == "read"
    assert command_kind("git tag") == "read"
    assert command_kind("git tag -l 'v*'") == "read"
    assert command_kind("git remote") == "read"
    assert command_kind("ip addr") == "read"
    assert command_kind("ip link show") == "read"
    assert command_kind("hostname -f") == "read"
    assert command_kind("date") == "read"
    assert command_kind("timedatectl status") == "read"
    assert command_kind("journalctl -u app --no-pager") == "read"
    assert command_kind("cd /srv && ls") == "read"

    assert command_kind("systemctl restart app") == "write"
    assert command_kind("docker rm web") == "write"
    assert command_kind("docker network rm bridge") == "write"
    assert command_kind("docker volume rm data") == "write"
    assert command_kind("git branch -D main") == "write"
    assert command_kind("git branch new-feature") == "write"
    assert command_kind("git tag v1.0") == "write"
    assert command_kind("git remote remove origin") == "write"
    assert command_kind("ip link set eth0 down") == "write"
    assert command_kind("date -s 2020-01-01") == "write"
    assert command_kind("timedatectl set-time 2020-01-01") == "write"
    assert command_kind("hostname evil.example") == "write"
    assert command_kind("echo $(rm -rf /var/www)") == "write"
    assert command_kind("ls `id`") == "write"
    assert command_kind("printf %s $(bash -c 'rm -rf /tmp/x')") == "write"
    assert command_kind("journalctl --vacuum-time=1d") == "write"
    assert command_kind("echo x > /tmp/f") == "write"
    assert command_kind("find . -delete") == "write"
    assert command_kind("curl -X POST http://x") == "write"
    with pytest.raises(ValueError, match="为空"):
        command_kind("   ")


def test_exec_blocks_writes_without_allow_write(fake_paramiko) -> None:
    session = SshSession(profile())
    session.connect()
    client = fake_paramiko.instances[-1]
    seen = list(client.commands)

    with pytest.raises(RuntimeError, match="改动远程主机"):
        session.exec("systemctl restart app")
    with pytest.raises(RuntimeError, match="安全策略拒绝"):
        session.exec("sudo systemctl restart app")
    assert client.commands == seen

    assert session.exec("uptime")[0] == 0
    assert session.exec("systemctl restart app", allow_write=True)[0] == 0
    session.close()


def test_warnings_surface_risky_shapes(fake_paramiko) -> None:
    session = SshSession(profile())
    assert session.warnings("kill -9 4242")
    assert session.warnings("uptime") == []
