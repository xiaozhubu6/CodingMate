from __future__ import annotations

from codingagent.security.bash_check import check_command
from codingagent.security.policy import (
    FULL_ACCESS,
    READ_ONLY,
    WORKSPACE_WRITE,
    ApprovalMemory,
    Policy,
)
from codingagent.tools.base import BaseTool, ToolResult


class ReadTool(BaseTool):
    name = "Read"
    read_only = True


class WriteTool(BaseTool):
    name = "Write"
    read_only = False


def test_read_only_mode_allows_reads_and_denies_writes() -> None:
    policy = Policy(mode=READ_ONLY)
    assert policy.authorize(ReadTool(), {}).kind == "allow"
    assert policy.authorize(WriteTool(), {}).kind == "deny"


def test_workspace_write_asks_for_writes() -> None:
    policy = Policy(mode=WORKSPACE_WRITE)
    assert policy.authorize(ReadTool(), {}).kind == "allow"
    assert policy.authorize(WriteTool(), {}).kind == "ask"


def test_full_access_allows_everything() -> None:
    policy = Policy(mode=FULL_ACCESS)
    assert policy.authorize(WriteTool(), {}).kind == "allow"


def test_explicit_deny_rule_wins() -> None:
    policy = Policy(mode=FULL_ACCESS, rules={"Write": "deny"})
    assert policy.authorize(WriteTool(), {}).kind == "deny"


def test_session_approval_memory() -> None:
    memory = ApprovalMemory()
    memory.remember("Write")
    policy = Policy(mode=READ_ONLY, approvals=memory)
    assert policy.authorize(WriteTool(), {}).kind == "allow"


def test_session_approval_is_scoped_by_action() -> None:
    """Browser 等按 action 区分：允许 click 不应放行 eval。"""

    class BrowserLike(BaseTool):
        name = "Browser"
        read_only = False

        def read_only_for(self, args):
            return str(args.get("action", "")) in {"status", "snapshot"}

    memory = ApprovalMemory()
    memory.remember("Browser", "click")
    policy = Policy(mode=WORKSPACE_WRITE, approvals=memory)
    tool = BrowserLike()
    assert policy.authorize(tool, {"action": "click"}).kind == "allow"
    assert policy.authorize(tool, {"action": "eval"}).kind == "ask"


def test_tool_veto_blocks_before_asking() -> None:
    class Dangerous(BaseTool):
        name = "Bash"
        read_only = False

        def validate(self, args):
            return "bad command"

    assert Policy(mode=WORKSPACE_WRITE).authorize(Dangerous(), {}).kind == "deny"


def test_per_call_read_only_classification() -> None:
    """运维工具按语句内容决定要不要审批，而不是整把工具一刀切。"""

    class Sql(BaseTool):
        name = "OpsSql"
        read_only = False

        def read_only_for(self, args):
            return str(args.get("sql", "")).strip().upper().startswith("SELECT")

    write = Sql()
    assert Policy(mode=WORKSPACE_WRITE).authorize(write, {"sql": "SELECT 1"}).kind == "allow"
    assert Policy(mode=WORKSPACE_WRITE).authorize(write, {"sql": "DELETE FROM t"}).kind == "ask"
    assert Policy(mode=READ_ONLY).authorize(write, {"sql": "SELECT 1"}).kind == "allow"
    assert Policy(mode=READ_ONLY).authorize(write, {"sql": "DELETE FROM t"}).kind == "deny"


def test_bash_check_catches_obvious_disasters() -> None:
    assert check_command("rm -rf /") is not None
    assert check_command("sudo apt install x") is not None
    assert check_command("ls -la") is None
