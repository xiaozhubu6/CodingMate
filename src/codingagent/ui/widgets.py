"""Chat widgets 与通用小组件。"""

from __future__ import annotations

import json
from typing import Any

import flet as ft

from codingagent.models import ToolCall
from codingagent.ui.theme import ACCENT, BORDER, ERR, FAINT, MUTED, OK, TEXT

USER_BG = "#eef2ff"
TOOL_BORDER = "#d0d7de"


def pill(
    text: str,
    *,
    color: str = MUTED,
    bg: str | None = None,
    border: bool = True,
    size: int = 11,
) -> ft.Container:
    """细边框小徽章（Linear 风格）。"""
    return ft.Container(
        content=ft.Text(text, size=size, color=color),
        padding=ft.Padding.symmetric(horizontal=7, vertical=1),
        border_radius=999,
        bgcolor=bg,
        border=ft.Border.all(1, BORDER) if border else None,
    )


def status_pill(text: str, tone: str = "neutral") -> ft.Container:
    color, bg = _PILL_TONES.get(tone, _PILL_TONES["neutral"])
    return pill(text, color=color, bg=bg, border=False)


_PILL_TONES = {
    "ok": (OK, "#f0fdf4"),
    "err": (ERR, "#fef2f2"),
    "warn": ("#b45309", "#fffbeb"),
    "run": ("#2563eb", "#eff6ff"),
    "neutral": (MUTED, "#f8fafc"),
}


def set_status_pill(control: ft.Container, text: str, tone: str = "neutral") -> None:
    color, bg = _PILL_TONES.get(tone, _PILL_TONES["neutral"])
    control.content.value = text
    control.content.color = color
    control.bgcolor = bg


def empty_hint(text: str) -> ft.Container:
    return ft.Container(
        content=ft.Text(text, size=12, color=FAINT),
        alignment=ft.Alignment(0, 0),
        expand=True,
    )


def section_title(text: str) -> ft.Text:
    return ft.Text(text, size=11, color=MUTED, weight=ft.FontWeight.W_600)


class HoverRow:
    """悬停时显示删除按钮的消息行。

    ``payload`` 由调用方保存，删除时用于同步 session 数据。
    """

    def __init__(
        self,
        body: ft.Control,
        *,
        on_delete,
        payload: Any = None,
        indent: float | None = None,
    ):
        self.payload = payload
        self.on_delete = on_delete
        self.delete_btn = ft.IconButton(
            icon=ft.Icons.CLOSE,
            icon_size=13,
            icon_color=FAINT,
            tooltip="删除这条",
            visible=False,
            on_click=self._delete,
        )
        self.container = ft.Container(
            content=ft.Row(
                [self.delete_btn, body],
                spacing=4,
                vertical_alignment=ft.CrossAxisAlignment.START,
            ),
            on_hover=self._hover,
            padding=ft.Padding.symmetric(horizontal=4, vertical=2),
            border_radius=8,
            width=indent,
        )

    def _hover(self, event: ft.HoverEvent) -> None:
        self.delete_btn.visible = event.data == "true"
        if self.container.page:
            self.container.page.update()

    def _delete(self, _event: Any) -> None:
        self.on_delete(self)


def card(
    content: ft.Control,
    *,
    border: str = BORDER,
    bg: str = "#ffffff",
    pad: int = 12,
    radius: int = 10,
) -> ft.Container:
    return ft.Container(
        content=content,
        border=ft.Border.all(1, border),
        border_radius=radius,
        bgcolor=bg,
        padding=pad,
    )


def icon_btn(
    icon: str,
    tooltip: str,
    on_click,
    *,
    size: int = 16,
    color: str = MUTED,
    bg: str | None = None,
) -> ft.IconButton:
    return ft.IconButton(
        icon=icon,
        icon_size=size,
        icon_color=color,
        tooltip=tooltip,
        on_click=on_click,
        style=ft.ButtonStyle(bgcolor=bg) if bg else None,
    )


def markdown(value: str = "") -> ft.Markdown:
    kwargs: dict[str, Any] = {
        "value": value,
        "selectable": True,
        "extension_set": ft.MarkdownExtensionSet.GITHUB_FLAVORED,
    }
    return ft.Markdown(**kwargs)


def user_bubble(text: str) -> ft.Container:
    return ft.Container(
        content=ft.Markdown(value=text, selectable=True),
        bgcolor=USER_BG,
        padding=12,
        border_radius=10,
    )


def thinking_text(value: str = "") -> ft.Text:
    return ft.Text(value, size=12, color="#6b7280", italic=True, selectable=True)


def notice_text(text: str, *, error: bool = False) -> ft.Text:
    return ft.Text(
        text,
        size=12,
        color="#b91c1c" if error else "#6b7280",
        selectable=True,
    )


class ToolCard:
    """One collapsible-ish card per tool call."""

    def __init__(self, call: ToolCall):
        self.call = call
        self.title = ft.Text(call.name, weight=ft.FontWeight.BOLD, size=13)
        self.status = ft.Text("准备中", size=11, color="#6b7280")
        self.arguments = ft.Text(
            json.dumps(call.arguments, ensure_ascii=False, indent=2),
            font_family="monospace",
            size=12,
            selectable=True,
            color="#374151",
        )
        self.result = ft.Text("", font_family="monospace", size=12, selectable=True)
        self.body = ft.Column([self.arguments, self.result], spacing=6, visible=True)
        self.toggle = ft.TextButton("收起", on_click=self._toggle)
        self.container = ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [self.title, self.status, self.toggle],
                        spacing=8,
                        alignment=ft.MainAxisAlignment.START,
                    ),
                    self.body,
                ],
                spacing=6,
            ),
            border=ft.Border.all(1, TOOL_BORDER),
            border_radius=8,
            padding=10,
        )
        self._expanded = True

    def _toggle(self, _event: Any) -> None:
        self._expanded = not self._expanded
        self.body.visible = self._expanded
        self.toggle.content = "收起" if self._expanded else "展开"
        if self.container.page:
            self.container.page.update()

    def set_status(self, text: str, color: str = "#6b7280") -> None:
        self.status.value = text
        self.status.color = color

    def set_result(self, output: str, is_error: bool) -> None:
        shown = output if len(output) <= 4000 else output[:4000] + "\n…[已截断]"
        self.result.value = shown
        self.result.color = "#b91c1c" if is_error else "#111827"
        self.set_status("失败" if is_error else "完成", "#b91c1c" if is_error else "#15803d")
