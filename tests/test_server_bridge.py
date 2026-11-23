"""Tests for the local HTTP bridge (auth, files, SSE event flow, approvals)."""

from __future__ import annotations

import json
import queue
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codingagent.engine.loop import TurnSummary
from codingagent.models import ToolCall
from codingagent.server.api import create_app
from codingagent.server.bridge import ServerBridge


class StubSettings:
    def __init__(self) -> None:
        self.model = "test-model"
        self.resolved_model = "test-model"
        self.permission_mode = "workspace_write"
        self.effort = "high"
        self.api_key = "stub-key"
        self.base_url = ""
        self.applied: object = None

    def save(self) -> None:
        self.saved = True

    def effective_api_key(self) -> str | None:
        return self.api_key or None

    def effective_base_url(self) -> str | None:
        return self.base_url or None


class StubController:
    """Minimal controller duck-type: emits one text + one gated tool call."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self.settings = StubSettings()
        self.policy = type("Policy", (), {"mode": "workspace_write"})()
        self.session = type("Session", (), {"id": "sess-1"})()
        self.applied_count = 0

    def apply_settings(self, settings: object) -> None:
        self.applied_count += 1
        self.settings.applied = settings

    def new_session(self):
        self.session = type("Session", (), {"id": "sess-2"})()
        return self.session

    def list_sessions(self) -> list[dict]:
        return []

    def switch_workspace(self, raw: str) -> None:
        path = Path(raw)
        if not path.is_dir():
            raise ValueError("目录不存在")
        self.workspace = path

    def send(self, text: str, *, sink, approvals, cancel, attachments=None):
        sink.text("echo:" + text)
        call = ToolCall(id="c1", name="Bash", arguments={"command": "ls"})
        sink.tool_start(call)
        decision = approvals.request(call, "测试审批")
        sink.tool_result(call, "decision=" + decision, is_error=False)
        sink.turn_end(TurnSummary(stop_reason="end_turn"))
        return TurnSummary()


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "main.py").write_text("print('ok')\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# demo\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(workspace: Path):
    bridge = ServerBridge(StubController(workspace))
    app = create_app(bridge, "secret-token")
    with TestClient(app) as c:
        yield c, bridge


def test_token_required(client) -> None:
    c, _ = client
    assert c.get("/api/state").status_code == 401
    assert c.get("/api/state", headers={"X-API-Token": "wrong"}).status_code == 401
    assert c.get("/api/state?token=secret-token").status_code == 200
    assert c.get("/api/state", headers={"X-API-Token": "secret-token"}).status_code == 200


def test_state_and_tree(client) -> None:
    c, bridge = client
    r = c.get("/api/state", headers={"X-API-Token": "secret-token"})
    data = r.json()
    assert data["model"] == "test-model"
    assert data["running"] is False
    assert data["session_id"] == "sess-1"

    tree = c.get("/api/files/tree", headers={"X-API-Token": "secret-token"}).json()["tree"]
    names = {node["n"] for node in tree}
    assert names == {"app", "README.md"}
    app_node = next(node for node in tree if node["n"] == "app")
    assert app_node["c"][0]["n"] == "main.py"


def test_file_read_save_and_escape(client, workspace: Path) -> None:
    c, _ = client
    h = {"X-API-Token": "secret-token"}
    r = c.get("/api/files/content?path=app/main.py", headers=h)
    assert r.json()["content"] == "print('ok')\n"

    assert c.get("/api/files/content?path=../../etc/passwd", headers=h).status_code == 403
    assert c.get("/api/files/content?path=missing.py", headers=h).status_code == 404

    r = c.put(
        "/api/files/content?path=app/new.py",
        headers=h,
        json={"content": "x = 1\n"},
    )
    assert r.status_code == 200
    assert (workspace / "app" / "new.py").read_text(encoding="utf-8") == "x = 1\n"


def test_ws_file_serving(client, workspace: Path) -> None:
    """Preview route: no token, traversal-protected, MIME + nosniff."""
    c, _ = client
    (workspace / "docs").mkdir()
    (workspace / "docs" / "page.html").write_text("<h1>hi</h1>", encoding="utf-8")
    (workspace / "docs" / "style.css").write_text("body{}", encoding="utf-8")
    (workspace / "site").mkdir()
    (workspace / "site" / "index.html").write_text("home", encoding="utf-8")

    r = c.get("/ws/docs/page.html")
    assert r.status_code == 200
    assert r.text == "<h1>hi</h1>"
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["x-content-type-options"] == "nosniff"

    assert c.get("/ws/docs/style.css").headers["content-type"].startswith("text/css")
    assert c.get("/ws/site/").text == "home"  # directory falls back to index.html
    assert c.get("/ws/missing.txt").status_code == 404
    # Raw ../ is collapsed by the HTTP client before it reaches the app;
    # the encoded form arrives intact and must be rejected by PathEscape.
    assert c.get("/ws/../../etc/passwd").status_code == 404
    assert c.get("/ws/%2e%2e/%2e%2e/etc/passwd").status_code == 403


def test_sessions_and_permission(client) -> None:
    c, bridge = client
    h = {"X-API-Token": "secret-token"}
    assert c.post("/api/sessions", headers=h).json()["id"] == "sess-2"
    r = c.post("/api/permission-mode", headers=h, json={"decision": "read_only"})
    assert r.json()["mode"] == "read_only"
    assert bridge.controller.settings.permission_mode == "read_only"
    assert c.post("/api/permission-mode", headers=h, json={"decision": "nope"}).status_code == 400


def test_bridge_event_flow_with_approval(workspace: Path) -> None:
    bridge = ServerBridge(StubController(workspace))
    events = bridge.subscribe()
    bridge.start_turn("hello")

    first = events.get(timeout=2)
    assert first["type"] == "turn_start"
    assert events.get(timeout=2)["type"] == "text"
    assert events.get(timeout=2)["type"] == "tool_start"

    approval = events.get(timeout=2)
    assert approval["type"] == "approval"
    assert approval["tool"] == "Bash"
    assert bridge.decide(approval["id"], "session") is True

    kinds = []
    while True:
        ev = events.get(timeout=2)
        kinds.append(ev["type"])
        if ev["type"] == "idle":
            break
    assert "tool_result" in kinds
    assert kinds[-2] == "turn_end"
    assert kinds[-1] == "idle"
    assert bridge.running is False


def test_native_folder_pick(monkeypatch, client, workspace: Path) -> None:
    from codingagent.server import api as api_mod

    c, bridge = client
    h = {"X-API-Token": "secret-token"}

    monkeypatch.setattr(api_mod, "pick_native_folder", lambda: None)
    assert c.post("/api/workspace/pick", headers=h).json() == {"path": None}

    monkeypatch.setattr(api_mod, "pick_native_folder", lambda: str(workspace))
    picked = c.post("/api/workspace/pick", headers=h).json()
    assert picked == {"path": str(workspace)}

    r = c.post("/api/workspace", headers=h, json={"path": picked["path"]})
    assert r.status_code == 200
    assert bridge.controller.workspace == workspace

    monkeypatch.setattr(api_mod, "pick_native_folder", lambda: "/no/such/dir")
    bad = c.post("/api/workspace", headers=h, json={"path": "/no/such/dir"})
    assert bad.status_code == 400


def test_approval_timeout_and_unknown_id(workspace: Path) -> None:
    bridge = ServerBridge(StubController(workspace))
    assert bridge.decide("nope", "once") is False


def test_model_get_set_and_key(client) -> None:
    from codingagent.providers import registry

    c, bridge = client
    h = {"X-API-Token": "secret-token"}

    data = c.get("/api/model", headers=h).json()
    assert data["model"] == "test-model"
    assert data["effort"] == "high"
    assert data["key_configured"] is True

    r = c.put("/api/model", headers=h, json={"model": "test-model-2", "effort": "low"})
    assert r.status_code == 200
    s = bridge.controller.settings
    assert s.model == "test-model-2" and s.effort == "low"
    assert s.saved is True
    assert bridge.controller.applied_count == 1  # engine rebuilt

    assert c.put("/api/model", headers=h, json={"effort": "nope"}).status_code == 400
    assert c.put("/api/model", headers=h, json={"model": "  "}).status_code == 400

    bridge.running = True
    assert c.put("/api/model", headers=h, json={"model": "x"}).status_code == 409
    bridge.running = False

    r = c.put("/api/model/key", headers=h, json={"api_key": "sk-new", "base_url": "https://gw"})
    assert r.json()["key_configured"] is True
    assert s.api_key == "sk-new" and s.base_url == "https://gw"
    assert bridge.controller.applied_count == 2


def test_model_test_endpoint(client, monkeypatch) -> None:
    from codingagent.models import TextDelta
    from codingagent.providers import registry

    c, _ = client
    h = {"X-API-Token": "secret-token"}

    class FakeProvider:
        def stream(self, request):
            yield TextDelta("pong")

    monkeypatch.setattr(registry, "build_provider", lambda **kw: FakeProvider())
    r = c.post("/api/model/test", headers=h, json={})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert r.json()["reply"] == "pong"
    assert r.json()["latency_ms"] >= 0

    def boom(**kw):
        raise RuntimeError("鉴权失败：401")

    monkeypatch.setattr(registry, "build_provider", boom)
    r = c.post("/api/model/test", headers=h, json={})
    assert r.json()["ok"] is False
    assert "401" in r.json()["error"]


def test_real_server_sse_roundtrip(workspace: Path) -> None:
    """End-to-end: uvicorn + SSE stream + approval POST over real HTTP."""
    import httpx
    import uvicorn

    from codingagent.server.api import create_app as make_app

    bridge = ServerBridge(StubController(workspace))
    app = make_app(bridge, "tok")
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    base = f"http://127.0.0.1:{port}"

    received: queue.Queue[dict] = queue.Queue()

    def reader() -> None:
        # trust_env=False: a system HTTP proxy must not intercept 127.0.0.1.
        with httpx.Client(timeout=10, trust_env=False) as http:
            with http.stream("GET", f"{base}/api/events?token=tok") as resp:
                for line in resp.iter_lines():
                    if line.startswith("data: "):
                        received.put(json.loads(line[6:]))
                        if json.loads(line[6:])["type"] == "idle":
                            return

    rt = threading.Thread(target=reader, daemon=True)
    rt.start()
    time.sleep(0.3)  # let the SSE connection establish

    with httpx.Client(timeout=10, trust_env=False) as http:
        assert http.get(f"{base}/api/state").status_code == 401
        r = http.post(f"{base}/api/send?token=tok", json={"text": "hi"})
        assert r.status_code == 200

        approval = received.get(timeout=5)
        while approval["type"] != "approval":
            approval = received.get(timeout=5)
        r = http.post(
            f"{base}/api/approvals/{approval['id']}/decide?token=tok",
            json={"decision": "once"},
        )
        assert r.status_code == 200

        types = []
        deadline = time.time() + 5
        while time.time() < deadline:
            ev = received.get(timeout=5)
            types.append(ev["type"])
            if ev["type"] == "idle":
                break
        assert "turn_end" in types

    server.should_exit = True
