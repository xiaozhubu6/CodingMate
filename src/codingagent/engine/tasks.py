"""Background shell tasks.

Each task owns a subprocess and a reader thread; output is capped so a noisy
command cannot grow memory without bound.
"""

from __future__ import annotations

import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from codingagent.security.sandbox import prepare

MAX_OUTPUT = 200_000


@dataclass
class TaskNote:
    at: float
    text: str
    status: str = ""


@dataclass
class Task:
    id: str
    command: str
    status: str = "running"  # running | completed | failed | stopped
    output: str = ""
    exit_code: int | None = None
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None
    team_id: str = ""
    notes: list[TaskNote] = field(default_factory=list)
    process: subprocess.Popen | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)

    def append(self, chunk: str) -> None:
        with self.lock:
            self.output += chunk
            if len(self.output) > MAX_OUTPUT:
                self.output = self.output[-MAX_OUTPUT:]

    def snapshot(self, max_chars: int = 8000) -> str:
        with self.lock:
            text = self.output
        return text[-max_chars:] if len(text) > max_chars else text

    def summary(self) -> dict:
        return {
            "id": self.id,
            "command": self.command,
            "status": self.status,
            "exit_code": self.exit_code,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "team_id": self.team_id,
            "notes": [
                {"at": note.at, "status": note.status, "text": note.text}
                for note in self.notes
            ],
        }


class TaskRegistry:
    def __init__(self) -> None:
        self._tasks: dict[str, Task] = {}
        self._lock = threading.Lock()

    def start(
        self, command: str, cwd: Path, timeout: int | None = None, *, sandbox: bool = False
    ) -> Task:
        argv, use_shell = prepare(command, cwd, sandbox)
        process = subprocess.Popen(
            argv,
            shell=use_shell,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        task = Task(id=uuid.uuid4().hex[:8], command=command, process=process)
        with self._lock:
            self._tasks[task.id] = task
        threading.Thread(target=self._watch, args=(task,), daemon=True).start()
        if timeout:
            threading.Thread(
                target=self._watchdog, args=(task, timeout), daemon=True
            ).start()
        return task

    def _watch(self, task: Task) -> None:
        assert task.process is not None and task.process.stdout is not None
        for line in task.process.stdout:
            task.append(line)
        code = task.process.wait()
        with task.lock:
            task.exit_code = code
            task.ended_at = time.time()
            if task.status != "stopped":
                task.status = "completed" if code == 0 else "failed"

    def _watchdog(self, task: Task, timeout: int) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with task.lock:
                if task.status != "running":
                    return
            time.sleep(0.2)
        self.stop(task.id, reason="timeout")

    def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def update(self, task_id: str, note: str, status: str = "") -> Task | None:
        """Attach a progress note; optionally override the lifecycle status."""
        task = self._tasks.get(task_id)
        if task is None:
            return None
        with task.lock:
            task.notes.append(
                TaskNote(at=time.time(), text=note, status=status or task.status)
            )
            if status:
                task.status = status
        return task

    def list(self) -> list[Task]:
        with self._lock:
            return sorted(self._tasks.values(), key=lambda t: t.started_at)

    def stop(self, task_id: str, reason: str = "") -> bool:
        task = self._tasks.get(task_id)
        if task is None or task.process is None:
            return False
        if task.status != "running":
            return False
        task.append(f"\n[stopped{': ' + reason if reason else ''}]\n")
        with task.lock:
            task.status = "stopped"
            task.ended_at = time.time()
        try:
            task.process.terminate()
            task.process.wait(timeout=0.3)
        except (OSError, subprocess.TimeoutExpired):
            try:
                task.process.kill()
                task.process.wait(timeout=0.3)
            except (OSError, subprocess.TimeoutExpired):
                pass
        return True

    def stop_all(self) -> None:
        running = [task.id for task in self.list() if task.status == "running"]
        workers = [
            threading.Thread(
                target=self.stop, args=(task_id,), kwargs={"reason": "shutdown"}, daemon=True
            )
            for task_id in running
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=1.0)
