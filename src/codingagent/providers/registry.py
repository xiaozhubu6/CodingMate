"""Model aliases and provider construction."""

from __future__ import annotations

from codingagent.providers.anthropic import AnthropicProvider
from codingagent.providers.base import Provider, ProviderError
from codingagent.providers.openai_compat import PROFILES, OpenAiCompatProvider

# Aliases resolve to the current generation. Keep this table in one place so
# the UI and config share it.
MODEL_ALIASES: dict[str, str] = {
    "opus": "claude-opus-5-5",
    "sonnet": "claude-sonnet-5-5",
    "haiku": "claude-haiku-5-5",
    "grok": "grok-3",
    "grok-mini": "grok-3-mini",
    "grok-2": "grok-2",
    "kimi": "kimi-k2.5",
}

DEFAULT_MODEL = "claude-opus-5-5"

# Models this project knows how to route without asking the user.
PROVIDER_PRESETS: dict[str, tuple[str, str]] = {
    "grok": ("openai", "xai"),
    "kimi": ("openai", "dashscope"),
}


def resolve_model(name: str) -> str:
    return MODEL_ALIASES.get(name.strip().lower(), name.strip())


def provider_preset(model: str) -> tuple[str, str] | None:
    """(provider kind, compat profile) for a known non-Anthropic model."""
    raw = model.strip().lower()
    if raw in PROVIDER_PRESETS:
        return PROVIDER_PRESETS[raw]
    resolved = resolve_model(raw)
    if resolved.startswith("grok"):
        return ("openai", "xai")
    if resolved.startswith("kimi"):
        return ("openai", "dashscope")
    return None


def is_anthropic_model(model: str) -> bool:
    return resolve_model(model).startswith("claude-")


def build_provider(
    *,
    kind: str,
    model: str,
    api_key: str | None = None,
    auth_token: str | None = None,
    base_url: str | None = None,
    compat_profile: str = "openai",
) -> Provider:
    if kind == "anthropic":
        return AnthropicProvider(
            api_key=api_key, auth_token=auth_token, base_url=base_url
        )
    if kind == "openai":
        profile = PROFILES.get(compat_profile)
        if profile is None:
            raise ProviderError(f"未知的 OpenAI 兼容配置：{compat_profile}")
        return OpenAiCompatProvider(profile, api_key=api_key, base_url=base_url)
    raise ProviderError(f"未知的 provider：{kind}")
