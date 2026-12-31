"""Persistent settings (``~/.codingagent/config.json``)."""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from codingagent.app.paths import config_dir, config_path

CONFIG_DIR = config_dir()
CONFIG_PATH = config_path()


@dataclass
class ModelProfile:
    """一个独立的模型档案：自带网关、凭据与模型名，可整体切换。"""

    id: str
    name: str
    model: str
    base_url: str = ""
    api_key: str = ""
    effort: str = "high"

    @classmethod
    def new(cls, name: str, model: str, **kw: object) -> "ModelProfile":
        return cls(id=uuid.uuid4().hex[:8], name=name, model=model, **kw)

    def redacted(self) -> dict:
        data = asdict(self)
        data["has_key"] = bool(self.api_key)
        data.pop("api_key", None)
        return data


@dataclass
class Settings:
    # OpenAI-compatible connection: the only three model fields the UI sets.
    model: str = "gpt-4o"
    api_key: str = ""
    base_url: str = ""
    max_tokens: int = 64000
    effort: str = "high"
    thinking: bool = True
    permission_mode: str = "workspace_write"
    workspace: str = str(Path.home())
    # False：尚未由用户选定项目。测试里直接构造 Settings 时默认视为已选定。
    workspace_selected: bool = True
    enabled_plugins: list[str] = field(default_factory=list)
    auto_compact_tokens: int = 150_000
    permission_rules: dict[str, str] = field(default_factory=dict)
    sandbox: bool = False
    telemetry: bool = False
    prompt_cache: bool = False
    fallback_models: list[str] = field(default_factory=list)
    policy_rules: list[dict] = field(default_factory=list)
    # 多模型档案；active_profile_id 非空时优先于顶层 model/api_key/base_url。
    model_profiles: list[ModelProfile] = field(default_factory=list)
    active_profile_id: str = ""
    # Where this instance was loaded from; not persisted.
    config_path: str = ""

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or CONFIG_PATH
        if not path.exists():
            settings = cls()
            settings.workspace_selected = False
            settings.config_path = str(path)
            return settings
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            settings = cls()
            settings.workspace_selected = False
            settings.config_path = str(path)
            return settings
        known = {f.name for f in fields(cls)}
        filtered = {k: v for k, v in data.items() if k in known}
        # 嵌套 dataclass 需要从 dict 还原，丢弃无法解析的条目。
        filtered["model_profiles"] = [
            ModelProfile(**item)
            for item in filtered.get("model_profiles", [])
            if isinstance(item, dict) and {"id", "name", "model"} <= set(item)
        ]
        settings = cls(**filtered)
        # 旧配置没有该字段时，视为用户已经在用某个工作区。
        if "workspace_selected" not in data:
            settings.workspace_selected = True
        settings.config_path = str(path)
        return settings

    def save(self, path: Path | None = None) -> Path:
        target = path or (Path(self.config_path) if self.config_path else CONFIG_PATH)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        data.pop("config_path", None)
        target.write_text(
            json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        # The file can contain an API key.
        os.chmod(target, 0o600)
        return target

    @property
    def resolved_model(self) -> str:
        return self.model

    def effective_api_key(self) -> str | None:
        if self.api_key:
            return self.api_key
        return os.environ.get("OPENAI_API_KEY")

    def effective_base_url(self) -> str | None:
        return self.base_url or None
