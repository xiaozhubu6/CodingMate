"""Environment checks shown by ``/doctor``."""

from __future__ import annotations

from pathlib import Path

from codingagent.app.settings import Settings
from codingagent.app.workspace import is_git_repo
from codingagent.security.sandbox import available as sandbox_available


def doctor(settings: Settings, workspace: Path) -> str:
    rows: list[tuple[str, bool, str]] = []

    key = settings.effective_api_key()
    rows.append(
        (
            "凭证",
            bool(key),
            "已配置" if key else "未配置 API key（设置里填写，或设置 OPENAI_API_KEY）",
        )
    )

    rows.append(
        (
            "模型",
            bool(settings.model.strip()),
            f"{settings.model} @ {settings.base_url or '默认网关'}",
        )
    )

    rows.append(
        (
            "工作区",
            workspace.is_dir() and settings.workspace_selected,
            str(workspace) if settings.workspace_selected else "尚未选择项目文件夹",
        )
    )
    if settings.workspace_selected:
        rows.append(("git 仓库", is_git_repo(workspace), str(workspace / ".git")))
    else:
        rows.append(("git 仓库", True, "尚未选择项目文件夹"))
    if settings.sandbox:
        sandbox_detail = (
            "已开启：限制工作区外写入，不限制网络"
            if sandbox_available()
            else "已请求开启，但当前平台不支持"
        )
        rows.append(("沙箱", sandbox_available(), sandbox_detail))
    else:
        rows.append(("沙箱", True, "未开启"))
    rows.append(
        ("项目记忆", True, ", ".join(p.name for p in _memory_files(workspace)) or "无")
    )

    lines = []
    for name, ok, detail in rows:
        lines.append(f"[{'ok' if ok else '!!'}] {name}: {detail}")
    return "\n".join(lines)


def _memory_files(workspace: Path) -> list[Path]:
    from codingagent.app.memory import discover

    return discover(workspace)
