from __future__ import annotations

from codingagent.models import Block, Message
from codingagent.providers.anthropic import to_wire_messages as to_anthropic
from codingagent.providers.openai_compat import to_wire_messages as to_openai
from codingagent.providers.registry import DEFAULT_MODEL, resolve_model


def sample_messages() -> list[Message]:
    return [
        Message.user_text("please read a.py"),
        Message(
            role="assistant",
            blocks=[
                Block(type="thinking", thinking="I should read", signature="sig"),
                Block(type="text", text="reading"),
                Block(type="tool_use", id="c1", name="Read", input={"path": "a.py"}),
            ],
        ),
        Message.tool_results([Block.tool_result_block("c1", "file body")]),
    ]


def test_anthropic_wire_shape() -> None:
    wire = to_anthropic(sample_messages())

    assert wire[0]["role"] == "user"
    assert wire[1]["role"] == "assistant"
    kinds = [b["type"] for b in wire[1]["content"]]
    assert kinds == ["thinking", "text", "tool_use"]
    assert wire[1]["content"][0]["signature"] == "sig"
    assert wire[2]["content"][0] == {
        "type": "tool_result",
        "tool_use_id": "c1",
        "content": "file body",
        "is_error": False,
    }


def test_openai_wire_shape() -> None:
    wire = to_openai(sample_messages(), reasoning_content=True)

    assistant = wire[1]
    assert assistant["role"] == "assistant"
    assert assistant["content"] == "reading"
    assert assistant["reasoning_content"] == "I should read"
    assert assistant["tool_calls"][0]["function"]["name"] == "Read"
    assert assistant["tool_calls"][0]["function"]["arguments"] == '{"path": "a.py"}'

    tool_message = wire[2]
    assert tool_message == {
        "role": "tool",
        "tool_call_id": "c1",
        "content": "file body",
    }


def test_model_aliases() -> None:
    assert resolve_model("opus") == "claude-opus-5-5"
    assert resolve_model("SONNET") == "claude-sonnet-5-5"
    assert resolve_model("claude-opus-5-5") == DEFAULT_MODEL
