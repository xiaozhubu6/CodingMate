from __future__ import annotations

import subprocess
from pathlib import Path

from codingagent.app.controller import AgentController
from codingagent.app.settings import Settings


def test_system_prompt_includes_git_snapshot(tmp_path: Path) -> None:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    (tmp_path / "readme.txt").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True
    )
    controller = AgentController(
        Settings(workspace=str(tmp_path), config_path=str(tmp_path / "config.json"))
    )
    try:
        prompt = controller.build_system_prompt()
        assert "当前分支" in prompt
        assert "Read / Glob / Grep / GitStatus" in prompt
    finally:
        controller.shutdown()
