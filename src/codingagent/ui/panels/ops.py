"""运维面板占位壳：SSH / 数据库 / Redis / ES / Docker。

后端尚未提供这些模块的接口，先按原型搭好外壳与说明，接口就绪后填充。
"""

from __future__ import annotations

from typing import Any

import flet as ft

from codingagent.ui.panels import Panel
from codingagent.ui.theme import BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import empty_hint

OPS_META = {
    "ssh": ("SSH", "连接远端主机、多会话终端。连接管理待后端接入。"),
    "database": ("数据库", "MySQL / PostgreSQL 连接、表结构与查询。待后端接入。"),
    "redis": ("Redis", "连接实例、键浏览与命令执行。待后端接入。"),
    "es": ("ES", "Elasticsearch 索引浏览与查询。待后端接入。"),
    "docker": ("Docker", "容器与镜像管理。待后端接入。"),
}


class OpsPanel(Panel):
    id = "ops"

    def __init__(self, app, kind: str = "ssh"):
        self.kind = kind
        super().__init__(app)

    def build(self) -> ft.Control:
        label, description = OPS_META.get(self.kind, (self.kind, ""))
        toolbar = ft.Container(
            content=ft.Row(
                [
                    ft.Text(label, size=13, weight=ft.FontWeight.W_600),
                    ft.Text(description, size=12, color=FAINT),
                ],
                spacing=10,
            ),
            padding=ft.Padding.symmetric(horizontal=16, vertical=10),
            border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)),
        )
        body = ft.Container(
            content=empty_hint(f"{label} 模块待后端接入"),
            expand=True,
            bgcolor="#f8fafc",
        )
        return ft.Column([toolbar, body], spacing=0, expand=True)
