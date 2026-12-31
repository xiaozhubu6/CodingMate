from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path


def test_shutdown_with_open_sse_finishes_quickly(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "project"
    home.mkdir()
    workspace.mkdir()
    script = textwrap.dedent(
        f"""
        import threading
        import time
        import httpx
        from codingagent.app.settings import Settings
        from codingagent.server.runner import start, _shutdown_runtime

        settings = Settings(
            workspace={str(workspace)!r},
            config_path={str(tmp_path / "config.json")!r},
            workspace_selected=True,
            api_key="k",
        )
        controller, bridge, server, base_url, token = start(settings)
        headers = {{"X-API-Token": token}}
        ready = threading.Event()

        def hold() -> None:
            with httpx.stream("GET", base_url + "/api/events", headers=headers, timeout=30) as resp:
                assert resp.status_code == 200
                for chunk in resp.iter_bytes():
                    if chunk:
                        ready.set()
                        break
                ready.wait(5)
                time.sleep(8)

        thread = threading.Thread(target=hold, daemon=True)
        thread.start()
        assert ready.wait(5)
        started = time.monotonic()
        _shutdown_runtime(controller, bridge, server)
        print(f"ELAPSED {{time.monotonic() - started:.3f}}", flush=True)
        """
    )
    env = os.environ.copy()
    env["CODINGAGENT_HOME"] = str(home)
    started = time.monotonic()
    result = subprocess.run(
        [sys.executable, "-c", script],
        check=False,
        capture_output=True,
        text=True,
        env=env,
        timeout=20,
    )
    wall = time.monotonic() - started
    assert result.returncode == 0, result.stderr or result.stdout
    line = next(item for item in result.stdout.splitlines() if item.startswith("ELAPSED "))
    elapsed = float(line.split()[1])
    assert elapsed < 2.5, result.stdout + result.stderr
    # 进程退出还要等 SSE 线程池；旧实现会在这里再卡最多 15 秒。
    assert wall < 6.0, f"process exit took {wall:.2f}s\n{result.stdout}\n{result.stderr}"
