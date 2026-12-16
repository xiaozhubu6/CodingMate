from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from codingagent.app.paths import attachments_dir
from codingagent.tools.base import ToolContext
from codingagent.tools.browser import (
    RESULT_MARKER,
    BrowserTool,
    _parse_output,
)
from codingagent.tools.registry import default_registry


def ctx(tmp_path: Path) -> ToolContext:
    return ToolContext(workspace=tmp_path)


def test_registry_includes_browser() -> None:
    assert default_registry().get("Browser") is not None


def test_read_only_split_by_action() -> None:
    tool = BrowserTool()
    for action in ("status", "snapshot", "screenshot"):
        assert tool.read_only_for({"action": action}) is True
    for action in ("navigate", "click", "fill", "press", "eval", "handoff"):
        assert tool.read_only_for({"action": action}) is False


def test_validate_required_fields() -> None:
    tool = BrowserTool()
    assert tool.validate({"action": "navigate"}) is not None
    assert tool.validate({"action": "navigate", "url": "ftp://x"}) is not None
    assert tool.validate({"action": "navigate", "url": "https://x.test"}) is None
    assert tool.validate({"action": "click"}) is not None
    assert tool.validate({"action": "click", "selector": "@3"}) is None
    assert tool.validate({"action": "fill", "selector": "input"}) is not None
    assert tool.validate({"action": "press", "selector": "input"}) is not None
    assert tool.validate({"action": "eval"}) is not None
    assert tool.validate({"action": "eval", "js": "1+1"}) is None
    assert tool.validate({"action": "handoff"}) is None
    assert tool.validate({"action": "explode"}) is not None


def test_validate_goal_and_server_name() -> None:
    tool = BrowserTool()
    assert tool.validate({"action": "status", "goal": "x" * 121}) is not None
    assert tool.validate({"action": "status", "server_name": "bad name"}) is not None
    assert tool.validate({"action": "status", "server_name": "a_b-1.2"}) is None


def test_missing_cli_reports_install_hint(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("codingagent.tools.browser.shutil.which", lambda _name: None)
    result = BrowserTool().execute({"action": "status"}, ctx(tmp_path))
    assert result.is_error
    assert "ego-browser" in result.output


def test_successful_call_builds_argv_and_parses_marker(monkeypatch, tmp_path: Path) -> None:
    calls: dict = {}

    def fake_run(argv, **kwargs):
        calls["argv"] = argv
        calls["stdin"] = kwargs.get("input", "")
        return subprocess.CompletedProcess(
            argv, 0, stdout=f"{RESULT_MARKER}" + '{"ok": true, "output": "pong"}\n', stderr=""
        )

    monkeypatch.setattr("codingagent.tools.browser.shutil.which", lambda _name: "/usr/bin/ego-browser")
    monkeypatch.setattr("codingagent.tools.browser.subprocess.run", fake_run)

    result = BrowserTool().execute(
        {"action": "navigate", "goal": "查订单", "url": "https://example.test"}, ctx(tmp_path)
    )
    assert not result.is_error
    assert "pong" in result.output
    assert calls["argv"] == ["ego-browser", "nodejs"]
    # 动作、目标网址、空间名都进了包装脚本
    assert '"navigate"' in calls["stdin"]
    assert "https://example.test" in calls["stdin"]
    assert "查订单" in calls["stdin"]


def test_named_server_adds_flag(monkeypatch, tmp_path: Path) -> None:
    seen: dict = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = argv
        return subprocess.CompletedProcess(
            argv, 0, stdout=f'{RESULT_MARKER}{{"ok": true, "output": ""}}\n', stderr=""
        )

    monkeypatch.setattr("codingagent.tools.browser.shutil.which", lambda _name: "/usr/bin/ego-browser")
    monkeypatch.setattr("codingagent.tools.browser.subprocess.run", fake_run)

    BrowserTool().execute(
        {"action": "status", "server_name": "app-a"}, ctx(tmp_path)
    )
    assert seen["argv"] == ["ego-browser", "--ego-server-name=app-a", "nodejs"]


def test_click_is_a_write_and_passes_selector(monkeypatch, tmp_path: Path) -> None:
    seen: dict = {}

    def fake_run(argv, **kwargs):
        seen["stdin"] = kwargs.get("input", "")
        return subprocess.CompletedProcess(
            argv, 0, stdout=f'{RESULT_MARKER}{{"ok": true, "output": "已点击 @5"}}\n', stderr=""
        )

    monkeypatch.setattr("codingagent.tools.browser.shutil.which", lambda _name: "/usr/bin/ego-browser")
    monkeypatch.setattr("codingagent.tools.browser.subprocess.run", fake_run)

    result = BrowserTool().execute(
        {"action": "click", "selector": "@5", "label": "提交订单"}, ctx(tmp_path)
    )
    assert not result.is_error
    assert "@5" in seen["stdin"]
    assert "提交订单" in seen["stdin"]


def test_marker_missing_is_error(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("codingagent.tools.browser.shutil.which", lambda _name: "/usr/bin/ego-browser")
    monkeypatch.setattr(
        "codingagent.tools.browser.subprocess.run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 1, stdout="", stderr="boom"),
    )
    result = BrowserTool().execute({"action": "status"}, ctx(tmp_path))
    assert result.is_error
    assert "boom" in result.output


def test_marker_is_read_from_stderr(monkeypatch, tmp_path: Path) -> None:
    # ego-browser 的 console.log 实际写到 stderr 而非 stdout。
    monkeypatch.setattr("codingagent.tools.browser.shutil.which", lambda _name: "/usr/bin/ego-browser")
    monkeypatch.setattr(
        "codingagent.tools.browser.subprocess.run",
        lambda *a, **k: subprocess.CompletedProcess(
            a[0], 0, stdout="", stderr=f'{RESULT_MARKER}{{"ok": true, "output": "ok"}}\n'
        ),
    )
    result = BrowserTool().execute({"action": "status"}, ctx(tmp_path))
    assert not result.is_error
    assert "ok" in result.output


def test_browser_side_failure_is_error(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("codingagent.tools.browser.shutil.which", lambda _name: "/usr/bin/ego-browser")
    monkeypatch.setattr(
        "codingagent.tools.browser.subprocess.run",
        lambda *a, **k: subprocess.CompletedProcess(
            a[0], 0, stdout=f'{RESULT_MARKER}{{"ok": false, "error": "EGO_PAGE_UNRESPONSIVE"}}\n', stderr=""
        ),
    )
    result = BrowserTool().execute({"action": "snapshot"}, ctx(tmp_path))
    assert result.is_error
    assert "EGO_PAGE_UNRESPONSIVE" in result.output


def test_timeout_is_error(monkeypatch, tmp_path: Path) -> None:
    def boom(*_a, **_k):
        raise subprocess.TimeoutExpired("ego-browser", 1)

    monkeypatch.setattr("codingagent.tools.browser.shutil.which", lambda _name: "/usr/bin/ego-browser")
    monkeypatch.setattr("codingagent.tools.browser.subprocess.run", boom)
    result = BrowserTool().execute({"action": "status"}, ctx(tmp_path))
    assert result.is_error
    assert "超时" in result.output


def test_screenshot_writes_under_config_home(monkeypatch, tmp_path: Path) -> None:
    seen: dict = {}

    def fake_run(argv, **kwargs):
        seen["stdin"] = kwargs.get("input", "")
        return subprocess.CompletedProcess(
            argv, 0, stdout=f'{RESULT_MARKER}{{"ok": true, "output": "截图已保存"}}\n', stderr=""
        )

    monkeypatch.setattr("codingagent.tools.browser.shutil.which", lambda _name: "/usr/bin/ego-browser")
    monkeypatch.setattr("codingagent.tools.browser.subprocess.run", fake_run)

    BrowserTool().execute({"action": "screenshot", "full_page": True}, ctx(tmp_path))
    assert str(attachments_dir()) in seen["stdin"]
    assert "ego-" in seen["stdin"]


def test_parse_output_takes_last_marker_line() -> None:
    payload = '{"ok": true, "output": "x"}'
    assert _parse_output(f"noise\n{RESULT_MARKER}{payload}\n") == {"ok": True, "output": "x"}
    assert _parse_output("no marker here") is None


def test_bridge_marks_read_only_per_action() -> None:
    # bridge 用真实注册表给 tool_start 事件计算只读标记（Stub 无 registry 时返回 False）。
    from codingagent.server.bridge import ServerBridge
    from codingagent.tools.registry import default_registry

    class _Controller:
        registry = default_registry()

    bridge = ServerBridge(_Controller())
    assert bridge.tool_is_read_only("Browser", {"action": "navigate"}) is False
    assert bridge.tool_is_read_only("Browser", {"action": "snapshot"}) is True
    assert bridge.tool_is_read_only("Browser", {"action": "click"}) is False
    assert bridge.tool_is_read_only("Browser", {"action": "eval"}) is False
    # 未知工具与无注册表的 Stub 都安全地按写处理
    assert bridge.tool_is_read_only("Nope", {}) is False

    class _Stub:
        pass

    assert ServerBridge(_Stub()).tool_is_read_only("Browser", {"action": "snapshot"}) is False


def test_registry_spec_is_strict_and_complete() -> None:
    spec = next(s for s in default_registry().specs() if s["name"] == "Browser")
    assert spec["strict"] is True
    assert spec["input_schema"]["additionalProperties"] is False
    assert "action" in spec["input_schema"]["required"]
    enum = spec["input_schema"]["properties"]["action"]["enum"]
    assert set(enum) == {"status", "snapshot", "navigate", "screenshot", "click", "fill", "press", "eval", "handoff"}
