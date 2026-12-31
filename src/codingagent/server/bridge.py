"""Local HTTP bridge between the web UI and the headless agent controller.

One server instance owns one controller. Events from the engine are fanned
out to SSE subscribers; approval requests block on a queue until the UI
posts the user's decision.
"""

from __future__ import annotations

import queue
import threading
import time
import uuid
from typing import Any

from codingagent.engine.events import ApprovalSink, EventSink
from codingagent.models import ToolCall, Usage

# 唤醒阻塞中的 SSE queue.get，避免退出时干等超时。
SSE_CLOSED: dict[str, Any] = {"type": "_sse_closed"}


class HttpEventSink(EventSink):
    def __init__(self, bridge: "ServerBridge") -> None:
        self.bridge = bridge

    def text(self, text: str) -> None:
        self.bridge.broadcast({"type": "text", "text": text})

    def thinking(self, text: str) -> None:
        self.bridge.broadcast({"type": "thinking", "text": text})

    def tool_start(self, call: ToolCall) -> None:
        self.bridge.broadcast(
            {
                "type": "tool_start",
                "id": call.id,
                "name": call.name,
                "args": call.arguments,
                "read_only": self.bridge.tool_is_read_only(call.name, call.arguments),
            }
        )

    def tool_result(self, call: ToolCall, output: str, is_error: bool) -> None:
        self.bridge.broadcast(
            {
                "type": "tool_result",
                "id": call.id,
                "name": call.name,
                "output": output,
                "is_error": is_error,
            }
        )

    def usage(self, usage: Usage) -> None:
        self.bridge.broadcast({"type": "usage", "usage": usage.as_dict()})

    def notice(self, text: str) -> None:
        self.bridge.broadcast({"type": "notice", "text": text})

    def turn_end(self, summary: object) -> None:
        self.bridge.broadcast({"type": "turn_end", "summary": summary.to_dict()})


class HttpApproval(ApprovalSink):
    """Blocks the engine thread until the UI decides (10 min timeout)."""

    def __init__(self, bridge: "ServerBridge") -> None:
        self.bridge = bridge

    def request(self, call: ToolCall, reason: str) -> str:
        approval_id = uuid.uuid4().hex
        reply: queue.Queue[str] = queue.Queue(maxsize=1)
        self.bridge.pending[approval_id] = reply
        self.bridge.broadcast(
            {
                "type": "approval",
                "id": approval_id,
                "tool": call.name,
                "args": call.arguments,
                "reason": reason,
            }
        )
        try:
            return reply.get(timeout=600)
        except queue.Empty:
            return "deny"
        finally:
            self.bridge.pending.pop(approval_id, None)
            self.bridge.broadcast({"type": "approval_decided", "id": approval_id})


class ServerBridge:
    def __init__(self, controller: Any) -> None:
        self.controller = controller
        self.subscribers: set[queue.Queue[dict[str, Any]]] = set()
        self.pending: dict[str, queue.Queue[str]] = {}
        self.cancel = threading.Event()
        self.running = False
        self._lock = threading.Lock()

    # -- event fan-out -----------------------------------------------------

    def subscribe(self) -> queue.Queue[dict[str, Any]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1000)
        self.subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict[str, Any]]) -> None:
        self.subscribers.discard(q)
        self._wake(q)

    def close_streams(self) -> None:
        """叫醒所有 SSE 等待线程，供进程退出使用。"""
        for q in tuple(self.subscribers):
            self._wake(q)
        self.subscribers.clear()

    def _wake(self, q: queue.Queue[dict[str, Any]]) -> None:
        try:
            q.put_nowait(SSE_CLOSED)
        except queue.Full:
            try:
                q.get_nowait()
                q.put_nowait(SSE_CLOSED)
            except (queue.Empty, queue.Full):
                pass

    def broadcast(self, event: dict[str, Any]) -> None:
        event["ts"] = time.time()
        for q in tuple(self.subscribers):
            try:
                q.put_nowait(event)
            except queue.Full:
                # A stalled SSE connection must not block the engine thread.
                try:
                    q.get_nowait()
                    q.put_nowait(event)
                except (queue.Empty, queue.Full):
                    pass

    # -- turns -------------------------------------------------------------

    def start_turn(self, text: str, attachments: list[Any] | None = None) -> None:
        with self._lock:
            if self.running:
                raise RuntimeError("已有任务在运行")
            self.running = True
            self.cancel.clear()
        threading.Thread(
            target=self._run_turn, args=(text, attachments or []), daemon=True
        ).start()

    def _run_turn(self, text: str, attachments: list[Any]) -> None:
        self.broadcast({"type": "turn_start"})
        try:
            kwargs: dict[str, Any] = {}
            if attachments:
                kwargs["attachments"] = attachments
            self.controller.send(
                text,
                sink=HttpEventSink(self),
                approvals=HttpApproval(self),
                cancel=self.cancel,
                **kwargs,
            )
        except Exception as exc:  # surfaced to the UI, never kills the server
            self.broadcast({"type": "error", "error": str(exc)})
        finally:
            for reply in self.pending.values():
                reply.put("deny")
            self.pending.clear()
            self.running = False
            self.broadcast({"type": "idle"})

    def stop(self) -> None:
        self.cancel.set()

    def tool_is_read_only(self, name: str, args: dict[str, Any]) -> bool:
        """Ask the registered tool, honoring per-call read_only_for (e.g. Browser)."""
        registry = getattr(self.controller, "registry", None)
        tool = registry.get(name) if registry is not None else None
        if tool is None:
            return False
        per_call = getattr(tool, "read_only_for", None)
        if per_call is not None:
            try:
                return bool(per_call(args))
            except Exception:  # noqa: BLE001 - 判定失败按写操作处理，更安全
                return False
        return bool(getattr(tool, "read_only", False))

    def decide(self, approval_id: str, decision: str) -> bool:
        reply = self.pending.get(approval_id)
        if reply is None:
            return False
        reply.put(decision)
        return True
