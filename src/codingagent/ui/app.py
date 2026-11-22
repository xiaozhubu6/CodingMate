"""Flet 桌面外壳：编排 controller、设置、权限审批与面板。"""

from __future__ import annotations

import asyncio
import json
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import flet as ft
from flet_web import get_package_web_dir

from codingagent.app.commands import CommandRegistry
from codingagent.app.context import expand_references
from codingagent.app.controller import AgentController
from codingagent.app.settings import Settings
from codingagent.engine.events import ApprovalSink
from codingagent.models import ToolCall
from codingagent.ui.shell import Shell

_instances: list["CodingAgentUI"] = []

# macOS 自带的全 Unicode 字体，离线注册给 CanvasKit 渲染中文。
_CJK_FONT_SOURCE = Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf")


class CodingAgentUI(ApprovalSink):
    def __init__(
        self,
        page: ft.Page,
        settings: Settings,
        font_family: str | None = None,
        mode: str = "desktop",
    ):
        self.page = page
        self.settings = settings
        self.mode = mode
        self.controller = AgentController(settings)
        self.font_family = font_family

        self.cancel = threading.Event()
        self.running = False

        self.page.title = "DevDeck"
        self.page.theme_mode = ft.ThemeMode.LIGHT
        if font_family:
            self.page.theme = ft.Theme(font_family=font_family)
        self.page.padding = 0
        self.page.window.width = 1440
        self.page.window.height = 900
        _instances.append(self)

        self.shell = Shell(self)
        self.page.add(self.shell.root)
        self.workspace_picker = ft.FilePicker()
        self.page.services.append(self.workspace_picker)
        self.page.on_keyboard_event = self._on_key
        self.page.on_error = self._on_page_error
        self.shell.switch_panel("workbench")
        self.workbench = self.shell.panel("workbench")
        self.chat = self.workbench.chat
        self.page.services.append(self.chat.file_picker)
        self.page.services.append(self.workbench.clipboard)

        self.controller.set_ask_user(self.ask_user_handler)

        def on_close(_event: Any) -> None:
            from codingagent.app import ops as ops_backend

            ops_backend.close_all()
            self.controller.shutdown()

        self.page.on_close = on_close

        self.chat.render_history()
        self.shell.sync_header()
        self.shell.refresh_sessions()
        self.shell.sync_status()
        self._sync_usage()

    # -- 公共小工具 --------------------------------------------------------

    def refresh(self) -> None:
        try:
            self.page.update()
        except Exception:
            pass

    def _on_key(self, event: Any) -> None:
        if not (event.ctrl or event.meta):
            return
        key = str(getattr(event, "key", "")).lower()
        if key == "s":
            self.workbench.save_active()
        elif key == "p":
            self.workbench._quick_open(event)

    def _on_page_error(self, event: Any) -> None:
        self.notice(f"界面错误：{getattr(event, 'data', event)}", error=True)

    def notice(self, text: str, error: bool = False) -> None:
        self.chat.append_notice(text, error=error)
        self.refresh()

    def confirm(self, title: str, body: str, on_ok) -> None:
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(title),
            content=ft.Text(body, size=12.5),
            actions=[
                ft.TextButton("取消", on_click=lambda _e: self.page.pop_dialog()),
                ft.FilledButton(
                    "执行",
                    on_click=lambda _e: (self.page.pop_dialog(), on_ok()),
                ),
            ],
        )
        self.page.show_dialog(dialog)
        self.refresh()

    def _sync_usage(self) -> None:
        self.chat.usage_label.value = self.chat._usage_text()
        self.refresh()

    # -- 会话管理 ----------------------------------------------------------

    def on_new_session(self) -> None:
        if self.running:
            return
        self.controller.new_session()
        self.chat.render_history()
        self.shell.refresh_sessions()
        self.shell.sync_status()
        self._sync_usage()

    def on_load_session(self, session_id: str) -> None:
        if self.running or not session_id:
            return
        if self.controller.load_session(session_id):
            self.chat.render_history()
            self.shell.refresh_sessions()
            self.shell.sync_status()
            self._sync_usage()

    def on_delete_session(self) -> None:
        if self.running:
            return

        def do_delete() -> None:
            self.controller.delete_session(self.controller.session.id)
            self.chat.render_history()
            self.shell.refresh_sessions()
            self.shell.sync_status()
            self._sync_usage()
            self.notice("会话已删除")

        self.confirm(
            "删除当前会话",
            "删除后不可恢复，确定删除当前会话？",
            do_delete,
        )

    # -- 工作区 ------------------------------------------------------------

    def on_open_workspace(self) -> None:
        if self.running:
            return
        field = ft.TextField(
            label="工作区路径", value=str(self.controller.workspace), autofocus=True
        )

        def do_open(_event: Any) -> None:
            raw = (field.value or "").strip()
            if not raw:
                return
            self.page.pop_dialog()
            self._apply_workspace(raw)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("手动输入工作区"),
            content=field,
            actions=[
                ft.TextButton("取消", on_click=lambda _e: self.page.pop_dialog()),
                ft.FilledButton("打开", on_click=do_open),
            ],
        )
        self.page.show_dialog(dialog)
        self.refresh()

    def on_pick_workspace(self, _event: Any = None) -> None:
        """Open the OS directory picker instead of asking for a typed path."""
        if self.running:
            return
        # run_task is reliable across Flet versions; a bare async handler may
        # not be awaited by the dispatcher.
        self.page.run_task(self._pick_workspace_task)

    async def _pick_workspace_task(self) -> None:
        initial = str(self.controller.workspace)
        try:
            if self.mode == "desktop":
                picked = await asyncio.wait_for(
                    self.workspace_picker.get_directory_path(
                        dialog_title="选择工作区",
                        initial_directory=initial,
                    ),
                    timeout=60,
                )
            else:
                # Flet 的 get_directory_path 仅桌面客户端支持，web 渲染下
                # 直接抛异常，改用系统原生目录对话框。
                picked = await asyncio.to_thread(self._pick_directory_native, initial)
        except asyncio.TimeoutError:
            self.notice("目录选择器无响应，改用手动输入", error=True)
            self.on_open_workspace()
            return
        except Exception as exc:  # noqa: BLE001 - picker is an external boundary
            self.notice(f"目录选择器不可用，改用手动输入：{exc}", error=True)
            self.on_open_workspace()
            return
        if picked:
            self._apply_workspace(picked)

    def _pick_directory_native(self, initial: str) -> str | None:
        if self.mode == "window":
            import webview

            if webview.windows:
                result = webview.windows[0].create_file_dialog(
                    webview.FOLDER_DIALOG, directory=initial
                )
                return result[0] if result else None
        escaped = initial.replace("\\", "\\\\").replace('"', '\\"')
        script = (
            f'set f to choose folder with prompt "选择工作区" '
            f'default location (POSIX file "{escaped}")\n'
            "return POSIX path of f"
        )
        proc = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True, timeout=300
        )
        if proc.returncode != 0:
            if "User canceled" in proc.stderr:
                return None
            raise RuntimeError(proc.stderr.strip() or "osascript 调用失败")
        return proc.stdout.strip() or None

    def _apply_workspace(self, raw: str) -> None:
        try:
            self.controller.switch_workspace(raw)
        except Exception as exc:  # noqa: BLE001
            self.notice(str(exc), error=True)
            self.refresh()
            return
        self.settings.workspace = str(self.controller.workspace)
        self.settings.save()
        self.chat.render_history()
        self.shell.sync_header()
        self.shell.refresh_sessions()
        self.shell.sync_status()
        self.workbench.refresh()
        self.notice(f"已打开工作区：{self.controller.workspace}")

    def on_mode_change(self, value: str) -> None:
        self.settings.permission_mode = value
        self.settings.save()
        self.controller.apply_settings(self.settings)
        self.shell.sync_header()
        self.shell.sync_status()
        self.notice(f"权限模式已切换：{value}")

    # -- 发送 / 停止 -------------------------------------------------------

    def on_send(self, raw: str) -> None:
        if self.running:
            return
        text = raw.strip()
        if not text:
            return

        command = CommandRegistry(self.controller).run(text)
        if command is not None:
            self.chat.input.value = ""
            if command.text:
                self.notice(command.text, error=not command.ok)
            if command.action == "new":
                self.on_new_session()
            elif command.action == "clear":
                self.controller.session.messages.clear()
                self.controller.save()
                self.chat.render_history()
            elif command.action == "reload":
                self.chat.render_history()
                self.shell.refresh_sessions()
            elif command.action == "quit":
                self.page.window.close()
            elif command.action == "prompt":
                attachments = self.chat.take_attachments()
                self.chat.append_user_message(text)
                self.refresh()
                self._start_turn(command.text, attachments)
                return
            self.refresh()
            return

        expansion = expand_references(self.controller.workspace, text)
        if expansion.files:
            self.notice("已引用：" + "、".join(expansion.files))
        for problem in expansion.problems:
            self.notice(problem, error=True)

        self.chat.input.value = ""
        attachments = self.chat.take_attachments()
        self.chat.append_user_message(text, attachments)
        self._start_turn(expansion.text, attachments)

    def _start_turn(self, text: str, attachments=None) -> None:
        self.running = True
        self.cancel.clear()
        self.chat.set_running(True)
        self.chat.begin_turn()
        self.shell.sync_status(running=True)

        def worker() -> None:
            try:
                self.controller.send(
                    text,
                    sink=self.chat,
                    approvals=self,
                    cancel=self.cancel,
                    attachments=attachments,
                )
            except Exception as exc:  # noqa: BLE001 - surface any failure in the UI
                self.notice(f"运行失败：{exc}", error=True)
            finally:
                self._end_turn()

        self.page.run_thread(worker)

    def on_stop(self) -> None:
        self.cancel.set()
        self.notice("正在中断…")

    def _end_turn(self) -> None:
        self.running = False
        self.chat.set_running(False)
        self.chat.end_turn()
        self.shell.refresh_sessions()
        self.shell.sync_status(running=False)

    # -- ApprovalSink ------------------------------------------------------

    def request(self, call: ToolCall, reason: str) -> str:
        holder = {"answer": "deny"}
        done = threading.Event()

        def decide(answer: str):
            def handler(_event: Any) -> None:
                holder["answer"] = answer
                try:
                    self.page.pop_dialog()
                finally:
                    done.set()
                    self.refresh()

            return handler

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(f"允许执行 {call.name}？"),
            content=ft.Column(
                [
                    ft.Text(reason, size=12, color="#6b7280"),
                    ft.Text(
                        json.dumps(call.arguments, ensure_ascii=False, indent=2)[:3000],
                        font_family="monospace",
                        size=12,
                        selectable=True,
                    ),
                ],
                tight=True,
                spacing=8,
            ),
            actions=[
                ft.TextButton("拒绝", on_click=decide("deny")),
                ft.OutlinedButton("本会话允许", on_click=decide("session")),
                ft.OutlinedButton("永久允许", on_click=decide("always")),
                ft.FilledButton("本次允许", on_click=decide("once")),
            ],
        )
        try:
            self.page.show_dialog(dialog)
            self.refresh()
        except Exception:
            return "deny"
        if not done.wait(timeout=300):
            return "deny"
        return holder["answer"]

    # -- 结构化提问 --------------------------------------------------------

    def ask_user_handler(self, payload: dict[str, Any]) -> dict[str, Any]:
        answers: dict[str, Any] = {}
        for question in payload.get("questions") or []:
            answers[str(question.get("question", ""))] = self._ask_one(question)
        return answers

    def _ask_one(self, question: dict[str, Any]) -> str:
        holder = {"answer": ""}
        done = threading.Event()
        custom = ft.TextField(label="其他回答（可选）", dense=True)

        def finish(answer: str):
            def handler(_event: Any) -> None:
                holder["answer"] = answer
                try:
                    self.page.pop_dialog()
                finally:
                    done.set()
                    self.refresh()

            return handler

        actions = []
        for option in (question.get("options") or [])[:4]:
            label = str(option.get("label", ""))
            actions.append(ft.TextButton(label, on_click=finish(label)))
        actions.append(
            ft.FilledButton(
                "提交", on_click=lambda _e: finish((custom.value or "").strip())
            )
        )

        body: list[Any] = [ft.Text(str(question.get("question", "")), size=14)]
        for option in (question.get("options") or [])[:4]:
            description = option.get("description")
            if description:
                body.append(
                    ft.Text(
                        f"{option.get('label', '')} — {description}",
                        size=12,
                        color="#6b7280",
                    )
                )
        body.append(custom)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(str(question.get("header") or "需要你的选择")),
            content=ft.Column(body, tight=True, spacing=8),
            actions=actions,
        )
        try:
            self.page.show_dialog(dialog)
            self.refresh()
        except Exception:
            return ""
        if not done.wait(timeout=600):
            return ""
        return holder["answer"]

    # -- 设置 --------------------------------------------------------------

    def on_settings(self, _event: Any = None) -> None:
        provider = ft.Dropdown(
            label="Provider",
            value=self.settings.provider,
            options=[
                ft.DropdownOption("anthropic", "Anthropic"),
                ft.DropdownOption("openai", "OpenAI 兼容"),
            ],
        )
        profile = ft.Dropdown(
            label="兼容配置",
            value=self.settings.compat_profile,
            options=[
                ft.DropdownOption("openai", "OpenAI"),
                ft.DropdownOption("dashscope", "DashScope / Kimi"),
                ft.DropdownOption("ollama", "Ollama"),
                ft.DropdownOption("xai", "xAI / Grok"),
                ft.DropdownOption("custom", "自定义网关"),
            ],
        )
        model = ft.TextField(label="模型", value=self.settings.model)
        api_key = ft.TextField(
            label="API Key",
            value=self.settings.api_key,
            password=True,
            can_reveal_password=True,
        )
        base_url = ft.TextField(label="Base URL（可选）", value=self.settings.base_url)
        mode = ft.Dropdown(
            label="权限模式",
            value=self.settings.permission_mode,
            options=[
                ft.DropdownOption("read_only", "只读"),
                ft.DropdownOption("workspace_write", "工作区可写"),
                ft.DropdownOption("full_access", "全放行"),
            ],
        )
        effort = ft.Dropdown(
            label="推理强度",
            value=self.settings.effort,
            options=[
                ft.DropdownOption(v, v)
                for v in ("low", "medium", "high", "xhigh", "max")
            ],
        )
        thinking = ft.Switch(label="自适应思考", value=self.settings.thinking)
        sandbox = ft.Switch(label="沙箱（macOS 写屏障）", value=self.settings.sandbox)
        telemetry = ft.Switch(label="遥测 JSONL", value=self.settings.telemetry)
        prompt_cache = ft.Switch(label="提示缓存", value=self.settings.prompt_cache)
        fallback = ft.TextField(
            label="Fallback 模型（逗号分隔）",
            value=", ".join(self.settings.fallback_models),
        )
        auto_compact = ft.TextField(
            label="自动压缩阈值（tokens，0 关闭）",
            value=str(self.settings.auto_compact_tokens),
        )

        def save(_event: Any) -> None:
            self.settings.provider = provider.value or "anthropic"
            self.settings.compat_profile = profile.value or "openai"
            self.settings.model = model.value.strip() or self.settings.model
            self.settings.api_key = (api_key.value or "").strip()
            self.settings.base_url = (base_url.value or "").strip()
            self.settings.permission_mode = mode.value or "workspace_write"
            self.settings.effort = effort.value or "high"
            self.settings.thinking = bool(thinking.value)
            self.settings.sandbox = bool(sandbox.value)
            self.settings.telemetry = bool(telemetry.value)
            self.settings.prompt_cache = bool(prompt_cache.value)
            self.settings.fallback_models = [
                item.strip() for item in (fallback.value or "").split(",") if item.strip()
            ]
            raw_threshold = (auto_compact.value or "").strip()
            if raw_threshold.isdigit():
                self.settings.auto_compact_tokens = int(raw_threshold)
            self.settings.save()
            self.controller.apply_settings(self.settings)
            self.shell.sync_header()
            self.shell.sync_status()
            self.page.pop_dialog()
            self.notice("设置已保存")

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("设置"),
            content=ft.Column(
                [
                    provider,
                    profile,
                    model,
                    api_key,
                    base_url,
                    mode,
                    effort,
                    thinking,
                    sandbox,
                    telemetry,
                    prompt_cache,
                    fallback,
                    auto_compact,
                ],
                tight=True,
                spacing=10,
                scroll=ft.ScrollMode.AUTO,
                height=620,
            ),
            actions=[
                ft.TextButton("取消", on_click=lambda _e: self.page.pop_dialog()),
                ft.FilledButton("保存", on_click=save),
            ],
        )
        self.page.show_dialog(dialog)
        self.refresh()


def _desktop_client_cached() -> bool:
    root = Path.home() / ".flet" / "client"
    return any((p / "Flet.app").exists() for p in root.glob("flet-desktop-*"))


def _ensure_web_assets() -> tuple[str | None, str | None]:
    """离线 Web 渲染需要本地中文字体；返回 (assets_dir, 字体族名)。"""
    root = Path.home() / ".codingagent" / "webassets"
    font = root / "assets" / "fonts" / "cjk.ttf"
    if not font.exists():
        if not _CJK_FONT_SOURCE.exists():
            return None, None
        font.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_CJK_FONT_SOURCE, font)
    manifest = root / "assets" / "FontManifest.json"
    # 用户清单会整体替换 Flet 默认清单，必须并入 MaterialIcons 等默认字体族，
    # 否则图标按中文字体渲染成乱码。每次重写以修复旧缓存。
    default_manifest = Path(get_package_web_dir()) / "assets" / "FontManifest.json"
    families = json.loads(default_manifest.read_text(encoding="utf-8"))
    families.append({"family": "CJK", "fonts": [{"asset": "fonts/cjk.ttf"}]})
    # Web 离线没有系统等宽字体可回落，未注册的 monospace 会丢中文 glyph。
    families.append({"family": "monospace", "fonts": [{"asset": "fonts/cjk.ttf"}]})
    manifest.write_text(json.dumps(families), encoding="utf-8")
    return str(root), "CJK"


def _run_window(main, *, no_cdn: bool, assets_dir: str | None) -> None:
    """pywebview 独立窗口：uvicorn 后台线程 + 主线程系统 WebView。"""
    import uvicorn
    import webview

    app = ft.run(main, export_asgi_app=True, no_cdn=no_cdn, assets_dir=assets_dir)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    )
    threading.Thread(target=server.run, daemon=True).start()

    url = f"http://127.0.0.1:{port}/"
    deadline = time.monotonic() + 30
    while True:
        try:
            urllib.request.urlopen(url, timeout=1)
            break
        except OSError:
            if time.monotonic() > deadline:
                raise RuntimeError("本地 Web 服务启动超时")
            time.sleep(0.2)

    webview.create_window("DevDeck", url, width=1440, height=900)
    try:
        # private_mode=False 保留 localStorage，Flutter 客户端依赖它。
        webview.start(private_mode=False)
    finally:
        server.should_exit = True
        from codingagent.app import ops as ops_backend

        ops_backend.close_all()
        for ui in _instances:
            ui.controller.shutdown()


def run(settings: Settings, mode: str = "auto") -> None:
    if mode == "auto":
        if _desktop_client_cached():
            mode = "desktop"
        else:
            try:
                import webview  # noqa: F401

                mode = "window"
            except ImportError:
                mode = "web"

    no_cdn = False
    assets_dir = None
    font_family = None
    if mode in ("window", "web"):
        assets_dir, font_family = _ensure_web_assets()
        no_cdn = font_family is not None

    def main(page: ft.Page) -> None:
        CodingAgentUI(page, settings, font_family=font_family, mode=mode)

    if mode == "desktop":
        ft.run(main)
    elif mode == "web":
        ft.run(main, view=ft.AppView.WEB_BROWSER, no_cdn=no_cdn, assets_dir=assets_dir)
    else:
        _run_window(main, no_cdn=no_cdn, assets_dir=assets_dir)
