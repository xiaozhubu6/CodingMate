"""Skills: directories containing a SKILL.md with name/description instructions."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

SKILL_FILE = "SKILL.md"
SKILLS_ROOT = Path.home() / ".codingagent" / "skills"
NAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")


class SkillInstallError(ValueError):
    pass


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str
    path: Path


def _split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    header = text[3:end].strip()
    body = text[end + 4 :].lstrip("\n")
    meta: dict[str, str] = {}
    for line in header.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            meta[key.strip()] = value.strip().strip("\"'")
    return meta, body


def load_skill(path: Path) -> Skill | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    meta, body = _split_frontmatter(text)
    name = meta.get("name") or path.parent.name
    if not name or not body.strip():
        return None
    description = meta.get("description") or _first_line(body)
    return Skill(
        name=name,
        description=description,
        body=body.strip(),
        path=path.parent,
    )


def _first_line(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip().lstrip("#").strip()
        if stripped:
            return stripped[:120]
    return ""


def discover(workspace: Path, extra_dirs: tuple[Path, ...] = ()) -> dict[str, Skill]:
    """Global skills, project skills, then plugin skills; later wins."""
    roots = [
        Path.home() / ".codingagent" / "skills",
        workspace / ".codingagent" / "skills",
        *extra_dirs,
    ]
    skills: dict[str, Skill] = {}
    for root in roots:
        if not root.is_dir():
            continue
        for directory in sorted(root.iterdir()):
            if not directory.is_dir():
                continue
            skill_file = directory / SKILL_FILE
            if not skill_file.is_file():
                continue
            skill = load_skill(skill_file)
            if skill is not None:
                skills[skill.name] = skill
    return skills


def install(source: str | Path, root: Path | None = None, force: bool = False) -> Skill:
    source_path = Path(source).expanduser()
    skill_file = source_path / SKILL_FILE
    if not skill_file.is_file():
        raise SkillInstallError(f"目录里没有 {SKILL_FILE}：{source_path}")
    skill = load_skill(skill_file)
    if skill is None:
        raise SkillInstallError("SKILL.md 缺少名称或正文")
    target_root = (root or SKILLS_ROOT).expanduser()
    target = target_root / skill.name
    if target.exists() and not force:
        raise SkillInstallError(f"技能已存在：{target}（如需覆盖请先 uninstall）")
    target_root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source_path, target, dirs_exist_ok=True)
    installed = load_skill(target / SKILL_FILE)
    if installed is None:
        raise SkillInstallError("安装后无法读取 SKILL.md")
    return installed


def uninstall(name: str, root: Path | None = None) -> Path:
    if not NAME_PATTERN.match(name):
        raise SkillInstallError(f"非法的技能名：{name}")
    target_root = (root or SKILLS_ROOT).expanduser().resolve()
    target = (target_root / name).resolve()
    if target.parent != target_root:
        raise SkillInstallError(f"非法的技能路径：{name}")
    if not target.is_dir():
        raise SkillInstallError(f"技能不存在：{name}")
    if not (target / SKILL_FILE).is_file():
        raise SkillInstallError(f"目标不是技能目录：{target}")
    shutil.rmtree(target)
    return target


def prompt_section(skills: dict[str, Skill]) -> str:
    if not skills:
        return ""
    lines = ["# 可用技能", "需要时用 Skill 工具按名字加载，然后按返回的说明执行。", ""]
    for name in sorted(skills):
        lines.append(f"- {name}：{skills[name].description}")
    return "\n".join(lines)
