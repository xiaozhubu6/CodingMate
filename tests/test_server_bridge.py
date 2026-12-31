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
        self.permission_mode = "workspace_write"
        self.sandbox = False
        self.effort = "high"
        self.api_key = "stub-key"
        self.base_url = ""
        self.applied: object = None
        self.active_profile_id = ""
        self.workspace_selected = True

    # 与真实 Settings.resolved_model 一致：跟随 model 字段。
    @property
    def resolved_model(self) -> str:
        return self.model

    def save(self) -> None:
        self.saved = True

    def effective_api_key(self) -> str | None:
        return self.api_key or None

    def effective_base_url(self) -> str | None:
        return self.base_url or None


class FakeSession:
    def __init__(self, sid: str, title: str | None = None) -> None:
        self.id = sid
        self.title = title or "会话 " + sid
        self.workspace = ""
        self.created_at = time.time()

    def messages_as_dicts(self) -> list[dict]:
        return [{"role": "user", "blocks": [{"type": "text", "text": "hi"}]}]


class FakeStore:
    def __init__(self) -> None:
        self.items: dict[str, FakeSession] = {}

    def load(self, workspace: Path, session_id: str) -> FakeSession | None:
        return self.items.get(session_id)

    def export_markdown(self, session: FakeSession) -> str:
        return f"# {session.title}\n\n导出正文\n"


class StubController:
    """Minimal controller duck-type: emits one text + one gated tool call."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self.settings = StubSettings()
        self.policy = type("Policy", (), {"mode": "workspace_write"})()
        self.session = FakeSession("sess-1")
        self._session_persisted = True
        self.store = FakeStore()
        self.applied_count = 0
        self.state: dict = {}
        # 连接配置落到测试临时目录，不碰真实 ~/.codingagent。
        from codingagent.app.ops.store import ConnectionStore

        self.connections = ConnectionStore(workspace / "connections.json")
        self._profiles: dict[str, dict] = {}
        self._mcp: dict[str, dict] = {}
        self._skills: dict[str, dict] = {"demo": {"name": "demo", "description": "示例技能", "body": "# demo"}}
        self._token_count = 12345

    def apply_settings(self, settings: object) -> None:
        self.applied_count += 1
        self.settings.applied = settings

    def new_session(self):
        self.session = FakeSession("sess-2")
        self.store.items[self.session.id] = self.session
        return self.session

    def list_sessions(self) -> list[dict]:
        return [
            {"id": s.id, "title": s.title, "created_at": s.created_at}
            for s in self.store.items.values()
        ]

    def list_sessions_for(self, workspace) -> list[dict]:
        _ = workspace
        return self.list_sessions()

    def search_sessions(self, query: str) -> list[dict]:
        q = query.strip().lower()
        return [
            {**m, "match": "标题"}
            for m in self.list_sessions()
            if not q or q in m["title"].lower()
        ]

    def load_session(self, session_id: str) -> bool:
        loaded = self.store.load(self.workspace, session_id)
        if loaded is None:
            return False
        self.session = loaded
        return True

    def rename_session(self, session_id: str, title: str) -> bool:
        target = self.store.items.get(session_id)
        if target is None:
            return False
        target.title = title.strip()
        if self.session.id == session_id:
            self.session.title = target.title
        return True

    def delete_session(self, session_id: str) -> None:
        self.store.items.pop(session_id, None)
        if session_id == self.session.id:
            remaining = list(self.store.items.values())
            if remaining:
                self.session = max(remaining, key=lambda s: s.created_at)
                self._session_persisted = True
            else:
                self.session = FakeSession("empty")
                self._session_persisted = False

    def clear_sessions(self) -> int:
        removed = len(self.store.items)
        self.store.items.clear()
        self.session = FakeSession("empty")
        self._session_persisted = False
        return removed

    # -- model profiles (in-memory) --
    @staticmethod
    def _redact(p: dict) -> dict:
        return {**{k: v for k, v in p.items() if k != "api_key"}, "has_key": bool(p.get("api_key"))}

    def _profile_view(self, pid: str):
        def redacted() -> dict:
            return self._redact(self._profiles[pid])

        return type("P", (), {"redacted": staticmethod(redacted)})()

    def list_model_profiles(self) -> list[dict]:
        return [self._redact(p) for p in self._profiles.values()]

    def add_model_profile(self, data: dict) -> object:
        if not data.get("name", "").strip():
            raise ValueError("档案名称不能为空")
        if not data.get("model", "").strip():
            raise ValueError("模型名不能为空")
        pid = f"p{len(self._profiles) + 1}"
        self._profiles[pid] = {"id": pid, **data}
        return self._profile_view(pid)

    def update_model_profile(self, profile_id: str, data: dict) -> object | None:
        if profile_id not in self._profiles:
            return None
        patch = {k: v for k, v in data.items() if v is not None}
        if not patch.get("api_key"):
            patch.pop("api_key", None)
        self._profiles[profile_id].update(patch)
        return self._profile_view(profile_id)

    def delete_model_profile(self, profile_id: str) -> bool:
        return self._profiles.pop(profile_id, None) is not None

    def activate_model_profile(self, profile_id: str) -> bool:
        if profile_id not in self._profiles:
            return False
        self.settings.active_profile_id = profile_id
        return True

    # -- mcp (in-memory) --
    def list_mcp_servers(self, *, probe: bool = False) -> dict:
        _ = probe
        return {"servers": list(self._mcp.values()), "problems": []}

    def add_mcp_server(self, name: str, raw: dict) -> dict:
        from codingagent.engine.mcp_client import validate_server_config

        config, problems = validate_server_config(name, raw)
        if config is None:
            raise ValueError("；".join(problems) or "MCP 配置无效")
        if name in self._mcp:
            raise ValueError(f"MCP 服务器「{name}」已存在")
        self._mcp[name] = {
            "name": name,
            "transport": "http" if raw.get("url") else "stdio",
            "status": "healthy",
        }
        return {"name": name, "problems": problems}

    def delete_mcp_server(self, name: str) -> bool:
        return self._mcp.pop(name, None) is not None

    def restart_mcp_server(self, name: str) -> dict:
        if name not in self._mcp:
            raise ValueError("没有已加载的 MCP 服务器")
        return {"status": "healthy", "detail": "restarted"}

    # -- skills (in-memory) --
    def list_skills(self) -> list[dict]:
        return list(self._skills.values())

    def get_skill(self, name: str) -> dict | None:
        return self._skills.get(name)

    def install_skill(self, source: str) -> dict:
        skill = {"name": Path(source).name or "skill", "description": "stub skill", "body": ""}
        self._skills[skill["name"]] = skill
        return skill

    def uninstall_skill(self, name: str) -> bool:
        return self._skills.pop(name, None) is not None

    # -- compaction (in-memory) --
    def session_tokens(self) -> int:
        return self._token_count

    def session_token_stats(self) -> dict:
        return {
            "tokens": self._token_count,
            "input_tokens": 10,
            "output_tokens": 5,
        }

    def usage_stats(self) -> dict:
        return {
            "total": {
                "input_tokens": 10,
                "output_tokens": 5,
                "total_tokens": 15,
            },
        }

    def compact_session(self, *, force: bool = False) -> dict:
        before = self._token_count
        self._token_count = max(0, before // 2)
        return {
            "ok": True,
            "before_tokens": before,
            "after_tokens": self._token_count,
            "trimmed_tool_results": 1,
            "summarized": bool(force),
            "unchanged": False,
        }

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


def test_unsubscribe_wakes_blocked_sse_wait(client) -> None:
    _c, bridge = client
    q = bridge.subscribe()
    result: dict[str, object] = {}
    done = threading.Event()

    def waiter() -> None:
        started = time.time()
        try:
            result["item"] = q.get(True, 15)
        except queue.Empty:
            result["empty"] = True
        result["elapsed"] = time.time() - started
        done.set()

    threading.Thread(target=waiter, daemon=True).start()
    time.sleep(0.05)
    bridge.unsubscribe(q)
    assert done.wait(1.0), "SSE 等待线程在断开后仍被卡住"
    assert result.get("elapsed", 99) < 1.0


def test_sse_connections_do_not_starve_normal_api(client) -> None:
    # 多个挂起的 SSE 长连接不得阻塞事件循环：普通 API 必须快速返回。
    # 用线程模拟多个保持连接的 EventSource 客户端。
    import threading
    import time

    c, _ = client
    h = {"X-API-Token": "secret-token"}
    errors: list[Exception] = []

    def hold_sse() -> None:
        try:
            with c.stream("GET", "/api/events", headers=h) as resp:
                assert resp.status_code == 200
                for chunk in resp.iter_bytes():
                    if chunk:
                        break  # 收到首个 retry/ping 帧即证明通道可用
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=hold_sse, daemon=True) for _ in range(6)]
    for t in threads:
        t.start()
    time.sleep(0.4)  # 让 SSE 连接先挂上去

    start = time.time()
    r = c.get("/api/model", headers=h)
    elapsed = time.time() - start
    assert r.status_code == 200
    assert r.json()["resolved_model"] == "test-model"
    # 旧实现下事件循环被 q.get 阻塞，普通请求会被拖到秒级甚至超时。
    assert elapsed < 2.0
    for t in threads:
        t.join(timeout=3)
    assert not errors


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


def test_file_inventory_for_palette_and_at_completion(client, workspace: Path) -> None:
    c, _ = client
    h = {"X-API-Token": "secret-token"}
    (workspace / "app").mkdir(exist_ok=True)
    (workspace / "app" / "main.py").write_text("print('ok')\n", encoding="utf-8")
    (workspace / ".venv").mkdir()
    (workspace / ".venv" / "ignored.py").write_text("not visible\n", encoding="utf-8")
    assert c.get("/api/files/list").status_code == 401
    r = c.get("/api/files/list", headers=h)
    assert r.status_code == 200
    assert "app/main.py" in r.json()["files"]
    assert ".venv/ignored.py" not in r.json()["files"]
    assert len(r.json()["files"]) <= 1000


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


def test_session_management_endpoints(client) -> None:
    c, bridge = client
    h = {"X-API-Token": "secret-token"}
    ctrl = bridge.controller
    ctrl.store.items["sess-1"] = ctrl.session
    ctrl.store.items["sess-3"] = FakeSession("sess-3", "排查连接问题")

    ids = {s["id"] for s in c.get("/api/sessions", headers=h).json()["sessions"]}
    assert ids == {"sess-1", "sess-3"}
    # 按工作区只读列出（不切换作用域）
    by_ws = c.get("/api/sessions", headers=h, params={"workspace": str(ctrl.workspace)})
    assert by_ws.status_code == 200
    assert {s["id"] for s in by_ws.json()["sessions"]} == {"sess-1", "sess-3"}

    hits = c.get("/api/sessions/search?q=连接", headers=h).json()["sessions"]
    assert [s["id"] for s in hits] == ["sess-3"]

    # detail of a non-current session loads it controller-side
    r = c.get("/api/sessions/sess-3", headers=h)
    assert r.status_code == 200 and r.json()["title"] == "排查连接问题"
    assert r.json()["messages"][0]["role"] == "user"
    assert ctrl.session.id == "sess-3"
    assert c.get("/api/sessions/nope", headers=h).status_code == 404

    r = c.post("/api/sessions/sess-1/load", headers=h)
    assert r.status_code == 200 and ctrl.session.id == "sess-1"
    assert c.post("/api/sessions/nope/load", headers=h).status_code == 404

    assert c.post("/api/sessions/sess-3/rename", headers=h, json={"title": "  "}).status_code == 400
    assert c.post("/api/sessions/sess-3/rename", headers=h, json={"title": "新标题"}).status_code == 200
    assert ctrl.store.items["sess-3"].title == "新标题"
    assert c.post("/api/sessions/nope/rename", headers=h, json={"title": "x"}).status_code == 404

    r = c.get("/api/sessions/sess-3/export", headers=h)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/markdown")
    assert "attachment" in r.headers["content-disposition"]
    assert "新标题" in r.text
    assert c.get("/api/sessions/nope/export", headers=h).status_code == 404

    # 删除当前会话后切到剩余会话；若无剩余则回到空状态
    r = c.post("/api/sessions/sess-1/delete", headers=h)
    assert r.status_code == 200 and r.json()["current_id"] == "sess-3"
    assert "sess-1" not in ctrl.store.items
    assert c.post("/api/sessions/nope/delete", headers=h).status_code == 404

    bridge.running = True
    assert c.post("/api/sessions/sess-3/load", headers=h).status_code == 409
    assert c.post("/api/sessions/sess-3/delete", headers=h).status_code == 409
    bridge.running = False


def test_sessions_clear(client) -> None:
    c, bridge = client
    h = {"X-API-Token": "secret-token"}
    ctrl = bridge.controller
    ctrl.new_session()
    assert len(ctrl.store.items) == 1

    r = c.post("/api/sessions/clear", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["removed"] == 1
    # 清空后不自动建会话，侧栏为空。
    assert len(ctrl.store.items) == 0
    assert ctrl._session_persisted is False

    bridge.running = True
    assert c.post("/api/sessions/clear", headers=h).status_code == 409
    bridge.running = False


def test_sessions_and_permission(client) -> None:
    c, bridge = client
    h = {"X-API-Token": "secret-token"}
    assert c.post("/api/sessions", headers=h).json()["id"] == "sess-2"
    r = c.post("/api/permission-mode", headers=h, json={"decision": "read_only"})
    assert r.json()["mode"] == "read_only"
    assert bridge.controller.settings.permission_mode == "read_only"
    assert c.post("/api/permission-mode", headers=h, json={"decision": "nope"}).status_code == 400


def test_browser_fetch_endpoint(client) -> None:
    """Real loopback HTTP server: extraction, binary short-circuit, errors."""
    import http.server
    import socketserver

    page = (
        "<!doctype html><html><head><title>测试页面 &amp; Co</title>"
        "<style>.x{color:red}</style><script>alert(1)</script></head>"
        "<body><nav>导航链接</nav><main><h1>标题一</h1>"
        "<p>正文段落&nbsp;内容</p><ul><li>条目 A</li><li>条目 B</li></ul>"
        "</main><footer>页脚</footer></body></html>"
    )

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - stdlib signature
            if self.path == "/data.json":
                payload = b'{"a": 1}'
                ctype = "application/json"
            else:
                payload, ctype = page.encode(), "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):  # silence test stderr
            pass

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as httpd:
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        c, _ = client
        h = {"X-API-Token": "secret-token"}
        base = f"http://127.0.0.1:{port}"

        assert c.post("/api/browser/fetch", json={"url": base + "/page"}).status_code == 401

        r = c.post("/api/browser/fetch", headers=h, json={"url": base + "/page"})
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == 200 and "text/html" in data["content_type"]
        assert data["title"] == "测试页面 & Co"  # entities decoded via convert_charrefs
        text = data["text"]
        assert "正文段落 内容" in text and "标题一" in text and "条目 A" in text
        assert "alert" not in text and "color:red" not in text  # script/style stripped
        assert "导航链接" not in text and "页脚" not in text  # chrome tags skipped

        r = c.post("/api/browser/fetch", headers=h, json={"url": base + "/data.json"})
        assert r.status_code == 200 and r.json()["text"] == ""

        assert c.post("/api/browser/fetch", headers=h, json={"url": "ftp://example.com/a"}).status_code == 400
        assert c.post("/api/browser/fetch", headers=h, json={"url": "not a url"}).status_code == 400

        httpd.shutdown()
        # Closed server port → connection error mapped to a 400, not a 500.
        r = c.post("/api/browser/fetch", headers=h, json={"url": base + "/dead"})
        assert r.status_code == 400


def test_browser_fetch_bypasses_proxy_for_private_hosts(monkeypatch) -> None:
    """System/macOS proxies cannot reach loopback; private hosts force trust_env off."""
    import asyncio

    import httpx

    from codingagent.server import browser_fetch

    seen: list[bool] = []
    real_client = httpx.AsyncClient

    class RecordingClient(real_client):
        def __init__(self, *args, **kwargs):
            seen.append(kwargs["trust_env"])
            super().__init__(*args, **kwargs)

        async def send(self, request, **kwargs):  # never touch the network
            raise httpx.ConnectError("stubbed")

    monkeypatch.setattr(browser_fetch.httpx, "AsyncClient", RecordingClient)

    for url in ("http://127.0.0.1:1/x", "http://localhost:1/x", "https://10.0.0.1/"):
        with pytest.raises(browser_fetch.FetchError):
            asyncio.run(browser_fetch.fetch_page(url))
    assert seen == [False, False, False]  # loopback/private: proxy bypassed

    with pytest.raises(browser_fetch.FetchError):
        asyncio.run(browser_fetch.fetch_page("https://example.com/"))
    assert seen[-1] is True  # public host: system proxy honored


def test_sandbox_toggle_persists_to_state_and_settings(client, monkeypatch) -> None:
    from codingagent.server import api as api_mod

    monkeypatch.setattr(api_mod.sandbox, "available", lambda: True)
    c, bridge = client
    h = {"X-API-Token": "secret-token"}

    assert c.get("/api/sandbox", headers=h).json() == {"enabled": False, "available": True}

    r = c.post("/api/sandbox", headers=h, json={"enabled": True})
    assert r.status_code == 200
    assert r.json()["enabled"] is True
    assert bridge.controller.state["sandbox"] is True  # Bash 工具实际读取的 key
    assert bridge.controller.settings.sandbox is True  # 已落盘，重启后保持
    assert bridge.controller.settings.saved

    c.post("/api/sandbox", headers=h, json={"enabled": False})
    assert bridge.controller.state["sandbox"] is False


def test_sandbox_enable_rejected_when_unavailable(client, monkeypatch) -> None:
    from codingagent.server import api as api_mod

    monkeypatch.setattr(api_mod.sandbox, "available", lambda: False)
    c, bridge = client
    h = {"X-API-Token": "secret-token"}
    r = c.post("/api/sandbox", headers=h, json={"enabled": True})
    assert r.status_code == 400
    assert bridge.controller.state.get("sandbox") is not True


def test_state_reports_sandbox(client) -> None:
    c, bridge = client
    h = {"X-API-Token": "secret-token"}
    data = c.get("/api/state", headers=h).json()
    assert data["sandbox"] is False
    assert "sandbox_available" in data
    bridge.controller.state["sandbox"] = True
    assert c.get("/api/state", headers=h).json()["sandbox"] is True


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


def test_skill_folder_pick_uses_native_dialog(monkeypatch, client) -> None:
    from codingagent.server import api as api_mod

    c, _bridge = client
    h = {"X-API-Token": "secret-token"}
    prompts: list[str] = []

    def fake_pick(prompt: str = "选择工作区文件夹") -> str:
        prompts.append(prompt)
        return "/tmp/skill-dir"

    monkeypatch.setattr(api_mod, "pick_native_folder", fake_pick)
    assert c.post("/api/skills/pick", headers=h).json() == {"path": "/tmp/skill-dir"}
    assert prompts == ["选择技能目录（需包含 SKILL.md）"]

    monkeypatch.setattr(api_mod, "pick_native_folder", lambda prompt="": None)
    assert c.post("/api/skills/pick", headers=h).json() == {"path": None}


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


def test_model_key_endpoint_can_save_model_and_base_url_together(client) -> None:
    # 一次保存同时落模型、base_url、Key，避免设置页只存 Key 丢模型。
    c, bridge = client
    h = {"X-API-Token": "secret-token"}
    r = c.put(
        "/api/model/key",
        headers=h,
        json={"model": "saved-via-key-endpoint", "base_url": "https://gw2", "effort": "low"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["resolved_model"] == "saved-via-key-endpoint"
    s = bridge.controller.settings
    assert s.model == "saved-via-key-endpoint"
    assert s.base_url == "https://gw2"
    assert s.effort == "low"

    bridge.running = True
    assert c.put("/api/model/key", headers=h, json={"model": "x"}).status_code == 409
    bridge.running = False
    # 只更新 base_url（不带 model）不应报错也不应清空模型。
    r2 = c.put("/api/model/key", headers=h, json={"base_url": "https://gw3"})
    assert r2.status_code == 200
    assert bridge.controller.settings.model == "saved-via-key-endpoint"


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


# -- 运维连接管理端点 -------------------------------------------------------

def test_connections_require_auth(client) -> None:
    c, _ = client
    assert c.get("/api/connections").status_code == 401


def test_connection_crud_and_redaction(client) -> None:
    c, _ = client
    h = {"X-API-Token": "secret-token"}

    # 初始为空，但返回类型清单与默认端口。
    r = c.get("/api/connections", headers=h)
    assert r.status_code == 200
    assert r.json()["connections"] == []
    assert "redis" in r.json()["kinds"]
    assert r.json()["default_ports"]["mysql"] == 3306

    # 创建（含密码与 extra 密钥）。
    r = c.post(
        "/api/connections",
        headers=h,
        json={
            "kind": "redis",
            "name": "prod-redis",
            "host": "10.0.3.22",
            "port": 6379,
            "password": "p@ss",
            "extra": {"api_key": "abc123", "db": 0},
        },
    )
    assert r.status_code == 200
    created = r.json()["connection"]
    cid = created["id"]
    assert "password" not in created
    assert created["has_password"] is True
    assert created["extra"]["api_key"] == "***"
    assert created["extra"]["db"] == 0

    # 列表能查到且同样脱敏。
    listed = c.get("/api/connections", headers=h).json()["connections"]
    assert len(listed) == 1 and listed[0]["id"] == cid

    # 按类型过滤。
    assert c.get("/api/connections?kind=ssh", headers=h).json()["connections"] == []
    assert len(c.get("/api/connections?kind=redis", headers=h).json()["connections"]) == 1

    # 更新：空密码保持原密码，修改 host 生效。
    r = c.put(f"/api/connections/{cid}", headers=h, json={"host": "10.0.3.99", "password": ""})
    assert r.status_code == 200
    assert r.json()["connection"]["host"] == "10.0.3.99"
    assert r.json()["connection"]["has_password"] is True

    # 更新不存在的 id。
    assert c.put("/api/connections/nope", headers=h, json={"host": "x"}).status_code == 404

    # 非法类型。
    bad = c.post("/api/connections", headers=h, json={"kind": "oracle", "name": "x"})
    assert bad.status_code == 400

    # 删除。
    assert c.delete(f"/api/connections/{cid}", headers=h).status_code == 200
    assert c.delete(f"/api/connections/{cid}", headers=h).status_code == 404


def test_connection_probe_failure_is_200_payload(client) -> None:
    # 试连不可达目标不抛 5xx，而是结构化错误，供表单内联展示。
    c, _ = client
    h = {"X-API-Token": "secret-token"}
    r = c.post(
        "/api/connections/test",
        headers=h,
        json={"kind": "redis", "name": "probe", "host": "127.0.0.1", "port": 1},
    )
    assert r.status_code == 200
    assert r.json()["ok"] is False
    assert r.json()["error"]


def test_connection_test_saved_404(client) -> None:
    c, _ = client
    h = {"X-API-Token": "secret-token"}
    assert c.post("/api/connections/missing/test", headers=h).status_code == 404


# -- 模型档案 / MCP / Skills / 压缩 -----------------------------------------

def test_model_profiles_crud(client) -> None:
    c, _ = client
    h = {"X-API-Token": "secret-token"}
    assert c.get("/api/model-profiles", headers=h).json()["profiles"] == []

    r = c.post("/api/model-profiles", headers=h, json={
        "name": "火山", "model": "ark-latest", "base_url": "https://ark.example/v1",
        "api_key": "sk-secret", "effort": "high",
    })
    assert r.status_code == 200
    pid = r.json()["profile"]["id"]
    # 回显脱敏，不带明文 key
    assert "api_key" not in r.json()["profile"]
    assert r.json()["profile"]["has_key"] is True

    # 缺模型名报错
    assert c.post("/api/model-profiles", headers=h, json={"name": "x", "model": ""}).status_code == 400

    # 更新（空 key 保持原值）
    r = c.put(f"/api/model-profiles/{pid}", headers=h, json={"name": "火山引擎"})
    assert r.status_code == 200 and r.json()["profile"]["name"] == "火山引擎"

    # 激活
    assert c.post(f"/api/model-profiles/{pid}/activate", headers=h).status_code == 200
    assert c.get("/api/model-profiles", headers=h).json()["active_id"] == pid

    # 删除
    assert c.delete(f"/api/model-profiles/{pid}", headers=h).status_code == 200
    assert c.delete("/api/model-profiles/nope", headers=h).status_code == 404


def test_mcp_servers_crud(client) -> None:
    c, _ = client
    h = {"X-API-Token": "secret-token"}
    # 初始为空但结构完整
    assert c.get("/api/mcp", headers=h).json()["servers"] == []

    # 非法配置（缺 command/url）应 400
    bad = c.post("/api/mcp", headers=h, json={"name": "bad", "config": {"timeout": 10}})
    assert bad.status_code == 400

    r = c.post("/api/mcp", headers=h, json={
        "name": "fetch-server",
        "config": {"url": "https://mcp.example/sse", "timeout": 30},
    })
    assert r.status_code == 200
    assert c.get("/api/mcp", headers=h).json()["servers"][0]["transport"] == "http"

    # 重名报错
    dup = c.post("/api/mcp", headers=h, json={"name": "fetch-server", "config": {"url": "https://x"}})
    assert dup.status_code == 400

    assert c.post("/api/mcp/fetch-server/restart", headers=h).status_code == 200
    assert c.delete("/api/mcp/fetch-server", headers=h).status_code == 200
    assert c.delete("/api/mcp/fetch-server", headers=h).status_code == 404


def test_skills_list_and_lifecycle(client) -> None:
    c, ctrl = client
    h = {"X-API-Token": "secret-token"}
    listed = c.get("/api/skills", headers=h).json()["skills"]
    assert any(s["name"] == "demo" for s in listed)

    detail = c.get("/api/skills/demo", headers=h)
    assert detail.status_code == 200 and detail.json()["name"] == "demo"
    assert c.get("/api/skills/missing", headers=h).status_code == 404

    # 安装（stub 用目录名）
    r = c.post("/api/skills/install", headers=h, json={"source": "/tmp/my-skill"})
    assert r.status_code == 200 and r.json()["name"] == "my-skill"

    assert c.delete("/api/skills/my-skill", headers=h).status_code == 200
    assert c.delete("/api/skills/my-skill", headers=h).status_code == 404


def test_session_compaction(client) -> None:
    c, _ = client
    h = {"X-API-Token": "secret-token"}
    assert c.get("/api/session/tokens", headers=h).json()["tokens"] == 12345
    r = c.post("/api/session/compact", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["before_tokens"] == 12345
    assert body["after_tokens"] < body["before_tokens"]
    assert body["ok"] is True


def test_usage_stats(client) -> None:
    c, _ = client
    h = {"X-API-Token": "secret-token"}
    body = c.get("/api/usage", headers=h).json()
    assert body["total"]["total_tokens"] == 15
    assert body["total"]["input_tokens"] == 10
    assert "projects" not in body
