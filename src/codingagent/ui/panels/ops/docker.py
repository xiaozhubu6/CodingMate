"""Docker 面板：容器与镜像管理（本地或远程 DOCKER_HOST，走 docker CLI）。"""

from __future__ import annotations

from typing import Any

import flet as ft

from codingagent.app.ops.docker import DockerClient, DockerError
from codingagent.ui.panels import Panel
from codingagent.ui.panels.ops.base import run_bg
from codingagent.ui.theme import BORDER, FAINT, MUTED, PANEL_BG, TEXT
from codingagent.ui.widgets import card, empty_hint, icon_btn, section_title, status_pill

STATE_TONES = {"running": "ok", "paused": "warn", "exited": "neutral", "dead": "err"}


class DockerPanel(Panel):
    id = "docker"

    def __init__(self, app):
        self._host_field = ft.TextField(
            hint_text="DOCKER_HOST（可选，留空为本机）",
            dense=True,
            text_size=11.5,
            width=280,
            on_submit=self._on_host_change,
        )
        self._version = status_pill("未检测", "neutral")
        self._body = ft.ListView(expand=True, padding=16, spacing=10)
        self._client = DockerClient()
        super().__init__(app)

    def build(self) -> ft.Control:
        toolbar = ft.Container(
            content=ft.Row(
                [
                    ft.Text("Docker", size=13, weight=ft.FontWeight.W_600),
                    ft.Text("容器与镜像管理（docker CLI）", size=12, color=FAINT),
                    ft.Container(expand=True),
                    self._version,
                    self._host_field,
                    icon_btn(ft.Icons.REFRESH, "刷新", self.refresh),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=16, vertical=8),
            border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)),
        )
        return ft.Column(
            [toolbar, ft.Container(content=self._body, expand=True, bgcolor=PANEL_BG)],
            spacing=0,
            expand=True,
        )

    def _on_host_change(self, _event: Any) -> None:
        self._client = DockerClient(self._host_field.value or "")
        self.refresh()

    def refresh(self) -> None:
        client = self._client

        def worker() -> None:
            try:
                version = client.version()
                containers = client.containers()
                images = client.images()
            except DockerError as exc:
                self._version.content.value = "不可用"
                self._body.controls.clear()
                self._body.controls.append(empty_hint(f"Docker 不可用：{exc}"))
                self.app.refresh()
                return
            self._version.content.value = f"v{version}"
            self._render(containers, images)

        run_bg(self.app, worker)

    def _render(self, containers: list[dict], images: list[dict]) -> None:
        self._body.controls.clear()
        self._body.controls.append(section_title(f"容器（{len(containers)}）"))
        if not containers:
            self._body.controls.append(ft.Text("（无容器）", size=12, color=FAINT))
        for item in containers:
            self._body.controls.append(self._container_card(item))
        self._body.controls.append(section_title(f"镜像（{len(images)}）"))
        if not images:
            self._body.controls.append(ft.Text("（无镜像）", size=12, color=FAINT))
        for item in images:
            self._body.controls.append(self._image_row(item))
        self.app.refresh()

    def _container_card(self, item: dict) -> ft.Control:
        name = item.get("Names", "")
        state = item.get("State", "?")
        running = state == "running"
        actions: list[ft.Control] = []
        if running:
            actions.append(icon_btn(ft.Icons.STOP, "停止", lambda _e, n=name: self._action(n, "stop")))
            actions.append(icon_btn(ft.Icons.RESTART_ALT, "重启", lambda _e, n=name: self._action(n, "restart")))
        else:
            actions.append(icon_btn(ft.Icons.PLAY_ARROW, "启动", lambda _e, n=name: self._action(n, "start")))
        actions.append(icon_btn(ft.Icons.ARTICLE_OUTLINED, "日志", lambda _e, n=name: self._show_logs(n)))
        actions.append(icon_btn(ft.Icons.DELETE_OUTLINE, "删除", lambda _e, n=name: self._remove_container(n)))
        return card(
            ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text(name, size=13, weight=ft.FontWeight.W_600, color=TEXT),
                            status_pill(state, STATE_TONES.get(state, "neutral")),
                            ft.Text(item.get("Status", ""), size=11.5, color=MUTED),
                            ft.Container(expand=True),
                            *actions,
                        ],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Text(
                        f"{item.get('Image', '')}    {item.get('Ports', '')}".strip(),
                        size=11.5,
                        color=MUTED,
                        font_family="monospace",
                        selectable=True,
                    ),
                ],
                spacing=4,
            ),
            radius=8,
        )

    def _image_row(self, item: dict) -> ft.Control:
        repo = item.get("Repository", "<none>")
        tag = item.get("Tag", "")
        ref = f"{repo}:{tag}" if tag and tag != "<none>" else repo
        image_id = str(item.get("ID", ""))[:12]
        return ft.Container(
            content=ft.Row(
                [
                    ft.Text(ref, size=12, font_family="monospace", color=TEXT, expand=True, no_wrap=True),
                    ft.Text(image_id, size=11, color=FAINT, font_family="monospace"),
                    ft.Text(str(item.get("Size", "")), size=11, color=MUTED, width=80, text_align=ft.TextAlign.RIGHT),
                    icon_btn(ft.Icons.DELETE_OUTLINE, "删除镜像", lambda _e, r=ref: self._remove_image(r)),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            border=ft.Border.all(1, BORDER),
            border_radius=8,
            bgcolor="#ffffff",
        )

    # -- 操作 --------------------------------------------------------------

    def _action(self, name: str, action: str) -> None:
        labels = {"start": "启动", "stop": "停止", "restart": "重启"}

        def do_action() -> None:
            client = self._client

            def worker() -> None:
                try:
                    client.container_action(name, action)
                except DockerError as exc:
                    self.app.notice(f"{action} 失败：{exc}", error=True)
                    return
                self.app.notice(f"已{labels[action]}：{name}")
                self.refresh()

            run_bg(self.app, worker)

        if action == "stop":
            self.app.confirm("停止容器", f"确定停止容器「{name}」？", do_action)
        else:
            do_action()

    def _show_logs(self, name: str) -> None:
        client = self._client

        def worker() -> None:
            try:
                logs = client.logs(name, tail=200)
            except DockerError as exc:
                self.app.notice(f"读取日志失败：{exc}", error=True)
                return
            dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text(f"日志：{name}（最近 200 行）"),
                content=ft.Container(
                    content=ft.Column(
                        [
                            ft.Text(
                                logs or "（无日志）",
                                size=11.5,
                                font_family="monospace",
                                selectable=True,
                                color=TEXT,
                            )
                        ],
                        scroll=ft.ScrollMode.AUTO,
                    ),
                    width=720,
                    height=480,
                ),
                actions=[ft.TextButton("关闭", on_click=lambda _e: self.page.pop_dialog())],
            )
            self.page.show_dialog(dialog)
            self.app.refresh()

        run_bg(self.app, worker)

    def _remove_container(self, name: str) -> None:
        def do_remove() -> None:
            client = self._client

            def worker() -> None:
                try:
                    client.remove_container(name, force=True)
                except DockerError as exc:
                    self.app.notice(f"删除失败：{exc}", error=True)
                    return
                self.app.notice(f"已删除容器：{name}")
                self.refresh()

            run_bg(self.app, worker)

        self.app.confirm(
            "删除容器",
            f"确定删除容器「{name}」？运行中的容器会被强制停止并删除，不可恢复。",
            do_remove,
        )

    def _remove_image(self, ref: str) -> None:
        def do_remove() -> None:
            client = self._client

            def worker() -> None:
                try:
                    client.remove_image(ref)
                except DockerError as exc:
                    self.app.notice(f"删除失败：{exc}", error=True)
                    return
                self.app.notice(f"已删除镜像：{ref}")
                self.refresh()

            run_bg(self.app, worker)

        self.app.confirm("删除镜像", f"确定删除镜像「{ref}」？", do_remove)