"""Opt-in telemetry: append-only JSONL, credentials redacted."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from codingagent.app.paths import telemetry_path
from codingagent.security.redact import redact

TELEMETRY_PATH = telemetry_path()


class Telemetry:
    def __init__(self, enabled: bool = False, path: Path | None = None):
        self.enabled = enabled
        self.path = path or TELEMETRY_PATH
        self._lock = threading.Lock()

    def record(self, event: str, **fields: Any) -> None:
        if not self.enabled:
            return
        payload = {
            "ts": round(time.time(), 3),
            "event": event,
            **fields,
        }
        line = redact(json.dumps(payload, ensure_ascii=False))
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock, self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            # Telemetry must never break a turn.
            self.enabled = False
