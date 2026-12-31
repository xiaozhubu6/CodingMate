"""FastAPI app exposing the controller to the local web UI.

Bound to 127.0.0.1 only; every request must carry the per-launch token,
either via the X-API-Token header or a ?token= query (needed for EventSource).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import os
import queue
import shutil
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from codingagent.app import git_ops
from codingagent.app.ops.store import DEFAULT_PORTS, KINDS
from codingagent.app.paths import attachments_dir
from codingagent.app.skip_dirs import SKIP_DIR_NAMES
from codingagent.security import sandbox
from codingagent.security.path_scope import PathEscape, resolve_in_workspace
from codingagent.server.bridge import SSE_CLOSED, ServerBridge
from codingagent.app.bundle import web_static_dir
from codingagent.server.dialogs import pick_native_folder

_WEB_DIR = web_static_dir()

# SSE 用专用 executor：阻塞的 queue.get 放这里，不占用事件循环默认 executor，
# 也避免 uvloop 在解释器关闭时重建默认 executor 触发 RuntimeError。
_SSE_EXECUTOR = ThreadPoolExecutor(max_workers=16, thread_name_prefix="sse")


def shutdown_sse_executor() -> None:
    """进程退出时放开 SSE 线程池，不再等待仍阻塞的 get。"""
    _SSE_EXECUTOR.shutdown(wait=False, cancel_futures=True)


class SendBody(BaseModel):
    text: str
    attachments: list[str] = []


class DecideBody(BaseModel):
    decision: str


class RenameBody(BaseModel):
    title: str


class FetchBody(BaseModel):
    url: str


class WorkspaceBody(BaseModel):
    path: str


class SaveBody(BaseModel):
    content: str


class SandboxBody(BaseModel):
    enabled: bool


class ModelBody(BaseModel):
    model: str | None = None
    effort: str | None = None


class KeyBody(BaseModel):
    api_key: str | None = None
    base_url: str | None = None
    model: str | None = None
    effort: str | None = None


class TestModelBody(BaseModel):
    model: str | None = None
    api_key: str | None = None
    base_url: str | None = None


class GitCommitBody(BaseModel):
    message: str


class GitStageBody(BaseModel):
    path: str
    staged: bool = True


class GitBranchBody(BaseModel):
    name: str
    checkout: bool = True


class FileCreateBody(BaseModel):
    path: str
    kind: str = "file"  # "file" | "dir"


class FileRenameBody(BaseModel):
    path: str
    new_path: str


class FileDeleteBody(BaseModel):
    path: str


class AttachBody(BaseModel):
    name: str
    kind: str  # "media" | "text"
    data: str  # dataURL/base64 for media, raw text for text


class ForkBody(BaseModel):
    name: str | None = None
    at: int | None = None


class TokenGrantBody(BaseModel):
    tool: str
    ttl_hours: float | None = None
    max_uses: int | None = None
    reason: str = "用户创建审批令牌"


class TokenRevokeBody(BaseModel):
    token: str


class ConnectionBody(BaseModel):
    kind: str
    name: str
    host: str = "localhost"
    port: int = 0
    username: str = ""
    password: str = ""
    database: str = ""
    extra: dict[str, Any] = {}


class ConnectionUpdateBody(BaseModel):
    name: str | None = None
    host: str | None = None
    port: int | None = None
    username: str | None = None
    password: str | None = None
    database: str | None = None
    extra: dict[str, Any] | None = None


class ModelProfileBody(BaseModel):
    name: str
    model: str
    base_url: str = ""
    api_key: str = ""
    effort: str = "high"


class ModelProfileUpdateBody(BaseModel):
    name: str | None = None
    model: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    effort: str | None = None


class McpServerBody(BaseModel):
    name: str
    config: dict[str, Any]


class SkillInstallBody(BaseModel):
    source: str


EFFORTS = ("low", "medium", "high")

# Search stays shallow on purpose: the UI shows the first handful of hits,
# and a bounded walk keeps a huge workspace from stalling the request.
_SEARCH_SKIP_DIRS = set(SKIP_DIR_NAMES)
_SEARCH_MAX_FILE_BYTES = 1_000_000
_SEARCH_MAX_MATCHES = 40
_SEARCH_LINE_CLIP = 200
_SEARCH_MAX_FILES = 1000
_SEARCH_DEADLINE = 5.0

# Uploaded media is copied into the config dir and referenced by path:
# session JSONL stores the path, and the provider encodes bytes only when a
# request is built, so the file must outlive the turn (old sessions replay it).
# 测试通过 monkeypatch 该常量或设置 CODINGAGENT_HOME 重定向。
_ATTACH_DIR = attachments_dir()
_ATTACH_TEXT_MAX = 512 * 1024
_ATTACH_KEEP = 200


def _search_workspace(root: Path, query: str) -> list[dict[str, Any]]:
    needle = query.lower()
    matches: list[dict[str, Any]] = []
    deadline = time.monotonic() + _SEARCH_DEADLINE
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SEARCH_SKIP_DIRS)
        if time.monotonic() > deadline:
            break
        for filename in sorted(filenames):
            if len(matches) >= _SEARCH_MAX_MATCHES or time.monotonic() > deadline:
                return matches
            path = Path(dirpath) / filename
            try:
                if path.stat().st_size > _SEARCH_MAX_FILE_BYTES:
                    continue
                data = path.read_bytes()
            except OSError:
                continue
            if b"\x00" in data[:4096]:  # binary
                continue
            rel = path.relative_to(root).as_posix()
            file_matches: list[dict[str, Any]] = []
            for lineno, line in enumerate(data.decode("utf-8", "ignore").splitlines(), 1):
                if needle in line.lower():
                    file_matches.append(
                        {"path": rel, "line": lineno, "text": line.strip()[:_SEARCH_LINE_CLIP]}
                    )
                    if len(matches) + len(file_matches) >= _SEARCH_MAX_MATCHES:
                        break
            if not file_matches and needle in filename.lower():
                file_matches.append({"path": rel, "line": 0, "text": filename})
            matches.extend(file_matches)
    return matches


def _workspace_file_paths(root: Path) -> list[str]:
    """Bounded file inventory for palette and @-completion; never reads contents."""
    files: list[str] = []
    deadline = time.monotonic() + _SEARCH_DEADLINE
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SEARCH_SKIP_DIRS)
        for filename in sorted(filenames):
            files.append(str((Path(dirpath) / filename).relative_to(root).as_posix()))
            if len(files) >= _SEARCH_MAX_FILES or time.monotonic() > deadline:
                return files
    return files


def _refuse_git_dir(rel: str) -> None:
    if ".git" in Path(rel).parts:
        raise HTTPException(status_code=400, detail="不允许通过接口操作 .git 目录")


def _drain_provider(provider: Any, request: Any) -> str:
    """Consume a minimal ping stream and return the text reply."""
    from codingagent.models import TextDelta

    chunks: list[str] = []
    for event in provider.stream(request):
        if isinstance(event, TextDelta):
            chunks.append(event.text)
    return "".join(chunks).strip()


def _workspace_tree(root: Path, prefix: str = "") -> list[dict[str, Any]]:
    """Recursive tree matching the prototype's {n, c} node shape."""
    nodes: list[dict[str, Any]] = []
    try:
        entries = sorted(
            (p for p in root.iterdir() if p.name not in SKIP_DIR_NAMES),
            key=lambda p: (p.is_file(), p.name.lower()),
        )
    except OSError:
        return nodes
    for path in entries:
        rel = f"{prefix}{path.name}"
        if path.is_dir():
            nodes.append({"n": path.name, "c": _workspace_tree(path, rel + "/")})
        else:
            nodes.append({"n": path.name})
    return nodes


def create_app(bridge: ServerBridge, token: str, static_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="codingagent-local", docs_url=None, redoc_url=None)
    web_root = static_dir or _WEB_DIR

    # Served same-origin; the explicit allowlist stops random web pages from
    # driving the local agent (the token check is the real barrier).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1", "http://localhost"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def require_token(request: Request) -> None:
        header = request.headers.get("authorization", "")
        presented = (
            request.headers.get("x-api-token")
            or request.query_params.get("token")
            or (header.removeprefix("Bearer ") if header.startswith("Bearer ") else "")
        )
        if presented != token:
            raise HTTPException(status_code=401, detail="bad token")

    auth = Depends(require_token)

    def ws() -> Path:
        settings = getattr(bridge.controller, "settings", None)
        if settings is not None and not bool(getattr(settings, "workspace_selected", True)):
            raise HTTPException(status_code=409, detail="请先选择项目文件夹")
        return bridge.controller.workspace

    # -- meta --------------------------------------------------------------

    @app.get("/api/state", dependencies=[auth])
    async def state() -> dict[str, Any]:
        c = bridge.controller
        settings = c.settings
        key_fn = getattr(settings, "effective_api_key", None)
        return {
            "workspace": str(c.workspace),
            "workspace_selected": bool(getattr(settings, "workspace_selected", True)),
            "branch": git_ops.workspace_branch(c.workspace),
            "model": settings.resolved_model,
            "permission_mode": settings.permission_mode,
            "sandbox": bool(c.state.get("sandbox")),
            "sandbox_available": sandbox.available(),
            "running": bridge.running,
            "session_id": c.session.id,
            "has_session": bool(getattr(c, "_session_persisted", True)),
            "key_configured": bool(key_fn()) if callable(key_fn) else True,
        }

    @app.get("/api/files/tree", dependencies=[auth])
    async def files_tree() -> dict[str, Any]:
        return {"tree": _workspace_tree(ws())}

    @app.get("/api/files/list", dependencies=[auth])
    async def files_list() -> dict[str, Any]:
        files = await asyncio.to_thread(_workspace_file_paths, ws())
        return {"files": files}

    @app.get("/api/files/content", dependencies=[auth])
    async def files_content(path: str) -> dict[str, Any]:
        try:
            target = resolve_in_workspace(ws(), path)
        except PathEscape as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not target.is_file():
            raise HTTPException(status_code=404, detail="文件不存在")
        try:
            data = target.read_bytes()
        except OSError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {"path": path, "content": data.decode("utf-8", errors="replace")}

    @app.put("/api/files/content", dependencies=[auth])
    async def files_save(body: SaveBody, request: Request) -> dict[str, Any]:
        rel = request.query_params.get("path", "")
        try:
            target = resolve_in_workspace(ws(), rel)
        except PathEscape as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body.content, encoding="utf-8")
        return {"ok": True, "path": rel}

    @app.post("/api/files/create", dependencies=[auth])
    async def files_create(body: FileCreateBody) -> dict[str, Any]:
        rel = body.path.strip().strip("/")
        if not rel or body.kind not in ("file", "dir"):
            raise HTTPException(status_code=400, detail="名称或类型无效")
        _refuse_git_dir(rel)
        try:
            target = resolve_in_workspace(ws(), rel)
        except PathEscape as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if target.exists():
            raise HTTPException(status_code=409, detail="已存在同名文件或文件夹")
        try:
            if body.kind == "dir":
                target.mkdir(parents=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.touch(exist_ok=False)
        except FileExistsError as exc:
            raise HTTPException(status_code=409, detail="已存在同名文件或文件夹") from exc
        except OSError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "path": rel, "kind": body.kind}

    @app.post("/api/files/rename", dependencies=[auth])
    async def files_rename(body: FileRenameBody) -> dict[str, Any]:
        rel = body.path.strip().strip("/")
        new_rel = body.new_path.strip().strip("/")
        if not rel or not new_rel:
            raise HTTPException(status_code=400, detail="路径不能为空")
        _refuse_git_dir(rel)
        _refuse_git_dir(new_rel)
        try:
            source = resolve_in_workspace(ws(), rel)
            target = resolve_in_workspace(ws(), new_rel)
        except PathEscape as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not source.exists():
            raise HTTPException(status_code=404, detail="源文件不存在")
        if target.exists():
            raise HTTPException(status_code=409, detail="目标已存在")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            source.rename(target)
        except OSError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "path": new_rel}

    @app.post("/api/files/delete", dependencies=[auth])
    async def files_delete(body: FileDeleteBody) -> dict[str, Any]:
        rel = body.path.strip().strip("/")
        if not rel:
            raise HTTPException(status_code=400, detail="不能删除工作区根目录")
        _refuse_git_dir(rel)
        try:
            target = resolve_in_workspace(ws(), rel)
        except PathEscape as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not target.exists():
            raise HTTPException(status_code=404, detail="文件不存在")
        try:
            if target.is_dir():
                await asyncio.to_thread(shutil.rmtree, target)
            else:
                target.unlink()
        except OSError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True}

    @app.get("/api/files/search", dependencies=[auth])
    async def files_search(q: str = "") -> dict[str, Any]:
        query = q.strip()
        if not query:
            return {"matches": []}
        matches = await asyncio.to_thread(_search_workspace, ws(), query)
        return {"matches": matches}

    # -- chat attachments --------------------------------------------------
    # The browser posts file bytes (base64) or text; the media copy lives in
    # the config dir and /api/send turns the returned ids into model blocks.

    attachments: dict[str, dict[str, Any]] = {}

    @app.post("/api/attach", dependencies=[auth])
    async def attach_upload(body: AttachBody) -> dict[str, Any]:
        from codingagent.app import attachments as attachment_utils

        name = Path(body.name).name or "attachment"
        if body.kind == "text":
            if len(body.data) > _ATTACH_TEXT_MAX:
                raise HTTPException(status_code=400, detail="文本附件超过 512KB")
            entry: dict[str, Any] = {"kind": "text", "name": name, "text": body.data}
        elif body.kind == "media":
            suffix = Path(name).suffix.lower()
            if suffix not in attachment_utils.MEDIA_TYPES:
                raise HTTPException(
                    status_code=400,
                    detail=f"不支持的附件类型 {suffix or '(无扩展名)'}",
                )
            encoded = body.data
            if encoded.startswith("data:"):
                _, _, encoded = encoded.partition(",")
            try:
                blob = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise HTTPException(status_code=400, detail="附件编码无效") from exc
            if len(blob) > attachment_utils.MAX_BYTES:
                raise HTTPException(
                    status_code=400,
                    detail=f"附件超过 {attachment_utils.MAX_BYTES // (1024 * 1024)}MB",
                )
            _ATTACH_DIR.mkdir(parents=True, exist_ok=True)
            dest = _ATTACH_DIR / f"{uuid.uuid4().hex}{suffix}"
            try:
                dest.write_bytes(blob)
            except OSError as exc:
                raise HTTPException(status_code=500, detail=str(exc)) from exc
            entry = {"kind": "media", "name": name, "path": str(dest)}
        else:
            raise HTTPException(status_code=400, detail="未知附件类型")
        attachment_id = uuid.uuid4().hex
        attachments[attachment_id] = entry
        # Disk files stay (sessions replay them); only the id table is capped.
        while len(attachments) > _ATTACH_KEEP:
            attachments.pop(next(iter(attachments)))
        return {"id": attachment_id, "name": name}

    # -- git ----------------------------------------------------------------

    # Thin HTTP surface over app/git_ops.py, so the source-control panel and the
    # slash commands read and write exactly the same repository state. Writes are
    # staged/commit/branch only — nothing destructive reaches git from here.

    async def _git_call(fn: Any, *args: Any) -> Any:
        return await asyncio.to_thread(fn, *args)

    async def _need_repo() -> None:
        # is_repository shells out; keep it off the event loop.
        if not await _git_call(git_ops.is_repository, ws()):
            raise HTTPException(status_code=409, detail="当前工作区不是 git 仓库")

    @app.get("/api/git/status", dependencies=[auth])
    async def git_status() -> dict[str, Any]:
        return await _git_call(git_ops.status_payload, ws())

    @app.get("/api/git/diff", dependencies=[auth])
    async def git_diff(path: str = "", base: str = "", staged: bool = False) -> dict[str, Any]:
        try:
            diff = await _git_call(git_ops.diff_text, ws(), path, base, staged)
        except PathEscape as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {"diff": diff}

    @app.get("/api/git/head", dependencies=[auth])
    async def git_head(path: str) -> dict[str, Any]:
        try:
            content = await _git_call(git_ops.head_content, ws(), path)
        except PathEscape as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {"path": path, "content": content}

    @app.get("/api/git/log", dependencies=[auth])
    async def git_log(limit: int = 20) -> dict[str, Any]:
        # log_rows 在非仓库/无提交时本身就是空列表，不必先探一次
        return {"history": await _git_call(git_ops.log_rows, ws(), limit)}

    @app.get("/api/git/branches", dependencies=[auth])
    async def git_branches() -> dict[str, Any]:
        await _need_repo()
        return await _git_call(git_ops.branches_payload, ws())

    @app.post("/api/git/stage", dependencies=[auth])
    async def git_stage(body: GitStageBody) -> dict[str, Any]:
        await _need_repo()
        try:
            ok, output = await _git_call(
                git_ops.stage_paths, ws(), [body.path], body.staged
            )
        except PathEscape as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not ok:
            raise HTTPException(status_code=400, detail=output)
        return {"ok": True, "staged": body.staged}

    @app.post("/api/git/commit", dependencies=[auth])
    async def git_commit(body: GitCommitBody) -> dict[str, Any]:
        await _need_repo()
        ok, result = await _git_call(git_ops.commit_staged, ws(), body.message)
        if not ok:
            raise HTTPException(status_code=400, detail=result)
        return {"ok": True, "hash": result}

    @app.post("/api/git/branches", dependencies=[auth])
    async def git_branch_create(body: GitBranchBody) -> dict[str, Any]:
        await _need_repo()
        if bridge.running:
            raise HTTPException(status_code=409, detail="任务运行中，无法新建分支")
        ok, output = await _git_call(
            git_ops.create_branch_result, ws(), body.name.strip(), body.checkout
        )
        if not ok:
            raise HTTPException(status_code=400, detail=output)
        return {"ok": True, "branch": body.name.strip(), "output": output}

    @app.post("/api/git/switch", dependencies=[auth])
    async def git_switch(body: GitBranchBody) -> dict[str, Any]:
        await _need_repo()
        if bridge.running:
            raise HTTPException(status_code=409, detail="任务运行中，无法切换分支")
        ok, output = await _git_call(git_ops.switch_branch_result, ws(), body.name.strip())
        if not ok:
            raise HTTPException(status_code=400, detail=output)
        return {"ok": True, "branch": body.name.strip(), "output": output}

    # -- sessions / turns --------------------------------------------------

    @app.post("/api/sessions", dependencies=[auth])
    async def sessions_new() -> dict[str, Any]:
        session = bridge.controller.new_session()
        return {"id": session.id}

    @app.get("/api/sessions", dependencies=[auth])
    async def sessions_list(workspace: str | None = None) -> dict[str, Any]:
        # workspace 可选：不传则当前项目；传入则只读列出该目录会话，不切换作用域。
        if workspace:
            try:
                sessions = await asyncio.to_thread(
                    bridge.controller.list_sessions_for, workspace
                )
            except (ValueError, OSError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            return {"sessions": sessions}
        return {"sessions": bridge.controller.list_sessions()}

    @app.get("/api/sessions/search", dependencies=[auth])
    async def sessions_search(q: str = "") -> dict[str, Any]:
        return {"sessions": bridge.controller.search_sessions(q)}

    @app.get("/api/sessions/{session_id}", dependencies=[auth])
    async def sessions_detail(session_id: str) -> dict[str, Any]:
        c = bridge.controller
        if session_id != c.session.id:
            if not c.load_session(session_id):
                raise HTTPException(status_code=404, detail="会话不存在")
        return {
            "id": c.session.id,
            "title": c.session.title,
            "messages": c.session.messages_as_dicts(),
        }

    @app.post("/api/sessions/{session_id}/load", dependencies=[auth])
    async def sessions_load(session_id: str) -> dict[str, Any]:
        if bridge.running:
            raise HTTPException(status_code=409, detail="任务运行中，无法切换会话")
        if not bridge.controller.load_session(session_id):
            raise HTTPException(status_code=404, detail="会话不存在")
        return {"ok": True, "id": session_id}

    @app.post("/api/sessions/{session_id}/rename", dependencies=[auth])
    async def sessions_rename(session_id: str, body: RenameBody) -> dict[str, Any]:
        title = body.title.strip()
        if not title:
            raise HTTPException(status_code=400, detail="标题不能为空")
        if not bridge.controller.rename_session(session_id, title):
            raise HTTPException(status_code=404, detail="会话不存在")
        return {"ok": True}

    @app.post("/api/sessions/{session_id}/delete", dependencies=[auth])
    async def sessions_delete(session_id: str) -> dict[str, Any]:
        if bridge.running:
            raise HTTPException(status_code=409, detail="任务运行中，无法删除会话")
        c = bridge.controller
        if not any(s["id"] == session_id for s in c.list_sessions()):
            raise HTTPException(status_code=404, detail="会话不存在")
        c.delete_session(session_id)
        return {"ok": True, "current_id": c.session.id}

    @app.post("/api/sessions/clear", dependencies=[auth])
    async def sessions_clear() -> dict[str, Any]:
        if bridge.running:
            raise HTTPException(status_code=409, detail="任务运行中，无法清空会话")
        c = bridge.controller
        removed = c.clear_sessions()
        return {"ok": True, "removed": removed, "current_id": c.session.id}

    @app.get("/api/sessions/{session_id}/export", dependencies=[auth])
    async def sessions_export(session_id: str) -> PlainTextResponse:
        c = bridge.controller
        session = c.session if session_id == c.session.id else c.store.load(
            c.workspace, session_id
        )
        if session is None:
            raise HTTPException(status_code=404, detail="会话不存在")
        filename = (
            "".join(ch for ch in session.title if ch.isalnum() or ch in "._-一-鿿")
            or "session"
        )
        return PlainTextResponse(
            c.store.export_markdown(session),
            media_type="text/markdown; charset=utf-8",
            headers={
                # RFC 5987: ASCII fallback plus UTF-8 filename* for Chinese titles
                "Content-Disposition": (
                    f"attachment; filename=session.md; "
                    f"filename*=UTF-8''{quote(filename + '.md')}"
                ),
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.post("/api/sessions/{session_id}/fork", dependencies=[auth])
    async def sessions_fork(session_id: str, body: ForkBody | None = None) -> dict[str, Any]:
        if bridge.running:
            raise HTTPException(status_code=409, detail="任务运行中，无法分支会话")
        c = bridge.controller
        if session_id != c.session.id and not c.load_session(session_id):
            raise HTTPException(status_code=404, detail="会话不存在")
        name = (body.name or "").strip() if body else ""
        forked = c.fork_session(name or None, body.at if body else None)
        return {"id": forked.id, "title": forked.title}

    @app.post("/api/send", dependencies=[auth])
    async def send(body: SendBody) -> dict[str, Any]:
        text = body.text.strip()
        if not text:
            raise HTTPException(status_code=400, detail="空消息")
        settings = getattr(bridge.controller, "settings", None)
        if settings is not None:
            if not bool(getattr(settings, "workspace_selected", True)):
                raise HTTPException(status_code=409, detail="请先选择项目文件夹")
            key_fn = getattr(settings, "effective_api_key", None)
            if callable(key_fn) and not key_fn():
                raise HTTPException(status_code=400, detail="请先配置模型")
        blocks: list[Any] = []
        prompt = text
        for attachment_id in body.attachments:
            entry = attachments.pop(attachment_id, None)
            if entry is None:
                raise HTTPException(status_code=400, detail="附件已过期，请重新附加")
            if entry["kind"] == "text":
                prompt += (
                    f"\n\n<attachment name=\"{entry['name']}\">\n{entry['text']}\n</attachment>"
                )
            else:
                try:
                    blocks.append(bridge.controller.attach(entry["path"]))
                except Exception as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
        try:
            bridge.start_turn(prompt, attachments=blocks)
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"ok": True}

    @app.post("/api/stop", dependencies=[auth])
    async def stop() -> dict[str, Any]:
        bridge.stop()
        return {"ok": True}

    @app.post("/api/approvals/{approval_id}/decide", dependencies=[auth])
    async def decide(approval_id: str, body: DecideBody) -> dict[str, Any]:
        if body.decision not in ("once", "session", "always", "deny"):
            raise HTTPException(status_code=400, detail="未知决定")
        if not bridge.decide(approval_id, body.decision):
            raise HTTPException(status_code=404, detail="审批已过期")
        return {"ok": True}

    # -- approval tokens ---------------------------------------------------

    @app.get("/api/approvals/tokens", dependencies=[auth])
    async def tokens_list() -> dict[str, Any]:
        store = bridge.controller.policy.tokens
        if store is None:
            return {"tokens": []}
        return {
            "tokens": [
                {
                    "token": grant.token,
                    "policy": grant.scope.policy,
                    "action": grant.scope.action,
                    "repository": grant.scope.repository,
                    "branch": grant.scope.branch,
                    "reason": grant.reason,
                    "actor": grant.actor,
                    "created_at": grant.created_at,
                    "expires_at": grant.expires_at,
                    "max_uses": grant.max_uses,
                    "uses": grant.uses,
                }
                for grant in store.list_active()
            ]
        }

    @app.post("/api/approvals/tokens", dependencies=[auth])
    async def tokens_grant(body: TokenGrantBody) -> dict[str, Any]:
        tool = body.tool.strip()
        if not tool:
            raise HTTPException(status_code=400, detail="工具名不能为空")
        if body.max_uses is not None and body.max_uses <= 0:
            raise HTTPException(status_code=400, detail="可用次数必须为正数")
        ttl = None
        if body.ttl_hours is not None:
            if body.ttl_hours <= 0:
                raise HTTPException(status_code=400, detail="有效期必须为正数")
            ttl = int(body.ttl_hours * 3600)
        grant = bridge.controller.grant_tool(
            tool,
            ttl=ttl,
            max_uses=body.max_uses,
            reason=body.reason.strip() or "用户创建审批令牌",
        )
        return {"token": grant.token}

    @app.post("/api/approvals/tokens/revoke", dependencies=[auth])
    async def tokens_revoke(body: TokenRevokeBody) -> dict[str, Any]:
        store = bridge.controller.policy.tokens
        if store is None or not store.revoke(body.token):
            raise HTTPException(status_code=404, detail="令牌不存在或已撤销")
        return {"ok": True}

    # -- runtime: tasks / workers / cron / teams ---------------------------

    @app.get("/api/runtime", dependencies=[auth])
    async def runtime_state() -> dict[str, Any]:
        c = bridge.controller
        tasks: list[dict[str, Any]] = []
        registry = c.state.get("tasks")
        if registry is not None:
            for task in registry.list():
                item = task.summary()
                item["output"] = task.snapshot()
                tasks.append(item)
        cron: list[dict[str, Any]] = []
        cron_registry = c.state.get("cron")
        if cron_registry is not None:
            for job in cron_registry.list():
                cron.append(
                    {
                        "id": job.id,
                        "name": job.name,
                        "prompt": job.prompt,
                        "interval": job.interval,
                        "next_run": job.next_run,
                        "last_run": job.last_run,
                        "last_status": job.last_status,
                        "running": job.running,
                    }
                )
        return {
            "tasks": tasks,
            "workers": c.workers(),
            "cron": cron,
            "teams": c.teams(),
        }

    @app.post("/api/tasks/{task_id}/stop", dependencies=[auth])
    async def task_stop(task_id: str) -> dict[str, Any]:
        if not bridge.controller.stop_task(task_id):
            raise HTTPException(status_code=404, detail="任务不存在或已结束")
        return {"ok": True}

    @app.post("/api/workers/{worker_id}/restart", dependencies=[auth])
    async def worker_restart(worker_id: str) -> dict[str, Any]:
        if not bridge.controller.restart_worker(worker_id):
            raise HTTPException(status_code=404, detail="Worker 不存在")
        return {"ok": True}

    @app.post("/api/workers/{worker_id}/terminate", dependencies=[auth])
    async def worker_terminate(worker_id: str) -> dict[str, Any]:
        if not bridge.controller.terminate_worker(worker_id):
            raise HTTPException(status_code=404, detail="Worker 不存在")
        return {"ok": True}

    @app.post("/api/cron/{job_id}/delete", dependencies=[auth])
    async def cron_delete(job_id: str) -> dict[str, Any]:
        if not bridge.controller.delete_cron(job_id):
            raise HTTPException(status_code=404, detail="定时任务不存在")
        return {"ok": True}

    @app.get("/api/events", dependencies=[auth])
    async def events() -> StreamingResponse:
        async def astream():
            # 线程模型的 bridge 用阻塞 queue.Queue；用 executor 桥接到异步，
            # 避免在事件循环里阻塞、把工作线程长期占满导致普通 API 被饿死。
            loop = asyncio.get_running_loop()
            q = bridge.subscribe()
            try:
                yield "retry: 3000\n\n"
                while True:
                    try:
                        event = await loop.run_in_executor(
                            _SSE_EXECUTOR, q.get, True, 15
                        )
                        if event is SSE_CLOSED or event.get("type") == "_sse_closed":
                            break
                        yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                    except queue.Empty:
                        yield ": ping\n\n"
            finally:
                bridge.unsubscribe(q)

        return StreamingResponse(
            astream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # -- settings ----------------------------------------------------------

    @app.post("/api/workspace/pick", dependencies=[auth])
    async def workspace_pick() -> dict[str, Any]:
        # Native dialog blocks; keep the event loop free for SSE.
        path = await asyncio.to_thread(pick_native_folder)
        return {"path": path}

    @app.post("/api/workspace", dependencies=[auth])
    async def switch_workspace(body: WorkspaceBody) -> dict[str, Any]:
        if bridge.running:
            raise HTTPException(status_code=409, detail="任务运行中，无法切换工作区")
        try:
            bridge.controller.switch_workspace(body.path)
        except (ValueError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "workspace": str(bridge.controller.workspace)}

    @app.post("/api/workspace/close", dependencies=[auth])
    async def close_workspace() -> dict[str, Any]:
        if bridge.running:
            raise HTTPException(status_code=409, detail="任务运行中，无法关闭项目")
        closer = getattr(bridge.controller, "close_workspace", None)
        if closer is None:
            raise HTTPException(status_code=400, detail="当前无法关闭项目")
        closer()
        return {"ok": True, "workspace_selected": False}

    @app.post("/api/permission-mode", dependencies=[auth])
    async def permission_mode(body: DecideBody) -> dict[str, Any]:
        from codingagent.security.policy import MODES

        if body.decision not in MODES:
            raise HTTPException(status_code=400, detail="未知权限模式")
        c = bridge.controller
        c.settings.permission_mode = body.decision
        c.policy.mode = body.decision
        c.settings.save()
        return {"ok": True, "mode": body.decision}

    @app.get("/api/sandbox", dependencies=[auth])
    async def sandbox_get() -> dict[str, Any]:
        c = bridge.controller
        return {
            "enabled": bool(c.state.get("sandbox")),
            "available": sandbox.available(),
        }

    @app.post("/api/sandbox", dependencies=[auth])
    async def sandbox_set(body: SandboxBody) -> dict[str, Any]:
        if body.enabled and not sandbox.available():
            raise HTTPException(
                status_code=400,
                detail="当前平台不支持沙箱（仅 macOS sandbox-exec）",
            )
        c = bridge.controller
        # state["sandbox"] 是 Bash/后台任务/插件工具实际读取的开关
        c.state["sandbox"] = body.enabled
        c.settings.sandbox = body.enabled
        c.settings.save()
        return {"ok": True, "enabled": body.enabled, "available": True}

    # -- ops connections ---------------------------------------------------

    def _probe_connection(profile: Any) -> str:
        """Open a short-lived session and return a human-readable detail."""
        kind = profile.kind
        if kind in ("mysql", "postgres"):
            from codingagent.app.ops.database import DbSession

            session = DbSession(profile)
            session.connect()
            try:
                return f"{session.database} · {len(session.tables())} 张表"
            finally:
                session.close()
        if kind == "redis":
            from codingagent.app.ops.redis import RedisSession

            session = RedisSession(profile)
            session.connect()
            try:
                return f"redis {session.info().get('redis_version', '')}".strip()
            finally:
                session.close()
        if kind == "es":
            from codingagent.app.ops.es import EsSession

            session = EsSession(profile)
            session.connect()
            try:
                return f"集群状态 {session.health().get('status', 'unknown')}"
            finally:
                session.close()
        from codingagent.app.ops.ssh import SshSession

        session = SshSession(profile)
        session.connect()
        try:
            code, out, _ = session.exec("echo ok")
            return "shell 可用" if code == 0 and "ok" in out else "已连接"
        finally:
            session.close()

    @app.get("/api/connections", dependencies=[auth])
    async def connections_list(kind: str | None = None) -> dict[str, Any]:
        store = bridge.controller.connections
        return {
            "connections": [p.redacted() for p in store.list(kind)],
            "kinds": list(KINDS),
            "default_ports": dict(DEFAULT_PORTS),
        }

    @app.post("/api/connections/test", dependencies=[auth])
    async def connection_probe(body: ConnectionBody) -> dict[str, Any]:
        # 保存前试连：构造临时 profile，不落盘。
        from codingagent.app.ops.store import ConnectionProfile

        profile = ConnectionProfile(
            id="probe",
            kind=body.kind,
            name=body.name,
            host=body.host,
            port=body.port,
            username=body.username,
            password=body.password,
            database=body.database,
            extra=body.extra,
        )
        try:
            detail = await asyncio.to_thread(_probe_connection, profile)
        except Exception as exc:  # 连接错误原样反馈给表单
            return {"ok": False, "error": str(exc)[:300]}
        return {"ok": True, "detail": detail}

    @app.post("/api/connections", dependencies=[auth])
    async def connection_create(body: ConnectionBody) -> dict[str, Any]:
        store = bridge.controller.connections
        try:
            profile = store.add(
                body.kind,
                body.name,
                host=body.host,
                port=body.port,
                username=body.username,
                password=body.password,
                database=body.database,
                extra=body.extra,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "connection": profile.redacted()}

    @app.put("/api/connections/{connection_id}", dependencies=[auth])
    async def connection_update(connection_id: str, body: ConnectionUpdateBody) -> dict[str, Any]:
        store = bridge.controller.connections
        if store.get(connection_id) is None:
            raise HTTPException(status_code=404, detail="连接不存在")
        fields = body.model_dump(exclude_none=True)
        # 空密码表示"保持原密码不变"，避免表单回显的空值覆盖已存凭据。
        if not fields.get("password"):
            fields.pop("password", None)
        profile = store.update(connection_id, **fields)
        return {"ok": True, "connection": profile.redacted()}

    @app.delete("/api/connections/{connection_id}", dependencies=[auth])
    async def connection_delete(connection_id: str) -> dict[str, Any]:
        if not bridge.controller.connections.delete(connection_id):
            raise HTTPException(status_code=404, detail="连接不存在")
        return {"ok": True}

    @app.post("/api/connections/{connection_id}/test", dependencies=[auth])
    async def connection_test_saved(connection_id: str) -> dict[str, Any]:
        profile = bridge.controller.connections.get(connection_id)
        if profile is None:
            raise HTTPException(status_code=404, detail="连接不存在")
        try:
            detail = await asyncio.to_thread(_probe_connection, profile)
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:300]}
        return {"ok": True, "detail": detail}

    # -- built-in browser --------------------------------------------------

    @app.post("/api/browser/fetch", dependencies=[auth])
    async def browser_fetch(body: FetchBody) -> dict[str, Any]:
        from codingagent.server.browser_fetch import FetchError, fetch_page

        try:
            # Loopback-only service + per-launch token; any reachable URL is
            # fetched on the user's behalf, same as typing it into a browser.
            return await fetch_page(body.url)
        except FetchError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/browser/native", dependencies=[auth])
    async def browser_native() -> dict[str, Any]:
        from codingagent.server import native_window

        # Tells the UI whether external sites open in a real native window.
        return {"supported": native_window.supported()}

    @app.post("/api/browser/open", dependencies=[auth])
    async def browser_open(body: FetchBody) -> dict[str, Any]:
        from codingagent.server import native_window

        try:
            return await asyncio.to_thread(native_window.open_external, body.url)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # -- workspace file serving (preview) ----------------------------------
    # Read-only, no token: sandboxed preview iframes resolve relative
    # resources (css/js/images) against this route and cannot attach the
    # token. Another local process could read the workspace anyway; remote
    # pages cannot read responses (CORS allowlist + nosniff below).

    _WS_MIME = {
        ".html": "text/html; charset=utf-8",
        ".htm": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8",
        ".mjs": "text/javascript; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".md": "text/markdown; charset=utf-8",
        ".markdown": "text/markdown; charset=utf-8",
        ".txt": "text/plain; charset=utf-8",
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".avif": "image/avif",
        ".ico": "image/x-icon",
        ".woff": "font/woff",
        ".woff2": "font/woff2",
        ".ttf": "font/ttf",
        ".otf": "font/otf",
        ".mp4": "video/mp4",
        ".webm": "video/webm",
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
    }

    @app.get("/ws/{full_path:path}")
    async def workspace_files(full_path: str) -> StreamingResponse:
        try:
            target = resolve_in_workspace(ws(), full_path)
        except PathEscape as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            raise HTTPException(status_code=404)
        media = _WS_MIME.get(target.suffix.lower(), "application/octet-stream")
        return StreamingResponse(
            iter([target.read_bytes()]),
            media_type=media,
            headers={"X-Content-Type-Options": "nosniff"},
        )

    # -- model configuration ----------------------------------------------

    @app.get("/api/model", dependencies=[auth])
    async def model_get() -> dict[str, Any]:
        c = bridge.controller
        s = c.settings
        return {
            "model": s.model,
            "resolved_model": s.resolved_model,
            "effort": s.effort,
            "key_configured": bool(s.effective_api_key()),
            "base_url": s.base_url,
        }

    @app.put("/api/model", dependencies=[auth])
    async def model_set(body: ModelBody) -> dict[str, Any]:
        if bridge.running:
            raise HTTPException(status_code=409, detail="任务运行中，无法切换模型")
        c = bridge.controller
        if body.model is not None:
            if not body.model.strip():
                raise HTTPException(status_code=400, detail="模型不能为空")
            c.settings.model = body.model.strip()
        if body.effort is not None:
            if body.effort not in EFFORTS:
                raise HTTPException(status_code=400, detail="未知推理强度")
            c.settings.effort = body.effort
        c.settings.save()
        c.apply_settings(c.settings)  # rebuild engine with the new model
        return {"ok": True, "resolved_model": c.settings.resolved_model}

    @app.put("/api/model/key", dependencies=[auth])
    async def model_key(body: KeyBody) -> dict[str, Any]:
        c = bridge.controller
        if bridge.running and (body.model or body.effort):
            raise HTTPException(status_code=409, detail="任务运行中，无法切换模型")
        if body.api_key is not None and body.api_key.strip():
            c.settings.api_key = body.api_key.strip()
        if body.base_url is not None:
            c.settings.base_url = body.base_url.strip()
        if body.model is not None and body.model.strip():
            c.settings.model = body.model.strip()
        if body.effort is not None:
            if body.effort not in EFFORTS:
                raise HTTPException(status_code=400, detail="未知推理强度")
            c.settings.effort = body.effort
        c.settings.save()
        c.apply_settings(c.settings)
        return {
            "ok": True,
            "key_configured": bool(c.settings.effective_api_key()),
            "resolved_model": c.settings.resolved_model,
        }

    @app.post("/api/model/test", dependencies=[auth])
    async def model_test(body: TestModelBody) -> dict[str, Any]:
        from codingagent.models import Message, ModelRequest
        from codingagent.providers.registry import build_provider

        c = bridge.controller
        s = c.settings
        model = (body.model or s.model).strip()
        key = (
            body.api_key.strip()
            if body.api_key is not None
            else s.effective_api_key()
        )
        base_url = (
            body.base_url.strip()
            if body.base_url is not None
            else s.effective_base_url()
        )
        try:
            # 连通性测试要快速失败：短超时、不重试，避免网关不可达时长时间停在“测试中”。
            provider = build_provider(
                api_key=key, base_url=base_url, timeout=15.0, max_retries=0
            )
            request = ModelRequest(
                model=model,
                system="",
                messages=[Message.user_text("ping，回复 pong")],
                max_tokens=16,
                thinking=False,
            )
            loop = asyncio.get_running_loop()
            started = time.perf_counter()
            reply = await loop.run_in_executor(
                None, lambda: _drain_provider(provider, request)
            )
            latency_ms = int((time.perf_counter() - started) * 1000)
            return {"ok": True, "latency_ms": latency_ms, "reply": reply[:200]}
        except Exception as exc:  # auth/connection errors surface verbatim
            return {"ok": False, "error": str(exc)[:300]}

    # -- model profiles ----------------------------------------------------

    @app.get("/api/model-profiles", dependencies=[auth])
    async def model_profiles_list() -> dict[str, Any]:
        c = bridge.controller
        return {
            "profiles": c.list_model_profiles(),
            "active_id": c.settings.active_profile_id,
        }

    @app.post("/api/model-profiles", dependencies=[auth])
    async def model_profile_create(body: ModelProfileBody) -> dict[str, Any]:
        try:
            profile = bridge.controller.add_model_profile(body.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "profile": profile.redacted()}

    @app.put("/api/model-profiles/{profile_id}", dependencies=[auth])
    async def model_profile_update(profile_id: str, body: ModelProfileUpdateBody) -> dict[str, Any]:
        profile = bridge.controller.update_model_profile(profile_id, body.model_dump(exclude_none=True))
        if profile is None:
            raise HTTPException(status_code=404, detail="模型档案不存在")
        return {"ok": True, "profile": profile.redacted()}

    @app.delete("/api/model-profiles/{profile_id}", dependencies=[auth])
    async def model_profile_delete(profile_id: str) -> dict[str, Any]:
        if not bridge.controller.delete_model_profile(profile_id):
            raise HTTPException(status_code=404, detail="模型档案不存在")
        return {"ok": True}

    @app.post("/api/model-profiles/{profile_id}/activate", dependencies=[auth])
    async def model_profile_activate(profile_id: str) -> dict[str, Any]:
        if bridge.running:
            raise HTTPException(status_code=409, detail="任务运行中，无法切换模型")
        if not bridge.controller.activate_model_profile(profile_id):
            raise HTTPException(status_code=404, detail="模型档案不存在")
        return {"ok": True, "resolved_model": bridge.controller.settings.resolved_model}

    # -- mcp servers ------------------------------------------------------

    @app.get("/api/mcp", dependencies=[auth])
    async def mcp_list(probe: bool = False) -> dict[str, Any]:
        # 默认快速返回缓存状态；probe=1 才对每个服务同步 ping（可能较慢）。
        if probe:
            return await asyncio.to_thread(
                lambda: bridge.controller.list_mcp_servers(probe=True)
            )
        return bridge.controller.list_mcp_servers()

    @app.post("/api/mcp", dependencies=[auth])
    async def mcp_add(body: McpServerBody) -> dict[str, Any]:
        try:
            result = await asyncio.to_thread(
                bridge.controller.add_mcp_server, body.name, body.config
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, **result}

    @app.delete("/api/mcp/{name}", dependencies=[auth])
    async def mcp_delete(name: str) -> dict[str, Any]:
        if not await asyncio.to_thread(bridge.controller.delete_mcp_server, name):
            raise HTTPException(status_code=404, detail="MCP 服务器不存在")
        return {"ok": True}

    @app.post("/api/mcp/{name}/restart", dependencies=[auth])
    async def mcp_restart(name: str) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(bridge.controller.restart_mcp_server, name)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    # -- skills -----------------------------------------------------------

    @app.get("/api/skills", dependencies=[auth])
    async def skills_list() -> dict[str, Any]:
        return {"skills": bridge.controller.list_skills()}

    @app.get("/api/skills/{name}", dependencies=[auth])
    async def skill_detail(name: str) -> dict[str, Any]:
        skill = bridge.controller.get_skill(name)
        if skill is None:
            raise HTTPException(status_code=404, detail="技能不存在")
        return skill

    @app.post("/api/skills/pick", dependencies=[auth])
    async def skill_pick_folder() -> dict[str, Any]:
        # 原生目录选择器；浏览器拿不到绝对路径，必须由本地后端弹窗。
        path = await asyncio.to_thread(pick_native_folder, "选择技能目录（需包含 SKILL.md）")
        return {"path": path}

    @app.post("/api/skills/install", dependencies=[auth])
    async def skill_install(body: SkillInstallBody) -> dict[str, Any]:
        try:
            result = await asyncio.to_thread(bridge.controller.install_skill, body.source)
        except Exception as exc:  # SkillInstallError 等安装失败原样反馈
            raise HTTPException(status_code=400, detail=str(exc)[:300]) from exc
        return {"ok": True, **result}

    @app.delete("/api/skills/{name}", dependencies=[auth])
    async def skill_uninstall(name: str) -> dict[str, Any]:
        if not await asyncio.to_thread(bridge.controller.uninstall_skill, name):
            raise HTTPException(status_code=404, detail="技能不存在")
        return {"ok": True}

    # -- session compaction -----------------------------------------------

    @app.get("/api/session/tokens", dependencies=[auth])
    async def session_tokens() -> dict[str, Any]:
        stats = bridge.controller.session_token_stats()
        return stats

    @app.get("/api/usage", dependencies=[auth])
    async def usage_stats() -> dict[str, Any]:
        return await asyncio.to_thread(bridge.controller.usage_stats)

    @app.post("/api/session/compact", dependencies=[auth])
    async def session_compact() -> dict[str, Any]:
        if bridge.running:
            raise HTTPException(status_code=409, detail="任务运行中，无法压缩")
        try:
            return await asyncio.to_thread(lambda: bridge.controller.compact_session(force=True))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)[:300]) from exc

    # -- static frontend ---------------------------------------------------

    @app.get("/")
    async def index() -> StreamingResponse:
        # 纯静态托管：不针对任何前端文件名做改写或注入，前端启动状态统一
        # 经 /api/state 与 /api/model 在加载后拉取。
        page = web_root / "index.html"
        if not page.exists():
            raise HTTPException(status_code=404, detail="前端未安装")
        return StreamingResponse(
            iter([page.read_bytes()]),
            media_type="text/html; charset=utf-8",
            # 入口页不缓存，确保总能拿到最新前端。
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/{full_path:path}")
    async def static_files(full_path: str) -> StreamingResponse:
        target = (web_root / full_path).resolve()
        if not str(target).startswith(str(web_root.resolve())) or not target.is_file():
            raise HTTPException(status_code=404)
        suffix = target.suffix.lower()
        media = {
            ".html": "text/html; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".png": "image/png",
            ".svg": "image/svg+xml",
            ".json": "application/json",
        }.get(suffix, "application/octet-stream")
        # 代码类资源改动后必须立即生效，避免 WebView 启发式缓存旧 JS/CSS；图片可缓存。
        headers = {"Cache-Control": "no-store"} if suffix in {".html", ".js", ".css"} else {}
        return StreamingResponse(
            iter([target.read_bytes()]), media_type=media, headers=headers
        )

    return app
