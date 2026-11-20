from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from codingagent.engine.mcp_client import (
    McpManager,
    McpServer,
    McpServerConfig,
    load_mcp_config,
)

FIXTURE = Path(__file__).parent / "fixtures" / "fake_mcp_server.py"


def config() -> McpServerConfig:
    return McpServerConfig(
        name="fake",
        command=sys.executable,
        args=[str(FIXTURE)],
        timeout=20,
    )


def test_stdio_server_lists_and_calls_tools() -> None:
    server = McpServer(config())
    try:
        server.start()
        tools = server.list_tools()
        assert tools[0]["name"] == "echo"
        text, is_error = server.call_tool("echo", {"text": "hi"})
        assert text == "echo:hi"
        assert not is_error
    finally:
        server.close()


def test_manager_exposes_tool_definitions() -> None:
    from codingagent.tools.mcp_adapter import McpToolAdapter

    manager = McpManager([config()])
    try:
        manager.start()
        adapters = [
            McpToolAdapter(manager, server, definition)
            for server, definition in manager.tool_definitions()
        ]
        assert len(adapters) == 1
        adapter = adapters[0]
        assert adapter.name == "mcp__fake__echo"
        assert adapter.read_only
        result = adapter.execute({"text": "yo"}, None)
        assert result.output == "echo:yo"
        assert not result.is_error
    finally:
        manager.close()


def test_load_config_merges_and_reports_problems(tmp_path: Path) -> None:
    (tmp_path / ".codingagent").mkdir()
    (tmp_path / ".codingagent" / "mcp.json").write_text(
        json.dumps(
            {
                "servers": {
                    "alpha": {"command": "python3", "args": ["-u", "server.py"]},
                    "remote": {"url": "https://example.com/mcp"},
                }
            }
        ),
        encoding="utf-8",
    )

    servers, problems = load_mcp_config(tmp_path)

    assert sorted(server.name for server in servers) == ["alpha", "remote"]
    assert servers[0].args == ["-u", "server.py"]
    assert servers[1].url == "https://example.com/mcp"
    assert problems == []


def test_missing_config_is_empty(tmp_path: Path) -> None:
    servers, problems = load_mcp_config(tmp_path)
    assert servers == []
    assert problems == []


def test_controller_registers_mcp_tools(tmp_path: Path) -> None:
    from codingagent.app.controller import AgentController
    from codingagent.app.settings import Settings

    (tmp_path / ".codingagent").mkdir()
    (tmp_path / ".codingagent" / "mcp.json").write_text(
        json.dumps(
            {
                "servers": {
                    "fake": {"command": sys.executable, "args": [str(FIXTURE)], "timeout": 20}
                }
            }
        ),
        encoding="utf-8",
    )

    controller = AgentController(Settings(workspace=str(tmp_path)))
    try:
        assert "mcp__fake__echo" in controller.registry.names()
        tool = controller.registry.get("mcp__fake__echo")
        assert tool is not None
        result = tool.execute({"text": "hi"}, None)
        assert result.output == "echo:hi"
    finally:
        controller.shutdown()
