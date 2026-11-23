"""Provider construction: one OpenAI-compatible client.

Every backend (OpenAI, DashScope, xAI, Ollama, self-hosted gateway) speaks the
same protocol; the only variables are base_url, model and api_key.
"""

from __future__ import annotations

from codingagent.providers.base import Provider
from codingagent.providers.openai_compat import OpenAiCompatProvider


def build_provider(
    *,
    api_key: str | None = None,
    base_url: str | None = None,
) -> Provider:
    return OpenAiCompatProvider(api_key=api_key, base_url=base_url)
