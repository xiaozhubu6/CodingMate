from __future__ import annotations

import json
from pathlib import Path

from codingagent.app.costs import cost_usd, format_cost
from codingagent.app.telemetry import Telemetry
from codingagent.models import Usage
from codingagent.providers.registry import provider_preset, resolve_model


def test_model_aliases_for_new_providers() -> None:
    assert resolve_model("grok") == "grok-3"
    assert resolve_model("kimi") == "kimi-k2.5"
    assert provider_preset("grok") == ("openai", "xai")
    assert provider_preset("grok-mini") == ("openai", "xai")
    assert provider_preset("kimi") == ("openai", "dashscope")
    assert provider_preset("opus") is None


def test_cost_for_known_model() -> None:
    usage = Usage(input_tokens=1_000_000, output_tokens=1_000_000)
    assert cost_usd("claude-opus-5-5", usage) == 24.0
    assert format_cost("claude-opus-5-5", usage).startswith("成本估算：$24.00")


def test_cost_unknown_model() -> None:
    assert cost_usd("some-local-model", Usage(input_tokens=10)) is None
    assert "没有价格表" in format_cost("some-local-model", Usage())


def test_telemetry_writes_redacted_jsonl(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    telemetry = Telemetry(enabled=True, path=path)

    telemetry.record("turn_start", api_key="sk-ant-abcdefghijklmnop", model="x")

    line = json.loads(path.read_text(encoding="utf-8").strip())
    assert line["event"] == "turn_start"
    assert line["model"] == "x"
    assert "sk-ant-abcdefghijklmnop" not in path.read_text(encoding="utf-8")


def test_telemetry_disabled_writes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    Telemetry(enabled=False, path=path).record("turn_start", model="x")
    assert not path.exists()


def test_telemetry_failure_does_not_raise(tmp_path: Path) -> None:
    telemetry = Telemetry(enabled=True, path=tmp_path)  # path is a directory
    telemetry.record("turn_start", model="x")
    assert telemetry.enabled is False
