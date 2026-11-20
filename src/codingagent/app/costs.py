"""Token cost estimates in USD."""

from __future__ import annotations

from codingagent.models import Usage

# (input, output, cache read) USD per million tokens.
PRICES: dict[str, tuple[float, float, float]] = {
    "claude-fable-5-2": (8.0, 40.0, 0.2),
    "claude-fable-5-1": (10.0, 50.0, 0.25),
    "claude-fable-5": (10.0, 50.0, 0.25),
    "claude-opus-5-5": (4.0, 20.0, 0.2),
    "claude-opus-5": (5.0, 25.0, 0.25),
    "claude-opus-4-8": (5.0, 25.0, 0.25),
    "claude-opus-4-7": (5.0, 25.0, 0.25),
    "claude-opus-4-6": (5.0, 25.0, 0.25),
    "claude-sonnet-5-5": (2.0, 10.0, 0.1),
    "claude-sonnet-5": (2.0, 10.0, 0.1),
    "claude-sonnet-4-6": (3.0, 15.0, 0.15),
    "claude-haiku-5-5": (0.1, 0.5, 0.01),
    "claude-haiku-4-5": (1.0, 5.0, 0.1),
}


def cost_usd(model: str, usage: Usage) -> float | None:
    price = PRICES.get(model)
    if price is None:
        return None
    input_price, output_price, cache_price = price
    million = 1_000_000
    return (
        usage.input_tokens / million * input_price
        + usage.output_tokens / million * output_price
        + usage.cache_read_input_tokens / million * cache_price
        + usage.cache_creation_input_tokens / million * input_price * 1.25
    )


def format_cost(model: str, usage: Usage) -> str:
    cost = cost_usd(model, usage)
    if cost is None:
        return "成本：该模型没有价格表"
    return f"成本估算：${cost:.4f}"
