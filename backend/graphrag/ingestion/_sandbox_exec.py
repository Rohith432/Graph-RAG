"""Run as `python -I _sandbox_exec.py MODE WORKDIR MEMORY_MB CPU_S [READABLE...] -- ARGV...`: set resource limits, mount a
private /tmp, confine the filesystem with Landlock, exec. MODE "confine" needs its own user and mount namespace (see
sandbox.py); MODE "limits" sets only the resource limits.

Stdlib only, because it runs as a standalone script. Exits 97 without running ARGV if confinement cannot be applied.
"""

import ctypes
import os
import resource
import struct
import sys

CREATE_RULESET, ADD_RULE, RESTRICT_SELF = 444, 445, 446  # same numbers on x86_64 and arm64
EXECUTE, WRITE_FILE, READ_FILE, READ_DIR, TRUNCATE, IOCTL_DEV = 1, 2, 4, 8, 1 << 14, 1 << 15
READ_ONLY = ("/usr", "/bin", "/sbin", "/lib", "/lib64", "/opt", "/etc", "/proc", "/dev", "/sys/devices/system/cpu",
             "/var/cache/fontconfig", "/var/lib/libreoffice",
             "/var/spool/libreoffice")  # fmt: skip


def private_tmp(libc: ctypes.CDLL, workdir: str, extra: list[str]) -> None:
    """Give the child its own empty /tmp (LibreOffice insists on creating sockets there), keeping only the work directory.
    Places that hold Unix sockets of other programs are emptied too: Landlock does not stop a connect() to one."""
    hidden = ("/run", "/var/tmp", "/home", "/root", "/tmp")  # noqa: S108
    fd = os.open(workdir, os.O_PATH)
    # readable directories below a hidden one are bound back in, alone
    kept = [(p, os.open(p, os.O_PATH)) for p in extra if p.startswith(tuple(h + "/" for h in hidden))]
    for path in hidden[:-1]:
        if os.path.isdir(path) and libc.mount(b"tmpfs", path.encode(), b"tmpfs", 6, b"size=1m"):
            raise OSError(ctypes.get_errno(), "mount")
    if libc.mount(b"tmpfs", b"/tmp", b"tmpfs", 6, b"size=256m,mode=1777"):  # nosuid, nodev
        raise OSError(ctypes.get_errno(), "mount")
    for path, source in [*kept, (workdir, fd)]:
        os.makedirs(path, exist_ok=True)
        if libc.mount(f"/proc/self/fd/{source}".encode(), os.fsencode(path), None, 4096, None):  # MS_BIND
            raise OSError(ctypes.get_errno(), "mount")
        os.close(source)
    os.chdir(workdir)


def confine(workdir: str, extra: list[str]) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    private_tmp(libc, workdir, extra)
    libc.syscall.restype = ctypes.c_long

    def check(result: int) -> int:
        if result < 0:
            raise OSError(ctypes.get_errno(), "landlock")
        return result

    abi = check(libc.syscall(CREATE_RULESET, None, ctypes.c_size_t(0), 1))
    handled = (1 << 13) - 1
    if abi >= 2:
        handled |= 1 << 13
    if abi >= 3:
        handled |= TRUNCATE
    if abi >= 5:
        handled |= IOCTL_DEV
    attr = struct.pack("Q", handled)
    ruleset = check(libc.syscall(CREATE_RULESET, attr, ctypes.c_size_t(len(attr)), 0))
    rules = [(p, EXECUTE | READ_FILE | READ_DIR) for p in (*READ_ONLY, *extra)]
    rules += [("/dev/null", READ_FILE | WRITE_FILE | (TRUNCATE & handled)), ("/tmp", handled), (workdir, handled)]  # noqa: S108 - the private one
    for path, access in rules:
        try:
            fd = os.open(path, os.O_PATH)
        except FileNotFoundError:
            continue
        if not os.path.isdir(path):
            access &= EXECUTE | WRITE_FILE | READ_FILE | TRUNCATE | IOCTL_DEV
        check(libc.syscall(ADD_RULE, ruleset, 1, struct.pack("=Qi", access, fd), 0))
        os.close(fd)
    if libc.prctl(38, 1, 0, 0, 0):  # PR_SET_NO_NEW_PRIVS
        raise OSError(ctypes.get_errno(), "prctl")
    check(libc.syscall(RESTRICT_SELF, ruleset, 0))


def main() -> None:
    split = sys.argv.index("--")
    mode, workdir, memory_mb, cpu_s, *extra = sys.argv[1:split]
    argv = sys.argv[split + 1 :]
    for limit, value in ((resource.RLIMIT_CPU, int(cpu_s)), (resource.RLIMIT_FSIZE, 200 << 20),
                         (resource.RLIMIT_AS, int(memory_mb) << 20), (resource.RLIMIT_CORE, 0)):  # fmt: skip
        _, hard = resource.getrlimit(limit)
        value = value if hard == resource.RLIM_INFINITY else min(value, hard)
        resource.setrlimit(limit, (value, value))
    if mode == "confine":
        extra += [p for p in [os.environ.get("TESSDATA_PREFIX")] if p]
        try:
            confine(workdir, sorted({os.path.realpath(p) for p in extra if os.path.isdir(p)}))
        except OSError:
            sys.exit(97)
    os.execvp(argv[0], argv)  # noqa: S606 - deliberately no shell


if __name__ == "__main__":
    main()
