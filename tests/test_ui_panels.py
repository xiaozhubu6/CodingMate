from __future__ import annotations

from pathlib import Path

import flet as ft

from codingagent.app.controller import AgentController
from codingagent.app.settings import Settings
from codingagent.ui.panels.approvals import ApprovalsPanel
from codingagent.ui.panels.memory import MemoryPanel
from codingagent.ui.panels.sessions import SessionsPanel
from codingagent.ui.panels.tasks import TasksPanel
from codingagent.ui.panels.workers import WorkersPanel


class FakeApp:
    def __init__(self, controller: AgentController, settings: Settings):
        self.controller = controller
        self.settings = settings
        self.page = None
        self.shell = None
        self.chat = None
        self.font_family = None
        self.notices: list[str] = []

    def refresh(self) -> None:
        pass

    def notice(self, text: str, error: bool = False) -> None:
        self.notices.append(text)

    def confirm(self, title: str, body: str, on_ok) -> None:
        pass


def build_app(tmp_path: Path) -> tuple[FakeApp, AgentController]:
    settings = Settings(workspace=str(tmp_path), config_path=str(tmp_path / "config.json"))
    controller = AgentController(settings)
    return FakeApp(controller, settings), controller


def test_new_panels_build_and_refresh(tmp_path: Path) -> None:
    app, controller = build_app(tmp_path)
    try:
        for cls in (SessionsPanel, TasksPanel, WorkersPanel, MemoryPanel, ApprovalsPanel):
            panel = cls(app)
            panel.refresh()
            assert panel.content is not None
    finally:
        controller.shutdown()


def test_memory_panel_renders_entries(tmp_path: Path) -> None:
    from codingagent.engine.memory_store import MemoryStore

    app, controller = build_app(tmp_path)
    try:
        store = MemoryStore(tmp_path / "memory")
        store.write(
            "user/prefs.md",
            "---\nname: 偏好\ndescription: 简短回答\ntype: user\n---\n\n正文\n",
        )
        controller.memory = store
        panel = MemoryPanel(app)
        panel.refresh()
        assert panel.content is not None
    finally:
        controller.shutdown()


def test_explorer_create_rename_delete(tmp_path: Path) -> None:
    from codingagent.ui.panels.workbench import WorkbenchPanel

    app, controller = build_app(tmp_path)
    try:
        panel = WorkbenchPanel(app)
        panel.refresh()

        folder = panel._create_folder(tmp_path, "pkg")
        assert folder is not None and folder.is_dir()

        file = panel._create_file(folder, "a.py")
        assert file is not None and file.is_file()

        renamed = panel._rename_to(file, "b.py")
        assert renamed is not None and renamed.is_file()
        assert not (folder / "a.py").exists()

        assert panel._delete_path(folder)
        assert not folder.exists()

        assert panel._create_file(tmp_path, "../escape.py") is None
        assert panel._create_folder(tmp_path, "bad/name") is None
        assert panel._delete_path(tmp_path.resolve()) is False
    finally:
        controller.shutdown()


def test_workbench_nests_tree_and_renders_code(tmp_path: Path) -> None:
    from codingagent.ui.panels.workbench import WorkbenchPanel

    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("one\ntwo\n", encoding="utf-8")
    (tmp_path / "top.txt").write_text("hello\n", encoding="utf-8")

    app, controller = build_app(tmp_path)
    try:
        panel = WorkbenchPanel(app)
        panel.refresh()

        dir_rows = [
            control
            for control in panel.file_tree.controls
            if hasattr(control, "content") and isinstance(control.content, ft.Row)
        ]
        children = [
            control
            for control in panel.file_tree.controls
            if isinstance(control, ft.Column)
        ]
        assert children and children[0].controls, "目录子节点必须嵌套在子列里"

        panel.open_file(tmp_path / "pkg" / "a.py", "pkg/a.py")
        editor = panel._editors["pkg/a.py"]
        assert editor.value == "one\ntwo\n"

        editor.value = "changed\n"
        panel._dirty.add("pkg/a.py")
        assert panel.save_active()
        assert (tmp_path / "pkg" / "a.py").read_text(encoding="utf-8") == "changed\n"
    finally:
        controller.shutdown()
