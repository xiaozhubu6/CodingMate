"""Skills 面板：列出当前工作区可用的 skills。"""

from __future__ import annotations

import flet as ft

from codingagent.ui.panels import Panel
from codingagent.ui.theme import ACCENT_SOFT, BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import card, pill, section_title


class SkillsPanel(Panel):
    id = "skills"

    def __init__(self, app):
        self._body = ft.ListView(expand=True, padding=16, spacing=10)
        super().__init__(app)

    def build(self) -> ft.Control:
        toolbar = ft.Container(
            content=ft.Row(
                [
                    ft.Text("Skills", size=13, weight=ft.FontWeight.W_600),
                    ft.Text(
                        "来自工作区与已启用插件",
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
        skills = self.app.controller.skills
        plugins = self.app.controller.plugins
        if plugins:
            names = ", ".join(p.name for p in plugins)
            self._body.controls.append(
                ft.Row(
                    [
                        section_title("已启用插件"),
                        ft.Text(names, size=11.5, color=MUTED, no_wrap=True,
                                overflow=ft.TextOverflow.ELLIPSIS),
                    ],
                    spacing=10,
                )
            )
        if not skills:
            self._body.controls.append(
                ft.Text("没有发现 skills", size=12, color=FAINT)
            )
            self.app.refresh()
            return
        for skill in sorted(skills.values(), key=lambda s: s.name.lower()):
            self._body.controls.append(
                card(
                    ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.Text(skill.name, size=13, weight=ft.FontWeight.W_600),
                                    pill("skill", color="#1d4ed8", bg=ACCENT_SOFT),
                                ],
                                spacing=8,
                            ),
                            ft.Text(
                                skill.description or "（无描述）",
                                size=12,
                                color=MUTED,
                            ),
                            ft.Text(
                                str(skill.path),
                                size=11,
                                color=FAINT,
                                selectable=True,
                                no_wrap=True,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                        ],
                        spacing=6,
                    ),
                    radius=8,
                )
            )
        self.app.refresh()
