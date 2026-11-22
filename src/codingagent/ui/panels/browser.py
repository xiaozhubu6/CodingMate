"""浏览器面板。

flet 1.1.2 不带 WebView 控件（需要单独的 flet-webview 包），当前版本先提供
地址栏与「在系统浏览器打开」的占位壳，后续接入内置渲染。
"""

from __future__ import annotations

import webbrowser
from typing import Any

import flet as ft

from codingagent.ui.panels import Panel
from codingagent.ui.theme import BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import empty_hint, icon_btn

QUICK_LINKS = [
    ("GitHub", "https://github.com"),
    ("MDN", "https://developer.mozilla.org"),
    ("Stack Overflow", "https://stackoverflow.com"),
    ("localhost:5173", "http://localhost:5173"),
    ("localhost:8000", "http://localhost:8000"),
]


class BrowserPanel(Panel):
    id = "browser"

    def __init__(self, app):
        self.url_field = ft.TextField(
            hint_text="输入网址…",
            dense=True,
            expand=True,
            on_submit=self._open,
            prefix_icon=ft.Icons.LOCK_OPEN,
        )
        super().__init__(app)

    def build(self) -> ft.Control:
        toolbar = ft.Container(
            content=ft.Row(
                [
                    icon_btn(ft.Icons.ARROW_BACK, "后退", lambda _e: None, size=14),
                    icon_btn(ft.Icons.ARROW_FORWARD, "前进", lambda _e: None, size=14),
                    icon_btn(ft.Icons.REFRESH, "刷新", lambda _e: None, size=14),
                    self.url_field,
                    ft.FilledButton("打开", on_click=self._open),
                    icon_btn(
                        ft.Icons.OPEN_IN_NEW,
                        "在系统浏览器打开",
                        self._open_external,
                        size=14,
                    ),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=16, vertical=10),
            border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)),
        )
        quick = ft.Row(
            [
                ft.TextButton(
                    label,
                    on_click=lambda _e, url=url: self._go(url),
                    style=ft.ButtonStyle(
                        text_style=ft.TextStyle(size=12, font_family=self.app.font_family),
                        padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                    ),
                )
                for label, url in QUICK_LINKS
            ],
            spacing=0,
            wrap=True,
        )
        body = ft.Container(
            content=ft.Column(
                [
                    ft.Container(content=quick, padding=ft.Padding.symmetric(horizontal=12, vertical=8)),
                    ft.Container(
                        content=empty_hint(
                            "内置渲染暂未接入（flet-webview）\n"
                            "输入网址后可在系统浏览器打开"
                        ),
                        expand=True,
                        bgcolor="#f8fafc",
                    ),
                ],
                spacing=0,
                expand=True,
            ),
            expand=True,
        )
        return ft.Column([toolbar, body], spacing=0, expand=True)

    def _open(self, _event: Any) -> None:
        self._go(self.url_field.value or "")

    def _go(self, url: str) -> None:
        url = url.strip()
        if not url:
            return
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        self.url_field.value = url
        self._open_external(None)

    def _open_external(self, _event: Any) -> None:
        url = (self.url_field.value or "").strip()
        if url and url.startswith(("http://", "https://")):
            webbrowser.open(url)
