"""颜色常量与面板元数据，对应已批准的原型 v5.3。"""

from __future__ import annotations

from dataclasses import dataclass

# 基础色
BORDER = "#e5e7eb"
TEXT = "#111827"
MUTED = "#6b7280"
FAINT = "#9ca3af"
ACCENT = "#1d4ed8"
ACCENT_SOFT = "#eef2ff"
NAV_BG = "#f1f5f9"
PAGE_BG = "#ffffff"
HOVER_BG = "#e2e8f0"
PANEL_BG = "#f8fafc"

# 语义色
OK = "#15803d"
OK_BG = "#f0fdf4"
ERR = "#b91c1c"
ERR_BG = "#fef2f2"
WARN = "#b45309"
WARN_BG = "#fffbeb"
RUNNING = "#2563eb"

# 特殊面板
TERM_BG = "#0f172a"
TERM_FG = "#e2e8f0"
TERM_DIM = "#64748b"
TERM_GREEN = "#4ade80"
TERM_BLUE = "#60a5fa"
CODE_BG = "#f6f8fa"
DIFF_ADD = "#dafbe1"
DIFF_ADD_FG = "#116329"
DIFF_DEL = "#ffebe9"
DIFF_DEL_FG = "#82071e"
DIFF_HUNK = "#ddf4ff"
DIFF_HUNK_FG = "#0550ae"
DIFF_META = "#6e7781"

MONO = "monospace"


@dataclass(frozen=True)
class PanelMeta:
    id: str
    label: str
    icon: str


PANELS: list[PanelMeta] = [
    PanelMeta("workbench", "工作台", "DASHBOARD"),
    PanelMeta("sessions", "会话", "HISTORY"),
    PanelMeta("tasks", "任务", "TASK_ALT"),
    PanelMeta("workers", "Worker", "GROUPS"),
    PanelMeta("memory", "记忆", "PSYCHOLOGY"),
    PanelMeta("approvals", "审批", "KEY"),
    PanelMeta("browser", "浏览器", "EXPLORE"),
    PanelMeta("ssh", "SSH", "SETTINGS_ETHERNET"),
    PanelMeta("database", "数据库", "STORAGE"),
    PanelMeta("redis", "Redis", "MEMORY"),
    PanelMeta("es", "ES", "SEARCH"),
    PanelMeta("docker", "Docker", "DVR"),
    PanelMeta("mcp", "MCP", "HUB"),
    PanelMeta("skills", "Skills", "EXTENSION"),
    PanelMeta("env", "环境", "MONITOR_HEART"),
    PanelMeta("usage", "用量", "BAR_CHART"),
]

MODE_LABELS = {
    "read_only": "只读",
    "workspace_write": "工作区可写",
    "full_access": "全放行",
}
