"""Scheduled prompts while the app is running."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

MIN_INTERVAL = 10.0


@dataclass
class CronJob:
    id: str
    name: str
    prompt: str
    interval: float
    next_run: float = 0.0
    last_run: float | None = None
    last_status: str = ""
    running: bool = False


class CronRegistry:
    """A ticker thread that hands due jobs to a runner callback."""

    def __init__(
        self,
        runner: Callable[[CronJob], str],
        min_interval: float = MIN_INTERVAL,
        tick: float = 1.0,
    ):
        self.runner = runner
        self.min_interval = min_interval
        self.tick = tick
        self._jobs: dict[str, CronJob] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.wait(self.tick):
            now = time.time()
            with self._lock:
                due = [
                    job
                    for job in self._jobs.values()
                    if not job.running and job.next_run <= now
                ]
                for job in due:
                    job.running = True
                    job.next_run = now + job.interval
            for job in due:
                threading.Thread(target=self._run, args=(job,), daemon=True).start()

    def _run(self, job: CronJob) -> None:
        try:
            status = self.runner(job)
        except Exception as exc:  # noqa: BLE001 - a scheduled job must not kill the ticker
            status = f"失败：{exc}"
        with self._lock:
            job.running = False
            job.last_run = time.time()
            job.last_status = status[:200]

    def add(self, name: str, prompt: str, interval: float) -> CronJob:
        interval = max(float(interval), self.min_interval)
        job = CronJob(
            id=uuid.uuid4().hex[:8],
            name=name.strip() or prompt.strip()[:30] or "定时任务",
            prompt=prompt,
            interval=interval,
            next_run=time.time() + interval,
        )
        with self._lock:
            self._jobs[job.id] = job
        self.start()
        return job

    def list(self) -> list[CronJob]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda job: job.next_run)

    def delete(self, job_id: str) -> bool:
        with self._lock:
            return self._jobs.pop(job_id, None) is not None

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.4)
            self._thread = None
