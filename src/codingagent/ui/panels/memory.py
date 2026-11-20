"""记忆面板：查看 MEMORY.md 索引与已写入的记忆文件。"""

from __future__ import annotations

import flet as ft

from codingagent.ui.panels import Panel
from codingagent.ui.theme import BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import card, empty_hint, icon_btn, markdown, pill, section_title


class MemoryPanel(Panel):
    id = "memory"

    def __init__(self, app):
        self._body = ft.ListView(expand=True, padding=16, spacing=10)
        super().__init__(app)

    def build(self) -> ft.Control:
        toolbar = ft.Container(
            content=ft.Row(
                [
                    ft.Text("记忆", size=13, weight=ft.FontWeight.W_600),
                    ft.Text(str(self.app.controller.memory.root), size=11, color=FAINT, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS, expand=True),
                    ft.TextButton("查看索引", on_click=self._show_index),
                    icon_btn(ft.Icons.REFRESH, "刷新", lambda _e: self.refresh(), size=13),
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
        try:
            entries = self.app.controller.memory.entries()
        except Exception as exc:  # noqa: BLE001 - panel must not crash the shell
            self._body.controls.append(ft.Text(f"读取记忆失败：{exc}", size=12, color="#b91c1c"))
            self.app.refresh()
            return
        if not entries:
            self._body.controls.append(
                empty_hint("还没有记忆。让 agent 使用 MemoryWrite 写入偏好或项目约定。")
            )
        groups: dict[str, list] = {}
        for entry in entries:
            groups.setdefault(entry.type or "reference", []).append(entry)
        for kind in sorted(groups):
            self._body.controls.append(section_title(kind))
            for entry in groups[kind]:
                relative = entry.path.relative_to(self.app.controller.memory.root)
                self._body.controls.append(
                    card(
                        ft.Column(
                            [
                                ft.Row(
                                    [
                                        ft.Text(entry.name, size=13, weight=ft.FontWeight.W_600, color=TEXT),
                                        pill(str(relative), size=10),
                                        ft.Container(expand=True),
                                        ft.TextButton(
                                            "查看",
                                            on_click=lambda _e, rel=str(relative): self._show(rel),
                                        ),
                                    ],
                                    spacing=8,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                                ft.Text(entry.description or "（无描述）", size=11.5, color=MUTED),
                            ],
                            spacing=4,
                        ),
                        radius=8,
                    )
                )
        self.app.refresh()

    def _show(self, relative: str) -> None:
        try:
            content = self.app.controller.memory.read(relative)
        except Exception as exc:  # noqa: BLE001
            self.app.notice(str(exc), error=True)
            return
        self._dialog(f"记忆：{relative}", markdown(content))

    def _show_index(self, _event) -> None:
        index = self.app.controller.memory.index_markdown()
        self._dialog("MEMORY.md", markdown(index or "（索引为空）"))

    def _dialog(self, title: str, content: ft.Control) -> None:
        self.page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text(title, size=14),
                content=ft.Container(
                    content=ft.Column([content], scroll=ft.ScrollMode.AUTO),
                    width=620,
                    height=420,
                ),
                actions=[ft.TextButton("关闭", on_click=lambda _e: self.page.pop_dialog())],
            )
        )
        self.app.refresh()
