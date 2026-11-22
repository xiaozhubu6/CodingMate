"""Redis 面板：键浏览、值预览与命令执行。"""

from __future__ import annotations

from typing import Any

import flet as ft

from codingagent.app.ops.redis import RedisSession
from codingagent.app.ops.store import ConnectionProfile
from codingagent.ui.panels.ops.base import OpsBasePanel, run_bg
from codingagent.ui.theme import BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import icon_btn, pill, section_title, status_pill

TYPE_TONES = {"string": "ok", "hash": "run", "list": "warn", "set": "neutral", "zset": "neutral"}


class RedisPanel(OpsBasePanel):
    id = "redis"
    kind = "redis"
    label = "Redis"
    description = "键浏览、值预览与命令执行"

    def __init__(self, app):
        self._info_row = ft.Row(spacing=6, wrap=True)
        self._pattern = ft.TextField(
            hint_text="匹配模式，如 user:*",
            value="*",
            dense=True,
            text_size=12,
            expand=True,
            on_submit=self._scan_new,
        )
        self._keys = ft.ListView(expand=True, spacing=2)
        self._more_btn = ft.TextButton("加载更多", on_click=self._scan_more, visible=False)
        self._cursor = 0
        self._value_title = ft.Text("选择左侧的键查看值", size=12.5, color=MUTED)
        self._value_type = pill("", size=10)
        self._value_text = ft.Text(
            "", size=12, font_family="monospace", selectable=True, no_wrap=False
        )
        self._delete_btn = icon_btn(ft.Icons.DELETE_OUTLINE, "删除键", self._delete_key, size=14)
        self._delete_btn.visible = False
        self._selected_key = ""
        self._cmd_input = ft.TextField(
            hint_text="输入 Redis 命令，如 GET foo / INFO clients",
            dense=True,
            text_size=12,
            text_style=ft.TextStyle(font_family="monospace", size=12),
            expand=True,
            on_submit=self._execute,
        )
        self._cmd_output = ft.Text(
            "", size=12, font_family="monospace", selectable=True, color=TEXT
        )
        self._built = False
        self._loaded = False
        super().__init__(app)

    def make_session(self, profile: ConnectionProfile):
        return RedisSession(profile)

    def extra_fields(self, profile: ConnectionProfile | None) -> list[ft.Control]:
        self._db_field = ft.TextField(
            label="DB 编号",
            value=str((profile.extra.get("db") if profile else "") or "0"),
            dense=True,
        )
        return [self._db_field]

    def collect_extra(self) -> dict:
        raw = (self._db_field.value or "0").strip()
        try:
            return {"db": int(raw)}
        except ValueError:
            return {"db": 0}

    def on_disconnected(self) -> None:
        self._loaded = False
        self._cursor = 0
        self._selected_key = ""
        self._keys.controls.clear()
        self._info_row.controls.clear()
        self._value_text.value = ""
        self._cmd_output.value = ""
        self._more_btn.visible = False
        self._delete_btn.visible = False

    def refresh_connected(self) -> None:
        if not self._built:
            left = ft.Container(
                width=340,
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                self._pattern,
                                icon_btn(ft.Icons.SEARCH, "扫描", self._scan_new),
                            ],
                            spacing=4,
                        ),
                        self._keys,
                        self._more_btn,
                    ],
                    spacing=8,
                    expand=True,
                ),
                padding=12,
                border=ft.Border.only(right=ft.BorderSide(1, BORDER)),
            )
            right = ft.Container(
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                self._value_title,
                                self._value_type,
                                ft.Container(expand=True),
                                self._delete_btn,
                            ],
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ft.Container(
                            content=ft.Column(
                                [self._value_text], scroll=ft.ScrollMode.AUTO, expand=True
                            ),
                            expand=True,
                            bgcolor="#ffffff",
                            border=ft.Border.all(1, BORDER),
                            border_radius=8,
                            padding=10,
                        ),
                        section_title("命令"),
                        ft.Row(
                            [
                                self._cmd_input,
                                ft.FilledButton("执行", on_click=self._execute),
                            ],
                            spacing=6,
                        ),
                        ft.Container(
                            content=ft.Column(
                                [self._cmd_output], scroll=ft.ScrollMode.AUTO
                            ),
                            height=160,
                            bgcolor="#ffffff",
                            border=ft.Border.all(1, BORDER),
                            border_radius=8,
                            padding=10,
                        ),
                    ],
                    spacing=8,
                    expand=True,
                ),
                padding=12,
                expand=True,
            )
            self._body.content = ft.Column(
                [
                    ft.Container(content=self._info_row, padding=ft.Padding(12, 10, 12, 0)),
                    ft.Row([left, right], spacing=0, expand=True),
                ],
                spacing=8,
                expand=True,
            )
            self._built = True
        if not self._loaded:
            self._loaded = True
            self._load_info()
            self._scan_new()

    # -- 信息 / 扫描 -------------------------------------------------------

    def _load_info(self) -> None:
        session = self.session
        if session is None:
            return

        def worker() -> None:
            try:
                info = session.info()
            except Exception as exc:  # noqa: BLE001
                self.app.notice(f"读取 INFO 失败：{exc}", error=True)
                return
            self._info_row.controls = [
                status_pill(f"v{info['version']}", "ok"),
                pill(f"模式 {info['mode']}"),
                pill(f"DB {info['db']}"),
                pill(f"键 {info['keys']}"),
                pill(f"客户端 {info['clients']}"),
                pill(f"运行 {info['uptime_days']} 天"),
            ]
            self.app.refresh()

        run_bg(self.app, worker)

    def _scan_new(self, _event: Any = None) -> None:
        self._cursor = 0
        self._keys.controls.clear()
        self._scan(append=False)

    def _scan_more(self, _event: Any) -> None:
        self._scan(append=True)

    def _scan(self, append: bool) -> None:
        session = self.session
        if session is None:
            return
        pattern = (self._pattern.value or "*").strip() or "*"
        cursor = self._cursor

        def worker() -> None:
            try:
                next_cursor, items = session.scan(pattern, cursor=cursor)
            except Exception as exc:  # noqa: BLE001
                self.app.notice(f"SCAN 失败：{exc}", error=True)
                return
            self._cursor = next_cursor
            self._more_btn.visible = next_cursor != 0
            if not append and not items and next_cursor == 0:
                self._keys.controls.append(ft.Text("（没有匹配的键）", size=12, color=FAINT))
            for item in items:
                self._keys.controls.append(self._key_row(item))
            self.app.refresh()

        run_bg(self.app, worker)

    def _key_row(self, item: dict) -> ft.Control:
        ttl = item["ttl"]
        ttl_text = "持久" if ttl == -1 else (f"{ttl}s" if ttl >= 0 else "?")
        return ft.Container(
            content=ft.Row(
                [
                    ft.Text(
                        item["key"],
                        size=12,
                        font_family="monospace",
                        color=TEXT,
                        expand=True,
                        no_wrap=True,
                    ),
                    pill(item["type"], size=10),
                    ft.Text(ttl_text, size=10.5, color=FAINT, width=52, text_align=ft.TextAlign.RIGHT),
                ],
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=6, vertical=3),
            border_radius=6,
            ink=True,
            on_click=lambda _e, k=item["key"]: self._show_value(k),
        )

    # -- 值 / 命令 ---------------------------------------------------------

    def _show_value(self, key: str) -> None:
        session = self.session
        if session is None:
            return
        self._selected_key = key
        self._value_title.value = key
        self._value_text.value = "加载中…"
        self._delete_btn.visible = True
        self.app.refresh()

        def worker() -> None:
            try:
                result = session.value(key)
            except Exception as exc:  # noqa: BLE001
                self._value_text.value = f"读取失败：{exc}"
                self.app.refresh()
                return
            self._value_type.content.value = result["type"]
            text = result["value"]
            if result["truncated"]:
                text += "\n…[已截断]"
            self._value_text.value = text
            self.app.refresh()

        run_bg(self.app, worker)

    def _delete_key(self, _event: Any) -> None:
        key = self._selected_key
        session = self.session
        if not key or session is None:
            return

        def do_delete() -> None:
            def worker() -> None:
                try:
                    session.delete(key)
                except Exception as exc:  # noqa: BLE001
                    self.app.notice(f"删除失败：{exc}", error=True)
                    return
                self.app.notice(f"已删除键：{key}")
                self._selected_key = ""
                self._value_title.value = "选择左侧的键查看值"
                self._value_text.value = ""
                self._delete_btn.visible = False
                self._scan_new()

            run_bg(self.app, worker)

        self.app.confirm("删除键", f"确定删除键「{key}」？删除后不可恢复。", do_delete)

    def _execute(self, _event: Any) -> None:
        line = (self._cmd_input.value or "").strip()
        session = self.session
        if not line or session is None:
            return
        upper = line.split()[0].upper()
        if upper in ("FLUSHALL", "FLUSHDB"):
            self.app.confirm(
                "危险命令",
                f"「{upper}」会清空当前实例/库的所有键，确定执行？",
                lambda: self._run_command(line),
            )
            return
        self._run_command(line)

    def _run_command(self, line: str) -> None:
        session = self.session
        if session is None:
            return
        self._cmd_input.value = ""
        self._cmd_output.value = f"> {line}\n执行中…"
        self.app.refresh()

        def worker() -> None:
            try:
                output = session.execute(line)
            except Exception as exc:  # noqa: BLE001
                self._cmd_output.value = f"> {line}\n(错误) {exc}"
                self.app.refresh()
                return
            self._cmd_output.value = f"> {line}\n{output}"
            self.app.refresh()

        run_bg(self.app, worker)