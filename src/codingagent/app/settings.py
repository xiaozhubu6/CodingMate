"""Persistent settings (``~/.codingagent/config.json``)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

CONFIG_DIR = Path.home() / ".codingagent"
CONFIG_PATH = CONFIG_DIR / "config.json"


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
    enabled_plugins: list[str] = field(default_factory=list)
    auto_compact_tokens: int = 150_000
    permission_rules: dict[str, str] = field(default_factory=dict)
    sandbox: bool = False
    telemetry: bool = False
    prompt_cache: bool = False
    fallback_models: list[str] = field(default_factory=list)
    policy_rules: list[dict] = field(default_factory=list)
    # Where this instance was loaded from; not persisted.
    config_path: str = ""

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or CONFIG_PATH
        if not path.exists():
            settings = cls()
            settings.config_path = str(path)
            return settings
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            settings = cls()
            settings.config_path = str(path)
            return settings
        known = {f.name for f in fields(cls)}
        settings = cls(**{k: v for k, v in data.items() if k in known})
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
