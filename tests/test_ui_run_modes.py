from __future__ import annotations

from pathlib import Path

import flet as ft
import pytest

from codingagent.app.settings import Settings
from codingagent.ui import app as ui_app


@pytest.fixture
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return tmp_path


def test_desktop_client_cached(fake_home: Path) -> None:
    assert ui_app._desktop_client_cached() is False
    bundle = fake_home / ".flet" / "client" / "flet-desktop-full-1.1.2" / "Flet.app"
    bundle.mkdir(parents=True)
    assert ui_app._desktop_client_cached() is True


def test_ensure_web_assets_bundles_cjk_font(
    fake_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "fake-font.ttf"
    source.write_bytes(b"font-data")
    monkeypatch.setattr(ui_app, "_CJK_FONT_SOURCE", source)

    assets_dir, family = ui_app._ensure_web_assets()
    assert family == "CJK"
    root = Path(assets_dir)
    assert (root / "assets" / "fonts" / "cjk.ttf").read_bytes() == b"font-data"
    manifest = (root / "assets" / "FontManifest.json").read_text(encoding="utf-8")
    assert '"family": "CJK"' in manifest

    again_dir, again_family = ui_app._ensure_web_assets()
    assert (again_dir, again_family) == (assets_dir, family)


def test_ensure_web_assets_without_system_font(
    fake_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ui_app, "_CJK_FONT_SOURCE", tmp_path / "missing.ttf")
    assert ui_app._ensure_web_assets() == (None, None)


def test_run_desktop_mode(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict] = []
    monkeypatch.setattr(ft, "run", lambda main, **kw: calls.append(kw))
    ui_app.run(Settings(workspace=str(fake_home)), mode="desktop")
    assert calls == [{}]


def test_run_web_mode_uses_local_assets(
    fake_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "fake-font.ttf"
    source.write_bytes(b"font-data")
    monkeypatch.setattr(ui_app, "_CJK_FONT_SOURCE", source)
    calls: list[dict] = []
    monkeypatch.setattr(ft, "run", lambda main, **kw: calls.append(kw))

    ui_app.run(Settings(workspace=str(fake_home)), mode="web")
    assert len(calls) == 1
    assert calls[0]["view"] == ft.AppView.WEB_BROWSER
    assert calls[0]["no_cdn"] is True
    assert calls[0]["assets_dir"] == str(fake_home / ".codingagent" / "webassets")


def test_run_auto_prefers_cached_desktop(
    fake_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = fake_home / ".flet" / "client" / "flet-desktop-full-1.1.2" / "Flet.app"
    bundle.mkdir(parents=True)
    calls: list[dict] = []
    monkeypatch.setattr(ft, "run", lambda main, **kw: calls.append(kw))
    ui_app.run(Settings(workspace=str(fake_home)))
    assert calls == [{}]


def test_run_auto_falls_back_to_window(
    fake_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "fake-font.ttf"
    source.write_bytes(b"font-data")
    monkeypatch.setattr(ui_app, "_CJK_FONT_SOURCE", source)
    captured: list[dict] = []
    monkeypatch.setattr(
        ui_app, "_run_window", lambda main, **kw: captured.append(kw)
    )
    ui_app.run(Settings(workspace=str(fake_home)))
    assert len(captured) == 1
    assert captured[0]["no_cdn"] is True


def test_run_passes_mode_to_ui(fake_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ui_app, "_ensure_web_assets", lambda: (None, None))
    captured: list[dict] = []

    class FakeUI:
        def __init__(self, page, settings, **kw):
            captured.append(kw)

    monkeypatch.setattr(ui_app, "CodingAgentUI", FakeUI)
    monkeypatch.setattr(ft, "run", lambda main, **kw: main(object()))
    ui_app.run(Settings(workspace=str(fake_home)), mode="web")
    assert captured == [{"font_family": None, "mode": "web"}]


def _bare_ui(mode: str) -> ui_app.CodingAgentUI:
    ui = ui_app.CodingAgentUI.__new__(ui_app.CodingAgentUI)
    ui.mode = mode
    return ui


def test_native_picker_uses_pywebview_in_window_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys
    import types

    calls: list[dict] = []

    class FakeWindow:
        def create_file_dialog(self, dialog_type, directory=""):
            calls.append({"type": dialog_type, "directory": directory})
            return ("/picked/dir",)

    fake = types.ModuleType("webview")
    fake.FOLDER_DIALOG = 20
    fake.windows = [FakeWindow()]
    monkeypatch.setitem(sys.modules, "webview", fake)

    picked = _bare_ui("window")._pick_directory_native("/start")
    assert picked == "/picked/dir"
    assert calls == [{"type": 20, "directory": "/start"}]


def test_native_picker_osascript_success(monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    captured: list[list[str]] = []

    def fake_run(cmd, **kw):
        captured.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="/picked/dir\n", stderr="")

    monkeypatch.setattr(ui_app.subprocess, "run", fake_run)
    picked = _bare_ui("web")._pick_directory_native('/start"dir')
    assert picked == "/picked/dir"
    assert captured[0][0] == "osascript"
    assert '/start\\"dir' in captured[0][2]


def test_native_picker_osascript_cancel(monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(
            cmd, 1, stdout="", stderr="execution error: User canceled. (-128)"
        )

    monkeypatch.setattr(ui_app.subprocess, "run", fake_run)
    assert _bare_ui("web")._pick_directory_native("/start") is None


def test_native_picker_osascript_error(monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom")

    monkeypatch.setattr(ui_app.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="boom"):
        _bare_ui("web")._pick_directory_native("/start")