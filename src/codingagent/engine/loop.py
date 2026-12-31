"""The agent loop.

Invariants this file exists to protect:

* every ``tool_use`` in the assistant turn gets exactly one ``tool_result``,
  including when the user interrupts;
* all results for one turn go back in a single user message;
* thinking blocks and their signatures are preserved in history;
* no tool runs before hooks and the policy say it may.
"""

from __future__ import annotations

import threading
import time
from collections import ChainMap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from codingagent.engine.compaction import compact_with_model, estimate_tokens, trim_old_tool_results
from codingagent.engine.events import ApprovalSink, EventSink, NullSink
from codingagent.engine.hooks import HookResult, HookRunner, NoHooks
from codingagent.engine.session import Session
from codingagent.models import (
    Block,
    Message,
    ModelEvent,
    ModelRequest,
    StopEvent,
    TextDelta,
    ThinkingDelta,
    ThinkingSignature,
    ToolCall,
    ToolUse,
    Usage,
    UsageEvent,
)
from codingagent.providers.base import Provider, ProviderError
from codingagent.providers.cache import PromptCache
from codingagent.providers.preflight import preflight
from codingagent.security.policy import READ_ONLY, Decision, Policy, tool_is_read_only
from codingagent.tools.base import ToolContext
from codingagent.tools.registry import ToolRegistry

DEFAULT_MAX_ITERATIONS = 40


@dataclass
class TurnSummary:
    iterations: int = 0
    usage: Usage = field(default_factory=Usage)
    stop_reason: str = "end_turn"
    interrupted: bool = False
    tool_calls: int = 0
    compacted: bool = False
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "iterations": self.iterations,
            "usage": self.usage.as_dict(),
            "stop_reason": self.stop_reason,
            "interrupted": self.interrupted,
            "tool_calls": self.tool_calls,
            "compacted": self.compacted,
            "error": self.error,
        }


class Engine:
    def __init__(
        self,
        provider: Provider,
        registry: ToolRegistry,
        policy: Policy,
        *,
        system_prompt: str = "",
        system_prompt_fn: Callable[[], str] | None = None,
        max_iterations: int = DEFAULT_MAX_ITERATIONS,
        hooks: HookRunner | None = None,
        ask_user: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        compact_threshold: int | None = 150_000,
        cache: PromptCache | None = None,
        fallbacks: list[str] | None = None,
        state: dict[str, Any] | None = None,
        stall_timeout: float = 45.0,
        on_checkpoint: Callable[[Session], None] | None = None,
    ):
        self.provider = provider
        self.registry = registry
        self.policy = policy
        self.system_prompt = system_prompt
        self.system_prompt_fn = system_prompt_fn
        self.max_iterations = max_iterations
        self.hooks = hooks or NoHooks()
        self.ask_user = ask_user
        self.compact_threshold = compact_threshold
        self.cache = cache
        self.fallbacks = [model for model in (fallbacks or []) if model]
        # Shared services (skills, memory, MCP, task registries).
        self.state: dict[str, Any] = state if state is not None else {}
        # Per-session volatile state (todos, plan mode).
        self._session_states: dict[str, dict[str, Any]] = {}
        self._allow_subagents = True
        self.stall_timeout = stall_timeout
        self.same_model_retries = 2
        self.on_checkpoint = on_checkpoint

    def _session_state(self, session_id: str) -> dict[str, Any]:
        local = self._session_states.get(session_id)
        if local is None:
            if len(self._session_states) > 100:
                self._session_states.pop(next(iter(self._session_states)))
            local = {}
            self._session_states[session_id] = local
        return local

    def run_turn(
        self,
        session: Session,
        user_input: str,
        *,
        sink: EventSink | None = None,
        approvals: ApprovalSink | None = None,
        cancel: threading.Event | None = None,
        model: str = "claude-opus-5-5",
        max_tokens: int = 64000,
        thinking: bool = True,
        effort: str | None = "high",
        attachments: list[Block] | None = None,
    ) -> TurnSummary:
        sink = sink or NullSink()
        cancel = cancel or threading.Event()
        summary = TurnSummary()

        prompt_hook = self.hooks.user_prompt_submit(user_input)
        if not prompt_hook.allow:
            sink.notice(f"输入被 hook 拒绝：{prompt_hook.reason}")
            summary.stop_reason = "hook_denied"
            return summary

        ctx = ToolContext(
            workspace=Path(session.workspace),
            cancel=cancel,
            state=ChainMap(self._session_state(session.id), self.state),
            tools=self.registry,
            ask_user=self.ask_user,
            run_subagent=self._make_subagent_runner(
                session, model, max_tokens, thinking, effort, cancel
            ),
            notify=sink.notice,
        )

        session.messages.append(
            Message(
                role="user",
                blocks=[Block.text_block(user_input), *(attachments or [])],
            )
        )
        self._checkpoint(session)

        for iteration in range(1, self.max_iterations + 1):
            summary.iterations = iteration
            if cancel.is_set():
                summary.interrupted = True
                break

            request = ModelRequest(
                model=model,
                system=(
                    self.system_prompt_fn()
                    if self.system_prompt_fn is not None
                    else self.system_prompt
                ),
                messages=session.messages,
                tools=self.registry.specs(),
                max_tokens=max_tokens,
                thinking=thinking,
                effort=effort,
            )

            problem = preflight(
                model=model,
                system=request.system,
                messages=request.messages,
                tools=request.tools,
                max_tokens=max_tokens,
            )
            if problem:
                sink.notice(problem)
                summary.stop_reason = "context_limit"
                break

            models = [model, *[f for f in self.fallbacks if f != model]]
            blocks: list[Block] = []
            calls: list[ToolCall] = []
            stop_reason = "end_turn"
            usage = Usage()
            failure: ProviderError | None = None
            for index, attempt_model in enumerate(models):
                request.model = attempt_model
                for same_attempt in range(self.same_model_retries + 1):
                    blocks, calls, stop_reason, usage, failure = self._collect(
                        request, sink, cancel
                    )
                    if failure is None:
                        break
                    if failure.retryable and same_attempt < self.same_model_retries:
                        delay = min(0.5 * (2**same_attempt), 4.0)
                        sink.notice(
                            f"{attempt_model} 可重试失败，{delay:.1f}s 后重试（"
                            f"{same_attempt + 1}/{self.same_model_retries}）：{failure}"
                        )
                        if cancel.wait(timeout=delay):
                            break
                    else:
                        break
                if failure is None:
                    break
                if index + 1 < len(models):
                    sink.notice(
                        f"{attempt_model} 调用失败，尝试 {models[index + 1]}：{failure}"
                    )
            if failure is not None:
                sink.notice(f"模型调用失败：{failure}")
                summary.stop_reason = "error"
                break

            summary.usage.add(usage)
            sink.usage(usage)

            if not blocks:
                summary.interrupted = cancel.is_set()
                summary.stop_reason = stop_reason
                break

            session.messages.append(Message(role="assistant", blocks=blocks))
            summary.stop_reason = stop_reason
            self._checkpoint(session)

            if not calls:
                break

            summary.tool_calls += len(calls)
            results = self._run_tools(calls, ctx, sink, approvals)
            # One user message carries every tool_result for this turn.
            session.messages.append(Message.tool_results(results))
            self._checkpoint(session)

            if cancel.is_set():
                summary.interrupted = True
                break

            if self._auto_compact(session, sink, model, max_tokens, thinking, effort):
                summary.compacted = True

        if self._hit_iteration_limit(summary, session, cancel):
            self._close_iteration_limit(
                session,
                sink=sink,
                cancel=cancel,
                model=model,
                max_tokens=max_tokens,
                thinking=thinking,
                effort=effort,
                summary=summary,
            )

        self.hooks.stop(summary)
        sink.turn_end(summary)
        return summary

    def _checkpoint(self, session: Session) -> None:
        if self.on_checkpoint is not None:
            self.on_checkpoint(session)

    def _hit_iteration_limit(
        self, summary: TurnSummary, session: Session, cancel: threading.Event
    ) -> bool:
        if cancel.is_set() or summary.interrupted:
            return False
        if summary.stop_reason in {"error", "context_limit", "hook_denied"}:
            return False
        if summary.iterations < self.max_iterations:
            return False
        return bool(session.messages) and session.messages[-1].role == "user"

    def _close_iteration_limit(
        self,
        session: Session,
        *,
        sink: EventSink,
        cancel: threading.Event,
        model: str,
        max_tokens: int,
        thinking: bool,
        effort: str | None,
        summary: TurnSummary,
    ) -> None:
        sink.notice("已达到本轮步数上限，正在根据已有结果收口")
        session.messages.append(
            Message(
                role="user",
                blocks=[
                    Block.text_block(
                        "本轮工具步数已用尽。请根据目前结果直接回答用户："
                        "已经完成什么、还有什么没验证。不要再调用工具。"
                    )
                ],
            )
        )
        self._checkpoint(session)
        request = ModelRequest(
            model=model,
            system=(
                self.system_prompt_fn()
                if self.system_prompt_fn is not None
                else self.system_prompt
            ),
            messages=session.messages,
            tools=[],
            max_tokens=max_tokens,
            thinking=thinking,
            effort=effort,
        )
        blocks, _calls, stop_reason, usage, failure = self._collect(request, sink, cancel)
        if failure is not None:
            sink.notice(f"步数上限后的收口失败：{failure}")
            summary.stop_reason = "max_iterations"
            return
        summary.usage.add(usage)
        sink.usage(usage)
        if cancel.is_set():
            summary.interrupted = True
            summary.stop_reason = "max_iterations"
            return
        # Closing call is text-only: drop any tool_use the model still emitted.
        closing = [block for block in blocks if block.type != "tool_use"]
        if not any(block.type == "text" and block.text.strip() for block in closing):
            closing.append(Block.text_block("本轮步数已用尽，请再发一条消息继续。"))
        session.messages.append(Message(role="assistant", blocks=closing))
        self._checkpoint(session)
        summary.stop_reason = "max_iterations" if stop_reason == "end_turn" else stop_reason

    # -- internals ---------------------------------------------------------

    def _collect(
        self,
        request: ModelRequest,
        sink: EventSink,
        cancel: threading.Event,
    ) -> tuple[list[Block], list[ToolCall], str, Usage, ProviderError | None]:
        blocks: list[Block] = []
        calls: list[ToolCall] = []
        text_parts: list[str] = []
        thinking_parts: list[str] = []
        signature: str | None = None
        usage = Usage()
        stop_reason = "end_turn"
        failure: ProviderError | None = None
        finished = False
        collected: list[ModelEvent] = []

        def flush_text() -> None:
            if text_parts:
                blocks.append(Block(type="text", text="".join(text_parts)))
                text_parts.clear()

        def flush_thinking() -> None:
            nonlocal signature
            if thinking_parts or signature:
                blocks.append(
                    Block(
                        type="thinking",
                        thinking="".join(thinking_parts),
                        signature=signature,
                    )
                )
                thinking_parts.clear()
                signature = None

        cache_key = ""
        cached: list[ModelEvent] | None = None
        if self.cache is not None:
            cache_key = self.cache.key(request)
            cached = self.cache.get(cache_key)

        last_event = time.monotonic()
        nudged = False
        watchdog_stop = threading.Event()

        def watchdog() -> None:
            nonlocal nudged
            interval = min(0.5, self.stall_timeout / 2)
            while not watchdog_stop.wait(interval):
                if cancel.is_set():
                    return
                if not nudged and time.monotonic() - last_event > self.stall_timeout:
                    sink.notice(
                        f"模型已 {int(self.stall_timeout)} 秒没有响应，继续等待…"
                    )
                    nudged = True

        thread = threading.Thread(target=watchdog, daemon=True)
        thread.start()
        try:
            source = cached if cached is not None else self.provider.stream(request)
            for event in source:
                last_event = time.monotonic()
                collected.append(event)
                if cancel.is_set():
                    break
                if isinstance(event, TextDelta):
                    if thinking_parts or signature:
                        flush_thinking()
                    text_parts.append(event.text)
                    sink.text(event.text)
                elif isinstance(event, ThinkingDelta):
                    flush_text()
                    thinking_parts.append(event.text)
                    sink.thinking(event.text)
                elif isinstance(event, ThinkingSignature):
                    signature = event.signature
                elif isinstance(event, ToolUse):
                    flush_text()
                    flush_thinking()
                    blocks.append(
                        Block(
                            type="tool_use",
                            id=event.call.id,
                            name=event.call.name,
                            input=event.call.arguments,
                        )
                    )
                    calls.append(event.call)
                elif isinstance(event, UsageEvent):
                    usage.add(event.usage)
                elif isinstance(event, StopEvent):
                    stop_reason = event.stop_reason
                    finished = True
        except ProviderError as exc:
            failure = exc
        finally:
            watchdog_stop.set()
            flush_text()
            flush_thinking()

        if (
            cached is None
            and failure is None
            and finished
            and not cancel.is_set()
            and self.cache is not None
        ):
            self.cache.put(cache_key, collected)

        return blocks, calls, stop_reason, usage, failure

    def _run_tools(
        self,
        calls: list[ToolCall],
        ctx: ToolContext,
        sink: EventSink,
        approvals: ApprovalSink | None,
    ) -> list[Block]:
        results: list[Block] = []
        for call in calls:
            if ctx.cancel.is_set():
                results.append(
                    Block.tool_result_block(
                        call.id, "用户中断，未执行该工具。", is_error=True
                    )
                )
                continue

            tool = self.registry.get(call.name)
            if tool is None:
                output, is_error = f"未知工具：{call.name}", True
            else:
                sink.tool_start(call)
                output, is_error = self._run_one_tool(tool, call, ctx, sink, approvals)
            results.append(Block.tool_result_block(call.id, output, is_error))
            sink.tool_result(call, output, is_error)
        return results

    def _run_one_tool(
        self,
        tool: Any,
        call: ToolCall,
        ctx: ToolContext,
        sink: EventSink,
        approvals: ApprovalSink | None,
    ) -> tuple[str, bool]:
        hook = self.hooks.pre_tool_use(call)
        if not hook.allow:
            sink.notice(f"hook 拒绝了 {call.name}：{hook.reason}")
            return f"hook 拒绝：{hook.reason}", True

        args = hook.updated_input if hook.updated_input is not None else call.arguments

        if ctx.state.get("plan_mode") and not tool_is_read_only(tool, args):
            return (
                "计划模式下不允许修改文件或执行命令。"
                "先用只读工具把情况查清，再调用 ExitPlanMode 提交计划。",
                True,
            )

        decision = self.policy.authorize(tool, args)
        if decision.kind == "deny":
            sink.notice(f"已拒绝 {call.name}：{decision.reason}")
            return f"权限拒绝：{decision.reason}", True

        if decision.kind == "ask":
            answer = approvals.request(call, decision.reason) if approvals else "deny"
            if answer == "deny":
                sink.notice(f"用户拒绝了 {call.name}")
                return "用户拒绝了该操作。", True
            from codingagent.security.policy import approval_action

            scoped = approval_action(args)
            if answer in ("session", "always"):
                self.policy.approvals.remember(tool.name, scoped)
            if answer == "always" and self.policy.tokens is not None:
                from codingagent.security.approval_tokens import ApprovalScope

                self.policy.tokens.grant(
                    ApprovalScope(policy=tool.name, action=scoped),
                    reason="用户永久允许",
                )

        try:
            result = tool.execute(args, ctx)
        except Exception as exc:  # noqa: BLE001 - tool failures become tool results
            return f"工具执行异常：{exc}", True

        output, is_error = result.output, result.is_error
        post = self.hooks.post_tool_use(call, output, is_error)
        if post.additional_context:
            output += "\n\n[hook]\n" + post.additional_context.strip()
        if not post.allow:
            is_error = True
            output += f"\n\n[hook 拒绝] {post.reason}"
        if hook.additional_context:
            output = hook.additional_context.strip() + "\n\n" + output
        return output, is_error

    def _auto_compact(
        self,
        session: Session,
        sink: EventSink,
        model: str,
        max_tokens: int,
        thinking: bool,
        effort: str | None,
    ) -> bool:
        if not self.compact_threshold or estimate_tokens(session) <= self.compact_threshold:
            return False

        changed = trim_old_tool_results(session)
        if changed:
            sink.notice(f"已裁剪 {changed} 条较早的工具输出")
        if estimate_tokens(session) <= self.compact_threshold:
            return changed > 0

        before = len(session.messages)
        ok = compact_with_model(
            self.provider,
            session,
            model=model,
            max_tokens=min(max_tokens, 8000),
        )
        if ok:
            sink.notice(f"上下文已压缩：{before} 条消息 → {len(session.messages)} 条")
        return ok

    def _make_subagent_runner(
        self,
        session: Session,
        model: str,
        max_tokens: int,
        thinking: bool,
        effort: str | None,
        cancel: threading.Event,
    ) -> Callable[[str], str]:
        def run(prompt: str) -> str:
            if not self._allow_subagents:
                raise RuntimeError("子代理不支持继续派生子代理")
            sub_engine = Engine(
                self.provider,
                self.registry,
                Policy(mode=READ_ONLY),
                system_prompt=self.system_prompt,
                system_prompt_fn=self.system_prompt_fn,
                max_iterations=15,
                hooks=self.hooks,
                ask_user=self.ask_user,
                compact_threshold=self.compact_threshold,
                state=self.state,
            )
            sub_engine._allow_subagents = False
            sub_session = Session.new(Path(session.workspace))
            sub_engine.run_turn(
                sub_session,
                prompt,
                sink=NullSink(),
                approvals=None,
                cancel=cancel,
                model=model,
                max_tokens=max_tokens,
                thinking=thinking,
                effort=effort,
            )
            # Sub-agent cost counts against the session too.
            session.usage.add(sub_session.usage)
            return _last_assistant_text(sub_session) or "（子代理没有产出文本）"

        return run


def _last_assistant_text(session: Session) -> str:
    for message in reversed(session.messages):
        if message.role != "assistant":
            continue
        text = message.text().strip()
        if text:
            return text
    return ""
