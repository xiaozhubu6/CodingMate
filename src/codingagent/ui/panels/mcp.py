"""MCP 面板：配置的 server、运行状态与已注册工具。"""

from __future__ import annotations

import flet as ft

from codingagent.engine.mcp_client import load_mcp_config
from codingagent.ui.panels import Panel
from codingagent.ui.theme import BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import card, section_title, status_pill


class McpPanel(Panel):
    id = "mcp"

    def __init__(self, app):
        self._body = ft.ListView(expand=True, padding=16, spacing=10)
        super().__init__(app)

    def build(self) -> ft.Control:
        toolbar = ft.Container(
            content=ft.Row(
                [
                    ft.Text("MCP", size=13, weight=ft.FontWeight.W_600),
                    ft.Text(
                        "配置：~/.codingagent/mcp.json 与工作区 .codingagent/mcp.json",
                        size=12,
                        color=FAINT,
                    ),
                ],
                spacing=10,
            ),
            padding=ft.Padding.symmetric(horizontal=16, vertical=10),
            border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)),
        )
        return ft.Column(
            [
                toolbar,
                ft.Container(content=self._body, expand=True, bgcolor="#f8fafc"),
            ],
            spacing=0,
            expand=True,
        )

    def refresh(self) -> None:
        self._body.controls.clear()
        workspace = self.app.controller.workspace
        servers, problems = load_mcp_config(workspace)

        errors = list(problems)
        manager = self.app.controller.mcp
        if manager is not None:
            errors.extend(manager.errors)

        if errors:
            self._body.controls.append(section_title("问题"))
            for error in errors:
                self._body.controls.append(
                    ft.Container(
                        content=ft.Text(error, size=12, color="#b91c1c"),
                        padding=10,
                        border=ft.Border.all(1, "#fecaca"),
                        border_radius=8,
                        bgcolor="#fef2f2",
                    )
                )

        self._body.controls.append(section_title("Servers"))
        if not servers:
            self._body.controls.append(
                ft.Text(
                    "未配置 MCP server。在 mcp.json 里声明后重启生效。",
                    size=12,
                    color=FAINT,
                )
            )
        manager = self.app.controller.mcp
        adapters = manager.adapters() if manager is not None else []
        for server in servers:
            name = server.name
            tool_count = sum(1 for a in adapters if a.server_name == name)
            self._body.controls.append(
                card(
                    ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.Text(name, size=13, weight=ft.FontWeight.W_600),
                                    status_pill(
                                        "已连接" if tool_count > 0 else "未就绪",
                                        "ok" if tool_count > 0 else "neutral",
                                    ),
                                    ft.Text(
                                        f"{tool_count} 个工具",
                                        size=11,
                                        color=FAINT,
                                    ),
                                ],
                                spacing=8,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            ft.Text(
                                f"{server.command} {' '.join(server.args)}".strip(),
                                size=11.5,
                                color=MUTED,
                                font_family="monospace",
                                selectable=True,
                            ),
                        ],
                        spacing=6,
                    ),
                    radius=8,
                )
            )

        self._body.controls.append(section_title("已注册工具"))
        registry = self.app.controller.registry
        mcp_tools = [name for name in registry.names() if name.startswith("mcp__")]
        if not mcp_tools:
            self._body.controls.append(
                ft.Text("暂无 MCP 工具注册", size=12, color=FAINT)
            )
        else:
            self._body.controls.append(
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Text(
                                tool,
                                size=12,
                                color=TEXT,
                                font_family="monospace",
                                selectable=True,
                            )
                            for tool in sorted(mcp_tools)
                        ],
                        spacing=4,
                    ),
                    padding=12,
                    border=ft.Border.all(1, BORDER),
                    border_radius=8,
                    bgcolor="#ffffff",
                )
            )
        self.app.refresh()
