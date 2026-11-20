"""审批面板：审批令牌、工具规则、策略规则。"""

from __future__ import annotations

import time

import flet as ft

from codingagent.ui.panels import Panel
from codingagent.ui.theme import BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import card, empty_hint, icon_btn, section_title, status_pill


class ApprovalsPanel(Panel):
    id = "approvals"

    def __init__(self, app):
        self._body = ft.ListView(expand=True, padding=16, spacing=10)
        super().__init__(app)

    def build(self) -> ft.Control:
        toolbar = ft.Container(
            content=ft.Row(
                [
                    ft.Text("审批", size=13, weight=ft.FontWeight.W_600),
                    ft.Text("持久令牌与权限规则", size=12, color=FAINT),
                    ft.Container(expand=True),
                    ft.TextButton("签发令牌", on_click=self._grant_dialog),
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
        tokens = self.app.controller.tokens.list_active()
        self._body.controls.append(section_title("有效令牌"))
        if not tokens:
            self._body.controls.append(ft.Text("没有有效令牌", size=12, color=FAINT))
        for grant in tokens:
            expiry = (
                time.strftime("%m-%d %H:%M", time.localtime(grant.expires_at))
                if grant.expires_at
                else "不过期"
            )
            uses = f"{grant.uses}/{grant.max_uses}" if grant.max_uses else f"{grant.uses}/∞"
            self._body.controls.append(
                card(
                    ft.Row(
                        [
                            ft.Text(grant.token[:8], size=11.5, color=MUTED, font_family="monospace"),
                            ft.Text(f"{grant.scope.policy} → {grant.scope.action}", size=12.5, color=TEXT),
                            status_pill(f"uses {uses}", "neutral"),
                            ft.Text(expiry, size=11, color=FAINT),
                            ft.Container(expand=True),
                            ft.TextButton(
                                "撤销",
                                on_click=lambda _e, token=grant.token: self._revoke(token),
                            ),
                        ],
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    radius=8,
                )
            )

        settings = self.app.settings
        self._body.controls.append(section_title("工具规则"))
        if settings.permission_rules:
            for tool, rule in sorted(settings.permission_rules.items()):
                self._body.controls.append(
                    ft.Text(f"{tool} → {rule}", size=12, color=TEXT)
                )
        else:
            self._body.controls.append(ft.Text("没有工具规则", size=12, color=FAINT))

        self._body.controls.append(section_title("策略规则"))
        if settings.policy_rules:
            for rule in settings.policy_rules:
                self._body.controls.append(
                    ft.Text(
                        f"{rule.get('name') or rule.get('tool')} · {rule.get('tool', '*')}"
                        f" → {rule.get('action')} (priority {rule.get('priority', 0)})",
                        size=12,
                        color=TEXT,
                    )
                )
        else:
            self._body.controls.append(ft.Text("没有策略规则", size=12, color=FAINT))
        if not tokens and not settings.permission_rules and not settings.policy_rules:
            self._body.controls.insert(0, empty_hint("没有审批令牌或规则"))
        self.app.refresh()

    def _revoke(self, token: str) -> None:
        def do_revoke() -> None:
            if self.app.controller.tokens.revoke(token):
                self.app.notice("令牌已撤销")
            else:
                self.app.notice("令牌不存在或已撤销", error=True)
            self.refresh()

        self.app.confirm("撤销令牌", "撤销后该工具会重新需要审批。", do_revoke)

    def _grant_dialog(self, _event) -> None:
        names = self.app.controller.registry.names()
        tool = ft.Dropdown(
            label="工具",
            value=names[0] if names else None,
            options=[ft.DropdownOption(name, name) for name in names],
        )
        ttl = ft.TextField(label="有效期（秒，留空为不过期）", dense=True)
        uses = ft.TextField(label="最大使用次数（留空为不限）", dense=True)

        def save(_e) -> None:
            if not tool.value:
                self.app.notice("请选择工具", error=True)
                return
            ttl_value = int(ttl.value) if (ttl.value or "").strip().isdigit() else None
            uses_value = int(uses.value) if (uses.value or "").strip().isdigit() else None
            grant = self.app.controller.grant_tool(
                str(tool.value), ttl=ttl_value, max_uses=uses_value
            )
            self.page.pop_dialog()
            self.app.notice(f"已签发令牌 {grant.token[:8]} → {tool.value}")
            self.refresh()

        self.page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text("签发审批令牌"),
                content=ft.Column([tool, ttl, uses], tight=True, spacing=10),
                actions=[
                    ft.TextButton("取消", on_click=lambda _e: self.page.pop_dialog()),
                    ft.FilledButton("签发", on_click=save),
                ],
            )
        )
        self.app.refresh()
