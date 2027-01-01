"""Subprocess runner for soffice and tesseract: argv only, minimal environment, no network, killed as a group."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
from functools import cache
from pathlib import Path

from ..interfaces import IngestError

_WRAPPER = str(Path(__file__).with_name("_sandbox_exec.py"))
# New user, network and PID namespaces; --kill-child takes every descendant down with unshare.
_UNSHARE = ["unshare", "-rnpf", "--kill-child"]
_CONFINED = [*_UNSHARE, "--mount", sys.executable, "-I", _WRAPPER]


def _env(workdir: str) -> dict[str, str]:
    """Built from scratch so that no API key or other secret reaches the child."""
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": workdir, "TMPDIR": workdir, "LANG": "C.UTF-8", "OMP_THREAD_LIMIT": "1"}
    if "TESSDATA_PREFIX" in os.environ:
        env["TESSDATA_PREFIX"] = os.environ["TESSDATA_PREFIX"]
    return env


def _spawn(argv: list[str], workdir: str, timeout: float) -> int:
    proc = subprocess.Popen(argv, cwd=workdir, env=_env(workdir), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)  # fmt: skip
    try:
        return proc.wait(timeout=timeout)
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


@cache
def _probe(kind: str) -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        argv = [*_UNSHARE, "true"]
        if kind == "full":
            argv = [*_CONFINED, tmp, "--", "true"]
        try:
            return _spawn(argv, tmp, 20) == 0
        except (OSError, subprocess.SubprocessError):
            return False


def available() -> bool:
    """True when the network namespace, private /tmp and Landlock filesystem confinement all work here."""
    return _probe("full")


def run(argv: list[str], workdir: str, timeout: float, *, require_sandbox: bool = False) -> None:
    if available():
        argv = [*_CONFINED, workdir, "--", *argv]
    elif require_sandbox:
        raise IngestError("This format needs a sandboxed converter, which is not available on this system.")
    elif _probe("net"):
        argv = [*_UNSHARE, *argv]
    try:
        code = _spawn(argv, workdir, timeout)
    except subprocess.TimeoutExpired:
        raise IngestError("Converting the file took too long.") from None
    except OSError:
        raise IngestError("A required converter is not installed.") from None
    if code != 0:
        raise IngestError("The file could not be converted; it may be corrupt or unsupported.")
