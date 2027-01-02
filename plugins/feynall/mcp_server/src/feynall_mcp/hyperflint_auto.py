"""One background check per plugin/engine revision. Never run from a tool or on import."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from feynall_mcp import __version__

PLUGIN = Path(__file__).resolve().parents[3]
SCRIPT = PLUGIN / "scripts/repair_hyperflint.py"
MANIFEST = PLUGIN / "engines/subtropica/PATCH_VERSION.json"
STATE = ".feynall-hyperflint.json"
RETRY_SECONDS = 3600
LOG = logging.getLogger("feynall_mcp")


def enabled() -> bool:
    return sys.platform in ("linux", "darwin") and os.environ.get(
        "FEYNALL_AUTO_HYPERFLINT", "1"
    ).strip().lower() in {"1", "true", "on", "yes"}


def managed_dir(checkout: Path) -> bool:
    """Don't run code from linked worktrees, foreign or shared writable trees."""
    if checkout.parts[-2:] != ("subtropica", "feynall-fast") or not checkout.is_absolute():
        return False
    project = os.environ.get("FEYNALL_PROJECT_DIR", "")
    if (project and Path(project).is_absolute() and Path(project).resolve() != Path.home()
            and checkout.is_relative_to(Path(project).resolve())):
        return False
    for path in (checkout.parent.parent, checkout.parent, checkout):
        if path.is_symlink() or not path.is_dir():
            return False
        info = path.stat()
        if info.st_uid != os.geteuid() or info.st_mode & 0o022:
            return False
    git = checkout / ".git"
    return not (git.is_symlink() or git.is_file()) and (checkout / "SubTropica.wl").is_file()


@contextmanager
def exclusive(parent: Path, fd: int | None = None):
    """Use the shared installation directory itself, not a host-specific lockfile."""
    import fcntl

    if fd is None:
        fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if not os.path.samestat(os.fstat(fd), parent.stat()):
            raise RuntimeError("The engine directory changed during startup")
        os.set_inheritable(fd, False)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield fd
    finally:
        os.close(fd)


def fingerprint(checkout: Path) -> str:
    """Metadata only. Hashing the actual WL sources is the worker's job."""
    ext = "dylib" if sys.platform == "darwin" else "so"
    lib = "libhyperflint_librarylink." + ext
    hf = checkout / "HyperFLINT"
    arch = {"aarch64": "arm64", "amd64": "x86_64"}.get(os.uname().machine, os.uname().machine)
    dist = hf / "dist" / (("macos-" if sys.platform == "darwin" else "linux-") + arch)
    signature = [__version__, os.uname().release, arch, checkout.stat().st_ino,
                 json.loads(MANIFEST.read_text(encoding="utf-8"))["fork_commit"]]
    for path in (checkout / "SubTropica.wl", checkout / "Kernel/init.m",
                 checkout / "HyperIntica.wl", checkout / "mzv.wl", checkout / "PolynomialQuotientFF.wl",
                 hf / "build-release" / lib, hf / "bin" / lib, hf / "bin/hyperflint",
                 hf / "build-release/hyperflint", dist / lib, dist / "hyperflint",
                 hf / "data/mzv_reductions.json", checkout / "SPQR/Kernel/init.m",
                 checkout / "FiniteFlow/dep" / ("fflowmlink." + ext)):
        try:
            st = path.stat()
            signature.append((st.st_ino, st.st_size, st.st_mtime_ns, st.st_mode))
        except FileNotFoundError:
            signature.append(None)
    return hashlib.sha256(repr(signature).encode()).hexdigest()


def read_state(checkout: Path) -> dict:
    if sys.platform not in ("linux", "darwin"):
        return {}
    path = checkout.parent / STATE
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 8192:
            return {}
        state = json.loads(path.read_text(encoding="utf-8"))
        if (isinstance(state, dict) and state.get("status") in
                ("checking", "repairing", "verified", "repaired", "unmanaged", "failed")
                and state.get("fingerprint") == fingerprint(checkout)):
            return state
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    return {}


def record(checkout: Path, status: str, **details) -> None:
    data = {"fingerprint": fingerprint(checkout), "plugin_version": __version__,
            "status": status, "time": int(time.time()), **details}
    out = tempfile.NamedTemporaryFile("w", dir=checkout.parent, delete=False, encoding="utf-8")
    try:
        with out:
            json.dump(data, out, ensure_ascii=False)
        os.replace(out.name, checkout.parent / STATE)
    finally:
        Path(out.name).unlink(missing_ok=True)


def due(checkout: Path) -> bool:
    state = read_state(checkout)
    if state.get("status") in {"verified", "repaired", "unmanaged"}:
        return False
    when = state.get("time")
    return not (state.get("status") == "failed" and isinstance(when, (float, int))
                and 0 <= time.time() - when < RETRY_SECONDS)


def schedule() -> None:
    """Only the stdio entry point calls this. Never wait on Git, the kernel or a build."""
    if not enabled():
        return
    try:
        from feynall_mcp.accel.upstream_forks import managed_fast_checkout
        checkout = managed_fast_checkout()
        if not checkout or not managed_dir(checkout) or not SCRIPT.is_file() or not due(checkout):
            return
        from feynall_mcp.procs import filter_safe_path_env

        # Isolated interpreter, trusted package location, no project cwd or MCP streams.
        # Don't inherit repository overrides, askpass programs or a relative PATH.
        clean = filter_safe_path_env(workspace_dir=os.environ.get("FEYNALL_PROJECT_DIR"))
        env = {key: value for key, value in clean.items() if not key.startswith("GIT_")}
        paths = [p for p in os.get_exec_path(env) if os.path.isabs(p)]
        env.update(FEYNALL_ENGINES_DIR=str(checkout.parent.parent), GIT_TERMINAL_PROMPT="0",
                   GIT_ALLOW_PROTOCOL="https", HOMEBREW_NO_AUTO_UPDATE="1",
                   PATH=os.pathsep.join(dict.fromkeys(paths + ["/opt/homebrew/bin", "/usr/local/bin",
                                                             "/usr/bin", "/bin"])))
        for key in ("BASH_ENV", "ENV", "PYTHONPATH", "PYTHONHOME"):
            env.pop(key, None)
        with exclusive(checkout.parent) as fd:
            # Pass the locked descriptor across exec to close the simultaneous
            # launch race between different hosts, without waiting on the child.
            proc = subprocess.Popen(
                [sys.executable, "-I", str(SCRIPT), "--auto", "--lock-fd", str(fd)],
                cwd=SCRIPT.parent, env=env, pass_fds=(fd,),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True, close_fds=True,
            )
        # Reap on long-lived hosts, allow short-lived MCP sessions to exit immediately.
        from threading import Thread
        Thread(target=proc.wait, daemon=True, name="hyperflint-reaper").start()
    except BlockingIOError:
        pass  # Another plugin host or the manual repair is already running.
    except Exception as exc:
        LOG.warning("Could not schedule HyperFLINT maintenance: %s", exc)
