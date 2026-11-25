from __future__ import annotations

import threading
from pathlib import Path

from codingagent.tools.base import ToolContext
from codingagent.tools.misc import (
    ConfigTool,
    ReplTool,
    SendUserMessageTool,
    SleepTool,
    StructuredOutputTool,
)


def test_sleep_respects_cancel(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path, cancel=threading.Event())
    ctx.cancel.set()
    result = SleepTool().execute({"seconds": 5}, ctx)
    assert result.is_error


def test_sleep_caps_at_60_seconds(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    result = SleepTool().execute({"seconds": 999}, ctx)
    assert not result.is_error
    assert "60 秒" in result.output


def test_send_user_message_uses_notify(tmp_path: Path) -> None:
    seen: list[str] = []
    ctx = ToolContext(workspace=tmp_path, notify=seen.append)
    result = SendUserMessageTool().execute({"message": "阶段完成"}, ctx)
    assert not result.is_error
    assert seen == ["阶段完成"]


def test_config_read_and_write(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    empty = ConfigTool().execute({}, ctx)
    assert '"sandbox": false' in empty.output

    updated = ConfigTool().execute({"key": "effort", "value": "low"}, ctx)
    assert not updated.is_error
    assert ctx.state["config"]["effort"] == "low"

    rejected = ConfigTool().execute({"key": "api_key", "value": "x"}, ctx)
    assert rejected.is_error


def test_config_sandbox_writes_top_level_state(tmp_path: Path) -> None:
    # Bash/任务/插件读的是 state["sandbox"]，不是 state["config"]["sandbox"]
    ctx = ToolContext(workspace=tmp_path)
    result = ConfigTool().execute({"key": "sandbox", "value": True}, ctx)
    assert not result.is_error
    assert ctx.state["sandbox"] is True
    assert "sandbox" not in ctx.state.get("config", {})

    view = ConfigTool().execute({}, ctx)
    assert '"sandbox": true' in view.output

    ConfigTool().execute({"key": "effort", "value": "low"}, ctx)
    assert ctx.state["config"]["effort"] == "low"  # 其他键仍走 config 子表


def test_structured_output_accepts_valid_data(tmp_path: Path) -> None:
    spec = {
        "type": "object",
        "required": ["name"],
        "properties": {
            "name": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string"}},
            "level": {"type": "integer", "enum": [1, 2, 3]},
        },
    }
    ctx = ToolContext(workspace=tmp_path)
    ok = StructuredOutputTool().execute(
        {"schema": spec, "data": {"name": "demo", "tags": ["a"], "level": 2}}, ctx
    )
    assert not ok.is_error

    bad_type = StructuredOutputTool().execute(
        {"schema": spec, "data": {"name": 1, "tags": [], "level": 2}}, ctx
    )
    assert bad_type.is_error and "应为 string" in bad_type.output

    missing = StructuredOutputTool().execute({"schema": spec, "data": {}}, ctx)
    assert missing.is_error and "缺少必填字段" in missing.output

    bad_enum = StructuredOutputTool().execute(
        {"schema": spec, "data": {"name": "x", "level": 9}}, ctx
    )
    assert bad_enum.is_error and "允许值" in bad_enum.output


def test_repl_persists_state_between_calls(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    tool = ReplTool()

    tool.execute({"code": "value = 21 * 2"}, ctx)
    result = tool.execute({"code": "value + 1"}, ctx)
    assert "43" in result.output

    text = tool.execute({"code": "print('hello repl')"}, ctx)
    assert "hello repl" in text.output


def test_repl_reports_errors_and_reset(tmp_path: Path) -> None:
    ctx = ToolContext(workspace=tmp_path)
    tool = ReplTool()

    failure = tool.execute({"code": "1 / 0"}, ctx)
    assert failure.is_error
    assert "ZeroDivisionError" in failure.output

    tool.execute({"code": "kept = True"}, ctx)
    tool.execute({"code": "pass", "reset": True}, ctx)
    gone = tool.execute({"code": "kept"}, ctx)
    assert gone.is_error
    assert "NameError" in gone.output
