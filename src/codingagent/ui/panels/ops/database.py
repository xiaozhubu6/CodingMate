"""数据库面板：MySQL / PostgreSQL 库表浏览 + SQL 查询。"""

from __future__ import annotations

from typing import Any

import flet as ft

from codingagent.app.ops.database import QUERY_LIMIT, DbSession, quote_ident
from codingagent.app.ops.store import ConnectionProfile
from codingagent.ui.panels.ops.base import OpsBasePanel, run_bg
from codingagent.ui.theme import BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import card, icon_btn, section_title

MAX_CELL_CHARS = 300
MAX_COLUMNS = 30


class DatabasePanel(OpsBasePanel):
    id = "database"
    kind = "mysql"
    kinds = ("mysql", "postgres")
    label = "数据库"
    description = "MySQL / PostgreSQL 连接、表结构与查询（自动提交，结果限 200 行）"

    def __init__(self, app):
        self._db_dropdown = ft.Dropdown(
            dense=True,
            text_size=12,
            hint_text="选择数据库",
            on_select=self._on_db_change,
        )
        self._tables = ft.ListView(expand=True, spacing=2)
        self._sql = ft.TextField(
            hint_text="输入 SQL，⌘/Ctrl+Enter 或点击「执行」",
            multiline=True,
            min_lines=3,
            max_lines=6,
            text_style=ft.TextStyle(font_family="monospace", size=12.5),
            on_submit=self._on_execute,
        )
        self._query_status = ft.Text("", size=11.5, color=MUTED)
        self._result = ft.ListView(expand=True, spacing=8, padding=12)
        self._built = False
        self._loaded = False
        super().__init__(app)

    def make_session(self, profile: ConnectionProfile):
        return DbSession(profile)

    def on_disconnected(self) -> None:
        self._loaded = False
        self._db_dropdown.options = []
        self._db_dropdown.value = None
        self._tables.controls.clear()
        self._result.controls.clear()
        self._query_status.value = ""

    def refresh_connected(self) -> None:
        if not self._built:
            sidebar = ft.Container(
                width=250,
                content=ft.Column(
                    [
                        section_title("数据库"),
                        self._db_dropdown,
                        ft.Row(
                            [
                                section_title("表"),
                                ft.Container(expand=True),
                                icon_btn(ft.Icons.REFRESH, "刷新表列表", self._load_tables),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        self._tables,
                    ],
                    spacing=8,
                    expand=True,
                ),
                padding=12,
                border=ft.Border.only(right=ft.BorderSide(1, BORDER)),
            )
            main = ft.Container(
                content=ft.Column(
                    [
                        ft.Container(content=self._sql, padding=ft.Padding(12, 12, 12, 0)),
                        ft.Container(
                            content=ft.Row(
                                [
                                    ft.FilledButton("执行", on_click=self._on_execute),
                                    self._query_status,
                                ],
                                spacing=10,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            ),
                            padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                        ),
                        ft.Container(
                            content=self._result,
                            expand=True,
                            border=ft.Border.only(top=ft.BorderSide(1, BORDER)),
                        ),
                    ],
                    spacing=0,
                    expand=True,
                ),
                expand=True,
            )
            self._body.content = ft.Row([sidebar, main], spacing=0, expand=True)
            self._built = True
        if not self._loaded:
            self._loaded = True
            self._load_databases()

    # -- 数据加载 ----------------------------------------------------------

    def _load_databases(self) -> None:
        session = self.session
        if session is None:
            return

        def worker() -> None:
            try:
                names = session.databases()
            except Exception as exc:  # noqa: BLE001
                self.app.notice(f"读取数据库列表失败：{exc}", error=True)
                return
            self._db_dropdown.options = [ft.DropdownOption(n, n) for n in names]
            current = session.database or (names[0] if names else "")
            if current and current not in names:
                names.append(current)
                self._db_dropdown.options.append(ft.DropdownOption(current, current))
            self._db_dropdown.value = current or None
            self.app.refresh()
            if current and current != session.database:
                self._switch_to(current)
            else:
                self._load_tables()

        run_bg(self.app, worker)

    def _on_db_change(self, event: Any) -> None:
        name = event.control.value or ""
        if name and self.session is not None and name != self.session.database:
            self._switch_to(name)

    def _switch_to(self, name: str) -> None:
        session = self.session
        if session is None:
            return

        def worker() -> None:
            try:
                session.switch_database(name)
            except Exception as exc:  # noqa: BLE001
                self.app.notice(f"切换数据库失败：{exc}", error=True)
                return
            self._load_tables()

        run_bg(self.app, worker)

    def _load_tables(self, _event: Any = None) -> None:
        session = self.session
        if session is None:
            return

        def worker() -> None:
            try:
                names = session.tables()
            except Exception as exc:  # noqa: BLE001
                self.app.notice(f"读取表列表失败：{exc}", error=True)
                return
            self._tables.controls.clear()
            if not names:
                self._tables.controls.append(ft.Text("（无表）", size=12, color=FAINT))
            for name in names:
                self._tables.controls.append(
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Text(
                                    name,
                                    size=12,
                                    color=TEXT,
                                    font_family="monospace",
                                    expand=True,
                                    no_wrap=True,
                                ),
                                icon_btn(
                                    ft.Icons.ACCOUNT_TREE_OUTLINED,
                                    "表结构",
                                    lambda _e, n=name: self._show_columns(n),
                                    size=13,
                                ),
                            ],
                            spacing=2,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=ft.Padding.symmetric(horizontal=6, vertical=3),
                        border_radius=6,
                        ink=True,
                        on_click=lambda _e, n=name: self._preview_table(n),
                    )
                )
            self.app.refresh()

        run_bg(self.app, worker)

    def _show_columns(self, table: str) -> None:
        session = self.session
        if session is None:
            return

        def worker() -> None:
            try:
                columns = session.columns(table)
            except Exception as exc:  # noqa: BLE001
                self.app.notice(f"读取表结构失败：{exc}", error=True)
                return
            rows = [
                ft.Row(
                    [
                        ft.Text(c["name"], size=12, font_family="monospace", width=180),
                        ft.Text(c["type"], size=12, color=MUTED, font_family="monospace"),
                        ft.Text("NULL" if c["nullable"] else "NOT NULL", size=11, color=FAINT),
                    ],
                    spacing=8,
                )
                for c in columns
            ]
            dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text(f"表结构：{table}"),
                content=ft.Column(rows or [ft.Text("（无列信息）")], tight=True, spacing=4, scroll=ft.ScrollMode.AUTO, height=400),
                actions=[ft.TextButton("关闭", on_click=lambda _e: self.page.pop_dialog())],
            )
            self.page.show_dialog(dialog)
            self.app.refresh()

        run_bg(self.app, worker)

    def _preview_table(self, table: str) -> None:
        session = self.session
        if session is None:
            return
        quoted = quote_ident(session.kind, table)
        self._sql.value = f"SELECT * FROM {quoted} LIMIT 50"
        self._execute_sql(self._sql.value)

    # -- 查询 --------------------------------------------------------------

    def _on_execute(self, _event: Any) -> None:
        sql = (self._sql.value or "").strip()
        if sql:
            self._execute_sql(sql)

    def _execute_sql(self, sql: str) -> None:
        session = self.session
        if session is None:
            return
        self._query_status.value = "执行中…"
        self.app.refresh()

        def worker() -> None:
            try:
                result = session.query(sql, limit=QUERY_LIMIT)
            except Exception as exc:  # noqa: BLE001
                self._query_status.value = ""
                self._result.controls.clear()
                self._result.controls.append(
                    ft.Text(f"执行失败：{exc}", size=12, color="#b91c1c", selectable=True)
                )
                self.app.refresh()
                return
            self._render_result(result)

        run_bg(self.app, worker)

    def _render_result(self, result: dict) -> None:
        self._result.controls.clear()
        columns = result["columns"]
        rows = result["rows"]
        if not columns:
            self._query_status.value = f"完成，影响 {result['rowcount']} 行"
            self._result.controls.append(
                ft.Text(f"语句执行成功，影响 {result['rowcount']} 行。", size=12, color=MUTED)
            )
            self.app.refresh()
            return
        shown_columns = columns[:MAX_COLUMNS]
        table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text(name, size=11.5, weight=ft.FontWeight.W_600))
                for name in shown_columns
            ],
            rows=[
                ft.DataRow(
                    cells=[
                        ft.DataCell(
                            ft.Text(
                                str(row[i])[:MAX_CELL_CHARS] if i < len(row) else "",
                                size=11.5,
                                font_family="monospace",
                                selectable=True,
                                no_wrap=True,
                            )
                        )
                        for i in range(len(shown_columns))
                    ]
                )
                for row in rows
            ],
            column_spacing=16,
            heading_row_height=32,
            data_row_max_height=40,
        )
        note = f"{result['rowcount']} 行"
        if result["truncated"]:
            note += f"（超过 {QUERY_LIMIT} 行已截断）"
        if len(columns) > MAX_COLUMNS:
            note += f"，仅显示前 {MAX_COLUMNS} 列"
        self._query_status.value = note
        self._result.controls.append(
            card(ft.Row([table], scroll=ft.ScrollMode.AUTO), pad=8)
        )
        self.app.refresh()