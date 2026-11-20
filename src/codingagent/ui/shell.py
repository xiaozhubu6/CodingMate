"""外壳布局：顶栏 + 左侧导航 + 面板容器 + 状态栏。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import flet as ft

from codingagent.ui.panels import Panel, build_panel
from codingagent.ui.theme import (
    ACCENT,
    ACCENT_SOFT,
    BORDER,
    FAINT,
    MODE_LABELS,
    MUTED,
    NAV_BG,
    OK,
    PANELS,
    TEXT,
)

if TYPE_CHECKING:  # pragma: no cover
    from codingagent.ui.app import CodingAgentUI

APP_NAME = "DevDeck"
NAV_WIDTH = 60


class Shell:
    def __init__(self, app: "CodingAgentUI"):
        self.app = app
        self.panels: dict[str, Panel] = {}
        self.current = "workbench"
        self._nav_buttons: dict[str, ft.Control] = {}
        self._build()

    # -- 构建 --------------------------------------------------------------

    def _build(self) -> None:
        self.workspace_text = ft.Text(
            self._short_workspace(),
            size=11.5,
            color=MUTED,
            font_family="monospace",
            no_wrap=True,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
        self.model_text = ft.Text("", size=11.5, color=MUTED)
        self.mode_dropdown = ft.Dropdown(
            value=self.app.settings.permission_mode,
            width=130,
            dense=True,
            content_padding=ft.Padding.symmetric(horizontal=8, vertical=0),
            options=[
                ft.DropdownOption(value, label) for value, label in MODE_LABELS.items()
            ],
            on_select=self._on_mode_change,
        )
        self.session_dropdown = ft.Dropdown(
            width=190,
            dense=True,
            hint_text="会话",
            content_padding=ft.Padding.symmetric(horizontal=8, vertical=0),
            on_select=self._on_session_select,
        )
        self.usage_pill = ft.Text("", size=11, color=FAINT)

        header = ft.Container(
            content=ft.Row(
                [
                    ft.Text(APP_NAME, size=14, weight=ft.FontWeight.W_700, color=TEXT),
                    ft.Container(
                        content=ft.Text("工作台", size=10.5, color=ACCENT),
                        bgcolor=ACCENT_SOFT,
                        border_radius=999,
                        padding=ft.Padding.symmetric(horizontal=7, vertical=1),
                    ),
                    ft.Container(width=12),
                    self.workspace_text,
                    ft.IconButton(
                        icon=ft.Icons.FOLDER_OPEN,
                        icon_size=15,
                        icon_color=MUTED,
                        tooltip="选择工作区",
                        on_click=self.app.on_pick_workspace,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.EDIT,
                        icon_size=14,
                        icon_color=MUTED,
                        tooltip="手动输入工作区路径",
                        on_click=lambda _e: self.app.on_open_workspace(),
                    ),
                    ft.Container(expand=True),
                    self.model_text,
                    self.session_dropdown,
                    ft.IconButton(
                        icon=ft.Icons.ADD,
                        icon_size=16,
                        icon_color=MUTED,
                        tooltip="新建会话",
                        on_click=lambda _e: self.app.on_new_session(),
                    ),
                    ft.IconButton(
                        icon=ft.Icons.DELETE,
                        icon_size=15,
                        icon_color=MUTED,
                        tooltip="删除当前会话",
                        on_click=lambda _e: self.app.on_delete_session(),
                    ),
                    ft.Text("权限", size=11.5, color=MUTED),
                    self.mode_dropdown,
                    ft.IconButton(
                        icon=ft.Icons.SETTINGS,
                        icon_size=16,
                        icon_color=MUTED,
                        tooltip="设置",
                        on_click=lambda _e: self.app.on_settings(),
                    ),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=14, vertical=8),
            border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)),
            bgcolor="#ffffff",
        )

        navrail = ft.Container(
            content=ft.Column(
                [self._nav_item(meta) for meta in PANELS],
                spacing=2,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                scroll=ft.ScrollMode.AUTO,
                expand=True,
            ),
            width=NAV_WIDTH,
            bgcolor=NAV_BG,
            border=ft.Border.only(right=ft.BorderSide(1, BORDER)),
            padding=ft.Padding.symmetric(vertical=6),
        )

        self.panel_host = ft.Container(expand=True, bgcolor="#ffffff")

        self.status_mode = ft.Text("", size=11, color=OK)
        self.status_model = ft.Text("", size=11, color=MUTED)
        self.status_title = ft.Text("", size=11, color=MUTED, no_wrap=True)
        self.status_tokens = ft.Text("", size=11, color=MUTED)
        self.status_running = ft.Text("", size=11, color=ACCENT)
        statusbar = ft.Container(
            content=ft.Row(
                [
                    ft.Text("●", size=10, color=OK),
                    self.status_mode,
                    self.status_model,
                    self.status_title,
                    ft.Container(expand=True),
                    self.status_tokens,
                    self.status_running,
                ],
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=12, vertical=4),
            border=ft.Border.only(top=ft.BorderSide(1, BORDER)),
            bgcolor="#f8fafc",
        )

        self.body = ft.Row([navrail, self.panel_host], spacing=0, expand=True)
        self.root = ft.Column([header, self.body, statusbar], spacing=0, expand=True)

    def _nav_item(self, meta) -> ft.Control:
        icon = getattr(ft.Icons, meta.icon)
        button = ft.Container(
            content=ft.Column(
                [
                    ft.Icon(icon, size=17, color=MUTED),
                    ft.Text(meta.label, size=10, color=MUTED),
                ],
                spacing=2,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(vertical=6),
            border_radius=8,
            margin=ft.Margin.symmetric(horizontal=5),
            ink=True,
            on_click=lambda _e, pid=meta.id: self.switch_panel(pid),
            tooltip=meta.label,
        )
        self._nav_buttons[meta.id] = button
        return button

    # -- 面板切换 ----------------------------------------------------------

    def switch_panel(self, pid: str) -> None:
        panel = self.panels.get(pid)
        if panel is None:
            panel = build_panel(pid, self.app)
            self.panels[pid] = panel
        self.current = pid
        self.panel_host.content = panel.content
        panel.refresh()
        self._sync_nav()
        self.app.refresh()

    def panel(self, pid: str) -> Panel | None:
        return self.panels.get(pid)

    def _sync_nav(self) -> None:
        for pid, button in self._nav_buttons.items():
            active = pid == self.current
            button.bgcolor = "#ffffff" if active else None
            button.border = (
                ft.Border.all(1, BORDER) if active else ft.Border.all(1, "transparent")
            )
            icon = button.content.controls[0]
            label = button.content.controls[1]
            icon.color = ACCENT if active else MUTED
            label.color = ACCENT if active else MUTED
            label.weight = ft.FontWeight.W_600 if active else ft.FontWeight.NORMAL

    # -- 状态同步 ----------------------------------------------------------

    def _short_workspace(self) -> str:
        return str(self.app.controller.workspace)

    def sync_header(self) -> None:
        self.workspace_text.value = self._short_workspace()
        self.model_text.value = (
            f"{self.app.settings.provider} · {self.app.settings.resolved_model}"
        )
        self.mode_dropdown.value = self.app.settings.permission_mode
        self.app.refresh()

    def sync_status(self, running: bool = False) -> None:
        usage = self.app.controller.session.usage
        mode = MODE_LABELS.get(self.app.settings.permission_mode, "只读")
        self.status_mode.value = mode
        self.status_model.value = self.app.settings.resolved_model
        self.status_title.value = self.app.controller.session.title or "新会话"
        self.status_tokens.value = (
            f"输入 {usage.input_tokens:,} · 输出 {usage.output_tokens:,} · "
            f"缓存读 {usage.cache_read_input_tokens:,}"
        )
        self.status_running.value = "运行中…" if running else ""
        self.app.refresh()

    def refresh_sessions(self) -> None:
        metas = self.app.controller.list_sessions()
        current_id = self.app.controller.session.id
        self.session_dropdown.options = [
            ft.DropdownOption(
                meta.get("id", ""),
                (meta.get("title") or "新会话")[:24],
            )
            for meta in metas
        ]
        self.session_dropdown.value = current_id
        self.app.refresh()

    # -- 交互 --------------------------------------------------------------

    def _on_mode_change(self, event: Any) -> None:
        value = event.control.value
        if value and value != self.app.settings.permission_mode:
            self.app.on_mode_change(value)

    def _on_session_select(self, event: Any) -> None:
        value = event.control.value
        if value:
            self.app.on_load_session(value)
