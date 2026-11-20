"""用量面板：当前会话 token 明细 + 最近会话消耗表。"""

from __future__ import annotations

import time
from typing import Any

import flet as ft

from codingagent.ui.panels import Panel
from codingagent.ui.theme import ACCENT_SOFT, BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import card, section_title

MAX_SESSIONS = 30


class UsagePanel(Panel):
    id = "usage"

    def __init__(self, app):
        self._body = ft.ListView(expand=True, padding=16, spacing=12)
        super().__init__(app)

    def build(self) -> ft.Control:
        toolbar = ft.Container(
            content=ft.Row(
                [
                    ft.Text("用量", size=13, weight=ft.FontWeight.W_600),
                    ft.Text("当前工作区", size=12, color=FAINT),
                ],
                spacing=10,
            ),
            padding=ft.Padding.symmetric(horizontal=16, vertical=10),
            border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)),
        )
        return ft.Column(
            [
                toolbar,
                ft.Container(
                    content=self._body,
                    expand=True,
                    bgcolor="#f8fafc",
                ),
            ],
            spacing=0,
            expand=True,
        )

    def refresh(self) -> None:
        self._body.controls.clear()
        self._body.controls.extend(self._current_cards())
        self._body.controls.append(section_title("最近会话"))
        self._body.controls.append(ft.Text("加载中…", size=12, color=FAINT))
        self.app.refresh()

        def worker() -> None:
            rows = self._session_rows()
            # 保留前两张卡，替换“加载中”
            self._body.controls = [*self._current_cards(), section_title("最近会话"), *rows]
            self.app.refresh()

        self.app.page.run_thread(worker)

    def _current_cards(self) -> list[ft.Control]:
        usage = self.app.controller.session.usage
        title = self.app.controller.session.title or "当前会话"
        current = card(
            ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text("当前会话", size=13, weight=ft.FontWeight.W_600),
                            ft.Text(
                                title,
                                size=12,
                                color=FAINT,
                                no_wrap=True,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                        ],
                        spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Row(
                        [
                            self._stat("输入", usage.input_tokens),
                            self._stat("输出", usage.output_tokens),
                            self._stat("缓存读", usage.cache_read_input_tokens),
                            self._stat("缓存写", usage.cache_creation_input_tokens),
                        ],
                        spacing=24,
                    ),
                ],
                spacing=12,
            ),
            radius=8,
        )
        note = ft.Text(
            "token 统计来自会话累计；费用估算依赖具体模型定价，暂不显示。",
            size=11,
            color=FAINT,
        )
        return [current, note]

    def _stat(self, label: str, value: int) -> ft.Control:
        return ft.Column(
            [
                ft.Text(f"{value:,}", size=18, weight=ft.FontWeight.W_600, color=TEXT),
                ft.Text(label, size=11, color=MUTED),
            ],
            spacing=0,
        )

    def _session_rows(self) -> list[ft.Control]:
        rows: list[ft.Control] = []
        metas = self.app.controller.list_sessions()[:MAX_SESSIONS]
        store = self.app.controller.store
        workspace = self.app.controller.workspace
        for meta in metas:
            sid = meta.get("id", "")
            usage = None
            try:
                session = store.load(workspace, sid)
                if session is not None:
                    usage = session.usage
            except Exception:
                usage = None
            title = meta.get("title") or "新会话"
            when = time.strftime(
                "%m-%d %H:%M", time.localtime(meta.get("created_at", 0))
            )
            u = usage if usage is not None else None
            row = ft.Row(
                [
                    ft.Container(
                        content=ft.Text(title, size=12.5, color=TEXT),
                        expand=True,
                    ),
                    ft.Text(
                        f"输入 {u.input_tokens:,}" if u else "—",
                        size=11.5,
                        color=MUTED,
                        font_family="monospace",
                    ),
                    ft.Text(
                        f"输出 {u.output_tokens:,}" if u else "",
                        size=11.5,
                        color=MUTED,
                        font_family="monospace",
                    ),
                    ft.Text(when, size=11.5, color=FAINT, width=90, text_align=ft.TextAlign.RIGHT),
                ],
                spacing=10,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
            rows.append(
                ft.Container(
                    content=row,
                    padding=ft.Padding.symmetric(horizontal=12, vertical=10),
                    border=ft.Border.only(
                        bottom=ft.BorderSide(1, "#f1f5f9")
                    ),
                    bgcolor="#ffffff",
                )
            )
        if not rows:
            rows.append(ft.Text("暂无历史会话", size=12, color=FAINT))
        return [ft.Container(
            content=ft.Column(rows, spacing=0),
            border=ft.Border.all(1, BORDER),
            border_radius=10,
            bgcolor="#ffffff",
        )]
