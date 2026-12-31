"""Session model and on-disk store (JSONL, one file per session)."""

from __future__ import annotations

import copy
import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from codingagent.models import Block, Message, Usage


@dataclass
class Session:
    id: str
    workspace: str
    title: str = "新会话"
    created_at: float = field(default_factory=time.time)
    messages: list[Message] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    forked_from: str = ""

    @classmethod
    def new(cls, workspace: Path) -> "Session":
        return cls(id=uuid.uuid4().hex[:12], workspace=str(workspace.resolve()))

    def fork(self, name: str | None = None, at: int | None = None) -> "Session":
        """Copy this session (optionally only the first ``at`` messages).

        The cut is moved back to a message boundary that cannot leave a
        ``tool_use`` without its ``tool_result``.
        """
        end = len(self.messages) if at is None else _safe_cut(self.messages, at)
        title = self.title
        if name:
            title = f"{self.title} · {name}"
        return Session(
            id=uuid.uuid4().hex[:12],
            workspace=self.workspace,
            title=title,
            messages=copy.deepcopy(self.messages[:end]),
            forked_from=self.id,
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "workspace": self.workspace,
            "title": self.title,
            "created_at": self.created_at,
            "usage": self.usage.as_dict(),
            "forked_from": self.forked_from,
        }

    def messages_as_dicts(self) -> list[dict]:
        return [message_to_dict(m) for m in self.messages]


def block_to_dict(block: Block) -> dict:
    return {
        "type": block.type,
        "text": block.text,
        "thinking": block.thinking,
        "signature": block.signature,
        "id": block.id,
        "name": block.name,
        "input": block.input,
        "content": block.content,
        "is_error": block.is_error,
        "media_path": block.media_path,
        "media_type": block.media_type,
    }


def block_from_dict(data: dict) -> Block:
    return Block(
        type=data.get("type", "text"),
        text=data.get("text", ""),
        thinking=data.get("thinking", ""),
        signature=data.get("signature"),
        id=data.get("id", ""),
        name=data.get("name", ""),
        input=data.get("input") or {},
        content=data.get("content", ""),
        is_error=bool(data.get("is_error")),
        media_path=data.get("media_path", ""),
        media_type=data.get("media_type", ""),
    )


def message_to_dict(message: Message) -> dict:
    return {
        "role": message.role,
        "blocks": [block_to_dict(b) for b in message.blocks],
    }


def message_from_dict(data: dict) -> Message:
    return Message(
        role=data.get("role", "user"),
        blocks=[block_from_dict(b) for b in data.get("blocks", [])],
    )


def _safe_cut(messages: list[Message], at: int) -> int:
    """Largest index <= at whose prefix does not end mid tool-use."""
    limit = max(0, min(at, len(messages)))
    for index in range(limit, -1, -1):
        if index == 0:
            return 0
        previous = messages[index - 1]
        if previous.role == "user":
            return index
    return 0


def _find_snippet(session: Session, needle: str, radius: int = 40) -> str:
    for message in reversed(session.messages):
        for block in message.blocks:
            haystack = block.text or block.content
            if not haystack:
                continue
            index = haystack.lower().find(needle)
            if index == -1:
                continue
            start = max(0, index - radius)
            end = min(len(haystack), index + len(needle) + radius)
            snippet = " ".join(haystack[start:end].split())
            return snippet
    return ""


class SessionStore:
    """``~/.codingagent/projects/<workspace-hash>/sessions/<id>.jsonl``."""

    def __init__(self, root: Path | None = None):
        if root is None:
            from codingagent.app.paths import projects_dir

            root = projects_dir()
        self.root = root

    def project_dir(self, workspace: Path) -> Path:
        digest = hashlib.sha1(str(workspace.resolve()).encode()).hexdigest()[:12]
        return self.root / digest

    def session_dir(self, workspace: Path) -> Path:
        return self.project_dir(workspace) / "sessions"

    def session_path(self, workspace: Path, session_id: str) -> Path:
        return self.session_dir(workspace) / f"{session_id}.jsonl"

    def save(self, session: Session) -> Path:
        workspace = Path(session.workspace)
        directory = self.session_dir(workspace)
        directory.mkdir(parents=True, exist_ok=True)
        path = self.session_path(workspace, session.id)
        lines = [json.dumps({"type": "meta", **session.to_dict()}, ensure_ascii=False)]
        for message in session.messages:
            lines.append(
                json.dumps(
                    {"type": "message", "message": message_to_dict(message)},
                    ensure_ascii=False,
                )
            )
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def load(self, workspace: Path, session_id: str) -> Session | None:
        path = self.session_path(workspace, session_id)
        if not path.exists():
            return None
        meta: dict | None = None
        messages: list[Message] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("type") == "meta":
                meta = entry
            elif entry.get("type") == "message":
                messages.append(message_from_dict(entry.get("message") or {}))
        if meta is None:
            return None
        usage = meta.get("usage") or {}
        return Session(
            id=meta.get("id", session_id),
            workspace=meta.get("workspace", str(workspace)),
            title=meta.get("title", "新会话"),
            created_at=meta.get("created_at", time.time()),
            messages=messages,
            usage=Usage(**{k: usage.get(k, 0) for k in Usage.__annotations__}),
            forked_from=meta.get("forked_from", ""),
        )

    def list(self, workspace: Path) -> list[dict]:
        directory = self.session_dir(workspace)
        if not directory.exists():
            return []
        sessions: list[dict] = []
        expected = str(workspace.resolve())
        for path in directory.glob("*.jsonl"):
            meta = self._read_meta(path)
            if meta is None:
                continue
            if meta.get("workspace") != expected:
                continue
            sessions.append(meta)
        sessions.sort(key=lambda m: m.get("created_at", 0), reverse=True)
        return sessions

    def list_all_meta(self) -> list[dict]:
        """Scan every project for session meta (usage aggregation, no message bodies)."""
        if not self.root.exists():
            return []
        sessions: list[dict] = []
        for path in self.root.glob("*/sessions/*.jsonl"):
            meta = self._read_meta(path)
            if meta is not None:
                sessions.append(meta)
        sessions.sort(key=lambda m: m.get("created_at", 0), reverse=True)
        return sessions

    @staticmethod
    def _read_meta(path: Path) -> dict | None:
        try:
            first = path.read_text(encoding="utf-8").splitlines()[0]
            meta = json.loads(first)
        except (OSError, IndexError, json.JSONDecodeError):
            return None
        if meta.get("type") != "meta":
            return None
        return meta

    def search(
        self,
        workspace: Path,
        query: str,
        *,
        include_messages: bool = True,
        limit: int = 50,
    ) -> list[dict]:
        """Match sessions on title/id, then on message text when needed."""
        text = query.strip().lower()
        results: list[dict] = []
        for meta in self.list(workspace)[:limit]:
            title = str(meta.get("title") or "")
            session_id = str(meta.get("id") or "")
            if not text:
                results.append({**meta, "match": ""})
                continue
            if text in title.lower() or text in session_id.lower():
                results.append({**meta, "match": "标题"})
                continue
            if not include_messages:
                continue
            session = self.load(workspace, session_id)
            if session is None:
                continue
            snippet = _find_snippet(session, text)
            if snippet:
                results.append({**meta, "match": snippet})
        return results

    def delete(self, workspace: Path, session_id: str) -> None:
        self.session_path(workspace, session_id).unlink(missing_ok=True)

    def clear(self, workspace: Path) -> int:
        """删除该工作区的全部会话文件，返回删除数量。"""
        directory = self.session_dir(workspace)
        if not directory.exists():
            return 0
        count = 0
        for path in directory.glob("*.jsonl"):
            try:
                path.unlink()
                count += 1
            except OSError:
                continue
        return count

    def rename(self, workspace: Path, session_id: str, title: str) -> bool:
        session = self.load(workspace, session_id)
        if session is None:
            return False
        session.title = title.strip() or session.title
        self.save(session)
        return True

    def export_markdown(self, session: Session) -> str:
        lines = [
            f"# {session.title}",
            "",
            f"- 工作区：{session.workspace}",
            f"- 会话：{session.id}",
            f"- 创建：{time.strftime('%Y-%m-%d %H:%M', time.localtime(session.created_at))}",
            f"- 用量：输入 {session.usage.input_tokens} / 输出 {session.usage.output_tokens}",
            "",
        ]
        for message in session.messages:
            if message.role == "user":
                text = "\n".join(b.text for b in message.blocks if b.type == "text")
                results = [b for b in message.blocks if b.type == "tool_result"]
                if text:
                    lines.extend(["## 用户", "", text, ""])
                for result in results:
                    lines.extend(
                        [
                            f"### 工具结果（{result.id}）",
                            "",
                            "```",
                            result.content,
                            "```",
                            "",
                        ]
                    )
            else:
                for block in message.blocks:
                    if block.type == "thinking" and block.thinking:
                        lines.extend(["### 思考", "", block.thinking, ""])
                    elif block.type == "text" and block.text:
                        lines.extend(["## 助手", "", block.text, ""])
                    elif block.type == "tool_use":
                        lines.extend(
                            [
                                f"### 调用 {block.name}",
                                "",
                                "```json",
                                json.dumps(block.input, ensure_ascii=False, indent=2),
                                "```",
                                "",
                            ]
                        )
        return "\n".join(lines).rstrip() + "\n"

    def export(self, session: Session, target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.export_markdown(session), encoding="utf-8")
        return target

    def portable_text(self, session: Session) -> str:
        """JSONL bundle that another workspace can import back."""
        lines = [json.dumps({"type": "meta", **session.to_dict()}, ensure_ascii=False)]
        for message in session.messages:
            lines.append(
                json.dumps(
                    {"type": "message", "message": message_to_dict(message)},
                    ensure_ascii=False,
                )
            )
        return "\n".join(lines) + "\n"

    def share(self, session: Session, target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.portable_text(session), encoding="utf-8")
        return target

    def import_session(self, workspace: Path, text: str, title: str = "") -> Session:
        """Parse a portable bundle into a brand-new session under ``workspace``."""
        meta: dict = {}
        messages: list[Message] = []
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("type") == "meta":
                meta = entry
            elif entry.get("type") == "message":
                messages.append(message_from_dict(entry.get("message") or {}))
        if not meta and not messages:
            raise ValueError("文件里没有可导入的会话数据")
        session = Session(
            id=uuid.uuid4().hex[:12],
            workspace=str(workspace.resolve()),
            title=title or str(meta.get("title") or "导入的会话"),
            created_at=time.time(),
            messages=messages,
            forked_from=str(meta.get("id") or ""),
        )
        self.save(session)
        return session

    def import_file(self, workspace: Path, path: Path) -> Session:
        return self.import_session(workspace, path.read_text(encoding="utf-8"))
