"""FastAPI app exposing the controller to the local web UI.

Bound to 127.0.0.1 only; every request must carry the per-launch token,
either via the X-API-Token header or a ?token= query (needed for EventSource).
"""

from __future__ import annotations

import asyncio
import json
import queue
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from codingagent.app import git_ops
from codingagent.security import sandbox
from codingagent.security.path_scope import PathEscape, resolve_in_workspace
from codingagent.server.bridge import ServerBridge
from codingagent.server.dialogs import pick_native_folder

_APP_DIR = Path(__file__).resolve().parent
_WEB_DIR = _APP_DIR / "web"


class SendBody(BaseModel):
    text: str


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


EFFORTS = ("low", "medium", "high")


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
            (p for p in root.iterdir() if p.name != ".git"),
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
        return bridge.controller.workspace

    # -- meta --------------------------------------------------------------

    @app.get("/api/state", dependencies=[auth])
    async def state() -> dict[str, Any]:
        c = bridge.controller
        return {
            "workspace": str(c.workspace),
            "model": c.settings.resolved_model,
            "permission_mode": c.settings.permission_mode,
            "sandbox": bool(c.state.get("sandbox")),
            "sandbox_available": sandbox.available(),
            "running": bridge.running,
            "session_id": c.session.id,
        }

    @app.get("/api/files/tree", dependencies=[auth])
    async def files_tree() -> dict[str, Any]:
        return {"tree": _workspace_tree(ws())}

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
    async def sessions_list() -> dict[str, Any]:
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

    @app.post("/api/send", dependencies=[auth])
    async def send(body: SendBody) -> dict[str, Any]:
        text = body.text.strip()
        if not text:
            raise HTTPException(status_code=400, detail="空消息")
        try:
            bridge.start_turn(text)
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

    @app.get("/api/events", dependencies=[auth])
    async def events() -> StreamingResponse:
        def stream():
            q = bridge.subscribe()
            try:
                yield "retry: 3000\n\n"
                while True:
                    try:
                        event = q.get(timeout=15)
                        yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                    except queue.Empty:
                        yield ": ping\n\n"
            finally:
                bridge.unsubscribe(q)

        return StreamingResponse(
            stream(),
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
        if body.api_key is not None and body.api_key.strip():
            c.settings.api_key = body.api_key.strip()
        if body.base_url is not None:
            c.settings.base_url = body.base_url.strip()
        c.settings.save()
        c.apply_settings(c.settings)
        return {"ok": True, "key_configured": bool(c.settings.effective_api_key())}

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
            provider = build_provider(api_key=key, base_url=base_url)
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

    # -- static frontend ---------------------------------------------------

    @app.get("/")
    async def index() -> StreamingResponse:
        page = web_root / "index.html"
        if not page.exists():
            raise HTTPException(status_code=404, detail="前端未安装")
        return StreamingResponse(
            iter([page.read_bytes()]),
            media_type="text/html; charset=utf-8",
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
        return StreamingResponse(iter([target.read_bytes()]), media_type=media)

    return app
