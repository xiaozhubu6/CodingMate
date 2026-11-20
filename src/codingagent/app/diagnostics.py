"""Environment checks shown by ``/doctor``."""

from __future__ import annotations

from pathlib import Path

from codingagent.app.settings import Settings
from codingagent.app.workspace import is_git_repo


def doctor(settings: Settings, workspace: Path) -> str:
    rows: list[tuple[str, bool, str]] = []

    key = settings.effective_api_key() or settings.effective_auth_token()
    rows.append(
        (
            "凭证",
            bool(key),
            "已配置" if key else "未配置 API key（设置里填写，或设置环境变量）",
        )
    )

    model = settings.resolved_model
    provider_ok = (
        model.startswith("claude-") if settings.provider == "anthropic" else True
    )
    rows.append(
        (
            "模型 / provider",
            provider_ok,
            f"{model} → {settings.provider}"
            + ("" if provider_ok else "（provider 与模型不匹配）"),
        )
    )

    rows.append(("工作区", workspace.is_dir(), str(workspace)))
    rows.append(("git 仓库", is_git_repo(workspace), str(workspace / ".git")))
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
