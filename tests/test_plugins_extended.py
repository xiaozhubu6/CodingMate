from __future__ import annotations

import json
from pathlib import Path

from codingagent.app import plugins as plugin_store
from codingagent.app import skills as skill_store
from codingagent.app.commands import CommandRegistry
from codingagent.app.controller import AgentController
from codingagent.app.settings import Settings
from codingagent.engine.hooks import ShellHooks


def write_skill(root: Path, name: str) -> None:
    directory = root / name
    directory.mkdir(parents=True)
    (directory / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: d\n---\n\nbody\n", encoding="utf-8"
    )


def write_plugin(root: Path, name: str, manifest: dict) -> None:
    directory = root / name
    directory.mkdir(parents=True)
    (directory / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_manifest_parses_commands_hooks_tools(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    write_plugin(
        root,
        "p1",
        {
            "name": "p1",
            "commands": {"/hello": {"prompt": "Say hello $ARGUMENTS"}},
            "hooks": {"UserPromptSubmit": [{"command": "echo hi"}]},
            "tools": [
                {"name": "echo", "command": "cat", "read_only": True},
                {"name": "bad"},
            ],
        },
    )
    plugin = plugin_store.discover(root)[0]
    assert "/hello" in plugin.commands
    assert plugin.hooks["UserPromptSubmit"][0]["command"] == "echo hi"
    assert [tool["name"] for tool in plugin.tools] == ["echo"]


def test_controller_registers_plugin_tools_and_hooks(
    tmp_path: Path, monkeypatch
) -> None:
    plugins_root = tmp_path / "plugins"
    write_plugin(
        plugins_root,
        "p1",
        {
            "name": "p1",
            "commands": {"/hello": {"prompt": "Say hello $ARGUMENTS"}},
            "hooks": {"UserPromptSubmit": [{"command": "echo hi"}]},
            "tools": [
                {
                    "name": "echo",
                    "description": "echo json",
                    "command": "cat",
                    "read_only": True,
                    "input_schema": {
                        "type": "object",
                        "properties": {"x": {"type": "string"}},
                    },
                }
            ],
        },
    )
    monkeypatch.setattr(plugin_store, "PLUGINS_DIR", plugins_root)
    settings = Settings(
        workspace=str(tmp_path),
        config_path=str(tmp_path / "config.json"),
        enabled_plugins=["p1"],
    )
    controller = AgentController(settings)
    try:
        assert "plugin__p1__echo" in controller.registry.names()
        tool = controller.registry.get("plugin__p1__echo")
        from codingagent.tools.base import ToolContext

        result = tool.execute({"x": "1"}, ToolContext(workspace=tmp_path))
        assert not result.is_error
        assert '"x": "1"' in result.output

        assert isinstance(controller.engine.hooks, ShellHooks)
        assert any(
            entry.command == "echo hi" for entry in controller.engine.hooks.entries
        )

        command = CommandRegistry(controller).run("/hello world")
        assert command is not None
        assert command.action == "prompt"
        assert command.text == "Say hello world"
    finally:
        controller.shutdown()


def test_disabling_plugin_removes_its_tools(tmp_path: Path, monkeypatch) -> None:
    plugins_root = tmp_path / "plugins"
    write_plugin(
        plugins_root,
        "p1",
        {
            "name": "p1",
            "tools": [{"name": "echo", "command": "cat", "read_only": True}],
        },
    )
    monkeypatch.setattr(plugin_store, "PLUGINS_DIR", plugins_root)
    settings = Settings(
        workspace=str(tmp_path),
        config_path=str(tmp_path / "config.json"),
        enabled_plugins=["p1"],
    )
    controller = AgentController(settings)
    try:
        assert "plugin__p1__echo" in controller.registry.names()
        settings.enabled_plugins = []
        controller.apply_settings(settings)
        assert "plugin__p1__echo" not in controller.registry.names()
    finally:
        controller.shutdown()


def test_skill_install_and_uninstall(tmp_path: Path) -> None:
    source = tmp_path / "src" / "demo"
    write_skill(tmp_path / "src", "demo")
    root = tmp_path / "skills"

    skill = skill_store.install(source, root)

    assert skill.name == "demo"
    assert (root / "demo" / "SKILL.md").is_file()

    try:
        skill_store.install(source, root)
    except skill_store.SkillInstallError:
        pass
    else:  # pragma: no cover
        raise AssertionError("重复安装应当失败")

    removed = skill_store.uninstall("demo", root)
    assert removed == (root / "demo").resolve()
    assert not (root / "demo").exists()


def test_uninstall_rejects_traversal(tmp_path: Path) -> None:
    root = tmp_path / "skills"
    root.mkdir()
    try:
        skill_store.uninstall("../etc", root)
    except skill_store.SkillInstallError:
        pass
    else:  # pragma: no cover
        raise AssertionError("非法名称应当失败")
