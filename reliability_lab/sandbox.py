"""Runs one untrusted command in bubblewrap with a wall-clock limit.

The sandbox sees /usr read-only, small in-memory /tmp and home folders, and the paths passed in.
It does not see the real home folder, this project (so no hidden checks), or other drives.
There is no network, and no option to turn it on: bubblewrap cannot limit where a connection goes.
"""
import functools
import os
import resource
import shutil
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

MB = 1024 * 1024
HOME = "/home/bench"


class SandboxError(RuntimeError):
    """The sandbox itself could not start. Never the worker's fault."""


@dataclass
class Result:
    returncode: int | None
    stdout: bytes
    stderr: bytes
    elapsed: float
    timed_out: bool = False
    oversize: bool = False


def _tree_size(folder, limit):
    size = count = 0
    for base, dirs, names in os.walk(folder):
        for name in names + dirs:
            count += 1
            try:
                size += os.lstat(os.path.join(base, name)).st_size
            except OSError:
                pass
        if count > limit:
            break
    return size, count


@functools.cache
def _scopes_work():
    """Whether user systemd can really create a scope here. It often cannot in CI, cron or containers."""
    if not shutil.which("systemd-run"):
        return False
    try:
        return subprocess.run(["systemd-run", "--user", "--scope", "-q", "--collect", "--", "/bin/true"],
                              capture_output=True, stdin=subprocess.DEVNULL, timeout=15).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _scope(memory_mb):
    """A cgroup memory/process cap, when user systemd is available."""
    if _scopes_work():
        return ["systemd-run", "--user", "--scope", "-q", "--collect", "-p", f"MemoryMax={memory_mb}M",
                "-p", "MemorySwapMax=0", "-p", "TasksMax=256", "--"]
    return []


def run(argv, *, timeout, ro=(), rw=(), env=None, stdin=b"", cwd="/tmp",
        memory_mb=512, address_space=True, processes=64, file_mb=5, tmp_mb=16, watch=(), cgroup=False):
    """`ro`/`rw` are (host path, sandbox path) pairs; `rw` is applied last, so it can open single files. `watch` lists (host folder, max MB, max entries)."""
    if not shutil.which("bwrap"):
        raise SandboxError("bwrap is not installed; refusing to run without a sandbox")
    size = str(tmp_mb * MB)
    cmd = ["bwrap", "--die-with-parent", "--new-session", "--unshare-all", "--hostname", "bench",
           "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
           "--symlink", "usr/lib64", "/lib64", "--ro-bind-try", "/etc/ld.so.cache", "/etc/ld.so.cache",
           "--proc", "/proc", "--dev", "/dev", "--size", str(MB), "--tmpfs", "/dev/shm", "--remount-ro", "/dev",
           "--size", size, "--tmpfs", "/tmp", "--size", size, "--tmpfs", HOME]
    for host, inside in ro:
        cmd += ["--ro-bind", str(host), inside]
    for host, inside in rw:
        cmd += ["--bind", str(host), inside]

    # Secrets a provider needs go through the environment, never argv (argv is world-readable).
    child_env = {"PATH": "/usr/bin:/bin", "HOME": HOME, "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", **(env or {})}
    prefix = _scope(memory_mb) if cgroup else []
    if prefix:
        child_env.update({k: os.environ[k] for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS") if k in os.environ})
        cmd += ["--unsetenv", "XDG_RUNTIME_DIR", "--unsetenv", "DBUS_SESSION_BUS_ADDRESS"]
    cmd += ["--remount-ro", "/", "--chdir", cwd, "/usr/bin/prlimit", f"--nproc={processes}", "--", *argv]

    def limits():
        if address_space:
            resource.setrlimit(resource.RLIMIT_AS, (memory_mb * MB,) * 2)
        resource.setrlimit(resource.RLIMIT_FSIZE, (file_mb * MB,) * 2)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err, tempfile.TemporaryFile() as inp:
        inp.write(stdin)
        inp.seek(0)
        start = time.monotonic()
        proc = subprocess.Popen(prefix + cmd, stdin=inp, stdout=out, stderr=err, env=child_env,
                                preexec_fn=limits, start_new_session=True)
        timed_out = oversize = False
        try:
            while True:
                left = start + timeout - time.monotonic()
                try:
                    proc.wait(max(0.001, min(left, 0.2)))
                    break
                except subprocess.TimeoutExpired:
                    pass
                for folder, max_mb, max_entries in watch:
                    used, count = _tree_size(folder, max_entries)
                    oversize = oversize or used > max_mb * MB or count > max_entries
                timed_out = time.monotonic() - start >= timeout
                if timed_out or oversize:
                    break
        finally:
            elapsed = time.monotonic() - start
            if proc.poll() is None:  # killing bwrap takes the whole PID namespace with it
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
        out.seek(0)
        err.seek(0)
        result = Result(proc.returncode, out.read(4 * MB), err.read(64 * 1024), elapsed, timed_out, oversize)
    if result.returncode and not timed_out and result.stderr.startswith((b"bwrap:", b"Failed to connect to", b"Failed to start transient")):
        raise SandboxError(result.stderr.decode(errors="replace").strip()[:300])
    return result


def make_disposable(root):
    base = Path(root) / ".scratch"
    base.mkdir(mode=0o700, exist_ok=True)
    return tempfile.TemporaryDirectory(prefix="run-", dir=base, ignore_cleanup_errors=True)
