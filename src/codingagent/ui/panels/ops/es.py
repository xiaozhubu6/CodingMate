"""ES 面板：集群健康、索引浏览与查询。"""

from __future__ import annotations

import json
from typing import Any

import flet as ft

from codingagent.app.ops.es import SEARCH_SIZE, EsSession
from codingagent.app.ops.store import ConnectionProfile
from codingagent.ui.panels.ops.base import OpsBasePanel, run_bg
from codingagent.ui.theme import BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import card, icon_btn, section_title, status_pill

HEALTH_TONES = {"green": "ok", "yellow": "warn", "red": "err"}
MAX_SOURCE_CHARS = 4000


class EsPanel(OpsBasePanel):
    id = "es"
    kind = "es"
    label = "ES"
    description = "Elasticsearch 索引浏览与查询"

    def __init__(self, app):
        self._info_row = ft.Row(spacing=6, wrap=True)
        self._indices = ft.ListView(expand=True, spacing=2)
        self._current_index = ft.Text("未选择索引", size=12.5, weight=ft.FontWeight.W_600)
        self._query = ft.TextField(
            hint_text='查询 DSL（JSON），留空为 match_all，如 {"match": {"title": "hello"}}',
            multiline=True,
            min_lines=3,
            max_lines=6,
            text_style=ft.TextStyle(font_family="monospace", size=12),
        )
        self._size = ft.TextField(
            label="条数", value=str(SEARCH_SIZE), dense=True, width=80, text_size=12
        )
        self._search_status = ft.Text("", size=11.5, color=MUTED)
        self._hits = ft.ListView(expand=True, spacing=8, padding=12)
        self._selected_index = ""
        self._built = False
        self._loaded = False
        super().__init__(app)

    def make_session(self, profile: ConnectionProfile):
        return EsSession(profile)

    def extra_fields(self, profile: ConnectionProfile | None) -> list[ft.Control]:
        extra = profile.extra if profile else {}
        self._url_field = ft.TextField(
            label="完整 URL（可选，覆盖主机/端口，如 https://es.example.com:9200）",
            value=str(extra.get("url") or ""),
            dense=True,
        )
        self._api_key_field = ft.TextField(
            label="API Key（可选）",
            value=str(extra.get("api_key") or ""),
            password=True,
            can_reveal_password=True,
            dense=True,
        )
        self._verify_tls = ft.Switch(
            label="校验 TLS 证书", value=bool(extra.get("verify_tls", True))
        )
        return [self._url_field, self._api_key_field, self._verify_tls]

    def collect_extra(self) -> dict:
        extra: dict = {}
        url = (self._url_field.value or "").strip()
        if url:
            extra["url"] = url
        api_key = (self._api_key_field.value or "").strip()
        if api_key:
            extra["api_key"] = api_key
        extra["verify_tls"] = bool(self._verify_tls.value)
        return extra

    def on_disconnected(self) -> None:
        self._loaded = False
        self._selected_index = ""
        self._indices.controls.clear()
        self._info_row.controls.clear()
        self._hits.controls.clear()
        self._search_status.value = ""
        self._current_index.value = "未选择索引"

    def refresh_connected(self) -> None:
        if not self._built:
            left = ft.Container(
                width=320,
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                section_title("索引"),
                                ft.Container(expand=True),
                                icon_btn(ft.Icons.REFRESH, "刷新索引", self._load_indices),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        self._indices,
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
                                self._current_index,
                                ft.Container(expand=True),
                                self._size,
                                ft.FilledButton("查询", on_click=self._on_search),
                            ],
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        self._query,
                        self._search_status,
                        ft.Container(
                            content=self._hits,
                            expand=True,
                            border=ft.Border.only(top=ft.BorderSide(1, BORDER)),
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
            self._load_health()
            self._load_indices()

    def _load_health(self) -> None:
        session = self.session
        if session is None:
            return

        def worker() -> None:
            try:
                health = session.health()
            except Exception as exc:  # noqa: BLE001
                self.app.notice(f"读取集群健康失败：{exc}", error=True)
                return
            self._info_row.controls = [
                status_pill(
                    f"集群 {health['status']}",
                    HEALTH_TONES.get(health["status"], "neutral"),
                ),
                status_pill(str(health["cluster"]), "neutral"),
                status_pill(f"节点 {health['nodes']}"),
                status_pill(f"分片 {health['shards']}"),
            ]
            self.app.refresh()

        run_bg(self.app, worker)

    def _load_indices(self, _event: Any = None) -> None:
        session = self.session
        if session is None:
            return

        def worker() -> None:
            try:
                rows = session.indices()
            except Exception as exc:  # noqa: BLE001
                self.app.notice(f"读取索引失败：{exc}", error=True)
                return
            self._indices.controls.clear()
            if not rows:
                self._indices.controls.append(ft.Text("（无索引）", size=12, color=FAINT))
            for row in rows:
                self._indices.controls.append(
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Text(
                                    row["index"],
                                    size=12,
                                    font_family="monospace",
                                    color=TEXT,
                                    expand=True,
                                    no_wrap=True,
                                ),
                                status_pill(
                                    row["health"],
                                    HEALTH_TONES.get(row["health"], "neutral"),
                                ),
                                ft.Text(
                                    f"{row['docs']} 条 · {row['size']}",
                                    size=10.5,
                                    color=FAINT,
                                ),
                            ],
                            spacing=6,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=ft.Padding.symmetric(horizontal=6, vertical=3),
                        border_radius=6,
                        ink=True,
                        on_click=lambda _e, n=row["index"]: self._select_index(n),
                    )
                )
            self.app.refresh()

        run_bg(self.app, worker)

    def _select_index(self, name: str) -> None:
        self._selected_index = name
        self._current_index.value = name
        self.app.refresh()
        self._on_search()

    def _on_search(self, _event: Any = None) -> None:
        session = self.session
        if session is None:
            return
        if not self._selected_index:
            self.app.notice("请先在左侧选择一个索引", error=True)
            return
        raw_size = (self._size.value or "").strip()
        try:
            size = max(1, min(int(raw_size), 200)) if raw_size else SEARCH_SIZE
        except ValueError:
            size = SEARCH_SIZE
        index = self._selected_index
        query_text = self._query.value or ""
        self._search_status.value = "查询中…"
        self.app.refresh()

        def worker() -> None:
            try:
                result = session.search(index, query_text, size=size)
            except Exception as exc:  # noqa: BLE001
                self._search_status.value = ""
                self._hits.controls.clear()
                self._hits.controls.append(
                    ft.Text(f"查询失败：{exc}", size=12, color="#b91c1c", selectable=True)
                )
                self.app.refresh()
                return
            self._search_status.value = (
                f"共 {result['total']} 条命中，显示 {len(result['hits'])} 条，"
                f"耗时 {result['took_ms']}ms"
            )
            self._hits.controls.clear()
            if not result["hits"]:
                self._hits.controls.append(ft.Text("（无命中）", size=12, color=FAINT))
            for hit in result["hits"]:
                source = json.dumps(hit["source"], ensure_ascii=False, indent=2)
                if len(source) > MAX_SOURCE_CHARS:
                    source = source[:MAX_SOURCE_CHARS] + "\n…[已截断]"
                self._hits.controls.append(
                    card(
                        ft.Column(
                            [
                                ft.Text(
                                    f"_id: {hit['id']}    _score: {hit['score']}",
                                    size=11,
                                    color=MUTED,
                                    font_family="monospace",
                                ),
                                ft.Text(
                                    source,
                                    size=11.5,
                                    font_family="monospace",
                                    selectable=True,
                                    color=TEXT,
                                ),
                            ],
                            spacing=4,
                        ),
                        pad=10,
                        radius=8,
                    )
                )
            self.app.refresh()

        run_bg(self.app, worker)