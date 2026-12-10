"""Tool registry."""

from __future__ import annotations

from typing import Any, Iterable

from codingagent.tools.agent import AgentTool
from codingagent.tools.base import Tool
from codingagent.tools.browser import BrowserTool
from codingagent.tools.cron import CronCreateTool, CronDeleteTool, CronListTool
from codingagent.tools.files import EditTool, GlobTool, GrepTool, ReadTool, WriteTool
from codingagent.tools.git import (
    GitBlameTool,
    GitDiffTool,
    GitLogTool,
    GitShowTool,
    GitStatusTool,
)
from codingagent.tools.lsp import LspTool
from codingagent.tools.memory import MemoryReadTool, MemoryWriteTool
from codingagent.tools.misc import (
    ConfigTool,
    ReplTool,
    SendUserMessageTool,
    SleepTool,
    StructuredOutputTool,
)
from codingagent.tools.notebook import NotebookEditTool
from codingagent.tools.ops import (
    OpsDockerTool,
    OpsEsSearchTool,
    OpsRedisTool,
    OpsRemoteExecTool,
    OpsSqlTool,
)
from codingagent.tools.plan import EnterPlanModeTool, ExitPlanModeTool
from codingagent.tools.search import ToolSearchTool
from codingagent.tools.shell import BashTool
from codingagent.tools.tasks import (
    RunTaskPacketTool,
    TaskCreateTool,
    TaskGetTool,
    TaskListTool,
    TaskOutputTool,
    TaskStopTool,
    TaskUpdateTool,
)
from codingagent.tools.todo import TodoWriteTool
from codingagent.tools.web import WebFetchTool, WebSearchTool
from codingagent.tools.workers import (
    TeamCreateTool,
    TeamDeleteTool,
    WorkerAwaitReadyTool,
    WorkerCreateTool,
    WorkerGetTool,
    WorkerObserveCompletionTool,
    WorkerObserveTool,
    WorkerResolveTrustTool,
    WorkerRestartTool,
    WorkerSendPromptTool,
    WorkerTerminateTool,
)


class ToolRegistry:
    def __init__(self, tools: Iterable[Tool]):
        self._tools = {tool.name: tool for tool in tools}

    def add(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def remove(self, name: str) -> None:
        self._tools.pop(name, None)

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def specs(self) -> list[dict[str, Any]]:
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema,
                "strict": True,
                "eager_input_streaming": True,
            }
            for tool in self._tools.values()
        ]


def default_registry() -> ToolRegistry:
    """Only implemented tools are exposed to the model.

    Anything in ``codingagent.tools`` marked reserved stays out of this list
    until it has a real implementation - a registered stub would let the model
    call something that cannot work.
    """
    return ToolRegistry(
        [
            ReadTool(),
            WriteTool(),
            EditTool(),
            GlobTool(),
            GrepTool(),
            BashTool(),
            WebFetchTool(),
            WebSearchTool(),
            TodoWriteTool(),
            ToolSearchTool(),
            NotebookEditTool(),
            AgentTool(),
            EnterPlanModeTool(),
            ExitPlanModeTool(),
            TaskCreateTool(),
            TaskGetTool(),
            TaskListTool(),
            TaskOutputTool(),
            TaskStopTool(),
            TaskUpdateTool(),
            RunTaskPacketTool(),
            SleepTool(),
            SendUserMessageTool(),
            ConfigTool(),
            StructuredOutputTool(),
            ReplTool(),
            LspTool(),
            CronCreateTool(),
            CronListTool(),
            CronDeleteTool(),
            GitStatusTool(),
            GitDiffTool(),
            GitLogTool(),
            GitShowTool(),
            GitBlameTool(),
            MemoryReadTool(),
            MemoryWriteTool(),
            WorkerCreateTool(),
            WorkerGetTool(),
            WorkerObserveTool(),
            WorkerResolveTrustTool(),
            WorkerAwaitReadyTool(),
            WorkerSendPromptTool(),
            WorkerRestartTool(),
            WorkerTerminateTool(),
            WorkerObserveCompletionTool(),
            TeamCreateTool(),
            TeamDeleteTool(),
            OpsSqlTool(),
            OpsRedisTool(),
            OpsEsSearchTool(),
            OpsDockerTool(),
            OpsRemoteExecTool(),
            BrowserTool(),
        ]
    )
