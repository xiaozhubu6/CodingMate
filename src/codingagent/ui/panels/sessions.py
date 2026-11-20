"""会话面板：搜索、打开、重命名、删除、分支、回退、导出。"""

from __future__ import annotations

import flet as ft

from codingagent.security.path_scope import PathEscape, resolve_in_workspace
from codingagent.ui.panels import Panel
from codingagent.ui.theme import BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import card, empty_hint, icon_btn, pill, section_title


class SessionsPanel(Panel):
    id = "sessions"

    def __init__(self, app):
        self._body = ft.ListView(expand=True, padding=16, spacing=8)
        self.search = ft.TextField(
            hint_text="搜索会话或消息内容…",
            dense=True,
            on_change=lambda _e: self.refresh(),
        )
        self.rewind_field = ft.TextField(
            hint_text="保留消息条数", dense=True, width=140
        )
        super().__init__(app)

    def build(self) -> ft.Control:
        toolbar = ft.Container(
            content=ft.Row(
                [
                    ft.Text("会话", size=13, weight=ft.FontWeight.W_600),
                    ft.Text("搜索 / 分支 / 回退", size=12, color=FAINT),
                    ft.Container(expand=True),
                    icon_btn(ft.Icons.REFRESH, "刷新", lambda _e: self.refresh(), size=13),
                ],
                spacing=10,
            ),
            padding=ft.Padding.symmetric(horizontal=16, vertical=10),
            border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)),
        )
        current = ft.Container(
            content=ft.Row(
                [
                    section_title("当前会话"),
                    ft.Text(
                        f"共 {len(self.app.controller.session.messages)} 条消息",
                        size=11.5,
                        color=MUTED,
                    ),
                    ft.Container(expand=True),
                    self.rewind_field,
                    ft.OutlinedButton("回退", on_click=self._on_rewind),
                    ft.OutlinedButton("分支", on_click=self._fork),
                    ft.OutlinedButton("导出", on_click=self._on_export_current),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=16, vertical=8),
            border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)),
            bgcolor="#ffffff",
        )
        return ft.Column(
            [
                toolbar,
                current,
                ft.Container(
                    content=ft.Column(
                        [self.search, ft.Container(content=self._body, expand=True)],
                        spacing=8,
                        expand=True,
                    ),
                    expand=True,
                    bgcolor="#f8fafc",
                    padding=ft.Padding.only(top=8),
                ),
            ],
            spacing=0,
            expand=True,
        )

    def refresh(self) -> None:
        self._body.controls.clear()
        query = (self.search.value or "").strip()
        metas = self.app.controller.search_sessions(query)
        if not metas:
            self._body.controls.append(empty_hint("没有匹配的会话"))
        current_id = self.app.controller.session.id
        for meta in metas:
            self._body.controls.append(self._row(meta, current_id))
        self.app.refresh()

    def _row(self, meta: dict, current_id: str) -> ft.Control:
        sid = str(meta.get("id", ""))
        title = meta.get("title") or "新会话"
        marker = "当前 · " if sid == current_id else ""
        match = str(meta.get("match") or "")
        return card(
            ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text(title, size=12.5, color=TEXT, weight=ft.FontWeight.W_600),
                            pill(sid, size=10),
                            ft.Container(expand=True),
                            ft.TextButton("打开", on_click=lambda _e, s=sid: self._open(s)),
                            ft.TextButton("重命名", on_click=lambda _e, m=meta: self._rename(m)),
                            ft.TextButton("分支", on_click=lambda _e, s=sid: self._fork_from(s)),
                            ft.TextButton("导出", on_click=lambda _e, s=sid: self._export(s)),
                            ft.TextButton("删除", on_click=lambda _e, m=meta: self._delete(m)),
                        ],
                        spacing=4,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Text(
                        marker + (match if match and match != "标题" else ""),
                        size=11,
                        color=FAINT,
                        no_wrap=True,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                ],
                spacing=4,
            ),
            radius=8,
        )

    def _open(self, session_id: str) -> None:
        self.app.on_load_session(session_id)
        self.app.shell.switch_panel("workbench")
        self.refresh()

    def _fork_from(self, session_id: str) -> None:
        if not self.app.controller.load_session(session_id):
            self.app.notice("会话不存在", error=True)
            return
        forked = self.app.controller.fork_session("分支")
        self.app.chat.render_history()
        self.app.shell.refresh_sessions()
        self.app.notice(f"已分支到 {forked.id}")
        self.refresh()

    def _fork(self, _event) -> None:
        forked = self.app.controller.fork_session("分支")
        self.app.chat.render_history()
        self.app.shell.refresh_sessions()
        self.app.notice(f"已分支到 {forked.id}")
        self.refresh()

    def _on_rewind(self, _event) -> None:
        raw = (self.rewind_field.value or "").strip()
        if not raw.isdigit():
            self.app.notice("请输入要保留的消息条数", error=True)
            return
        forked = self.app.controller.fork_session("rewind", at=int(raw))
        self.app.chat.render_history()
        self.app.shell.refresh_sessions()
        self.app.notice(f"已回退到 {len(forked.messages)} 条消息（新会话 {forked.id}）")
        self.refresh()

    def _rename(self, meta: dict) -> None:
        field = ft.TextField(label="标题", value=str(meta.get("title") or ""))

        def save(_e) -> None:
            title = (field.value or "").strip()
            if title:
                self.app.controller.rename_session(str(meta.get("id")), title)
            self.page.pop_dialog()
            self.app.shell.refresh_sessions()
            self.refresh()

        self.page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text("重命名会话"),
                content=field,
                actions=[
                    ft.TextButton("取消", on_click=lambda _e: self.page.pop_dialog()),
                    ft.FilledButton("保存", on_click=save),
                ],
            )
        )
        self.app.refresh()

    def _delete(self, meta: dict) -> None:
        sid = str(meta.get("id"))
        title = meta.get("title") or "新会话"

        def do_delete() -> None:
            self.app.controller.delete_session(sid)
            self.app.chat.render_history()
            self.app.shell.refresh_sessions()
            self.app.notice(f"已删除会话 {title}")
            self.refresh()

        self.app.confirm("删除会话", f"确定删除「{title}」？删除后不可恢复。", do_delete)

    def _export(self, session_id: str) -> None:
        self._export_dialog(session_id, f"session-{session_id}.md")

    def _on_export_current(self, _event) -> None:
        session_id = self.app.controller.session.id
        self._export_dialog(session_id, f"session-{session_id}.md")

    def _export_dialog(self, session_id: str, default_name: str) -> None:
        field = ft.TextField(label="导出到（相对工作区）", value=default_name)

        def save(_e) -> None:
            raw = (field.value or "").strip()
            try:
                target = resolve_in_workspace(self.app.controller.workspace, raw)
            except PathEscape as exc:
                self.app.notice(str(exc), error=True)
                return
            result = self.app.controller.export_session(session_id, target)
            self.page.pop_dialog()
            if result is None:
                self.app.notice("会话不存在", error=True)
            else:
                self.app.notice(f"已导出到 {result}")
            self.refresh()

        self.page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text("导出会话"),
                content=field,
                actions=[
                    ft.TextButton("取消", on_click=lambda _e: self.page.pop_dialog()),
                    ft.FilledButton("导出", on_click=save),
                ],
            )
        )
        self.app.refresh()
