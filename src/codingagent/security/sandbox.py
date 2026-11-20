"""Optional macOS sandbox for Bash.

Uses ``sandbox-exec`` to deny file writes outside the workspace while leaving
everything else (network, reads) as-is. This is a real OS-level write barrier,
not a complete sandbox.

shortcut: macOS only and sandbox-exec is deprecated; replace with a container
once cross-platform isolation is required.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


class SandboxUnavailable(RuntimeError):
    pass


def available() -> bool:
    return sys.platform == "darwin" and shutil.which("sandbox-exec") is not None


def prepare(command: str, workspace: Path, sandbox: bool) -> tuple[str | list[str], bool]:
    """Return (argv, use_shell). Raises when sandboxing was requested but unsupported."""
    if not sandbox:
        return command, True
    wrapped = wrap(command, workspace)
    if wrapped is None:
        raise SandboxUnavailable("沙箱已开启，但当前平台不支持（仅 macOS sandbox-exec）")
    return wrapped, False


def run_shell(
    command: str,
    cwd: Path,
    timeout: int,
    *,
    sandbox: bool = False,
    input_text: str | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    argv, use_shell = prepare(command, cwd, sandbox)
    return subprocess.run(
        argv,
        shell=use_shell,
        cwd=cwd,
        input=input_text,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )


def wrap(command: str, workspace: Path) -> list[str] | None:
    if not available():
        return None
    root = str(workspace.resolve()).replace("\\", "\\\\").replace('"', '\\"')
    profile = (
        "(version 1)(allow default)"
        "(deny file-write*)"
        f'(allow file-write* (subpath "{root}"))'
        '(allow file-write* (literal "/dev/null"))'
        '(allow file-write* (literal "/dev/stdout"))'
        '(allow file-write* (literal "/dev/stderr"))'
    )
    return ["sandbox-exec", "-p", profile, "/bin/sh", "-c", command]
