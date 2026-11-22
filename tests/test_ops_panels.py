from __future__ import annotations

from pathlib import Path

import flet as ft
import pytest

from codingagent.app.ops import close_all, track, untrack
from codingagent.app.ops.docker import DockerClient, DockerError
from codingagent.app.ops.store import ConnectionProfile, ConnectionStore
from codingagent.ui.panels import build_panel
from codingagent.ui.panels.ops import DatabasePanel, DockerPanel, EsPanel, RedisPanel, SshPanel


class FakeApp:
    def __init__(self):
        self.page = None
        self.notices: list[tuple[str, bool]] = []

    def refresh(self) -> None:
        pass

    def notice(self, text: str, error: bool = False) -> None:
        self.notices.append((text, error))

    def confirm(self, title: str, body: str, on_ok) -> None:
        on_ok()


@pytest.fixture
def app(tmp_path, monkeypatch) -> FakeApp:
    monkeypatch.setattr(
        "codingagent.app.ops.store.CONNECTIONS_PATH", tmp_path / "connections.json"
    )
    return FakeApp()


def test_registry_builds_all_ops_panels(app) -> None:
    for pid, cls in (
        ("ssh", SshPanel),
        ("database", DatabasePanel),
        ("redis", RedisPanel),
        ("es", EsPanel),
        ("docker", DockerPanel),
    ):
        panel = build_panel(pid, app)
        assert isinstance(panel, cls)
        panel.refresh()
        assert panel.content is not None


def test_connection_dropdown_lists_profiles(app) -> None:
    panel = SshPanel(app)
    panel.store.add("ssh", "主机A", host="a.example.com")
    panel.store.add("ssh", "主机B", host="b.example.com")
    panel.refresh()
    labels = [opt.text for opt in panel.conn_dropdown.options]
    assert any("主机A" in str(label) for label in labels)
    assert panel.conn_dropdown.value == panel.store.list("ssh")[0].id


def test_connect_without_profile_notices(app) -> None:
    panel = RedisPanel(app)
    panel._on_connect(None)
    assert app.notices and app.notices[-1][1] is True


class FakeSshSession:
    def __init__(self):
        self.cwd = "/srv"
        self.connected = True
        self.commands: list[str] = []

    def run_in_cwd(self, command, timeout=60):
        self.commands.append(command)
        return 0, f"ran {command}\n", ""

    def change_dir(self, target):
        if target == "bad":
            return False, "no such dir"
        self.cwd = f"/srv/{target}"
        return True, self.cwd

    def close(self):
        self.connected = False


def test_ssh_terminal_runs_commands(app) -> None:
    panel = SshPanel(app)
    panel.profile = ConnectionProfile(id="t", kind="ssh", name="主机", host="h")
    session = FakeSshSession()
    panel.session = session
    panel.refresh()

    panel._term_input.value = "ls -la"
    panel._run_command(None)
    assert session.commands == ["ls -la"]
    texts = [c.value for c in panel._term_lines.controls]
    assert any("ran ls -la" in t for t in texts)

    panel._term_input.value = "cd sub"
    panel._run_command(None)
    assert session.cwd == "/srv/sub"
    assert panel._cwd_label.value == "/srv/sub"

    panel._term_input.value = "cd bad"
    panel._run_command(None)
    assert any("no such dir" in c.value for c in panel._term_lines.controls)

    panel._disconnect()
    assert panel.session is None and not session.connected


def test_database_renders_result_table(app) -> None:
    panel = DatabasePanel(app)
    panel._render_result(
        {"columns": ["id", "name"], "rows": [["1", "a"], ["2", "b"]], "rowcount": 2, "truncated": False}
    )
    assert panel._result.controls
    table = panel._result.controls[0].content.controls[0]
    assert isinstance(table, ft.DataTable)
    assert len(table.rows) == 2
    assert "2 行" in panel._query_status.value

    panel._render_result({"columns": [], "rows": [], "rowcount": 5, "truncated": False})
    assert "影响 5 行" in panel._query_status.value


def test_docker_panel_renders_and_handles_error(app, monkeypatch) -> None:
    monkeypatch.setattr(DockerClient, "version", lambda self: "27.1.0")
    monkeypatch.setattr(
        DockerClient,
        "containers",
        lambda self, all=True: [
            {"ID": "abc", "Names": "web", "Image": "nginx", "State": "running", "Status": "Up", "Ports": "80/tcp"}
        ],
    )
    monkeypatch.setattr(
        DockerClient, "images", lambda self: [{"ID": "img123456789", "Repository": "nginx", "Tag": "latest", "Size": "190MB"}]
    )
    panel = DockerPanel(app)
    panel.refresh()
    assert panel._version.content.value == "v27.1.0"
    assert len(panel._body.controls) >= 4

    def boom(self):
        raise DockerError("daemon 未运行")

    monkeypatch.setattr(DockerClient, "version", boom)
    panel.refresh()
    assert panel._version.content.value == "不可用"


def test_live_session_registry() -> None:
    class S:
        def __init__(self):
            self.closed = False

        def close(self):
            self.closed = True

    a, b = S(), S()
    track(a)
    track(a)
    track(b)
    untrack(a)
    close_all()
    assert not a.closed and b.closed
    close_all()


def test_ops_panels_share_store_no_overwrite(app, tmp_path) -> None:
    db_panel = DatabasePanel(app)
    ssh_panel = SshPanel(app)
    assert db_panel.store is ssh_panel.store

    ssh_panel.store.add("ssh", "主机A", host="a.example.com")
    db_panel.store.add("mysql", "库A", host="db.example.com")

    reloaded = ConnectionStore(tmp_path / "connections.json")
    kinds = {p.kind for p in reloaded.list()}
    assert kinds == {"ssh", "mysql"}