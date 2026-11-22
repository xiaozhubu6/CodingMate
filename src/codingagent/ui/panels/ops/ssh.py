"""SSH 面板：连接管理 + 命令式远端终端。"""

from __future__ import annotations

from typing import Any

import flet as ft

from codingagent.app.ops.ssh import SshSession
from codingagent.app.ops.store import ConnectionProfile
from codingagent.ui.panels.ops.base import OpsBasePanel, run_bg
from codingagent.ui.theme import TERM_BG, TERM_BLUE, TERM_DIM, TERM_FG, TERM_GREEN
from codingagent.ui.widgets import icon_btn

MAX_LINES = 2000


class SshPanel(OpsBasePanel):
    id = "ssh"
    kind = "ssh"
    label = "SSH"
    description = "远端主机终端（命令式执行，不支持交互式程序）"

    def __init__(self, app):
        self._term_lines = ft.ListView(
            expand=True, spacing=0, auto_scroll=True, padding=ft.Padding(8, 4, 8, 4)
        )
        self._term_input = ft.TextField(
            hint_text="输入命令，回车执行…",
            dense=True,
            border=ft.InputBorder.NONE,
            text_style=ft.TextStyle(color=TERM_FG, font_family="monospace", size=12.5),
            cursor_color=TERM_FG,
            expand=True,
            on_submit=self._run_command,
        )
        self._cwd_label = ft.Text("~", color=TERM_BLUE, font_family="monospace", size=12.5)
        self._cwd_header = ft.Text("~", color=TERM_DIM, font_family="monospace", size=11)
        self._built = False
        super().__init__(app)

    def make_session(self, profile: ConnectionProfile):
        return SshSession(profile)

    def extra_fields(self, profile: ConnectionProfile | None) -> list[ft.Control]:
        self._key_path = ft.TextField(
            label="私钥路径（可选，如 ~/.ssh/id_rsa）",
            value=str((profile.extra.get("key_path") if profile else "") or ""),
            dense=True,
        )
        return [self._key_path]

    def collect_extra(self) -> dict:
        value = (self._key_path.value or "").strip()
        return {"key_path": value} if value else {}

    def refresh_connected(self) -> None:
        if not self._built:
            header = ft.Container(
                content=ft.Row(
                    [
                        ft.Text("终端", size=12, weight=ft.FontWeight.W_600, color=TERM_FG),
                        self._cwd_header,
                        ft.Text(
                            self.profile.target() if self.profile else "",
                            size=11,
                            color=TERM_DIM,
                        ),
                        ft.Container(expand=True),
                        icon_btn(
                            ft.Icons.CLEANING_SERVICES,
                            "清屏",
                            self._clear,
                            size=13,
                            color=TERM_DIM,
                        ),
                    ],
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                bgcolor="#1e293b",
            )
            input_row = ft.Container(
                content=ft.Row(
                    [
                        ft.Text("➜", color=TERM_GREEN, font_family="monospace", size=12.5),
                        self._cwd_label,
                        self._term_input,
                    ],
                    spacing=4,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                padding=ft.Padding.symmetric(horizontal=8, vertical=4),
            )
            self._built = True
            self._body.content = ft.Column(
                [
                    header,
                    ft.Container(
                        content=ft.Column(
                            [self._term_lines, input_row], spacing=0, expand=True
                        ),
                        bgcolor=TERM_BG,
                        expand=True,
                    ),
                ],
                spacing=0,
                expand=True,
            )
            self._print(f"已连接 {self.profile.name}（{self.profile.target()}）", TERM_GREEN)
        if self.session is not None:
            self._cwd_label.value = self.session.cwd
            self._cwd_header.value = self.session.cwd

    def _clear(self, _event: Any) -> None:
        self._term_lines.controls.clear()
        self.app.refresh()

    def _print(self, text: str, color: str = TERM_FG) -> None:
        for line in text.splitlines() or [""]:
            self._term_lines.controls.append(
                ft.Text(
                    line if line else " ",
                    color=color,
                    font_family="monospace",
                    size=12.5,
                    selectable=True,
                )
            )
        overflow = len(self._term_lines.controls) - MAX_LINES
        if overflow > 0:
            del self._term_lines.controls[:overflow]
        self.app.refresh()

    def _run_command(self, _event: Any) -> None:
        command = (self._term_input.value or "").strip()
        if not command or self.session is None:
            return
        self._term_input.value = ""
        session = self.session
        self._print(f"➜ {session.cwd} {command}", TERM_GREEN)
        if command == "clear":
            self._term_lines.controls.clear()
            self.app.refresh()
            return
        if command == "cd" or command.startswith("cd "):
            target = command[2:].strip() or "~"

            def cd_worker() -> None:
                ok, message = session.change_dir(target)
                self._cwd_label.value = session.cwd
                self._cwd_header.value = session.cwd
                if not ok:
                    self._print(message, TERM_DIM)
                self.app.refresh()

            run_bg(self.app, cd_worker)
            return

        def worker() -> None:
            try:
                code, out, err = session.run_in_cwd(command)
                if out:
                    self._print(out.rstrip())
                if err:
                    self._print(err.rstrip(), TERM_DIM)
                if code != 0:
                    self._print(f"[exit {code}]", TERM_DIM)
            except Exception as exc:  # noqa: BLE001 - 网络/超时都展示给用户
                self._print(f"[错误] {exc}", TERM_DIM)
                if not session.connected:
                    self._disconnect()

        run_bg(self.app, worker)