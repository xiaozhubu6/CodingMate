from __future__ import annotations

import json
from pathlib import Path

import pytest

from codingagent.app import plugins as plugin_store


def _make_source(root: Path, name: str = "demo") -> Path:
    source = root / "source"
    source.mkdir()
    (source / plugin_store.MANIFEST).write_text(
        json.dumps({"name": name, "description": "test plugin"}),
        encoding="utf-8",
    )
    (source / "skills").mkdir()
    return source


def test_install_local_then_discover(tmp_path: Path) -> None:
    source = _make_source(tmp_path)
    store = tmp_path / "plugins"

    plugin = plugin_store.install(str(source), root=store)

    assert plugin.name == "demo"
    discovered = plugin_store.discover(store)
    assert [p.name for p in discovered] == ["demo"]
    assert (store / "demo" / plugin_store.MANIFEST).is_file()


def test_reinstall_replaces_old_copy(tmp_path: Path) -> None:
    source = _make_source(tmp_path)
    store = tmp_path / "plugins"
    plugin_store.install(str(source), root=store)

    (source / "extra.txt").write_text("v2", encoding="utf-8")
    plugin_store.install(str(source), root=store)

    assert (store / "demo" / "extra.txt").read_text(encoding="utf-8") == "v2"
    assert len(plugin_store.discover(store)) == 1


def test_uninstall_removes_directory(tmp_path: Path) -> None:
    source = _make_source(tmp_path)
    store = tmp_path / "plugins"
    plugin_store.install(str(source), root=store)

    assert plugin_store.uninstall("demo", root=store) is True
    assert plugin_store.discover(store) == []
    assert plugin_store.uninstall("demo", root=store) is False


def test_install_without_manifest_fails(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError):
        plugin_store.install(str(empty), root=tmp_path / "plugins")


def test_unsafe_names_are_rejected(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / plugin_store.MANIFEST).write_text(
        json.dumps({"name": "../escape"}), encoding="utf-8"
    )
    with pytest.raises(ValueError):
        plugin_store.install(str(source), root=tmp_path / "plugins")

    with pytest.raises(ValueError):
        plugin_store.uninstall("../escape", root=tmp_path / "plugins")
