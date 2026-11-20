from __future__ import annotations

import json
from pathlib import Path

from codingagent.app import plugins as plugin_store
from codingagent.app import skills as skill_store
from codingagent.tools.base import ToolContext
from codingagent.tools.skill import SkillTool


def write_skill(root: Path, name: str, description: str, body: str) -> Path:
    directory = root / name
    directory.mkdir(parents=True)
    path = directory / "SKILL.md"
    path.write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n",
        encoding="utf-8",
    )
    return path


def test_discover_project_skill(tmp_path: Path) -> None:
    root = tmp_path / ".codingagent" / "skills"
    write_skill(root, "demo", "演示技能", "# 步骤\n1. 做点事")

    skills = skill_store.discover(tmp_path)

    assert "demo" in skills
    assert skills["demo"].description == "演示技能"
    assert "做点事" in skills["demo"].body


def test_prompt_section_lists_skills(tmp_path: Path) -> None:
    root = tmp_path / ".codingagent" / "skills"
    write_skill(root, "demo", "演示技能", "body")
    skills = skill_store.discover(tmp_path)
    section = skill_store.prompt_section(skills)
    assert "demo" in section
    assert "演示技能" in section


def test_skill_tool_loads_body(tmp_path: Path) -> None:
    root = tmp_path / ".codingagent" / "skills"
    write_skill(root, "demo", "演示技能", "# 步骤\n1. 做点事")
    context = ToolContext(workspace=tmp_path, state={"skills": skill_store.discover(tmp_path)})

    result = SkillTool().execute({"name": "demo"}, context)

    assert not result.is_error
    assert "做点事" in result.output


def test_skill_tool_reports_unknown(tmp_path: Path) -> None:
    context = ToolContext(workspace=tmp_path, state={"skills": {}})
    result = SkillTool().execute({"name": "nope"}, context)
    assert result.is_error


def test_plugin_discovery_and_enabled_dirs(tmp_path: Path) -> None:
    plugins_root = tmp_path / "plugins"
    plugin_dir = plugins_root / "p1"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "plugin.json").write_text(
        json.dumps(
            {"name": "p1", "description": "演示插件", "skills_dir": "skills"}
        ),
        encoding="utf-8",
    )
    write_skill(plugin_dir / "skills", "from-plugin", "插件技能", "body")

    found = plugin_store.discover(plugins_root)

    assert [plugin.name for plugin in found] == ["p1"]
    assert plugin_store.enabled_skill_dirs(found, []) == ()
    dirs = plugin_store.enabled_skill_dirs(found, ["p1"])
    assert len(dirs) == 1

    skills = skill_store.discover(tmp_path, dirs)
    assert "from-plugin" in skills
