"""Cross-OS process tree inspection, memory/disk guards, license detection, and safe child PATH filtering."""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping

# Case-insensitive substrings indicating Wolfram license-seat exhaustion or activation failure.
LICENSE_EXHAUSTION_MARKERS: tuple[str, ...] = (
    "license error",
    "license-related problem",
    "is not activated",
    "no valid password",
    "exceeded the number of",
    "could not be started",
)

_RUSAGE_INFO_V0 = 0
_DARWIN_LIBPROC: ctypes.CDLL | None = None
_DARWIN_LIBPROC_LOADED = False


@dataclass(frozen=True)
class ProcEntry:
    """Single row parsed from POSIX `ps -e -o pid=,ppid=,pgid=,rss=,lstart=,comm=`."""

    pid: int
    ppid: int
    pgid: int
    rss_kb: int
    lstart: str
    comm: str


class _RUsageInfoV0(ctypes.Structure):
    """macOS `struct rusage_info_v0` (96 bytes) for `proc_pid_rusage`."""

    _fields_ = [
        ("ri_uuid", ctypes.c_uint8 * 16),
        ("ri_user_time", ctypes.c_uint64),
        ("ri_system_time", ctypes.c_uint64),
        ("ri_pkg_idle_wkups", ctypes.c_uint64),
        ("ri_interrupt_wkups", ctypes.c_uint64),
        ("ri_pageins", ctypes.c_uint64),
        ("ri_wired_size", ctypes.c_uint64),
        ("ri_resident_size", ctypes.c_uint64),
        ("ri_phys_footprint", ctypes.c_uint64),
        ("ri_proc_start_abstime", ctypes.c_uint64),
        ("ri_proc_exit_abstime", ctypes.c_uint64),
    ]


def _load_darwin_libproc() -> ctypes.CDLL | None:
    global _DARWIN_LIBPROC, _DARWIN_LIBPROC_LOADED
    if _DARWIN_LIBPROC_LOADED:
        return _DARWIN_LIBPROC
    _DARWIN_LIBPROC_LOADED = True
    try:
        lib = ctypes.CDLL("/usr/lib/libproc.dylib")
        lib.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        lib.proc_pid_rusage.restype = ctypes.c_int
        _DARWIN_LIBPROC = lib
    except OSError:
        _DARWIN_LIBPROC = None
    return _DARWIN_LIBPROC


def snapshot_process_table() -> dict[int, ProcEntry]:
    """Snapshot the active POSIX process table using `LC_ALL=C ps`."""
    if platform.system().lower() == "windows":
        return {}
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    try:
        proc = subprocess.run(
            ["ps", "-e", "-o", "pid=,ppid=,pgid=,rss=,lstart=,comm="],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if proc.returncode != 0:
        return {}

    table: dict[int, ProcEntry] = {}
    for raw_line in proc.stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(None, 9)
        if len(parts) < 9:
            continue
        try:
            pid = int(parts[0])
            ppid = int(parts[1])
            pgid = int(parts[2])
            rss_kb = max(0, int(parts[3]))
        except ValueError:
            continue
        lstart = " ".join(parts[4:9])
        comm = parts[9] if len(parts) >= 10 else ""
        table[pid] = ProcEntry(pid=pid, ppid=ppid, pgid=pgid, rss_kb=rss_kb, lstart=lstart, comm=comm)
    return table


def _default_excluded_pgids(exclude_pgids: Iterable[int] | None) -> set[int]:
    excluded = {0, 1}
    if exclude_pgids is not None:
        for g in exclude_pgids:
            if isinstance(g, int) and g >= 0:
                excluded.add(g)
        return excluded
    if platform.system().lower() != "windows":
        try:
            own_pgid = os.getpgrp()
            if own_pgid > 0:
                excluded.add(own_pgid)
        except OSError:
            pass
    return excluded


def collect_descendants(
    table: Mapping[int, ProcEntry],
    roots: Iterable[int],
    *,
    exclude_pgids: Iterable[int] | None = None,
) -> set[int]:
    """Collect the full `ppid` descendant tree plus all descendant `pgid` process groups.

    Always excludes PIDs/PGIDs 0 and 1, and excludes the caller's own process group
    by default (unless `exclude_pgids` is explicitly supplied, in which case those
    PGIDs are excluded in addition to 0 and 1).
    """
    excluded = _default_excluded_pgids(exclude_pgids)

    children_by_ppid: dict[int, list[int]] = {}
    members_by_pgid: dict[int, list[int]] = {}
    for pid, entry in table.items():
        if pid <= 1:
            continue
        children_by_ppid.setdefault(entry.ppid, []).append(pid)
        if entry.pgid > 1 and entry.pgid not in excluded:
            members_by_pgid.setdefault(entry.pgid, []).append(pid)

    queue: deque[int] = deque()
    queued: set[int] = set()
    result: set[int] = set()
    expanded_pgids: set[int] = set()

    for root in roots:
        if not isinstance(root, int) or root <= 1 or root in queued:
            continue
        queued.add(root)
        queue.append(root)

    while queue:
        pid = queue.popleft()
        entry = table.get(pid)
        if entry is not None and entry.pgid not in excluded:
            result.add(pid)
            if entry.pgid > 1 and entry.pgid not in expanded_pgids:
                expanded_pgids.add(entry.pgid)
                for member_pid in members_by_pgid.get(entry.pgid, ()):
                    if member_pid > 1 and member_pid not in queued:
                        queued.add(member_pid)
                        queue.append(member_pid)
        for child_pid in children_by_ppid.get(pid, ()):
            if child_pid > 1 and child_pid not in queued:
                queued.add(child_pid)
                queue.append(child_pid)

    return result


def process_footprint_kb(pid: int, *, fallback_rss_kb: int = 0) -> int:
    """Return physical memory footprint in KiB for `pid` (VmRSS+VmSwap on Linux, ri_phys_footprint on macOS)."""
    safe_fallback = max(0, int(fallback_rss_kb))
    if not isinstance(pid, int) or pid <= 0:
        return safe_fallback

    sys_name = platform.system().lower()
    if sys_name == "linux":
        status_path = Path(f"/proc/{pid}/status")
        try:
            text = status_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return safe_fallback
        vm_rss = 0
        vm_swap = 0
        saw_rss = False
        for line in text.splitlines():
            if line.startswith("VmRSS:"):
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        vm_rss = max(0, int(parts[1]))
                        saw_rss = True
                    except ValueError:
                        pass
            elif line.startswith("VmSwap:"):
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        vm_swap = max(0, int(parts[1]))
                    except ValueError:
                        pass
        if saw_rss:
            return vm_rss + vm_swap
        return safe_fallback

    if sys_name == "darwin":
        lib = _load_darwin_libproc()
        if lib is not None:
            info = _RUsageInfoV0()
            try:
                ret = lib.proc_pid_rusage(ctypes.c_int(pid), _RUSAGE_INFO_V0, ctypes.byref(info))
                if ret == 0 and info.ri_phys_footprint > 0:
                    return int(info.ri_phys_footprint // 1024)
            except (OSError, TypeError, ValueError):
                pass
        return safe_fallback

    return safe_fallback


def tree_memory_kb(
    table: Mapping[int, ProcEntry],
    roots: Iterable[int],
    *,
    exclude_pgids: Iterable[int] | None = None,
) -> int:
    """Sum physical memory footprint (KiB) across `roots` and all descendant PIDs/PGIDs."""
    pids = collect_descendants(table, roots, exclude_pgids=exclude_pgids)
    total = 0
    for pid in pids:
        entry = table.get(pid)
        fallback = entry.rss_kb if entry is not None else 0
        total += process_footprint_kb(pid, fallback_rss_kb=fallback)
    return total


def free_disk_gb(path: str | Path) -> float:
    """Return free disk space in GiB for the filesystem containing `path` (walking up if missing)."""
    target = Path(path).expanduser()
    while not target.exists():
        parent = target.parent
        if parent == target:
            break
        target = parent
    usage = shutil.disk_usage(target)
    return float(usage.free) / (1024.0 ** 3)


def detect_license_exhaustion(log_text: str) -> bool:
    """Return True if `log_text` contains any Wolfram license-seat exhaustion marker."""
    if not log_text:
        return False
    low = log_text.lower()
    return any(marker in low for marker in LICENSE_EXHAUSTION_MARKERS)


def _norm_candidates(raw_path: str | Path) -> list[Path]:
    """Return absolute and resolved Path variants for safe prefix comparison across symlinks."""
    out: list[Path] = []
    text = str(raw_path).strip()
    if not text:
        return out
    try:
        expanded = Path(text).expanduser()
    except RuntimeError:
        return out
    for cand in (Path(os.path.abspath(str(expanded))),):
        out.append(cand)
        try:
            resolved = cand.resolve()
            if resolved not in out:
                out.append(resolved)
        except OSError:
            pass
    return out


def _is_under_any(entry: str, blocked_roots: list[Path]) -> bool:
    entry_variants = _norm_candidates(entry)
    if not entry_variants:
        return True
    for ev in entry_variants:
        for root in blocked_roots:
            try:
                ev.relative_to(root)
                return True
            except ValueError:
                continue
    return False


def filter_safe_path_env(
    env: Mapping[str, str] | None = None,
    workspace_dir: str | Path | None = None,
    allow_unsafe: bool = False,
) -> dict[str, str]:
    """Return a copy of `env` with workspace, active virtualenv bin, temp, and relative dirs removed from PATH.

    Set `allow_unsafe=True` or `FEYNALL_ALLOW_UNSAFE_LOCATIONS=1` to bypass filtering.
    """
    out = dict(os.environ if env is None else env)
    if (
        allow_unsafe
        or out.get("FEYNALL_ALLOW_UNSAFE_LOCATIONS", "").strip() == "1"
        or os.environ.get("FEYNALL_ALLOW_UNSAFE_LOCATIONS", "").strip() == "1"
    ):
        return out

    # Locate PATH key case-insensitively (e.g. "Path" on Windows, "PATH" on POSIX).
    path_key = next((k for k in out if k.upper() == "PATH"), "PATH")
    raw_path = out.get(path_key, "")
    if not raw_path:
        return out

    blocked_roots: list[Path] = []
    if workspace_dir is not None and str(workspace_dir).strip():
        blocked_roots.extend(_norm_candidates(workspace_dir))

    # Active virtualenv bin/Scripts directories.
    venv_roots: list[str] = []
    for key in ("VIRTUAL_ENV",):
        for source in (out, os.environ):
            val = source.get(key, "").strip()
            if val and val not in venv_roots:
                venv_roots.append(val)
    if sys.prefix != sys.base_prefix and sys.prefix not in venv_roots:
        venv_roots.append(sys.prefix)
    for vr in venv_roots:
        for sub in ("bin", "Scripts"):
            blocked_roots.extend(_norm_candidates(Path(vr) / sub))

    # Temp directories (including macOS /private/tmp symlink aliases).
    temp_roots: list[str] = [tempfile.gettempdir()]
    for key in ("TMPDIR", "TEMP", "TMP"):
        for source in (out, os.environ):
            val = source.get(key, "").strip()
            if val and val not in temp_roots:
                temp_roots.append(val)
    if platform.system().lower() != "windows":
        for sys_tmp in ("/tmp", "/var/tmp", "/private/tmp", "/private/var/tmp"):
            if sys_tmp not in temp_roots:
                temp_roots.append(sys_tmp)
    for tr in temp_roots:
        blocked_roots.extend(_norm_candidates(tr))

    kept: list[str] = []
    for part in raw_path.split(os.pathsep):
        cleaned = part.strip()
        if not cleaned:
            continue
        # Block relative PATH entries (e.g. ".", "./bin") which enable CWD hijacking.
        if not os.path.isabs(cleaned):
            continue
        if _is_under_any(cleaned, blocked_roots):
            continue
        kept.append(cleaned)

    out[path_key] = os.pathsep.join(kept)
    return out
