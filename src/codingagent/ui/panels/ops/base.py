"""运维面板基类：连接配置管理 + 连接/断开 + 后台任务调度。"""

from __future__ import annotations

from typing import Any

import flet as ft

from codingagent.app.ops.store import DEFAULT_PORTS, ConnectionProfile, ConnectionStore
from codingagent.ui.panels import Panel
from codingagent.ui.theme import BORDER, ERR, FAINT, MUTED, PANEL_BG
from codingagent.ui.widgets import empty_hint, icon_btn, set_status_pill, status_pill


def run_bg(app, fn) -> None:
    """有 page 时走后台线程；测试环境（page=None）同步执行。"""
    if getattr(app, "page", None) is None:
        fn()
    else:
        app.page.run_thread(fn)


class OpsBasePanel(Panel):
    kind = ""
    kinds: tuple[str, ...] = ()
    label = ""
    description = ""

    def __init__(self, app):
        # 所有 ops 面板共享同一个 store：各自持有快照会在 save() 时互相覆盖。
        store = getattr(app, "connection_store", None)
        if store is None:
            store = ConnectionStore()
            app.connection_store = store
        self.store = store
        self.session: Any = None
        self.profile: ConnectionProfile | None = None
        self._selected_id = ""
        self._connecting = False
        self.status = status_pill("未连接", "neutral")
        self._conn_message = ft.Text("", size=12, color=ERR, selectable=True)
        self.conn_dropdown = ft.Dropdown(
            dense=True,
            width=220,
            hint_text="选择连接",
            text_size=12,
            on_select=self._on_select,
        )
        self.connect_btn = ft.FilledButton("连接", on_click=self._on_connect)
        self._body = ft.Container(expand=True, bgcolor=PANEL_BG)
        super().__init__(app)

    # -- 子类接口 ----------------------------------------------------------

    def make_session(self, profile: ConnectionProfile):
        raise NotImplementedError

    def refresh_connected(self) -> None:
        raise NotImplementedError

    def extra_fields(self, profile: ConnectionProfile | None) -> list[ft.Control]:
        return []

    def collect_extra(self) -> dict:
        return {}

    def on_disconnected(self) -> None:
        """断开连接后调用，子类按需重置状态。"""

    # -- 构建 --------------------------------------------------------------

    def build(self) -> ft.Control:
        toolbar = ft.Container(
            content=ft.Row(
                [
                    ft.Text(self.label, size=13, weight=ft.FontWeight.W_600),
                    ft.Text(
                        self.description,
                        size=12,
                        color=FAINT,
                        expand=True,
                        no_wrap=True,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    self.status,
                    self.conn_dropdown,
                    self.connect_btn,
                    icon_btn(ft.Icons.SETTINGS, "管理连接", self._open_manager),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=16, vertical=8),
            border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)),
        )
        return ft.Column([toolbar, self._body], spacing=0, expand=True)

    def refresh(self) -> None:
        self._sync_connections()
        if self.session is None:
            if self._connecting:
                set_status_pill(self.status, "连接中…", "run")
            elif self._conn_message.value:
                set_status_pill(self.status, "连接失败", "err")
            else:
                set_status_pill(self.status, "未连接", "neutral")
            self.connect_btn.content = "连接"
            self._body.content = ft.Column(
                [
                    ft.Container(
                        content=self._conn_message,
                        padding=ft.Padding.symmetric(horizontal=16, vertical=10),
                        visible=bool(self._conn_message.value),
                    ),
                    empty_hint(
                        f"选择或新建一个 {self.label} 连接，然后点击「连接」"
                    ),
                ],
                spacing=0,
                expand=True,
            )
        else:
            set_status_pill(self.status, "已连接", "ok")
            self.connect_btn.content = "断开"
            self.refresh_connected()
        self.app.refresh()

    def _sync_connections(self) -> None:
        kinds = self.kinds or (self.kind,)
        profiles = [p for k in kinds for p in self.store.list(k)]
        self.conn_dropdown.options = [
            ft.DropdownOption(p.id, f"{p.name} · {p.target()}") for p in profiles
        ]
        ids = {p.id for p in profiles}
        if self._selected_id not in ids:
            self._selected_id = profiles[0].id if profiles else ""
        self.conn_dropdown.value = self._selected_id or None

    def _on_select(self, event: Any) -> None:
        self._selected_id = event.control.value or ""

    # -- 连接 / 断开 -------------------------------------------------------

    def _on_connect(self, _event: Any) -> None:
        if self.session is not None:
            self._disconnect()
            return
        profile = self.store.get(self._selected_id)
        if profile is None:
            self.app.notice("请先新建一个连接", error=True)
            return
        self.connect_btn.disabled = True
        self._connecting = True
        self._conn_message.value = ""
        self.refresh()

        def worker() -> None:
            try:
                session = self.make_session(profile)
                session.connect()
            except Exception as exc:  # noqa: BLE001 - 网络边界，全部 surfaced
                self._connecting = False
                self._conn_message.value = f"连接失败：{exc}"
                self.app.notice(f"连接失败：{exc}", error=True)
                self.connect_btn.disabled = False
                self.refresh()
                return
            self._connecting = False
            self.session = session
            self.profile = profile
            self.connect_btn.disabled = False
            self.app.notice(f"已连接：{profile.name}")
            self.refresh()

        run_bg(self.app, worker)

    def _disconnect(self) -> None:
        if self.session is not None:
            try:
                self.session.close()
            except Exception:  # noqa: BLE001
                pass
        self.session = None
        self.profile = None
        self._connecting = False
        self._conn_message.value = ""
        self.on_disconnected()
        self.refresh()

    # -- 连接管理 ----------------------------------------------------------

    def _open_manager(self, _event: Any) -> None:
        kinds = self.kinds or (self.kind,)
        profiles = [p for k in kinds for p in self.store.list(k)]
        rows: list[ft.Control] = []
        for profile in profiles:
            rows.append(
                ft.Row(
                    [
                        ft.Text(profile.name, size=12.5, weight=ft.FontWeight.W_600),
                        ft.Text(
                            f"{profile.kind} · {profile.target()}",
                            size=11.5,
                            color=MUTED,
                            font_family="monospace",
                        ),
                        ft.Container(expand=True),
                        icon_btn(
                            ft.Icons.EDIT, "编辑", lambda _e, p=profile: self._open_editor(p)
                        ),
                        icon_btn(
                            ft.Icons.DELETE_OUTLINE,
                            "删除",
                            lambda _e, p=profile: self._delete_profile(p),
                        ),
                    ],
                    spacing=6,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                )
            )
        if not rows:
            rows.append(ft.Text("还没有连接配置", size=12, color=FAINT))
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"{self.label} 连接管理"),
            content=ft.Column(
                [*rows, ft.Divider(height=12), ft.FilledButton("新建连接", on_click=lambda _e: self._open_editor(None))],
                tight=True,
                spacing=8,
                width=460,
            ),
            actions=[ft.TextButton("关闭", on_click=lambda _e: self.page.pop_dialog())],
        )
        self.page.show_dialog(dialog)
        self.app.refresh()

    def _delete_profile(self, profile: ConnectionProfile) -> None:
        def do_delete() -> None:
            if self.profile is not None and self.profile.id == profile.id:
                self._disconnect()
            self.store.delete(profile.id)
            self.page.pop_dialog()
            self.refresh()

        self.page.pop_dialog()
        self.app.confirm("删除连接", f"确定删除连接「{profile.name}」？", do_delete)

    def _open_editor(self, profile: ConnectionProfile | None) -> None:
        self.page.pop_dialog()
        kinds = self.kinds or (self.kind,)
        editing = profile is not None
        kind_value = profile.kind if editing else kinds[0]

        name = ft.TextField(label="名称", value=profile.name if editing else "", dense=True)
        kind_dd = ft.Dropdown(
            label="类型",
            value=kind_value,
            dense=True,
            options=[ft.DropdownOption(k, k) for k in kinds],
            disabled=editing,
        )
        host = ft.TextField(
            label="主机", value=profile.host if editing else "localhost", dense=True
        )
        port = ft.TextField(
            label="端口",
            value=str(profile.port) if editing and profile.port else "",
            hint_text=str(DEFAULT_PORTS.get(kind_value, "")),
            dense=True,
        )
        username = ft.TextField(
            label="用户名", value=profile.username if editing else "", dense=True
        )
        password = ft.TextField(
            label="密码",
            value=profile.password if editing else "",
            password=True,
            can_reveal_password=True,
            dense=True,
        )
        database = ft.TextField(
            label="默认数据库（可选）",
            value=profile.database if editing else "",
            dense=True,
        )
        extra_controls = self.extra_fields(profile)

        def save(_event: Any) -> None:
            raw_port = (port.value or "").strip()
            try:
                port_num = int(raw_port) if raw_port else 0
            except ValueError:
                self.app.notice("端口必须是数字", error=True)
                return
            values = {
                "name": (name.value or "").strip(),
                "host": (host.value or "").strip() or "localhost",
                "port": port_num,
                "username": (username.value or "").strip(),
                "password": password.value or "",
                "database": (database.value or "").strip(),
                "extra": self.collect_extra(),
            }
            try:
                if editing:
                    self.store.update(profile.id, **values)
                else:
                    created = self.store.add(kind_dd.value or kinds[0], **values)
                    self._selected_id = created.id
            except ValueError as exc:
                self.app.notice(str(exc), error=True)
                return
            self.page.pop_dialog()
            self.refresh()

        body: list[ft.Control] = [name]
        if len(kinds) > 1:
            body.append(kind_dd)
        body.extend([host, port, username, password])
        if any(k in kinds for k in ("mysql", "postgres")):
            body.append(database)
        body.extend(extra_controls)
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("编辑连接" if editing else "新建连接"),
            content=ft.Column(body, tight=True, spacing=10, width=420),
            actions=[
                ft.TextButton("取消", on_click=lambda _e: self.page.pop_dialog()),
                ft.FilledButton("保存", on_click=save),
            ],
        )
        self.page.show_dialog(dialog)
        self.app.refresh()