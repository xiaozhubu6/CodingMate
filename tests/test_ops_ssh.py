from __future__ import annotations

import pytest

from codingagent.app.ops.ssh import SshSession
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