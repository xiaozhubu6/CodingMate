"""任务面板：后台任务、定时任务、当前 Todo 清单。"""

from __future__ import annotations

import time

import flet as ft

from codingagent.ui.panels import Panel
from codingagent.ui.theme import BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import card, empty_hint, icon_btn, section_title, status_pill


class TasksPanel(Panel):
    id = "tasks"

    def __init__(self, app):
        self._body = ft.ListView(expand=True, padding=16, spacing=10)
        super().__init__(app)

    def build(self) -> ft.Control:
        toolbar = ft.Container(
            content=ft.Row(
                [
                    ft.Text("任务", size=13, weight=ft.FontWeight.W_600),
                    ft.Text("后台命令 / 定时任务 / Todo", size=12, color=FAINT),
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
        self._body.controls.append(section_title("当前 Todo"))
        todos = self.app.controller.todos()
        if not todos:
            self._body.controls.append(ft.Text("没有 Todo", size=12, color=FAINT))
        else:
            marks = {"pending": "[ ]", "in_progress": "[~]", "completed": "[x]"}
            for todo in todos:
                self._body.controls.append(
                    ft.Text(
                        f"{marks.get(todo.get('status'), '[ ]')} {todo.get('content')}",
                        size=12,
                        color=TEXT,
                    )
                )

        self._body.controls.append(section_title("后台任务"))
        tasks = self.app.controller.tasks()
        if not tasks:
            self._body.controls.append(ft.Text("没有后台任务", size=12, color=FAINT))
        for task in tasks:
            status = str(task.get("status"))
            tone = {"running": "run", "completed": "ok", "failed": "err", "stopped": "warn"}.get(
                status, "neutral"
            )
            actions = []
            if status == "running":
                actions.append(
                    ft.TextButton(
                        "终止",
                        on_click=lambda _e, tid=task.get("id"): self._stop_task(tid),
                    )
                )
            self._body.controls.append(
                card(
                    ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.Text(str(task.get("id")), size=11.5, color=MUTED),
                                    status_pill(status, tone),
                                    ft.Container(expand=True),
                                    *actions,
                                ],
                                spacing=8,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            ft.Text(
                                str(task.get("command")),
                                size=12,
                                color=TEXT,
                                font_family="monospace",
                                no_wrap=True,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                        ],
                        spacing=4,
                    ),
                    radius=8,
                )
            )

        self._body.controls.append(section_title("定时任务"))
        jobs = self.app.controller.cron_jobs()
        if not jobs:
            self._body.controls.append(ft.Text("没有定时任务", size=12, color=FAINT))
        for job in jobs:
            last = (
                time.strftime("%H:%M:%S", time.localtime(job["last_run"]))
                if job.get("last_run")
                else "从未"
            )
            self._body.controls.append(
                card(
                    ft.Column(
                        [
                            ft.Row(
                                [
                                    ft.Text(str(job.get("name")), size=12.5, weight=ft.FontWeight.W_600),
                                    status_pill(
                                        "运行中" if job.get("running") else "空闲",
                                        "run" if job.get("running") else "neutral",
                                    ),
                                    ft.Container(expand=True),
                                    ft.TextButton(
                                        "删除",
                                        on_click=lambda _e, jid=job.get("id"): self._delete_cron(jid),
                                    ),
                                ],
                                spacing=8,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            ft.Text(
                                f"每 {int(job.get('interval', 0))} 秒 · 上次 {last}"
                                + (f" · {job.get('last_status')}" if job.get("last_status") else ""),
                                size=11,
                                color=MUTED,
                            ),
                        ],
                        spacing=4,
                    ),
                    radius=8,
                )
            )
        if not todos and not tasks and not jobs:
            self._body.controls.insert(
                0, empty_hint("没有任务。可以让 agent 调用 TaskCreate / CronCreate / TodoWrite。")
            )
        self.app.refresh()

    def _stop_task(self, task_id) -> None:
        if self.app.controller.stop_task(str(task_id)):
            self.app.notice(f"任务 {task_id} 已终止")
        self.refresh()

    def _delete_cron(self, job_id) -> None:
        if self.app.controller.delete_cron(str(job_id)):
            self.app.notice(f"定时任务 {job_id} 已删除")
        self.refresh()
