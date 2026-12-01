"""Tests for runtime aggregation/actions, session fork, and approval tokens.

The stub controller mirrors the parts of ``AgentController`` these endpoints
touch; registries are real so state shapes are exercised end to end.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from codingagent.engine.cron import CronRegistry
from codingagent.engine.session import Session, SessionStore
from codingagent.engine.tasks import TaskRegistry
from codingagent.engine.workers import TeamRegistry, WorkerRegistry
from codingagent.security.approval_tokens import ApprovalScope, ApprovalTokenStore
from codingagent.server.api import create_app
from codingagent.server.bridge import ServerBridge

TOKEN = "secret-token"


class StubController:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self.state: dict[str, Any] = {
            "tasks": TaskRegistry(),
            "workers": WorkerRegistry(lambda worker, prompt, cancel: ("done", 0, "")),
            "teams": TeamRegistry(),
            "cron": CronRegistry(lambda job: "ok", tick=0.05),
        }
        self.tokens = ApprovalTokenStore(workspace / "approvals.json", load=False)
        self.policy = type("Policy", (), {"tokens": self.tokens})()
        self.store = SessionStore(workspace / "projects")
        self.session = Session.new(workspace)
        self.store.save(self.session)

    # -- sessions ----------------------------------------------------------

    def list_sessions(self) -> list[dict]:
        return self.store.list(self.workspace)

    def load_session(self, session_id: str) -> bool:
        loaded = self.store.load(self.workspace, session_id)
        if loaded is None:
            return False
        self.session = loaded
        return True

    def fork_session(self, name: str | None = None, at: int | None = None) -> Session:
        forked = self.session.fork(name, at)
        self.session = forked
        self.store.save(forked)
        return forked

    # -- tokens ------------------------------------------------------------

    def grant_tool(
        self,
        tool_name: str,
        *,
        ttl: int | None = None,
        max_uses: int | None = None,
        reason: str = "用户永久允许",
    ) -> Any:
        return self.tokens.grant(
            ApprovalScope(policy=tool_name, action="invoke"),
            reason=reason,
            ttl=ttl,
            max_uses=max_uses,
        )

    # -- runtime -----------------------------------------------------------

    def workers(self) -> list[dict[str, Any]]:
        return [worker.snapshot() for worker in self.state["workers"].list()]

    def teams(self) -> list[dict[str, Any]]:
        return [team.snapshot() for team in self.state["teams"].list()]

    def stop_task(self, task_id: str) -> bool:
        return self.state["tasks"].stop(task_id, reason="test")

    def restart_worker(self, worker_id: str) -> bool:
        try:
            self.state["workers"].restart(worker_id)
            return True
        except ValueError:
            return False

    def terminate_worker(self, worker_id: str) -> bool:
        try:
            self.state["workers"].terminate(worker_id)
            return True
        except ValueError:
            return False

    def delete_cron(self, job_id: str) -> bool:
        return self.state["cron"].delete(job_id)


@pytest.fixture()
def env(tmp_path: Path):
    controller = StubController(tmp_path)
    bridge = ServerBridge(controller)
    app = create_app(bridge, TOKEN)
    with TestClient(app) as client:
        client.headers.update({"x-api-token": TOKEN})
        yield client, controller, tmp_path
    controller.state["cron"].stop()
    controller.state["tasks"].stop_all()


def _wait_task(task, timeout: float = 10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if task.status != "running":
            return task
        time.sleep(0.05)
    raise AssertionError("后台任务未在期限内结束")


def _long_task(controller) -> Any:
    command = f'"{sys.executable}" -c "import time; time.sleep(30)"'
    return controller.state["tasks"].start(command, controller.workspace)


# -- runtime ---------------------------------------------------------------


def test_runtime_reports_tasks_workers_cron_teams(env):
    client, controller, root = env
    command = f'"{sys.executable}" -c "print(\'hello-task\')"'
    task = controller.state["tasks"].start(command, root)
    _wait_task(task)
    worker = controller.state["workers"].create(root)
    controller.state["teams"].create("alpha", [task.id])
    job = controller.state["cron"].add("清理", "清理临时文件", 60)

    r = client.get("/api/runtime")
    assert r.status_code == 200, r.text
    data = r.json()

    assert len(data["tasks"]) == 1
    entry = data["tasks"][0]
    assert entry["command"] == command
    assert entry["status"] == "completed"
    assert entry["exit_code"] == 0
    assert "hello-task" in entry["output"]

    assert [w["worker_id"] for w in data["workers"]] == [worker.id]
    assert data["workers"][0]["state"] == "ready"

    assert [t["name"] for t in data["teams"]] == ["alpha"]
    assert data["teams"][0]["task_ids"] == [task.id]
    assert data["teams"][0]["task_count"] == 1

    assert [j["id"] for j in data["cron"]] == [job.id]
    assert data["cron"][0]["name"] == "清理"
    assert data["cron"][0]["interval"] >= 10


def test_runtime_empty_when_nothing_running(env):
    client, _, _ = env
    data = client.get("/api/runtime").json()
    assert data == {"tasks": [], "workers": [], "cron": [], "teams": []}


def test_task_stop(env):
    client, controller, root = env
    task = _long_task(controller)
    try:
        r = client.post(f"/api/tasks/{task.id}/stop")
        assert r.status_code == 200, r.text
        assert _wait_task(task).status == "stopped"
        assert client.post(f"/api/tasks/{task.id}/stop").status_code == 404
    finally:
        controller.state["tasks"].stop(task.id, reason="cleanup")


def test_worker_restart_and_terminate(env):
    client, controller, root = env
    worker = controller.state["workers"].create(root)

    r = client.post(f"/api/workers/{worker.id}/restart")
    assert r.status_code == 200, r.text
    assert worker.state == "ready"

    r = client.post(f"/api/workers/{worker.id}/terminate")
    assert r.status_code == 200, r.text
    assert worker.state == "terminated"

    assert client.post("/api/workers/nope/restart").status_code == 404
    assert client.post("/api/workers/nope/terminate").status_code == 404


def test_cron_delete(env):
    client, controller, _ = env
    job = controller.state["cron"].add("job", "prompt", 60)
    assert client.post(f"/api/cron/{job.id}/delete").status_code == 200
    assert client.post(f"/api/cron/{job.id}/delete").status_code == 404


# -- session fork ----------------------------------------------------------


def test_session_fork(env):
    client, controller, _ = env
    original_id = controller.session.id
    original_title = controller.session.title

    r = client.post(f"/api/sessions/{original_id}/fork", json={})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["id"] != original_id
    assert data["title"] == original_title
    assert controller.session.id == data["id"]
    assert any(s["id"] == data["id"] for s in controller.list_sessions())

    r = client.post(f"/api/sessions/{data['id']}/fork", json={"name": "实验"})
    assert r.status_code == 200, r.text
    assert r.json()["title"].endswith("实验")

    assert client.post("/api/sessions/missing/fork", json={}).status_code == 404


# -- approval tokens -------------------------------------------------------


def test_tokens_grant_list_revoke(env):
    client, controller, _ = env
    assert client.get("/api/approvals/tokens").json() == {"tokens": []}

    r = client.post(
        "/api/approvals/tokens",
        json={"tool": "Bash", "ttl_hours": 1, "max_uses": 3},
    )
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    assert controller.tokens.verify("Bash", "invoke") is True

    tokens = client.get("/api/approvals/tokens").json()["tokens"]
    assert len(tokens) == 1
    entry = tokens[0]
    assert entry["token"] == token
    assert entry["policy"] == "Bash"
    assert entry["action"] == "invoke"
    assert entry["max_uses"] == 3
    assert entry["uses"] == 0
    assert entry["expires_at"] is not None

    assert client.post("/api/approvals/tokens/revoke", json={"token": token}).status_code == 200
    assert client.get("/api/approvals/tokens").json() == {"tokens": []}
    assert controller.tokens.verify("Bash", "invoke") is False
    assert client.post("/api/approvals/tokens/revoke", json={"token": token}).status_code == 404


def test_tokens_validation(env):
    client, _, _ = env
    assert client.post("/api/approvals/tokens", json={"tool": "  "}).status_code == 400
    assert (
        client.post("/api/approvals/tokens", json={"tool": "Bash", "ttl_hours": 0}).status_code
        == 400
    )
    assert (
        client.post(
            "/api/approvals/tokens", json={"tool": "Bash", "max_uses": 0}
        ).status_code
        == 400
    )
