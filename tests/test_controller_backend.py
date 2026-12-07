from __future__ import annotations

from pathlib import Path

from codingagent.app.controller import AgentController
from codingagent.app.settings import Settings


def controller(tmp_path: Path) -> AgentController:
    return AgentController(
        Settings(workspace=str(tmp_path), config_path=str(tmp_path / "config.json"))
    )


def test_todos_reads_engine_state(tmp_path: Path) -> None:
    c = controller(tmp_path)
    c.engine.state["todos"] = [{"content": "a", "status": "pending"}]
    assert c.todos() == [{"content": "a", "status": "pending"}]
    c.shutdown()


def test_todos_survive_engine_rebuild(tmp_path: Path) -> None:
    c = controller(tmp_path)
    c.engine.state["todos"] = [{"content": "a", "status": "pending"}]
    c.apply_settings(c.settings)
    assert c.todos() == [{"content": "a", "status": "pending"}]
    c.shutdown()


def test_attach_returns_a_block(tmp_path: Path) -> None:
    image = tmp_path / "a.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n")
    block = AgentController.attach(image)
    assert block.type == "image"
    assert block.media_type == "image/png"


def test_delete_current_session_creates_a_new_one(tmp_path: Path) -> None:
    c = controller(tmp_path)
    old = c.session.id
    c.store.save(c.session)

    c.delete_session(old)

    assert c.session.id != old
    assert all(meta["id"] != old for meta in c.list_sessions())
    c.shutdown()


def test_rename_current_session(tmp_path: Path) -> None:
    c = controller(tmp_path)
    c.store.save(c.session)

    assert c.rename_session(c.session.id, "新名字")
    assert c.session.title == "新名字"
    assert c.store.load(c.workspace, c.session.id).title == "新名字"
    c.shutdown()


def test_search_sessions_uses_the_store(tmp_path: Path) -> None:
    c = controller(tmp_path)
    c.session.title = "登录问题"
    c.store.save(c.session)

    hits = c.search_sessions("登录")

    assert [meta["id"] for meta in hits] == [c.session.id]
    c.shutdown()


def test_export_session_to_file(tmp_path: Path) -> None:
    c = controller(tmp_path)
    c.store.save(c.session)
    target = tmp_path / "export.md"

    result = c.export_session(c.session.id, target)

    assert result == target
    assert target.exists()
    c.shutdown()


def test_tasks_and_stop_are_exposed(tmp_path: Path) -> None:
    from codingagent.tools.base import ToolContext
    from codingagent.tools.tasks import TaskCreateTool

    c = controller(tmp_path)
    ctx = ToolContext(workspace=tmp_path, state=c.state)
    TaskCreateTool().execute({"command": "sleep 5"}, ctx)

    tasks = c.tasks()
    assert len(tasks) == 1
    assert c.stop_task(tasks[0]["id"])
    c.shutdown()


def test_model_profile_full_lifecycle_and_persistence(tmp_path: Path) -> None:
    settings = Settings(workspace=str(tmp_path), config_path=str(tmp_path / "config.json"))
    c = AgentController(settings)

    profile = c.add_model_profile(
        {"name": "火山", "model": "ark-x", "base_url": "https://ark.example/v1",
         "api_key": "sk-secret", "effort": "medium"}
    )
    # 回视图脱敏
    view = profile.redacted()
    assert view["has_key"] is True and "api_key" not in view

    # 激活后顶层生效字段被同步
    assert c.activate_model_profile(profile.id)
    assert c.settings.model == "ark-x"
    assert c.settings.api_key == "sk-secret"
    assert c.settings.active_profile_id == profile.id

    # 空 key 更新不覆盖原凭据
    c.update_model_profile(profile.id, {"name": "火山引擎", "api_key": ""})
    assert c.settings.model_profiles[0].api_key == "sk-secret"
    assert c.settings.model_profiles[0].name == "火山引擎"

    # 重新从磁盘加载，档案完整还原
    reloaded = Settings.load(tmp_path / "config.json")
    assert len(reloaded.model_profiles) == 1
    assert reloaded.model_profiles[0].model == "ark-x"
    assert reloaded.active_profile_id == profile.id

    # 删除后激活态清空
    assert c.delete_model_profile(profile.id)
    assert c.settings.active_profile_id == ""
    c.shutdown()


def test_model_profile_validation(tmp_path: Path) -> None:
    import pytest

    c = AgentController(Settings(workspace=str(tmp_path), config_path=str(tmp_path / "c.json")))
    with pytest.raises(ValueError):
        c.add_model_profile({"name": "", "model": "m"})
    with pytest.raises(ValueError):
        c.add_model_profile({"name": "n", "model": ""})
    assert c.update_model_profile("missing", {"name": "x"}) is None
    assert c.activate_model_profile("missing") is False
    c.shutdown()
