"""Worker / Team 面板：状态、重启、终止、编组。"""

from __future__ import annotations

import flet as ft

from codingagent.ui.panels import Panel
from codingagent.ui.theme import BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import card, empty_hint, icon_btn, section_title, status_pill


class WorkersPanel(Panel):
    id = "workers"

    def __init__(self, app):
        self._body = ft.ListView(expand=True, padding=16, spacing=10)
        super().__init__(app)

    def build(self) -> ft.Control:
        toolbar = ft.Container(
            content=ft.Row(
                [
                    ft.Text("Worker / Team", size=13, weight=ft.FontWeight.W_600),
                    ft.Text("由 agent 的 WorkerCreate / TeamCreate 创建", size=12, color=FAINT),
                    ft.Container(expand=True),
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
        workers = self.app.controller.workers()
        self._body.controls.append(section_title("Workers"))
        if not workers:
            self._body.controls.append(ft.Text("没有 worker", size=12, color=FAINT))
        for worker in workers:
            state = str(worker.get("state"))
            tone = {
                "ready": "ok",
                "completed": "ok",
                "prompt_running": "run",
                "trust_required": "warn",
                "failed": "err",
                "terminated": "neutral",
            }.get(state, "neutral")
            self._body.controls.append(
                card(
                    ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.Text(str(worker.get("worker_id")), size=11.5, color=MUTED),
                                    status_pill(state, tone),
                                    ft.Text("trusted" if worker.get("trusted") else "untrusted", size=10.5, color=FAINT),
                                    ft.Container(expand=True),
                                    ft.TextButton(
                                        "重启",
                                        on_click=lambda _e, wid=worker.get("worker_id"): self._restart(wid),
                                    ),
                                    ft.TextButton(
                                        "终止",
                                        on_click=lambda _e, wid=worker.get("worker_id"): self._terminate(wid),
                                    ),
                                ],
                                spacing=8,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            ft.Text(
                                str(worker.get("cwd")),
                                size=11,
                                color=MUTED,
                                font_family="monospace",
                                no_wrap=True,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                            ft.Text(
                                f"attempts {worker.get('attempts')} · tokens {worker.get('tokens_output')}"
                                + (f" · 错误：{worker.get('last_error')}" if worker.get("last_error") else ""),
                                size=11,
                                color=FAINT,
                            ),
                        ],
                        spacing=4,
                    ),
                    radius=8,
                )
            )

        teams = self.app.controller.teams()
        self._body.controls.append(section_title("Teams"))
        if not teams:
            self._body.controls.append(ft.Text("没有 team", size=12, color=FAINT))
        for team in teams:
            self._body.controls.append(
                card(
                    ft.Row(
                        [
                            ft.Text(str(team.get("name")), size=12.5, weight=ft.FontWeight.W_600, color=TEXT),
                            ft.Text(f"{team.get('task_count')} 个任务", size=11.5, color=MUTED),
                            ft.Text(" ".join(team.get("task_ids") or []), size=11, color=FAINT),
                        ],
                        spacing=10,
                    ),
                    radius=8,
                )
            )
        if not workers and not teams:
            self._body.controls.insert(0, empty_hint("没有 worker 或 team"))
        self.app.refresh()

    def _restart(self, worker_id) -> None:
        if self.app.controller.restart_worker(str(worker_id)):
            self.app.notice(f"worker {worker_id} 已重启")
        self.refresh()

    def _terminate(self, worker_id) -> None:
        if self.app.controller.terminate_worker(str(worker_id)):
            self.app.notice(f"worker {worker_id} 已终止")
        self.refresh()
