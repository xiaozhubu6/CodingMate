"""环境检测面板：真实探测本机运行时（java/python/node 等）与版本。"""

from __future__ import annotations

import platform
import shutil
import subprocess
import threading
import time
from typing import Any

import flet as ft

from codingagent.ui.panels import Panel
from codingagent.ui.theme import BORDER, FAINT, MUTED, TEXT
from codingagent.ui.widgets import card, status_pill

# (显示名, 探测命令, 版本参数) — java -version 输出到 stderr，特殊处理
RUNTIMES = [
    ("Python", ["python3"], ["--version"]),
    ("pip", ["python3", "-m", "pip"], ["--version"]),
    ("Node", ["node"], ["--version"]),
    ("npm", ["npm"], ["--version"]),
    ("pnpm", ["pnpm"], ["--version"]),
    ("yarn", ["yarn"], ["--version"]),
    ("uv", ["uv"], ["--version"]),
    ("Java", ["java"], ["-version"], True),
    ("Go", ["go"], ["version"]),
    ("Rust", ["rustc"], ["--version"]),
    ("Git", ["git"], ["--version"]),
    ("Docker", ["docker"], ["--version"]),
    ("Docker Compose", ["docker", "compose"], ["version"]),
    ("kubectl", ["kubectl"], ["version", "--client"]),
    ("nginx", ["nginx"], ["-v"], True),
    ("redis-server", ["redis-server"], ["--version"]),
    ("mysql", ["mysql"], ["--version"]),
    ("psql", ["psql"], ["--version"]),
    ("sqlite3", ["sqlite3"], ["--version"]),
    ("elasticsearch", ["elasticsearch"], ["--version"]),
]


class EnvPanel(Panel):
    id = "env"

    def __init__(self, app):
        self._grid = ft.ResponsiveRow(spacing=10, run_spacing=10)
        self._summary = ft.Text("", size=12, color=MUTED)
        self._time = ft.Text("", size=12, color=FAINT)
        self._loading = ft.ProgressBar(width=160, visible=False)
        self._scan_lock = threading.Lock()
        super().__init__(app)

    def build(self) -> ft.Control:
        toolbar = ft.Container(
            content=ft.Row(
                [
                    ft.Text("环境", size=13, weight=ft.FontWeight.W_600),
                    self._time,
                    self._loading,
                    ft.Container(expand=True),
                    ft.OutlinedButton("重新检测", on_click=lambda _e: self.scan()),
                ],
                spacing=10,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=16, vertical=10),
            border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)),
        )
        sys_card = self._system_card()
        self._grid.controls.append(sys_card)
        return ft.Column(
            [
                toolbar,
                ft.Container(
                    content=ft.ListView(
                        [ft.Container(content=ft.Column(
                            [self._summary, ft.Container(height=10), self._grid],
                            spacing=0,
                        ), padding=16)],
                        expand=True,
                    ),
                    expand=True,
                    bgcolor="#f8fafc",
                ),
            ],
            spacing=0,
            expand=True,
        )

    def _system_card(self) -> ft.Control:
        try:
            import os
            mem_bytes = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
            mem = f"{mem_bytes / 1024 ** 3:.1f} GB"
        except Exception:
            mem = "未知"
        info = (
            f"{platform.system()} {platform.release()} · {platform.machine()}\n"
            f"Python {platform.python_version()} · {mem} 内存"
        )
        return ft.Container(
            content=card(
                ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Text("本机", size=13, weight=ft.FontWeight.W_600),
                                status_pill("运行中", "ok"),
                            ],
                            spacing=8,
                        ),
                        ft.Text(info, size=12, color=MUTED, selectable=True),
                    ],
                    spacing=8,
                ),
                radius=8,
            ),
            col={"sm": 12, "md": 6, "lg": 4},
        )

    def refresh(self) -> None:
        if not self._summary.value and not self._scanned:
            self.scan()

    @property
    def _scanned(self) -> bool:
        return bool(self._summary.value)

    def scan(self) -> None:
        with self._scan_lock:
            if self._loading.visible:
                return
            self._loading.visible = True
            self._summary.value = ""
        self.app.refresh()

        def worker() -> None:
            started = time.monotonic()
            results: list[dict[str, Any]] = []
            for name, command, args, *stderr_flag in RUNTIMES:
                results.append(self._probe(name, command, args, bool(stderr_flag)))
            rows: list[ft.Control] = [self._system_card()]
            for result in results:
                rows.append(self._env_card(result))
            found = sum(1 for r in results if r["status"] == "ok")
            missing = sum(1 for r in results if r["status"] == "missing")
            others = len(results) - found - missing
            summary_parts = [f"{found} 正常"]
            if others:
                summary_parts.append(f"{others} 异常")
            if missing:
                summary_parts.append(f"{missing} 未安装")
            elapsed = time.monotonic() - started
            self._summary.value = " · ".join(summary_parts)
            self._time.value = f"上次检测 {time.strftime('%H:%M:%S')} · 用时 {elapsed:.1f}s"
            self._grid.controls.clear()
            self._grid.controls.extend(rows)
            self._loading.visible = False
            self.app.refresh()

        self.app.page.run_thread(worker)

    def _probe(
        self, name: str, command: list[str], args: list[str], stderr: bool
    ) -> dict[str, Any]:
        exe = shutil.which(command[0])
        if exe is None:
            return {"name": name, "status": "missing", "version": "未安装", "path": ""}
        try:
            result = subprocess.run(
                [*command, *args],
                capture_output=True,
                text=True,
                timeout=8,
            )
            output = (result.stderr if stderr else result.stdout) or result.stdout
            first = (output or "").strip().splitlines()
            version = first[0] if first else "已安装"
            return {
                "name": name,
                "status": "ok" if result.returncode == 0 else "old",
                "version": version[:120],
                "path": exe,
            }
        except subprocess.TimeoutExpired:
            return {"name": name, "status": "old", "version": "检测超时", "path": exe}
        except Exception:
            return {"name": name, "status": "old", "version": "无法获取版本", "path": exe}

    def _env_card(self, result: dict[str, Any]) -> ft.Control:
        tone = {"ok": "ok", "missing": "neutral", "old": "warn"}[result["status"]]
        label = {"ok": "正常", "missing": "未安装", "old": "异常"}[result["status"]]
        dot = {"ok": "#15803d", "missing": "#9ca3af", "old": "#b45309"}[result["status"]]
        return ft.Container(
            content=card(
                ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Container(
                                    width=7, height=7, border_radius=99, bgcolor=dot
                                ),
                                ft.Text(result["name"], size=13, weight=ft.FontWeight.W_600),
                                status_pill(label, tone),
                            ],
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ft.Text(
                            result["version"],
                            size=12.5,
                            color=TEXT,
                            font_family="monospace",
                            selectable=True,
                            no_wrap=True,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                        ft.Text(
                            result["path"] or "未在 PATH 中找到",
                            size=11,
                            color=FAINT,
                            no_wrap=True,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                    ],
                    spacing=6,
                ),
                radius=8,
            ),
            col={"sm": 12, "md": 6, "lg": 4},
        )
