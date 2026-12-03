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
    timeout: float | None = None,
    max_retries: int | None = None,
) -> Provider:
    kwargs: dict[str, object] = {"api_key": api_key, "base_url": base_url}
    # 仅在显式传入时覆盖默认值，保证正常长任务仍用 600s/3 次的宽松策略。
    if timeout is not None:
        kwargs["timeout"] = timeout
    if max_retries is not None:
        kwargs["max_retries"] = max_retries
    return OpenAiCompatProvider(**kwargs)  # type: ignore[arg-type]
