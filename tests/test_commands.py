from __future__ import annotations

from pathlib import Path

from codingagent.app.commands import CommandRegistry
from codingagent.app.controller import AgentController
from codingagent.app.settings import Settings
from codingagent.models import Block, Message


def registry(tmp_path: Path) -> CommandRegistry:
    controller = AgentController(
        Settings(workspace=str(tmp_path), config_path=str(tmp_path / "config.json"))
    )
    return CommandRegistry(controller)


def test_help_lists_commands(tmp_path: Path) -> None:
    result = registry(tmp_path).run("/help")
    assert result is not None
    assert "/compact" in result.text
    assert "/skills" in result.text


def test_unknown_command_is_reported(tmp_path: Path) -> None:
    result = registry(tmp_path).run("/nope")
    assert result is not None
    assert not result.ok


def test_reserved_command_says_not_implemented(tmp_path: Path) -> None:
    result = registry(tmp_path).run("/plan")
    assert result is not None
    assert "尚未实现" in result.text


def test_init_creates_memory_file(tmp_path: Path) -> None:
    result = registry(tmp_path).run("/init")
    assert result is not None
    assert result.ok
    assert (tmp_path / "CLAUDE.md").exists()


def test_plain_text_is_not_a_command(tmp_path: Path) -> None:
    assert registry(tmp_path).run("hello") is None


def test_compact_reports_changed_blocks(tmp_path: Path) -> None:
    reg = registry(tmp_path)
    reg.session.messages = [
        Message.tool_results([Block.tool_result_block(f"c{i}", "x" * 100)])
        for i in range(10)
    ]
    result = reg.run("/compact")
    assert result is not None
    assert "2" in result.text


def test_mcp_reports_missing_config(tmp_path: Path) -> None:
    result = registry(tmp_path).run("/mcp")
    assert result is not None
    assert "mcp.json" in result.text


def test_share_and_import_roundtrip(tmp_path: Path) -> None:
    reg = registry(tmp_path)
    reg.session.title = "要共享的会话"
    reg.session.messages = [Message.user_text("上下文内容")]

    shared = reg.run("/share bundle.jsonl")
    assert shared is not None and shared.ok
    bundle = tmp_path / "bundle.jsonl"
    assert bundle.is_file()

    imported = reg.run("/import bundle.jsonl")
    assert imported is not None and imported.ok
    assert reg.session.title == "要共享的会话"
    assert reg.session.messages[0].text() == "上下文内容"


def test_import_missing_file_is_reported(tmp_path: Path) -> None:
    result = registry(tmp_path).run("/import nope.jsonl")
    assert result is not None and not result.ok


def test_skills_reports_empty_state(tmp_path: Path) -> None:
    result = registry(tmp_path).run("/skills")
    assert result is not None
    assert "没有技能" in result.text


def test_model_switch_persists(tmp_path: Path) -> None:
    reg = registry(tmp_path)
    result = reg.run("/model qwen3-max")
    assert result is not None and result.ok
    assert reg.settings.model == "qwen3-max"
    assert reg.settings.resolved_model == "qwen3-max"
    assert (tmp_path / "config.json").exists()


def test_model_switch_updates_model_only(tmp_path: Path) -> None:
    reg = registry(tmp_path)
    result = reg.run("/model qwen3-max")
    assert result.ok
    assert reg.settings.model == "qwen3-max"
    assert reg.settings.resolved_model == "qwen3-max"


def test_cost_includes_dollars(tmp_path: Path) -> None:
    from codingagent.models import Usage

    reg = registry(tmp_path)
    reg.settings.model = "claude-opus-5-5"  # a model present in the static price table
    reg.session.usage = Usage(input_tokens=1000, output_tokens=1000)
    result = reg.run("/cost")
    assert "成本估算：$" in result.text


def test_effort_switch_validates(tmp_path: Path) -> None:
    reg = registry(tmp_path)
    assert reg.run("/effort xhigh").ok
    assert reg.settings.effort == "xhigh"
    assert not reg.run("/effort turbo").ok


def test_permissions_rules_roundtrip(tmp_path: Path) -> None:
    reg = registry(tmp_path)
    assert reg.run("/permissions allow Bash").ok
    assert reg.settings.permission_rules["Bash"] == "allow"
    assert reg.controller.policy.rules["Bash"] == "allow"
    listed = reg.run("/permissions list")
    assert "Bash → allow" in listed.text
    assert reg.run("/permissions reset").ok
    assert reg.settings.permission_rules == {}


def test_permissions_rejects_unknown_tool(tmp_path: Path) -> None:
    result = registry(tmp_path).run("/permissions deny NotATool")
    assert not result.ok


def test_config_hides_the_key(tmp_path: Path) -> None:
    reg = registry(tmp_path)
    reg.settings.api_key = "sk-ant-secret-value-1234567890"
    result = reg.run("/config")
    assert "sk-ant-secret" not in result.text
    assert "已设置" in result.text


def test_context_reports_estimate(tmp_path: Path) -> None:
    result = registry(tmp_path).run("/context")
    assert "估算" in result.text
    assert "模型窗口" in result.text


def test_history_lists_messages(tmp_path: Path) -> None:
    reg = registry(tmp_path)
    reg.session.messages = [Message.user_text("修 bug"), Message(role="assistant", blocks=[Block(type="text", text="好的")])]
    result = reg.run("/history 5")
    assert "用户：修 bug" in result.text
    assert "助手：好的" in result.text


def test_commit_requires_a_message(tmp_path: Path) -> None:
    result = registry(tmp_path).run("/commit")
    assert not result.ok


def test_sessions_rename_resume_and_export(tmp_path: Path) -> None:
    reg = registry(tmp_path)
    first = reg.controller.session
    reg.controller.store.save(first)
    second = reg.controller.new_session()

    listed = reg.run("/sessions")
    assert first.id in listed.text
    assert second.id in listed.text

    assert reg.run("/rename 我的会话").action == "reload"
    assert reg.controller.session.title == "我的会话"

    resumed = reg.run("/resume latest")
    assert resumed.action == "reload"

    exported = reg.run("/export transcript.md")
    assert exported.ok
    assert (tmp_path / "transcript.md").exists()
