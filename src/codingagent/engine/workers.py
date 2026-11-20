"""Worker and team registries.

A worker is a background agent session with a boot state machine: it must be
trusted before it accepts prompts, and it records every state transition.
Runner callbacks are supplied by the application layer, so the registry stays
free of provider/session wiring.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

TRUST_CUES = (
    "do you trust the files in this folder",
    "trust the files in this folder",
    "trust this folder",
    "allow and continue",
)
READY_CUES = ("ready for input", "waiting for input", "prompt ready", "❯", "> ")
MISDELIVERY_CUES = (
    "prompt was not received",
    "prompt misdelivery",
    "no prompt received",
)

RECOVERY_RECIPES: dict[str, dict[str, Any]] = {
    "trust_prompt_unresolved": {"action": "resolve_trust", "automatic": False},
    "prompt_misdelivery": {"action": "resend_prompt", "automatic": True},
    "provider_failure": {"action": "retry_prompt", "automatic": True},
    "stale_branch": {"action": "warn_and_rebase", "automatic": False},
    "mcp_handshake_failure": {"action": "restart_worker", "automatic": True},
    "partial_plugin_startup": {"action": "reload_plugins", "automatic": False},
    "compile_red_cross_crate": {"action": "report_and_stop", "automatic": False},
}


def recipe_for(scenario: str) -> dict[str, Any]:
    return RECOVERY_RECIPES.get(
        scenario, {"action": "escalate", "automatic": False}
    )


def _within(path: Path, roots: list[Path]) -> bool:
    resolved = path.resolve()
    return any(resolved == root or resolved.is_relative_to(root) for root in roots)


@dataclass
class Worker:
    id: str
    cwd: Path
    trusted_roots: list[Path]
    auto_recover: bool = False
    state: str = "created"
    trusted: bool = False
    last_prompt: str = ""
    last_output: str = ""
    last_error: str = ""
    finish_reason: str = ""
    tokens_output: int = 0
    attempts: int = 0
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    events: list[dict[str, Any]] = field(default_factory=list)
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None

    def transition(self, state: str, detail: str = "") -> None:
        self.state = state
        self.updated_at = time.time()
        self.events.append(
            {"state": state, "detail": detail, "at": round(self.updated_at, 3)}
        )
        if len(self.events) > 100:
            del self.events[:50]

    def snapshot(self) -> dict[str, Any]:
        return {
            "worker_id": self.id,
            "cwd": str(self.cwd),
            "state": self.state,
            "trusted": self.trusted,
            "auto_recover": self.auto_recover,
            "finish_reason": self.finish_reason,
            "tokens_output": self.tokens_output,
            "attempts": self.attempts,
            "last_error": self.last_error,
            "last_output": self.last_output[-2000:],
            "updated_at": self.updated_at,
        }


Runner = Callable[[Worker, str, threading.Event], tuple[str, int, str]]


class WorkerRegistry:
    def __init__(self, runner: Runner):
        self.runner = runner
        self._workers: dict[str, Worker] = {}
        self._lock = threading.Lock()

    def create(
        self,
        cwd: Path,
        *,
        trusted_roots: list[Path] | None = None,
        auto_recover: bool = False,
    ) -> Worker:
        roots = [Path(root) for root in (trusted_roots or [cwd])]
        worker = Worker(
            id=uuid.uuid4().hex[:8],
            cwd=cwd,
            trusted_roots=roots,
            auto_recover=auto_recover,
        )
        worker.trusted = _within(cwd, roots)
        worker.transition("ready" if worker.trusted else "trust_required")
        with self._lock:
            self._workers[worker.id] = worker
        return worker

    def get(self, worker_id: str) -> Worker | None:
        return self._workers.get(worker_id)

    def list(self) -> list[Worker]:
        with self._lock:
            return sorted(self._workers.values(), key=lambda worker: worker.created_at)

    def resolve_trust(self, worker_id: str) -> Worker:
        worker = self._require(worker_id)
        if not _within(worker.cwd, worker.trusted_roots):
            raise ValueError(f"{worker.cwd} 不在可信根内，需要人手确认")
        worker.trusted = True
        worker.transition("ready", "trust resolved")
        return worker

    def await_ready(self, worker_id: str, timeout: int = 30) -> Worker:
        worker = self._require(worker_id)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if worker.state in ("ready", "completed", "failed", "terminated"):
                return worker
            time.sleep(0.05)
        return worker

    def observe(self, worker_id: str, screen_text: str) -> Worker:
        worker = self._require(worker_id)
        text = screen_text.lower()
        if any(cue in text for cue in TRUST_CUES) and not worker.trusted:
            worker.transition("trust_required", "trust prompt detected")
        elif any(cue in text for cue in MISDELIVERY_CUES) and worker.last_prompt:
            worker.last_error = "prompt misdelivery"
            worker.transition("failed", "prompt misdelivery detected")
            self._recover(worker, "prompt_misdelivery")
        elif worker.trusted and any(cue in text for cue in READY_CUES):
            worker.transition("ready", "ready cue detected")
        return worker

    def send_prompt(self, worker_id: str, prompt: str) -> Worker:
        worker = self._require(worker_id)
        if not worker.trusted:
            raise ValueError("worker 尚未建立信任")
        if worker.state == "prompt_running":
            raise ValueError("worker 正在执行上一条提示")
        worker.last_prompt = prompt
        worker.cancel = threading.Event()
        worker.transition("prompt_running", "prompt dispatched")
        self._start(worker, prompt)
        return worker

    def _start(self, worker: Worker, prompt: str) -> None:
        worker.attempts += 1

        def run() -> None:
            try:
                finish_reason, tokens, output = self.runner(
                    worker, prompt, worker.cancel
                )
            except Exception as exc:  # noqa: BLE001 - runner failures are worker state
                worker.last_error = str(exc)
                worker.transition("failed", "runner error")
                self._recover(worker, "provider_failure")
                return
            worker.finish_reason = finish_reason
            worker.tokens_output = tokens
            worker.last_output = output
            if worker.cancel.is_set():
                worker.transition("terminated", "cancelled")
            else:
                worker.transition("completed", finish_reason)

        worker.thread = threading.Thread(target=run, daemon=True)
        worker.thread.start()

    def _recover(self, worker: Worker, scenario: str) -> None:
        recipe = recipe_for(scenario)
        if not worker.auto_recover or not recipe.get("automatic"):
            return
        if worker.attempts >= 2:
            worker.events.append(
                {"state": "recovery_exhausted", "detail": scenario, "at": time.time()}
            )
            return
        worker.events.append(
            {"state": "recovery", "detail": recipe["action"], "at": time.time()}
        )
        if recipe["action"] in ("retry_prompt", "resend_prompt") and worker.last_prompt:
            worker.transition("ready", "recovering")
            worker.cancel = threading.Event()
            worker.transition("prompt_running", "recovery retry")
            self._start(worker, worker.last_prompt)
        elif recipe["action"] == "restart_worker":
            self.restart(worker.id)

    def restart(self, worker_id: str) -> Worker:
        worker = self._require(worker_id)
        worker.cancel.set()
        worker.cancel = threading.Event()
        worker.last_error = ""
        worker.finish_reason = ""
        worker.attempts = 0
        worker.transition("ready", "restarted")
        return worker

    def terminate(self, worker_id: str) -> Worker:
        worker = self._require(worker_id)
        worker.cancel.set()
        worker.transition("terminated", "terminated by user")
        return worker

    def observe_completion(
        self, worker_id: str, finish_reason: str, tokens_output: int
    ) -> Worker:
        worker = self._require(worker_id)
        worker.finish_reason = finish_reason
        worker.tokens_output = tokens_output
        worker.transition("completed", finish_reason)
        return worker

    def stop_all(self) -> None:
        for worker in self.list():
            if worker.state == "prompt_running":
                worker.cancel.set()

    def _require(self, worker_id: str) -> Worker:
        worker = self.get(worker_id)
        if worker is None:
            raise ValueError(f"worker 不存在：{worker_id}")
        return worker


@dataclass
class Team:
    id: str
    name: str
    task_ids: list[str]
    created_at: float = field(default_factory=time.time)
    status: str = "active"

    def snapshot(self) -> dict[str, Any]:
        return {
            "team_id": self.id,
            "name": self.name,
            "task_ids": self.task_ids,
            "task_count": len(self.task_ids),
            "status": self.status,
            "created_at": self.created_at,
        }


class TeamRegistry:
    def __init__(self) -> None:
        self._teams: dict[str, Team] = {}
        self._lock = threading.Lock()

    def create(self, name: str, task_ids: list[str]) -> Team:
        team = Team(id=uuid.uuid4().hex[:8], name=name, task_ids=task_ids)
        with self._lock:
            self._teams[team.id] = team
        return team

    def get(self, team_id: str) -> Team | None:
        return self._teams.get(team_id)

    def delete(self, team_id: str) -> Team | None:
        with self._lock:
            team = self._teams.pop(team_id, None)
        if team is not None:
            team.status = "deleted"
        return team

    def list(self) -> list[Team]:
        with self._lock:
            return sorted(self._teams.values(), key=lambda team: team.created_at)
