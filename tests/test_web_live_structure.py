"""Structural checks for the dependency-free web frontend."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src" / "codingagent" / "server" / "web"


def javascript(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".html":
        text = "\n".join(re.findall(r"<script>(.*?)</script>", text, re.S))
    return text


def test_frontend_javascript_parses() -> None:
    for name in ("index.html", "app-live.js"):
        result = subprocess.run(
            ["node", "--check"],
            input=javascript(WEB / name),
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, f"{name}: {result.stderr}"


def test_live_clears_every_demo_seed_before_rendering() -> None:
    live = (WEB / "app-live.js").read_text(encoding="utf-8")
    init = live.split("/* ---- 启动：拉真实工作区 ---- */", 1)[1]
    expected = (
        "for (const k of Object.keys(FILE_CONTENT)) delete FILE_CONTENT[k];",
        "S.sessions = {};",
        "S.problems = [];",
        "S.terminals = [];",
        "S.tasks = [];",
        "S.logs = [];",
        "S.context = [];",
        "S.checkpoints = [];",
        "S.docker = { containers: [], images: [] };",
        "S.connections = [];",
        "S.mcp = [];",
        "S.providers = [];",
        "S.plugins = [];",
        "S.skills = [];",
        "S.hooks = [];",
        "S.tokens = [];",
        "S.outputLogs = {};",
        "S.activeTerm = null;",
    )
    for statement in expected:
        assert statement in init


def test_live_removes_prototype_editor_dom_on_startup() -> None:
    live = (WEB / "app-live.js").read_text(encoding="utf-8")
    # 原型 init() 已渲染假 README 视图，Live 必须连 DOM 一起清掉，不能只清状态。
    assert '$("#tabs").innerHTML = "";' in live
    assert '$("#editor-host").innerHTML = "";' in live


def test_live_editor_only_claims_save_on_real_persist() -> None:
    index = (WEB / "index.html").read_text(encoding="utf-8")
    # 非 ⌘S 的按键不得再提示“已保存”，避免假成功。
    assert 'toast("已保存 "+rel' in index
    assert "Demo 模式不写入磁盘" in index


def test_live_file_mutations_refresh_git_status() -> None:
    live = (WEB / "app-live.js").read_text(encoding="utf-8")
    # 保存、新建、重命名、删除后都要重新拉 Git 状态。
    assert live.count("loadGitStatus().catch") >= 5


def test_live_translates_model_errors_with_action() -> None:
    live = (WEB / "app-live.js").read_text(encoding="utf-8")
    assert "function humanModelError" in live
    assert "API Key 缺失或无效" in live
    assert "打开模型设置" in live
    assert "liveModel.keyConfigured" in live


def test_live_runtime_hides_empty_advanced_groups() -> None:
    live = (WEB / "app-live.js").read_text(encoding="utf-8")
    assert "if (rt.workers.length)" in live
    assert "if (rt.cron.length)" in live
    assert "if (rt.teams.length)" in live
    assert '暂无 Worker' not in live
    assert '暂无 Team' not in live


def test_live_restores_sidebar_after_narrow_window() -> None:
    live = (WEB / "app-live.js").read_text(encoding="utf-8")
    assert 'window.addEventListener("resize"' in live
    assert "innerWidth > 760" in live


def test_live_drops_hardcoded_demo_models() -> None:
    live = (WEB / "app-live.js").read_text(encoding="utf-8")
    # 原型硬编码模型在 Live 必须清空，下拉按真实 MODELS 重建。
    assert "MODELS.splice(0, MODELS.length);" in live
    assert "sel.innerHTML = MODELS.map" in live
    # 状态栏模型名也必须来自真实 S.model，不能留原型硬编码值。
    assert 'stModel.textContent = S.model;' in live
    # 命令面板不得持有构建期的静态模型快照。
    assert "...MODELS.map(m => ({ label: \"模型：\" + m" not in live
    for fake in ("grok-4", "kimi-k2", "qwen3-max"):
        assert fake not in live


def test_live_shows_frontend_version_chip() -> None:
    live = (WEB / "app-live.js").read_text(encoding="utf-8")
    assert 'script[src*="app-live.js"]' in live
    assert "LIVE_VERSION" in live
    assert 'title = "前端版本指纹' in live


def test_demo_mode_shows_explicit_warning_without_token() -> None:
    live = (WEB / "app-live.js").read_text(encoding="utf-8")
    head = live.split('if (!LIVE) {', 1)[1].split("}", 1)[0]
    assert "演示原型" in head
    assert "未连接本地后端" in head
    # 无 token 必须在跑任何 Live 接管逻辑前 return。
    assert live.index("if (!LIVE)") < live.index('window.LS_TOKEN = TOKEN;')


def test_live_has_no_simulated_backend_fallback() -> None:
    live = (WEB / "app-live.js").read_text(encoding="utf-8")
    assert 'if (!name.startsWith("git.")) return _backendCall(name, payload);' not in live
    assert 'throw new Error("该功能尚未接入本地后端：" + name);' in live


def test_live_navigation_only_exposes_available_features() -> None:
    live = (WEB / "app-live.js").read_text(encoding="utf-8")
    assert 'ACTIVITY.splice(0, ACTIVITY.length, { id: "explorer"' in live
    assert 'id: "browser"' not in live
    assert 'id: "integrations"' not in live
    assert "PTABS.splice(0, PTABS.length" in live
    assert '["terminal"' not in live
    assert '["problems"' not in live
    assert "SB_RENDER.runtime = function" in live
    assert 'label: "新建终端"' not in live
    assert 'label: "演示错误状态' not in live
    assert "switchModel(m)" in live
    assert "setPanel(false);" in live
