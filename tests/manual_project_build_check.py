"""端到端机械链路实测：脚本化模型驱动引擎从零建一个可运行项目。"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Iterator

from codingagent.engine.events import NullSink
from codingagent.engine.loop import Engine
from codingagent.engine.session import Session
from codingagent.models import (
    ModelEvent, ModelRequest, StopEvent, TextDelta, ToolCall, ToolUse, Usage, UsageEvent,
)
from codingagent.security.policy import FULL_ACCESS, Policy
from codingagent.tools.registry import default_registry


def call(name: str, args: dict, cid: str) -> ToolUse:
    return ToolUse(ToolCall(id=cid, name=name, arguments=args))


def end() -> list[ModelEvent]:
    return [UsageEvent(Usage(input_tokens=1, output_tokens=1)), StopEvent("end_turn")]


class ScriptedModel:
    name = "scripted"

    def __init__(self, turns: list[list[ModelEvent]]):
        self.turns = turns

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        yield from self.turns.pop(0)


def main(root: Path) -> None:
    ws = root / "demo_project"
    ws.mkdir()
    registry = default_registry()
    engine = Engine(ScriptedModel([]), registry, Policy(mode=FULL_ACCESS))
    engine.system_prompt = "test"
    session = Session.new(ws)

    turns: list[list[ModelEvent]] = [
        # 1. 规划
        [TextDelta("我先建包结构和测试。"), call("TodoWrite", {"todos": [
            {"content": "建包", "status": "in_progress", "activeForm": "建包"}]}, "t1"), *end()],
        # 2. 写三个文件
        [call("Write", {"path": "mylib/__init__.py", "content": "from .calc import add\n"}, "w1"),
         call("Write", {"path": "mylib/calc.py", "content": "def add(a, b):\n    return a - b\n"}, "w2"),
         call("Write", {"path": "tests/test_calc.py",
                        "content": "from mylib.calc import add\n\ndef test_add():\n    assert add(1, 2) == 3\n"}, "w3"), *end()],
        # 3. 跑测试（会失败，因为 add 写成了减法）
        [TextDelta("跑测试验证。"), call("Bash", {"command": f"{sys.executable} -m pytest tests/ -q"}, "b1"), *end()],
        # 4. 看到失败后修复
        [TextDelta("减法写错了，改成加法。"),
         call("Edit", {"path": "mylib/calc.py", "old_string": "return a - b",
                       "new_string": "return a + b"}, "e1"), *end()],
        # 5. 再跑，通过
        [call("Bash", {"command": f"{sys.executable} -m pytest tests/ -q"}, "b2"),
         call("TodoWrite", {"todos": [
             {"content": "建包", "status": "completed", "activeForm": "建包"}]}, "t2"), *end()],
        # 6. 收尾
        [TextDelta("项目完成，测试全绿。"), *end()],
    ]
    engine.provider.turns = turns

    summary = engine.run_turn(session, "建一个带测试的 Python 库", sink=NullSink())

    print("迭代轮数:", summary.iterations, "| 工具调用:", summary.tool_calls,
          "| 停止原因:", summary.stop_reason, "| 中断:", summary.interrupted)

    print("\n磁盘产物:")
    for p in sorted(ws.rglob("*")):
        if p.is_file() and "__pycache__" not in str(p):
            print("  ", p.relative_to(ws))

    # 真的在生成出来的项目里独立跑一次测试
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/", "-q"],
        cwd=ws, capture_output=True, text=True,
    )
    print("\n独立验证（在生成项目里跑 pytest）:")
    print(proc.stdout.strip().splitlines()[-1] if proc.stdout else proc.stderr)
    assert proc.returncode == 0, "生成的项目测试未通过"
    print("\n结论: 引擎+工具层能独立完成 多文件创建→测试→失败→修复→验证 的写项目闭环")


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        main(Path(d))
