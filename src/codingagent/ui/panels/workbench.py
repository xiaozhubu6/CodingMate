"""工作台面板：项目树 + Git 变更 + 代码预览/diff + 聊天右抽屉 + 终端底抽屉。

布局对应原型 v5.3：

    ┌──────────┬──────────────────────────┬──────────┐
    │ 树(250)  │ 代码区（标签 + 内容）      │ 聊天(430)│
    │ 文件/Git │                          │          │
    ├──────────┴──────────────────────────┴──────────┤
    │ 终端抽屉（可拖拽调高，双击拖柄复位）              │
    └────────────────────────────────────────────────┘
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import flet as ft

from codingagent.app import git_ops
from codingagent.tools.base import atomic_write
from codingagent.ui.panels import Panel
from codingagent.ui.panels.chat import ChatDrawer
from codingagent.ui.theme import (
    ACCENT,
    ACCENT_SOFT,
    BORDER,
    CODE_BG,
    DIFF_ADD,
    DIFF_ADD_FG,
    DIFF_DEL,
    DIFF_DEL_FG,
    DIFF_HUNK,
    DIFF_HUNK_FG,
    DIFF_META,
    FAINT,
    MUTED,
    NAV_BG,
    TERM_BG,
    TERM_BLUE,
    TERM_DIM,
    TERM_FG,
    TERM_GREEN,
    TEXT,
)
from codingagent.ui.widgets import empty_hint, icon_btn, pill, section_title

if TYPE_CHECKING:  # pragma: no cover
    from codingagent.ui.app import CodingAgentUI

IGNORED_DIRS = {
    ".git", ".hg", ".svn", "__pycache__", "node_modules", ".venv", "venv",
    ".idea", ".vscode", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    "dist", "build", ".next", ".nuxt", "target", ".tox", ".eggs",
}
MAX_TREE_NODES = 800
MAX_FILE_ROWS = 1500
MAX_DIFF_ROWS = 2000
TERM_DEFAULT = 235
TERM_MIN = 110
MAX_EDIT_BYTES = 1_500_000


FILE_ICONS = {
    ".py": "CODE",
    ".js": "JAVASCRIPT",
    ".ts": "JAVASCRIPT",
    ".tsx": "JAVASCRIPT",
    ".jsx": "JAVASCRIPT",
    ".json": "DATA_OBJECT",
    ".md": "DESCRIPTION",
    ".html": "WEB",
    ".css": "STYLE",
    ".toml": "SETTINGS",
    ".yaml": "SETTINGS",
    ".yml": "SETTINGS",
    ".txt": "DESCRIPTION",
    ".sh": "TERMINAL",
}

TREE_FILE = 0
TREE_GIT = 1


def _git_branch(workspace: Path) -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=workspace, capture_output=True, text=True, timeout=5,
        )
        return out.stdout.strip() or ""
    except Exception:
        return ""


def _parse_status(output: str) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    for line in output.splitlines():
        if len(line) < 4:
            continue
        xy, path = line[:2], line[3:].strip()
        # git_ops 在无输出时返回「(无输出)」之类的占位文本，过滤掉
        if xy[0] not in "MADRC ?" or xy[1] not in "MDARC ?":
            continue
        if " -> " in path:
            path = path.split(" -> ")[-1]
        entries.append({"xy": xy, "path": path})
    return entries


class WorkbenchPanel(Panel):
    id = "workbench"

    def __init__(self, app: "CodingAgentUI"):
        self.chat = ChatDrawer(app)
        self._open_files: dict[str, ft.Container] = {}
        self._active_file: str | None = None
        self._tree_tab = TREE_FILE
        self._diff_cache: dict[str, str] = {}
        self._term_lines: ft.ListView | None = None
        self._term_cwd = str(app.controller.workspace)
        self._tree_workspace: Path | None = None
        self._editors: dict[str, ft.TextField] = {}
        self._saved_text: dict[str, str] = {}
        self._dirty: set[str] = set()
        self._suppress_change = False
        self._editor_read_only: set[str] = set()
        self._selected_path: Path | None = None
        self._selected_control: ft.Container | None = None
        self.clipboard = ft.Clipboard()
        super().__init__(app)

    # -- 构建 --------------------------------------------------------------

    def build(self) -> ft.Control:
        self.tree_tabs = ft.Row(
            [
                self._tree_tab_btn("文件", TREE_FILE),
                self._tree_tab_btn("Git", TREE_GIT),
            ],
            spacing=16,
        )
        self.file_tree = ft.ListView(expand=True, spacing=0, padding=ft.Padding(4, 0, 4, 8))
        self.git_view = ft.Column(expand=True, spacing=0, scroll=ft.ScrollMode.AUTO)
        self.tree_body = ft.Container(content=self.file_tree, expand=True)
        self.tree_col = ft.Container(
            content=ft.Column(
                [
                    ft.Container(
                        content=ft.Column(
                            [
                                ft.Row(
                                    [
                                        ft.Text(
                                            "资源管理器",
                                            size=10.5,
                                            color=MUTED,
                                            weight=ft.FontWeight.W_600,
                                        ),
                                        ft.Text(
                                            self.app.controller.workspace.name or "工作区",
                                            size=10.5,
                                            color=FAINT,
                                            no_wrap=True,
                                            overflow=ft.TextOverflow.ELLIPSIS,
                                            expand=True,
                                        ),
                                        ft.Container(expand=True),
                                        ft.PopupMenuButton(
                                            icon=ft.Icons.MORE_HORIZ,
                                            icon_size=14,
                                            icon_color=MUTED,
                                            tooltip="资源管理器操作",
                                            items=self._explorer_menu_items(),
                                        ),
                                    ],
                                    spacing=2,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                                self.tree_tabs,
                            ],
                            spacing=6,
                        ),
                        padding=ft.Padding.symmetric(horizontal=10, vertical=8),
                        border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)),
                    ),
                    self.tree_body,
                ],
                spacing=0,
                expand=True,
            ),
            width=250,
            bgcolor=NAV_BG,
            border=ft.Border.only(right=ft.BorderSide(1, BORDER)),
        )

        self.tab_strip = ft.Row(spacing=0, scroll=ft.ScrollMode.AUTO)
        self.breadcrumb = ft.Text("", size=11, color=MUTED)
        self.code_body = ft.Container(
            content=empty_hint("从左侧资源管理器打开文件（可编辑，⌘S 保存）"),
            expand=True,
            bgcolor=CODE_BG,
        )
        self.code_col = ft.Column(
            [
                ft.Container(
                    content=ft.Row(
                        [self.tab_strip, self._tab_tools()],
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=ft.Padding.only(left=8, right=8),
                    border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)),
                    bgcolor="#f8fafc",
                ),
                ft.Container(
                    content=ft.Row([self.breadcrumb], spacing=8),
                    padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                    bgcolor=CODE_BG,
                ),
                self.code_body,
                self._terminal(),
            ],
            spacing=0,
            expand=True,
        )

        return ft.Row(
            [self.tree_col, self.code_col, self.chat.container],
            spacing=0,
            expand=True,
        )

    def _tree_tab_btn(self, label: str, tab: int) -> ft.Control:
        def switch(_event: Any) -> None:
            self._tree_tab = tab
            self.refresh()

        return ft.TextButton(
            label,
            on_click=switch,
            style=ft.ButtonStyle(
                color=ACCENT if self._tree_tab == tab else MUTED,
                padding=ft.Padding.symmetric(horizontal=4, vertical=2),
                text_style=ft.TextStyle(
                    size=12,
                    weight=ft.FontWeight.W_600,
                    font_family=self.app.font_family,
                ),
            ),
        )

    def _tab_tools(self) -> ft.Control:
        self.save_btn = ft.TextButton("保存", on_click=self._on_save, disabled=True)
        self.revert_btn = ft.TextButton("还原", on_click=self._on_revert, disabled=True)
        return ft.Row(
            [
                self.save_btn,
                self.revert_btn,
                icon_btn(ft.Icons.SEARCH, "快速打开文件", self._quick_open, size=13),
                icon_btn(ft.Icons.TERMINAL, "显示/收起终端", self._toggle_term, size=13),
                icon_btn(ft.Icons.ACCOUNT_TREE, "定位到 Git 变更区", self._jump_to_git, size=13),
            ],
            spacing=0,
        )

    def _workspace_files(self) -> list[str]:
        workspace = self.app.controller.workspace
        files: list[str] = []
        for path in workspace.rglob("*"):
            if len(files) >= 2000:
                break
            if not path.is_file():
                continue
            parts = path.relative_to(workspace).parts
            if any(part in IGNORED_DIRS or (part.startswith(".") and part not in (".env",)) for part in parts):
                continue
            files.append(path.relative_to(workspace).as_posix())
        return files

    def _quick_open(self, _event: Any) -> None:
        results = ft.ListView(expand=True, spacing=2)
        files = self._workspace_files()

        def fill(query: str) -> None:
            needle = query.strip().lower()
            results.controls.clear()
            for rel in files:
                if needle and needle not in rel.lower():
                    continue
                results.controls.append(
                    ft.TextButton(
                        rel,
                        on_click=lambda _e, r=rel: self._open_quick(r),
                        style=ft.ButtonStyle(alignment=ft.Alignment.CENTER_LEFT),
                    )
                )
                if len(results.controls) >= 200:
                    break
            if results.page:
                results.page.update()

        def on_change(event: Any) -> None:
            fill(event.control.value or "")

        field = ft.TextField(
            hint_text="输入文件名过滤…",
            autofocus=True,
            dense=True,
            on_change=on_change,
        )
        fill("")
        self.page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text("快速打开"),
                content=ft.Column(
                    [field, ft.Container(content=results, height=360, width=520)],
                    tight=True,
                    spacing=8,
                ),
                actions=[ft.TextButton("关闭", on_click=lambda _e: self.page.pop_dialog())],
            )
        )
        self.app.refresh()

    def _open_quick(self, rel: str) -> None:
        self.page.pop_dialog()
        path = Path(self.app.controller.workspace) / rel
        self.open_file(path, rel)

    # -- 终端 --------------------------------------------------------------

    def _terminal(self) -> ft.Control:
        self.term_open = False
        self.term_height = TERM_DEFAULT
        self._term_lines = ft.ListView(
            expand=True, spacing=0, auto_scroll=True, padding=ft.Padding(8, 4, 8, 4)
        )
        self.term_input = ft.TextField(
            hint_text="输入命令（不支持交互式程序）…",
            dense=True,
            border=ft.InputBorder.NONE,
            text_style=ft.TextStyle(
                color=TERM_FG, font_family="monospace", size=12.5
            ),
            cursor_color=TERM_FG,
            expand=True,
            on_submit=self._term_run,
        )
        self.term_input_row = ft.Container(
            content=ft.Row(
                [
                    ft.Text("➜", color=TERM_GREEN, font_family="monospace", size=12.5),
                    ft.Text(
                        self._term_cwd_display(),
                        color=TERM_BLUE,
                        font_family="monospace",
                        size=12.5,
                    ),
                    self.term_input,
                ],
                spacing=4,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.Padding.symmetric(horizontal=8, vertical=4),
        )
        self.term_container = ft.Container(
            content=ft.Column(
                [self._term_lines, self.term_input_row], spacing=0, expand=True
            ),
            bgcolor=TERM_BG,
            height=0,
            visible=False,
            animate=ft.Animation(150, ft.AnimationCurve.EASE_OUT),
        )

        self._drag_last_y: float | None = None

        def on_pan(event: ft.DragUpdateEvent) -> None:
            # flet 1.1.2 的 DragUpdateEvent 没有 delta_y，用 global_position 差值
            if self._drag_last_y is None:
                self._drag_last_y = event.global_position.y
                return
            dy = event.global_position.y - self._drag_last_y
            self._drag_last_y = event.global_position.y
            self.term_height = max(
                TERM_MIN, min(self.term_height + dy, 640)
            )
            self.term_container.height = self.term_height
            self.app.refresh()

        def on_pan_end(_event: Any) -> None:
            self._drag_last_y = None

        def on_double_tap(_event: Any) -> None:
            self.term_height = TERM_DEFAULT
            self.term_container.height = TERM_DEFAULT
            self.app.refresh()

        drag = ft.GestureDetector(
            content=ft.Container(height=5, bgcolor=BORDER),
            on_pan_update=on_pan,
            on_pan_end=on_pan_end,
            on_double_tap=on_double_tap,
            mouse_cursor=ft.MouseCursor.RESIZE_UP_DOWN,
        )
        return ft.Container(
            content=ft.Column(
                [
                    drag,
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Text("终端", size=12, weight=ft.FontWeight.W_600, color=TERM_FG),
                                ft.Text(self._term_cwd_display(), size=11, color=TERM_DIM),
                                icon_btn(
                                    ft.Icons.CLOSE,
                                    "收起终端",
                                    self._toggle_term,
                                    size=13,
                                    color=TERM_DIM,
                                ),
                            ],
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                        bgcolor="#1e293b",
                    ),
                    self.term_container,
                ],
                spacing=0,
            ),
            border=ft.Border.only(top=ft.BorderSide(1, "#334155")),
        )

    def _term_cwd_display(self) -> str:
        try:
            rel = os.path.relpath(self._term_cwd, self.app.controller.workspace)
        except ValueError:
            rel = self._term_cwd
        return "~" if rel == "." else ("~/" + rel if not rel.startswith(("..", "/")) else rel)

    def _toggle_term(self, _event: Any) -> None:
        self.term_open = not self.term_open
        if self.term_open:
            self.term_container.visible = True
            self.term_container.height = self.term_height
        else:
            self.term_container.visible = False
            self.term_container.height = 0
        self.app.refresh()

    def _term_print(self, text: str, color: str = TERM_FG) -> None:
        for line in text.splitlines() or [""]:
            self._term_lines.controls.append(
                ft.Text(
                    line if line else " ",
                    color=color,
                    font_family="monospace",
                    size=12.5,
                    selectable=True,
                )
            )
        self.app.refresh()

    def _term_run(self, _event: Any) -> None:
        command = (self.term_input.value or "").strip()
        if not command:
            return
        self.term_input.value = ""
        self._term_print(
            f"➜ {self._term_cwd_display()} {command}", TERM_GREEN
        )
        if command == "clear":
            self._term_lines.controls.clear()
            self.app.refresh()
            return
        if command.startswith("cd "):
            target = command[3:].strip().strip('"').strip("'")
            new_cwd = os.path.expanduser(target)
            if not os.path.isabs(new_cwd):
                new_cwd = os.path.join(self._term_cwd, new_cwd)
            new_cwd = os.path.normpath(new_cwd)
            if os.path.isdir(new_cwd):
                self._term_cwd = new_cwd
                self._term_print(f"cd {self._term_cwd_display()}", TERM_DIM)
            else:
                self._term_print(f"cd: no such directory: {target}", TERM_DIM)
            self.app.refresh()
            return

        def worker() -> None:
            try:
                result = subprocess.run(
                    command,
                    shell=True,
                    cwd=self._term_cwd,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                if result.stdout:
                    self._term_print(result.stdout.rstrip())
                if result.stderr:
                    self._term_print(result.stderr.rstrip(), TERM_DIM)
                if result.returncode != 0:
                    self._term_print(f"[exit {result.returncode}]", TERM_DIM)
            except subprocess.TimeoutExpired:
                self._term_print("[超时 60s，已终止]", TERM_DIM)
            except Exception as exc:  # noqa: BLE001
                self._term_print(f"[错误] {exc}", TERM_DIM)

        self.app.page.run_thread(worker)

    # -- 项目树 ------------------------------------------------------------

    def _build_tree(self) -> None:
        self.file_tree.controls.clear()
        workspace = self.app.controller.workspace
        counter = [0]
        self._add_directory(workspace, self.file_tree.controls, 0, counter)
        if counter[0] >= MAX_TREE_NODES:
            self.file_tree.controls.append(
                ft.Text("…节点过多，已截断", size=11, color=FAINT)
            )

    def _add_directory(
        self, directory: Path, target: list, depth: int, counter: list[int]
    ) -> None:
        try:
            entries = sorted(
                directory.iterdir(), key=lambda p: (p.is_file(), p.name.lower())
            )
        except OSError:
            return
        for entry in entries:
            if counter[0] >= MAX_TREE_NODES:
                return
            if entry.is_dir():
                if entry.name in IGNORED_DIRS or entry.name.startswith("."):
                    continue
                counter[0] += 1
                # Children must be nested inside this directory's own column.
                children = ft.Column(spacing=0, visible=False)
                target.append(self._dir_row(entry, children, depth))
                target.append(children)
                if depth < 12:
                    self._add_directory(entry, children.controls, depth + 1, counter)
            else:
                counter[0] += 1
                target.append(
                    self._file_row(entry, relative_to=self.app.controller.workspace, indent=depth)
                )

    def _reload_tree(self) -> None:
        self.file_tree.controls.clear()
        self._tree_workspace = None
        self.refresh()

    def _dir_row(self, path: Path, children: ft.Column, indent: int) -> ft.Control:
        chevron = ft.Icon(
            ft.Icons.EXPAND_MORE, size=14, color=MUTED
        )

        def toggle(_event: Any) -> None:
            self._select_row(path, row)
            children.visible = not children.visible
            chevron.icon = (
                ft.Icons.CHEVRON_RIGHT if not children.visible else ft.Icons.EXPAND_MORE
            )
            self.app.refresh()

        row = ft.Container(
            content=ft.Row(
                [chevron, ft.Icon(ft.Icons.FOLDER, size=14, color="#f59e0b"), ft.Text(path.name, size=12.5)],
                spacing=4,
            ),
            padding=ft.Padding.only(left=2 + indent * 12, right=4, top=3, bottom=3),
            border_radius=5,
            on_click=toggle,
            ink=True,
        )
        return row

    def _file_row(self, path: Path, *, relative_to: Path, indent: int = 0) -> ft.Control:
        ext = path.suffix.lower()
        icon_name = FILE_ICONS.get(ext, "INSERT_DRIVE_FILE")
        icon = getattr(ft.Icons, icon_name, ft.Icons.INSERT_DRIVE_FILE)
        rel = path.relative_to(relative_to).as_posix()
        row = ft.Container(
            content=ft.Row(
                [ft.Icon(icon, size=14, color="#64748b"), ft.Text(path.name, size=12.5)],
                spacing=4,
            ),
            padding=ft.Padding.only(left=2 + indent * 14, right=4, top=3, bottom=3),
            border_radius=5,
            on_click=lambda e, p=path, r=rel: self._open_tree_file(p, r, e.control),
            ink=True,
            tooltip=rel,
        )
        return row

    def _open_tree_file(self, path: Path, rel: str, control: ft.Container) -> None:
        self._select_row(path, control)
        self.open_file(path, rel)

    def _select_row(self, path: Path, control: ft.Container) -> None:
        if self._selected_control is not None and self._selected_control is not control:
            self._selected_control.bgcolor = None
        self._selected_control = control
        control.bgcolor = "#e2e8f0"
        self._selected_path = path

    def _explorer_menu_items(self) -> list[ft.PopupMenuItem]:
        return [
            ft.PopupMenuItem("新建文件", icon=ft.Icons.NOTE_ADD, on_click=lambda _e: self._new_file_in(self._target_directory())),
            ft.PopupMenuItem("新建文件夹", icon=ft.Icons.CREATE_NEW_FOLDER, on_click=lambda _e: self._new_folder_in(self._target_directory())),
            ft.PopupMenuItem("重命名", icon=ft.Icons.DRIVE_FILE_RENAME_OUTLINE, on_click=lambda _e: self._menu_rename()),
            ft.PopupMenuItem("删除", icon=ft.Icons.DELETE_OUTLINE, on_click=lambda _e: self._menu_delete()),
            ft.PopupMenuItem("在 Finder 中显示", icon=ft.Icons.FOLDER_OPEN, on_click=lambda _e: self._menu_reveal()),
            ft.PopupMenuItem("复制相对路径", icon=ft.Icons.CONTENT_COPY, on_click=lambda _e: self._menu_copy()),
            ft.PopupMenuItem("全部折叠", icon=ft.Icons.UNFOLD_LESS, on_click=lambda _e: self._reload_tree()),
            ft.PopupMenuItem("刷新", icon=ft.Icons.REFRESH, on_click=lambda _e: self._reload_tree()),
        ]

    def _menu_rename(self) -> None:
        path = self._require_selection()
        if path is not None:
            self._rename_node(path)

    def _menu_delete(self) -> None:
        path = self._require_selection()
        if path is not None:
            self._delete_node(path)

    def _menu_reveal(self) -> None:
        path = self._require_selection()
        if path is not None:
            self._reveal(path)

    def _menu_copy(self) -> None:
        path = self._require_selection()
        if path is not None:
            self._copy_relative(path)

    def _require_selection(self) -> Path | None:
        if self._selected_path is None:
            self.app.notice("请先在左侧选中文件或目录", error=True)
            return None
        return self._selected_path

    def _target_directory(self) -> Path:
        selected = self._selected_path
        workspace = self.app.controller.workspace
        if selected is None:
            return workspace
        if selected.is_dir():
            return selected
        return selected.parent

    def _create_file(self, directory: Path, name: str) -> Path | None:
        if not self._valid_name(name):
            self.app.notice("非法文件名", error=True)
            return None
        target = (directory / name).resolve()
        if not target.is_relative_to(directory.resolve()):
            self.app.notice("路径越出目录", error=True)
            return None
        if target.exists():
            self.app.notice(f"已存在：{target.name}", error=True)
            return None
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(target, "")
        except OSError as exc:
            self.app.notice(f"创建失败：{exc}", error=True)
            return None
        return target

    def _create_folder(self, directory: Path, name: str) -> Path | None:
        if not self._valid_name(name):
            self.app.notice("非法文件夹名", error=True)
            return None
        target = (directory / name).resolve()
        if not target.is_relative_to(directory.resolve()):
            self.app.notice("路径越出目录", error=True)
            return None
        try:
            target.mkdir(parents=False, exist_ok=True)
        except OSError as exc:
            self.app.notice(f"创建失败：{exc}", error=True)
            return None
        return target

    def _rename_to(self, path: Path, name: str) -> Path | None:
        if not self._valid_name(name):
            self.app.notice("非法名称", error=True)
            return None
        target = path.with_name(name)
        if target.exists():
            self.app.notice(f"已存在：{name}", error=True)
            return None
        try:
            path.rename(target)
        except OSError as exc:
            self.app.notice(f"重命名失败：{exc}", error=True)
            return None
        self._close_editors_under(path)
        return target

    def _delete_path(self, path: Path) -> bool:
        workspace = self.app.controller.workspace.resolve()
        if path.resolve() == workspace:
            self.app.notice("不能删除工作区根目录", error=True)
            return False
        try:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        except OSError as exc:
            self.app.notice(f"删除失败：{exc}", error=True)
            return False
        self._close_editors_under(path)
        return True

    def _new_file_in(self, directory: Path) -> None:
        def create(name: str) -> None:
            target = self._create_file(directory, name)
            if target is None:
                return
            self.refresh()
            rel = target.relative_to(self.app.controller.workspace).as_posix()
            self.open_file(target, rel)

        self._prompt_name("新建文件", "untitled.py", create)

    def _new_folder_in(self, directory: Path) -> None:
        def create(name: str) -> None:
            if self._create_folder(directory, name) is not None:
                self.refresh()

        self._prompt_name("新建文件夹", "new-folder", create)

    def _rename_node(self, path: Path) -> None:
        if path == self.app.controller.workspace.resolve():
            self.app.notice("不能重命名工作区根目录", error=True)
            return

        def rename(name: str) -> None:
            if self._rename_to(path, name) is not None:
                self.refresh()
                self.app.notice(f"已重命名为 {name}")

        self._prompt_name("重命名", path.name, rename)

    def _delete_node(self, path: Path) -> None:
        if path.resolve() == self.app.controller.workspace.resolve():
            self.app.notice("不能删除工作区根目录", error=True)
            return
        kind = "目录" if path.is_dir() else "文件"

        def do_delete() -> None:
            if self._delete_path(path):
                self.refresh()
                self.app.notice(f"已删除{kind} {path.name}")

        self.app.confirm(
            f"删除{kind}",
            f"确定删除「{path.name}」？" + ("目录内容会一并删除。" if path.is_dir() else ""),
            do_delete,
        )

    def _reveal(self, path: Path) -> None:
        if sys.platform != "darwin":
            self.app.notice("仅支持 macOS 的 Finder", error=True)
            return
        try:
            subprocess.run(["open", "-R", str(path)], check=False)
        except OSError as exc:
            self.app.notice(f"打开 Finder 失败：{exc}", error=True)

    def _copy_relative(self, path: Path) -> None:
        try:
            rel = path.resolve().relative_to(self.app.controller.workspace.resolve()).as_posix()
        except ValueError:
            rel = str(path)
        self.app.page.run_task(self.clipboard.set, rel)
        self.app.notice(f"已复制：{rel}")

    def _close_editors_under(self, path: Path) -> None:
        workspace = self.app.controller.workspace.resolve()
        old = path.resolve()
        for rel in list(self._open_files):
            target = (workspace / rel).resolve()
            if target == old or old in target.parents:
                self._do_close(rel)

    @staticmethod
    def _valid_name(name: str) -> bool:
        return bool(name) and name not in (".", "..") and "/" not in name and "\\" not in name

    def _prompt_name(self, title: str, default: str, on_ok) -> None:
        field = ft.TextField(label="名称", value=default, autofocus=True)

        def save(_e) -> None:
            name = (field.value or "").strip()
            self.page.pop_dialog()
            if name:
                on_ok(name)

        self.page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text(title),
                content=field,
                actions=[
                    ft.TextButton("取消", on_click=lambda _e: self.page.pop_dialog()),
                    ft.FilledButton("确定", on_click=save),
                ],
            )
        )
        self.app.refresh()

    # -- 文件打开 / 代码预览 ------------------------------------------------

    def open_file(self, path: Path, rel: str) -> None:
        self._open_files[rel] = True
        self._active_file = rel
        self._render_tabs()
        editor = self._editors.get(rel)
        if editor is not None:
            self._reload_if_changed(rel, path)
            self._show_editor(rel, read_only=rel in self._editor_read_only)
            return

        try:
            size = path.stat().st_size
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            self._show_code([ft.Text(f"无法读取：{exc}", size=12, color="#b91c1c")], rel)
            return

        read_only = size > MAX_EDIT_BYTES
        editor = ft.TextField(
            value=text,
            multiline=True,
            min_lines=24,
            max_lines=None,
            expand=True,
            autofocus=True,
            read_only=read_only,
            text_style=ft.TextStyle(font_family="monospace", size=12.5),
            content_padding=ft.Padding.all(12),
            border=ft.InputBorder.NONE,
            on_change=lambda _e, r=rel: self._mark_dirty(r),
        )
        self._editors[rel] = editor
        self._saved_text[rel] = text
        if read_only:
            self._editor_read_only.add(rel)
        self._show_editor(rel, read_only=read_only)

    def _show_editor(self, rel: str, read_only: bool = False) -> None:
        editor = self._editors.get(rel)
        if editor is None:
            return
        lines = len(self._saved_text.get(rel, "").splitlines())
        suffix = f"{lines} 行"
        suffix += " · 只读（文件过大）" if read_only else " · 可编辑，⌘S 保存（无高亮）"
        self.breadcrumb.value = rel + f" · {suffix}"
        self.code_body.content = ft.Container(
            content=editor,
            bgcolor="#f6f8fa",
            expand=True,
        )
        self._update_editor_buttons()
        self.app.refresh()

    def _mark_dirty(self, rel: str) -> None:
        if self._suppress_change:
            return
        was_dirty = rel in self._dirty
        self._dirty.add(rel)
        if not was_dirty:
            self._render_tabs()
            self._update_editor_buttons()

    def _update_editor_buttons(self) -> None:
        rel = self._active_file
        active = rel is not None and rel in self._editors
        dirty = active and rel in self._dirty
        if hasattr(self, "save_btn"):
            self.save_btn.disabled = not dirty
            self.revert_btn.disabled = not active
        self.app.refresh()

    def _on_save(self, _event: Any) -> None:
        self.save_active()

    def _on_revert(self, _event: Any) -> None:
        self.revert_active()

    def save_active(self) -> bool:
        rel = self._active_file
        if rel is None or rel not in self._editors:
            return False
        if rel in self._editor_read_only:
            self.app.notice(f"{rel} 只读，无法保存", error=True)
            return False
        if rel not in self._dirty:
            return False
        editor = self._editors[rel]
        content = editor.value or ""
        workspace = self.app.controller.workspace.resolve()
        target = (workspace / rel).resolve()
        if not target.is_relative_to(workspace):
            self.app.notice(f"拒绝写入工作区外路径：{rel}", error=True)
            return False
        try:
            atomic_write(target, content)
        except OSError as exc:
            self.app.notice(f"保存失败：{exc}", error=True)
            return False
        self._saved_text[rel] = content
        self._dirty.discard(rel)
        self._render_tabs()
        self._update_editor_buttons()
        self.app.notice(f"已保存 {rel}")
        return True

    def revert_active(self) -> bool:
        rel = self._active_file
        if rel is None or rel not in self._editors:
            return False
        target = Path(self.app.controller.workspace) / rel
        try:
            disk = target.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            self.app.notice(f"读取失败：{exc}", error=True)
            return False
        self._suppress_change = True
        self._editors[rel].value = disk
        self._suppress_change = False
        self._saved_text[rel] = disk
        self._dirty.discard(rel)
        self._render_tabs()
        self._update_editor_buttons()
        self.app.notice(f"已还原 {rel}")
        return True

    def _reload_if_changed(self, rel: str, path: Path) -> None:
        try:
            disk = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        if disk == self._saved_text.get(rel):
            return
        if rel in self._dirty:
            self.app.notice(
                f"{rel} 在磁盘上已变化，保留你未保存的编辑（可点还原放弃）", error=True
            )
            return
        self._suppress_change = True
        self._editors[rel].value = disk
        self._suppress_change = False
        self._saved_text[rel] = disk

    def _show_code(self, controls: list[ft.Control], rel: str, suffix: str = "") -> None:
        self.breadcrumb.value = rel + (f" · {suffix}" if suffix else "")
        self.code_body.content = ft.Container(
            content=ft.Column(controls, spacing=0, expand=True),
            bgcolor=CODE_BG,
            expand=True,
        )
        self.app.refresh()

    def _render_tabs(self) -> None:
        self.tab_strip.controls.clear()
        for rel in list(self._open_files):
            active = rel == self._active_file
            label = rel.split("/")[-1]
            if rel in self._dirty:
                label = "● " + label
            self.tab_strip.controls.append(
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Text(label, size=12, color=TEXT if active else MUTED),
                            icon_btn(
                                ft.Icons.CLOSE,
                                "关闭",
                                lambda _e, r=rel: self._close_file(r),
                                size=11,
                                color=FAINT,
                            ),
                        ],
                        spacing=2,
                    ),
                    padding=ft.Padding.symmetric(horizontal=8, vertical=6),
                    border=ft.Border.only(
                        bottom=ft.BorderSide(2, ACCENT if active else "transparent")
                    ),
                    on_click=lambda _e, r=rel: self._activate_file(r),
                )
            )
        self.app.refresh()

    def _activate_file(self, rel: str) -> None:
        if rel not in self._open_files:
            return
        self._active_file = rel
        self._render_tabs()
        path = Path(self.app.controller.workspace) / rel
        self.open_file(path, rel)

    def _close_file(self, rel: str) -> None:
        if rel in self._dirty:
            self.app.confirm(
                "关闭未保存文件",
                f"{rel} 有未保存修改，确定放弃？",
                lambda: self._do_close(rel),
            )
            return
        self._do_close(rel)

    def _do_close(self, rel: str) -> None:
        self._open_files.pop(rel, None)
        self._editors.pop(rel, None)
        self._saved_text.pop(rel, None)
        self._dirty.discard(rel)
        self._editor_read_only.discard(rel)
        if self._active_file == rel:
            self._active_file = None
            self.breadcrumb.value = ""
            self.code_body.content = ft.Container(
                content=empty_hint("从左侧资源管理器打开文件（可编辑，⌘S 保存）"),
                bgcolor=CODE_BG,
                expand=True,
            )
        self._render_tabs()
        self._update_editor_buttons()
        self.app.refresh()

    # -- Git 视图 ----------------------------------------------------------

    def _jump_to_git(self, _event: Any) -> None:
        self._jump_to_tree_tab(TREE_GIT)

    def _jump_to_tree_tab(self, tab: int) -> None:
        self._tree_tab = tab
        self.refresh()

    def refresh(self) -> None:
        workspace = self.app.controller.workspace
        if self._tree_workspace != workspace:
            self._tree_workspace = workspace
            self._open_files.clear()
            self._editors.clear()
            self._saved_text.clear()
            self._dirty.clear()
            self._editor_read_only.clear()
            self._active_file = None
            self.file_tree.controls.clear()
            self.breadcrumb.value = ""
            self._term_cwd = str(workspace)
            self.code_body.content = ft.Container(
                content=empty_hint("从左侧资源管理器打开文件（可编辑，⌘S 保存）"),
                bgcolor=CODE_BG,
                expand=True,
            )
            self._render_tabs()
            self._update_editor_buttons()
        self.tree_tabs.controls.clear()
        self.tree_tabs.controls.extend(
            [self._tree_tab_btn("文件", TREE_FILE), self._tree_tab_btn("Git", TREE_GIT)]
        )
        if self._tree_tab == TREE_GIT:
            self._build_git_view()
            self.tree_body.content = self.git_view
        else:
            if not self.file_tree.controls:
                self._build_tree()
            self.tree_body.content = self.file_tree
        self.app.refresh()

    def _build_git_view(self) -> None:
        self.git_view.controls.clear()
        workspace = self.app.controller.workspace
        branch = _git_branch(workspace)
        status = git_ops.git_status(workspace)
        entries = _parse_status(status)

        staged = [e for e in entries if e["xy"][0] in "MADR"]
        modified = [e for e in entries if e["xy"][1] in "MD"]
        untracked = [e for e in entries if e["xy"] == "??"]

        self.git_view.controls.append(
            ft.Container(
                content=ft.Column(
                    [
                        ft.Row(
                            [
                                ft.Icon(ft.Icons.ACCOUNT_TREE, size=13, color=MUTED),
                                ft.Text(
                                    branch or "无分支",
                                    size=11.5,
                                    color=TEXT,
                                    font_family="monospace",
                                    no_wrap=True,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.REFRESH,
                                    icon_size=13,
                                    icon_color=MUTED,
                                    tooltip="刷新状态",
                                    on_click=lambda _e: self._build_git_view(),
                                ),
                                *self._git_actions(),
                            ],
                            spacing=2,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ft.Divider(height=1),
                    ],
                    spacing=4,
                ),
                padding=ft.Padding.symmetric(horizontal=8, vertical=6),
            )
        )

        def group(title: str, items: list[dict[str, str]]) -> None:
            if not items:
                return
            self.git_view.controls.append(section_title(f"{title} ({len(items)})"))
            for item in items:
                self.git_view.controls.append(self._git_item(item))

        group("暂存的更改", staged)
        group("已修改", modified)
        group("未跟踪", untracked)
        if not entries:
            self.git_view.controls.append(
                ft.Text("工作区干净", size=12, color=FAINT)
            )
        self.app.refresh()

    def _git_actions(self) -> list[ft.Control]:
        def run(title: str, command: list[str], confirm_text: str) -> None:
            def action(_event: Any) -> None:
                def execute() -> None:
                    try:
                        result = subprocess.run(
                            command,
                            cwd=self.app.controller.workspace,
                            capture_output=True,
                            text=True,
                            timeout=120,
                        )
                        output = (result.stdout or "") + (result.stderr or "")
                        self.app.notice(
                            f"{title}完成" if result.returncode == 0 else f"{title}失败"
                        )
                        self._show_git_output(title, output.strip(), result.returncode != 0)
                        self._build_git_view()
                    except Exception as exc:  # noqa: BLE001
                        self.app.notice(f"{title}失败：{exc}", error=True)

                self.app.confirm(
                    title=title,
                    body=confirm_text,
                    on_ok=execute,
                )

            return action

        pull = icon_btn(ft.Icons.ARROW_DOWNWARD, "拉取", run(
            "拉取", ["git", "pull"], "执行 git pull 拉取远端更新？"
        ), size=13)
        commit = icon_btn(ft.Icons.CHECK, "提交", self._commit_dialog, size=13)
        push = icon_btn(ft.Icons.ARROW_UPWARD, "推送", run(
            "推送", ["git", "push"], "执行 git push 推送本地提交？"
        ), size=13)
        return [pull, commit, push]

    def _commit_dialog(self, _event: Any) -> None:
        message = ft.TextField(label="提交信息", multiline=True, min_lines=2, max_lines=5)

        def do_commit(_e: Any) -> None:
            text = (message.value or "").strip()
            if not text:
                return
            self.app.page.pop_dialog()
            output = git_ops.git_commit(self.app.controller.workspace, text)
            self.app.notice("提交完成" if "错误" not in output else "提交失败")
            self._show_git_output("提交", output.strip(), "错误" in output)
            self._build_git_view()

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("提交"),
            content=message,
            actions=[
                ft.TextButton("取消", on_click=lambda _e: self.app.page.pop_dialog()),
                ft.FilledButton("提交", on_click=do_commit),
            ],
        )
        self.app.page.show_dialog(dialog)

    def _git_item(self, item: dict[str, str]) -> ft.Control:
        xy = item["xy"]
        path = item["path"]
        name = path.rsplit("/", 1)[-1]
        parent = path.rsplit("/", 1)[0] if "/" in path else "根目录"
        flag = xy[1] if xy[0] == " " else xy[0]
        color = ACCENT if flag not in ("?", "D") else ("#b91c1c" if flag == "D" else MUTED)

        def open_diff(_event: Any) -> None:
            self._show_diff(path)

        return ft.Container(
            content=ft.Row(
                [
                    ft.Text(flag, size=11.5, width=14, color=color, font_family="monospace"),
                    ft.Text(name, size=12, color="#374151", no_wrap=True),
                    ft.Text(
                        parent,
                        size=10.5,
                        color=FAINT,
                        no_wrap=True,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                ],
                spacing=6,
            ),
            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            border_radius=6,
            on_click=open_diff,
            ink=True,
            tooltip=path,
        )

    # -- diff 视图 ---------------------------------------------------------

    def _show_diff(self, path: str) -> None:
        workspace = self.app.controller.workspace
        diff = self._diff_cache.get(path)
        if diff is None:
            full = git_ops.git_diff(workspace)
            diff = self._extract_diff(full, path)
            self._diff_cache[path] = diff
        rows: list[ft.Control] = []
        if not diff:
            rows.append(ft.Text("该文件无差异（可能是未跟踪文件）", size=12, color=FAINT))
        else:
            for line in diff.splitlines()[:MAX_DIFF_ROWS]:
                rows.append(self._diff_line(line))
        self.breadcrumb.value = f"{path} · diff"
        self._active_file = None
        self._render_tabs()
        self._show_code(rows, path)

    def _extract_diff(self, full: str, path: str) -> str:
        blocks = re.split(r"(?m)^diff --git ", full)
        for block in blocks:
            if not block.strip():
                continue
            header = block.splitlines()[0] if block.splitlines() else ""
            m = re.search(r"b/(\S+)", header)
            target = m.group(1) if m else ""
            if target == path or path.endswith("/" + target) or target.endswith("/" + path):
                return "diff --git " + block
        return ""

    def _diff_line(self, line: str) -> ft.Control:
        if line.startswith("@@"):
            color, bg = DIFF_HUNK_FG, DIFF_HUNK
        elif line.startswith("+"):
            color, bg = DIFF_ADD_FG, DIFF_ADD
        elif line.startswith("-"):
            color, bg = DIFF_DEL_FG, DIFF_DEL
        elif line.startswith(("diff ", "index ", "---", "+++", "new file", "deleted file")):
            color, bg = DIFF_META, None
        else:
            color, bg = "#24292f", None
        return ft.Container(
            content=ft.Text(
                line if line else " ",
                size=12,
                color=color,
                font_family="monospace",
                selectable=True,
            ),
            bgcolor=bg,
            padding=ft.Padding.symmetric(horizontal=8, vertical=1),
        )

    def _show_git_output(self, title: str, output: str, is_error: bool) -> None:
        rows: list[ft.Control] = [
            ft.Text(title, size=13, weight=ft.FontWeight.W_600),
        ]
        for line in output.splitlines() or ["（无输出）"]:
            rows.append(
                ft.Text(
                    line if line else " ",
                    size=12,
                    color="#b91c1c" if is_error else "#24292f",
                    font_family="monospace",
                    selectable=True,
                )
            )
        self._show_code(rows, title)
