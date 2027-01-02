"""Subprocess runner for soffice, tesseract and the parsing child: argv only, minimal environment, no network, resource
limits, killed as a group."""

from __future__ import annotations

import os
import select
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
_LIMITED = [sys.executable, "-I", _WRAPPER]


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
        _sleep_until_exit(proc.pid, timeout)
        return proc.wait(timeout=0 if hasattr(os, "pidfd_open") else timeout)
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def _sleep_until_exit(pid: int, timeout: float) -> None:
    """Popen.wait with a timeout polls in steps of up to 50 ms, a fifth of the time a small file takes. Linux only."""
    if not hasattr(os, "pidfd_open"):
        return
    fd = os.pidfd_open(pid)
    try:
        poll = select.poll()
        poll.register(fd, select.POLLIN)
        poll.poll(timeout * 1000)
    finally:
        os.close(fd)


@cache
def _probe(kind: str) -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        argv = [*_UNSHARE, "true"]
        if kind == "full":
            argv = [*_UNSHARE, "--mount", *_LIMITED, "confine", tmp, "1024", "10", "--", "true"]
        try:
            return _spawn(argv, tmp, 20) == 0
        except (OSError, subprocess.SubprocessError):
            return False


def available() -> bool:
    """True when the network namespace, private /tmp and Landlock filesystem confinement all work here."""
    return _probe("full")


def run(
    argv: list[str], workdir: str, timeout: float, *, require_sandbox: bool = False, memory_mb: int = 4096, cpu_s: int = 120,
    readable: tuple[str, ...] = (), failure: str = "The file could not be converted; it may be corrupt or unsupported.",
) -> None:  # fmt: skip
    """`readable` lists directories the program needs besides the system ones. Resource limits apply even without a sandbox."""
    limits = [workdir, str(memory_mb), str(cpu_s)]
    if available():
        argv = [*_UNSHARE, "--mount", *_LIMITED, "confine", *limits, *readable, "--", *argv]
    elif require_sandbox:
        raise IngestError("This format needs a sandboxed converter, which is not available on this system.")
    else:
        argv = [*(_UNSHARE if _probe("net") else []), *_LIMITED, "limits", *limits, "--", *argv]
    try:
        code = _spawn(argv, workdir, timeout)
    except subprocess.TimeoutExpired:
        raise IngestError("Processing the file took too long.") from None
    except OSError:
        raise IngestError("A required converter is not installed.") from None
    if code != 0:
        raise IngestError(failure)
