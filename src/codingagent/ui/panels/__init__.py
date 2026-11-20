"""面板基类与注册表。

每个面板拿到 ``app``（CodingAgentUI 实例），通过它访问 controller /
settings / page，以及调用确认框、设置对话框等公共能力。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import flet as ft

if TYPE_CHECKING:  # pragma: no cover - 仅类型标注，避免循环导入
    from codingagent.ui.app import CodingAgentUI


class Panel:
    id: str = ""

    def __init__(self, app: "CodingAgentUI"):
        self.app = app
        self.content = self.build()

    @property
    def page(self) -> ft.Page:
        return self.app.page

    def build(self) -> ft.Control:
        raise NotImplementedError

    def refresh(self) -> None:
        """面板可见或数据变化时调用，子类按需覆写。"""


def build_panel(pid: str, app: "CodingAgentUI") -> Panel:
    from codingagent.ui.panels import (
        approvals,
        browser,
        env,
        mcp,
        memory,
        ops,
        sessions,
        skills,
        tasks,
        usage,
        workbench,
        workers,
    )

    classes = {
        "workbench": workbench.WorkbenchPanel,
        "sessions": sessions.SessionsPanel,
        "tasks": tasks.TasksPanel,
        "workers": workers.WorkersPanel,
        "memory": memory.MemoryPanel,
        "approvals": approvals.ApprovalsPanel,
        "browser": browser.BrowserPanel,
        "ssh": ops.OpsPanel,
        "database": ops.OpsPanel,
        "redis": ops.OpsPanel,
        "es": ops.OpsPanel,
        "docker": ops.OpsPanel,
        "mcp": mcp.McpPanel,
        "skills": skills.SkillsPanel,
        "env": env.EnvPanel,
        "usage": usage.UsagePanel,
    }
    cls = classes.get(pid, ops.OpsPanel)
    if cls is ops.OpsPanel:
        return cls(app, kind=pid)
    return cls(app)
