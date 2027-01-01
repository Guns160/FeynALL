"""Local cross-OS execution runner with ASCII scratch staging and detached process-group lifecycle."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from typing import Any, Literal

from feynall_mcp.doctor import (
    _pgid_alive,
    augmented_search_path,
    discover_wolfram_candidates,
    resolve_direct_wolfram_kernel,
    wolfram_launcher_kind,
)
from feynall_mcp.encoding import (
    get_ascii_scratch_root,
    has_non_ascii,
    normalize_posix_path,
    sha256_dir_manifest,
    validate_identifier,
)
from feynall_mcp.procs import (
    collect_descendants,
    detect_license_exhaustion,
    filter_safe_path_env,
    free_disk_gb,
    snapshot_process_table,
)
from feynall_mcp.runners.base import (
    ExecutionRunner,
    FetchResult,
    JobStatusResult,
    JobSubmissionResult,
    LogChunkResult,
    parse_tool_progress,
)
from feynall_mcp.wl_guard import validate_trusted_executable_path


def standalone_amflow_inputs(
    entry: Path, stage_dir: Path, tools: dict[str, Any], *, local_workspace: Path | None = None,
) -> dict[Path, Path] | None:
    """Return only the self-contained driver and its explicitly named local tools.

    Ordinary scripts have no manifest and retain full-directory staging. In
    particular, never carry a previous job's outputs/ or logs into a new solve.
    """
    if entry.suffix != ".py":
        return None
    with entry.open("rb") as script:
        script.readline(256)
        marker = b"# FEYNALL_AMFLOW_CPP_TOOLS="
        line = script.readline(65536)
    if not line.startswith(marker):
        return None
    configured = json.loads(line[len(marker):])
    root = stage_dir.resolve()
    files = {Path(entry.name): entry}
    for key, variable in (
        ("amflow_cli", "FEYNALL_AMFLOW_CLI"), ("kira", "FEYNALL_KIRA_EXECUTABLE"),
        ("fermat", "FERMATPATH"), ("python", None),
    ):
        env = os.environ.get(variable) if variable and local_workspace is not None else None
        raw = str(tools.get(key) or env or configured.get(key) or "").strip()
        if not raw or raw.startswith("~") or Path(raw).is_absolute() or PureWindowsPath(raw).drive:
            continue  # resolved on the worker
        rel = Path(raw)
        if ".." in rel.parts:
            raise ValueError(f"Relative {key} must be inside the staged driver directory")
        source = (root / rel).resolve()
        if not source.is_relative_to(root):
            raise ValueError(f"Relative {key} resolves outside the staged driver directory")
        if not source.is_file():
            if "/" not in raw and "\\" not in raw:
                continue  # a bare executable name may be on the worker's PATH
            raise ValueError(f"Relative {key} not found next to the staged driver: {raw}")
        if not os.access(source, os.X_OK):
            raise ValueError(f"Relative {key} is not executable: {raw}")
        if local_workspace is not None and os.environ.get("FEYNALL_STRICT_TRUSTED_PATHS", "").strip() == "1":
            validate_trusted_executable_path(root / rel, workspace_dir=local_workspace)
        files[rel] = source
    return files


def auto_extras_env(
    tools: dict[str, Any], search_path: str, *, stage: str = "custom_wl",
) -> dict[str, str]:
    """Resolve local overrides once, using the launcher's PATH and the selected profile."""
    extra: dict[str, str] = {}
    helpers = stage in ("custom_wl", "feyncalc", "feyncalc_auto")
    for key, variable, binary, needed in (
        ("fermat", "FERMATPATH", "fer64", helpers or stage in ("ibp_kira", "ibp_fire", "amflow", "amflow_cpp")),
        ("looptools_mathlink", "FEYNALL_LOOPTOOLS_MLINK", "LoopTools", helpers),
    ):
        if tools.get(key):
            extra[variable] = str(tools[key])
        elif needed and not os.environ.get(variable):
            path = shutil.which(binary, path=search_path)
            if path:
                extra[variable] = path
    if stage == "amflow_cpp":
        if tools.get("amflow_cli"):
            extra["FEYNALL_AMFLOW_CLI"] = str(tools["amflow_cli"])
        if tools.get("kira"):
            extra["FEYNALL_KIRA_EXECUTABLE"] = str(tools["kira"])
    if tools.get("form"):
        extra["FEYNALL_FORM_PATH"] = str(tools["form"])
    return extra


# Self-contained stdlib-only supervisor script written inside staged_dir and launched with `python -I`.
_SUPERVISOR_PY = '''"""FeynALL detached local job supervisor (stdlib-only, isolated mode)."""
import ctypes, hashlib, hmac, json, os, platform, shutil, signal, subprocess, sys, time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

if len(sys.argv) < 3:
    sys.stderr.write("Usage: supervisor.py <config_json> <config_sha256>\\n")
    sys.exit(2)

cfg_path = Path(sys.argv[1])
expected_sha = sys.argv[2].strip().lower()
try:
    raw_cfg = cfg_path.read_bytes()
except OSError as exc:
    sys.stderr.write(f"Failed to read supervisor config: {exc}\\n")
    sys.exit(2)

actual_sha = hashlib.sha256(raw_cfg).hexdigest()
if not expected_sha or not hmac.compare_digest(actual_sha, expected_sha):
    sys.stderr.write("Refusing tampered supervisor config: SHA-256 mismatch\\n")
    sys.exit(2)

cfg = json.loads(raw_cfg.decode("utf-8"))
status_path = Path(cfg["status_file"])
stdout_path = Path(cfg["stdout_log"])
stderr_path = Path(cfg["stderr_log"])
stdout_path.parent.mkdir(parents=True, exist_ok=True)
sys_name = platform.system().lower()
is_windows = sys_name == "windows"
sup_pid = os.getpid()
sup_pgid = None if is_windows else os.getpgrp()
excluded_pgids = {0, 1} if sup_pgid is None else {0, 1, sup_pgid}

_LICENSE_MARKERS = (
    "license error",
    "license-related problem",
    "is not activated",
    "no valid password",
    "exceeded the number of",
    "could not be started",
)


class _RUsageInfoV0(ctypes.Structure):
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


_darwin_libproc = None
_darwin_libproc_loaded = False


def _get_darwin_libproc():
    global _darwin_libproc, _darwin_libproc_loaded
    if _darwin_libproc_loaded:
        return _darwin_libproc
    _darwin_libproc_loaded = True
    try:
        lib = ctypes.CDLL("/usr/lib/libproc.dylib")
        lib.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        lib.proc_pid_rusage.restype = ctypes.c_int
        _darwin_libproc = lib
    except OSError:
        _darwin_libproc = None
    return _darwin_libproc


active_proc = None
active_pgid = None
active_known_pids = set()
active_known_pgids = set()
overall_peak_kb = 0
cancelled = False


def write_status(
    state,
    exit_code=None,
    pid=None,
    pgid=None,
    failure_reason=None,
    memory_mb=None,
    error_summary=None,
    tag="",
    extra_fields=None,
):
    payload = {
        "job_id": cfg["job_id"],
        "state": state,
        "pid": pid or sup_pid,
        "pgid": pgid if pgid is not None else sup_pgid,
        "supervisor_pid": sup_pid,
        "supervisor_pgid": sup_pgid,
        "started_at": cfg["started_at"],
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "exit_code": exit_code,
        "failure_reason": failure_reason,
        "memory_mb": memory_mb,
    }
    if error_summary:
        payload["error_summary"] = error_summary
    if extra_fields:
        payload.update(extra_fields)
    tmp = status_path.with_name(f"{status_path.name}.{sup_pid}.{tag}tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(status_path)


def _pgid_alive(pgid):
    if is_windows or not pgid or pgid <= 1 or pgid in excluded_pgids:
        return False
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _pid_alive(pid):
    if not pid or pid <= 1:
        return False
    if not is_windows:
        stat_path = Path(f"/proc/{pid}/stat")
        if stat_path.exists():
            try:
                raw = stat_path.read_text(encoding="utf-8", errors="ignore")
                rparen = raw.rfind(")")
                if rparen != -1:
                    fields = raw[rparen + 2 :].split()
                    if fields and fields[0] == "Z":
                        return False
            except OSError:
                pass
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _snapshot_process_table():
    if is_windows:
        return {}
    ps_env = dict(os.environ)
    ps_env["LC_ALL"] = "C"
    try:
        # This poll runs roughly five times a second during long reductions. Only
        # the separate PID identity checks need a formatted start time and name.
        proc = subprocess.run(
            ["ps", "-e", "-o", "pid=,ppid=,pgid=,rss="],
            env=ps_env,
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
    table = {}
    for raw_line in proc.stdout.splitlines():
        parts = raw_line.split()
        if len(parts) != 4:
            continue
        try:
            pid = int(parts[0])
            ppid = int(parts[1])
            pgid = int(parts[2])
            rss_kb = max(0, int(parts[3]))
        except ValueError:
            continue
        table[pid] = (ppid, pgid, rss_kb)
    return table


def _collect_descendants(table, roots):
    children = {}
    members = {}
    for pid, (ppid, pgid, _rss) in table.items():
        if pid <= 1:
            continue
        children.setdefault(ppid, []).append(pid)
        if pgid > 1 and pgid not in excluded_pgids:
            members.setdefault(pgid, []).append(pid)

    queue = deque()
    queued = set()
    result = set()
    expanded_pgids = set()
    for r in roots:
        if isinstance(r, int) and r > 1 and r not in queued:
            queued.add(r)
            queue.append(r)

    while queue:
        pid = queue.popleft()
        entry = table.get(pid)
        if entry is not None and entry[1] not in excluded_pgids:
            result.add(pid)
            pgid = entry[1]
            if pgid > 1 and pgid not in expanded_pgids:
                expanded_pgids.add(pgid)
                for mpid in members.get(pgid, ()):
                    if mpid > 1 and mpid not in queued:
                        queued.add(mpid)
                        queue.append(mpid)
        for cpid in children.get(pid, ()):
            if cpid > 1 and cpid not in queued:
                queued.add(cpid)
                queue.append(cpid)
    return result


def _process_footprint_kb(pid, fallback_rss_kb=0):
    safe_fb = max(0, int(fallback_rss_kb))
    if pid <= 0:
        return safe_fb
    if sys_name == "linux":
        try:
            text = Path(f"/proc/{pid}/status").read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return safe_fb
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
        return (vm_rss + vm_swap) if saw_rss else safe_fb
    if sys_name == "darwin":
        lib = _get_darwin_libproc()
        if lib is not None:
            info = _RUsageInfoV0()
            try:
                ret = lib.proc_pid_rusage(ctypes.c_int(pid), 0, ctypes.byref(info))
                if ret == 0 and info.ri_phys_footprint > 0:
                    return int(info.ri_phys_footprint // 1024)
            except (OSError, TypeError, ValueError):
                pass
    return safe_fb


def _free_disk_gb(path_str):
    target = Path(path_str).expanduser()
    while not target.exists():
        parent = target.parent
        if parent == target:
            break
        target = parent
    return float(shutil.disk_usage(target).free) / (1024.0 ** 3)


def _read_tail_since(path, start_offset=0, max_bytes=8192):
    try:
        if not path.exists():
            return ""
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            begin = max(max(0, int(start_offset)), size - max_bytes)
            if begin >= size:
                return ""
            fh.seek(begin, os.SEEK_SET)
            return fh.read(size - begin).decode("utf-8", errors="replace")
    except OSError:
        return ""


def _read_tail_text(path, max_bytes=8192):
    return _read_tail_since(path, 0, max_bytes)


def _detect_license_exhaustion(text):
    low = (text or "").lower()
    return any(m in low for m in _LICENSE_MARKERS)


def _expand_targets(known_pgids, known_pids, roots):
    table = _snapshot_process_table()
    desc = _collect_descendants(table, roots)
    for pid in desc:
        if pid > 1 and pid != sup_pid:
            known_pids.add(pid)
            entry = table.get(pid)
            if entry is not None and entry[1] > 1 and entry[1] not in excluded_pgids:
                known_pgids.add(entry[1])
    safe_pgids = sorted(g for g in known_pgids if g > 1 and g not in excluded_pgids)
    safe_pids = sorted(
        p for p in known_pids
        if p > 1 and p != sup_pid and (p not in table or table[p][1] not in excluded_pgids)
    )
    return safe_pgids, safe_pids


def _terminate_tree(proc, known_pgids, known_pids, grace_sec=0.5):
    if is_windows:
        if proc is not None and proc.poll() is None:
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
            except Exception:
                try:
                    proc.kill()
                except OSError:
                    pass
        return

    roots = set(known_pids)
    if proc is not None and proc.pid > 1:
        roots.add(proc.pid)
    safe_pgids, safe_pids = _expand_targets(known_pgids, known_pids, roots)

    for g in safe_pgids:
        try:
            os.killpg(g, signal.SIGTERM)
        except OSError:
            pass
    for p in safe_pids:
        if _pid_alive(p):
            try:
                os.kill(p, signal.SIGTERM)
            except OSError:
                pass

    deadline = time.monotonic() + max(0.0, grace_sec)
    while time.monotonic() < deadline:
        if proc is not None and proc.poll() is None:
            try:
                proc.wait(timeout=0.05)
            except subprocess.TimeoutExpired:
                pass
        else:
            time.sleep(0.03)
        roots = set(known_pids)
        if proc is not None and proc.pid > 1:
            roots.add(proc.pid)
        safe_pgids, safe_pids = _expand_targets(known_pgids, known_pids, roots)
        if not any(_pid_alive(p) for p in safe_pids) and not any(_pgid_alive(g) for g in safe_pgids):
            return

    roots = set(known_pids)
    if proc is not None and proc.pid > 1:
        roots.add(proc.pid)
    safe_pgids, safe_pids = _expand_targets(known_pgids, known_pids, roots)
    for g in safe_pgids:
        try:
            os.killpg(g, signal.SIGKILL)
        except OSError:
            pass
    for p in safe_pids:
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass
    if proc is not None:
        try:
            proc.wait(timeout=2.0)
        except Exception:
            pass
    end_wait = time.monotonic() + 0.5
    while time.monotonic() < end_wait:
        if not any(_pid_alive(p) for p in safe_pids) and not any(_pgid_alive(g) for g in safe_pgids):
            break
        time.sleep(0.02)


def _handle_cancel(signum, _frame):
    global cancelled
    cancelled = True
    _terminate_tree(active_proc, active_known_pgids, active_known_pids, grace_sec=0.5)
    write_status(
        "CANCELLED",
        exit_code=-int(signum),
        pid=active_proc.pid if active_proc is not None else sup_pid,
        pgid=active_pgid,
        failure_reason="cancelled",
        memory_mb=round(overall_peak_kb / 1024.0, 2) if overall_peak_kb > 0 else 0.0,
        tag="cancel.",
    )
    sys.exit(128 + int(signum))


if not is_windows:
    signal.signal(signal.SIGTERM, _handle_cancel)
    signal.signal(signal.SIGINT, _handle_cancel)


def _is_segfault(rc, out_offset=0, err_offset=0):
    sigsegv = int(getattr(signal, "SIGSEGV", 11))
    if rc in (128 + sigsegv, -sigsegv):
        return True
    if rc != 0:
        for p, off in ((stderr_path, err_offset), (stdout_path, out_offset)):
            if "segmentation fault" in _read_tail_since(p, off, 4096).lower():
                return True
    return False


env = dict(os.environ)
env.update(cfg.get("env", {}))
env["PYTHONUTF8"] = "1"

raw_timeout = cfg.get("timeout_sec")
total_timeout_sec = float(raw_timeout) if raw_timeout is not None and float(raw_timeout) > 0 else None
raw_mem = cfg.get("memory_limit_gb")
mem_limit_kb = (float(raw_mem) * 1024.0 * 1024.0) if raw_mem is not None and float(raw_mem) > 0 else None
raw_disk = cfg.get("min_free_disk_gb")
min_free_disk_gb = float(raw_disk) if raw_disk is not None and float(raw_disk) > 0 else None
raw_lic_max = cfg.get("license_retry_max")
license_retry_max = max(0, min(10, int(raw_lic_max))) if raw_lic_max is not None else 0
raw_lic_delay = cfg.get("license_retry_delay_sec")
license_retry_delay_sec = max(0.05, min(60.0, float(raw_lic_delay))) if raw_lic_delay is not None else 5.0
disk_paths = list(dict.fromkeys([str(cfg["cwd"]), str(status_path.parent)]))


def _run_once(argv, out_f, err_f, timeout_sec):
    global active_proc, active_pgid, active_known_pids, active_known_pgids, overall_peak_kb
    popen_kw = {
        "cwd": cfg["cwd"],
        "env": env,
        "stdin": subprocess.DEVNULL,
        "stdout": out_f,
        "stderr": err_f,
    }
    if is_windows:
        popen_kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
    else:
        popen_kw["start_new_session"] = True
    proc = subprocess.Popen(argv, **popen_kw)
    active_proc = proc
    active_pgid = None if is_windows else proc.pid
    active_known_pids = {proc.pid}
    active_known_pgids = set() if is_windows else {proc.pid}
    write_status("RUNNING", pid=proc.pid, pgid=active_pgid, memory_mb=0.0)

    poll_interval = 0.2
    if timeout_sec is not None:
        poll_interval = max(0.02, min(0.2, timeout_sec / 10.0))
    # Sample short jobs promptly, then return to the normal resource-check cadence.
    delay = min(0.025, poll_interval)
    disk_interval = 2.0
    status_interval = 1.0
    t_start = time.monotonic()
    last_disk_check = t_start
    last_status_flush = t_start
    failure_reason = None
    error_summary = None
    rc = None

    while not cancelled:
        rc = proc.poll()
        if not is_windows:
            table = _snapshot_process_table()
            desc = _collect_descendants(table, active_known_pids | {proc.pid})
            cur_mem_kb = 0
            for pid in desc:
                if pid > 1 and pid != sup_pid:
                    active_known_pids.add(pid)
                    entry = table.get(pid)
                    fallback = 0
                    if entry is not None:
                        fallback = entry[2]
                        if entry[1] > 1 and entry[1] not in excluded_pgids:
                            active_known_pgids.add(entry[1])
                    cur_mem_kb += _process_footprint_kb(pid, fallback)
            if cur_mem_kb > overall_peak_kb:
                overall_peak_kb = cur_mem_kb
        else:
            cur_mem_kb = 0

        if rc is not None:
            break

        now_mono = time.monotonic()
        if timeout_sec is not None and (now_mono - t_start) >= timeout_sec:
            failure_reason = "timeout"
            error_summary = f"Job exceeded timeout of {timeout_sec:.2f}s"
            _terminate_tree(proc, active_known_pgids, active_known_pids, grace_sec=0.5)
            rc = 124
            break

        if mem_limit_kb is not None and cur_mem_kb > mem_limit_kb:
            failure_reason = "memory"
            error_summary = (
                f"Job exceeded memory limit ({cur_mem_kb / 1024.0:.1f} MB > {mem_limit_kb / 1024.0:.1f} MB)"
            )
            _terminate_tree(proc, active_known_pgids, active_known_pids, grace_sec=0.5)
            rc = 137
            break

        if min_free_disk_gb is not None and (now_mono - last_disk_check) >= disk_interval:
            last_disk_check = now_mono
            try:
                free_gb = min(_free_disk_gb(dp) for dp in disk_paths)
            except OSError:
                free_gb = min_free_disk_gb
            if free_gb < min_free_disk_gb:
                failure_reason = "disk"
                error_summary = (
                    f"Free disk space dropped below threshold ({free_gb:.2f} GB < {min_free_disk_gb:.2f} GB)"
                )
                _terminate_tree(proc, active_known_pgids, active_known_pids, grace_sec=0.5)
                rc = 125
                break

        if (now_mono - last_status_flush) >= status_interval and not cancelled:
            last_status_flush = now_mono
            write_status(
                "RUNNING",
                pid=proc.pid,
                pgid=active_pgid,
                memory_mb=round(overall_peak_kb / 1024.0, 2),
            )

        if timeout_sec is not None:
            delay = min(delay, max(0, timeout_sec - (time.monotonic() - t_start)))
        time.sleep(delay)
        delay = min(delay * 2, poll_interval)

    if not cancelled and not is_windows and failure_reason is None:
        safe_pgids, safe_pids = _expand_targets(active_known_pgids, active_known_pids, active_known_pids | {proc.pid})
        if any(_pgid_alive(g) for g in safe_pgids) or any(_pid_alive(p) for p in safe_pids):
            _terminate_tree(proc, active_known_pgids, active_known_pids, grace_sec=0.5)

    return proc, active_pgid, rc if rc is not None else -1, failure_reason, error_summary


retries_attempted = 0
t_overall_start = time.monotonic()
fallback_argv = cfg.get("segfault_fallback_argv")
last_pid = sup_pid
last_pgid = sup_pgid
rc = -1
failure_reason = None
error_summary = None

with stdout_path.open("wb") as out_f, stderr_path.open("wb") as err_f:
    while not cancelled:
        rem_timeout = None
        if total_timeout_sec is not None:
            rem_timeout = total_timeout_sec - (time.monotonic() - t_overall_start)
            if rem_timeout <= 0.0:
                failure_reason = "timeout"
                error_summary = f"Job exceeded timeout of {total_timeout_sec:.2f}s"
                rc = 124
                break

        out_offset = out_f.tell()
        err_offset = err_f.tell()
        proc, child_pgid, rc, failure_reason, error_summary = _run_once(
            cfg["argv"], out_f, err_f, rem_timeout
        )
        last_pid = proc.pid
        last_pgid = child_pgid
        out_f.flush()
        err_f.flush()

        if not cancelled and failure_reason is None and fallback_argv and _is_segfault(rc, out_offset, err_offset):
            out_f.seek(0)
            out_f.truncate(0)
            note = (
                f"[FeynALL] wolframscript exited with SIGSEGV (code {rc}); "
                f"retrying directly with {fallback_argv[0]} -noinit -noprompt -script.\\n"
            )
            err_f.write(note.encode("utf-8"))
            err_f.flush()
            out_offset = out_f.tell()
            err_offset = err_f.tell()
            fb_timeout = None
            if total_timeout_sec is not None:
                fb_timeout = total_timeout_sec - (time.monotonic() - t_overall_start)
                if fb_timeout <= 0:
                    failure_reason = "timeout"
                    error_summary = f"Job exceeded timeout of {total_timeout_sec:.2f}s"
                    rc = 124
                    break
            proc, child_pgid, rc, failure_reason, error_summary = _run_once(
                fallback_argv, out_f, err_f, fb_timeout
            )
            last_pid = proc.pid
            last_pgid = child_pgid
            out_f.flush()
            err_f.flush()

        if cancelled or failure_reason is not None or rc == 0:
            break

        combined_tail = (
            _read_tail_since(stderr_path, err_offset, 8192)
            + "\\n"
            + _read_tail_since(stdout_path, out_offset, 8192)
        )
        if not _detect_license_exhaustion(combined_tail):
            failure_reason = "failed"
            break

        if retries_attempted >= license_retry_max:
            failure_reason = "no_license_seat"
            error_summary = "Wolfram license-seat exhaustion detected in job logs."
            break

        next_attempt = retries_attempted + 1
        active_proc = None
        active_pgid = None
        active_known_pids = set()
        active_known_pgids = set()
        write_status(
            "WAITING_LICENSE",
            exit_code=rc,
            pid=sup_pid,
            pgid=sup_pgid,
            memory_mb=round(overall_peak_kb / 1024.0, 2) if overall_peak_kb > 0 else 0.0,
            extra_fields={
                "license_retry_attempt": next_attempt,
                "license_retry_max": license_retry_max,
                "license_retries_attempted": retries_attempted,
            },
        )

        sleep_start = time.monotonic()
        sleep_end = sleep_start + license_retry_delay_sec
        timed_out_waiting = False
        while not cancelled:
            now_m = time.monotonic()
            if total_timeout_sec is not None and (now_m - t_overall_start) >= total_timeout_sec:
                timed_out_waiting = True
                break
            rem_sleep = sleep_end - now_m
            if rem_sleep <= 0.0:
                break
            chunk = min(0.05, rem_sleep)
            if total_timeout_sec is not None:
                rem_total = total_timeout_sec - (now_m - t_overall_start)
                if rem_total <= 0.0:
                    timed_out_waiting = True
                    break
                chunk = min(chunk, rem_total)
            time.sleep(chunk)

        if cancelled:
            break
        if timed_out_waiting or (
            total_timeout_sec is not None and (time.monotonic() - t_overall_start) >= total_timeout_sec
        ):
            failure_reason = "timeout"
            error_summary = (
                f"Job exceeded timeout of {total_timeout_sec:.2f}s while waiting for Wolfram license seat"
            )
            rc = 124
            break

        retries_attempted = next_attempt
        slept = time.monotonic() - sleep_start
        out_f.seek(0)
        out_f.truncate(0)
        retry_sep = (
            f"[FeynALL] Retry {retries_attempted}/{license_retry_max} after no_license_seat "
            f"(exit {rc}, waited {slept:.2f}s).\\n"
        )
        err_f.write(retry_sep.encode("utf-8"))
        err_f.flush()

if not cancelled:
    final_mem_mb = round(overall_peak_kb / 1024.0, 2) if overall_peak_kb > 0 else 0.0
    if failure_reason is None and rc != 0:
        failure_reason = "failed"
    state = "SUCCEEDED" if rc == 0 and failure_reason is None else "FAILED"
    if state == "SUCCEEDED":
        failure_reason = None
    final_extra = {"license_retries_attempted": retries_attempted}
    if license_retry_max > 0:
        final_extra["license_retry_max"] = license_retry_max
    write_status(
        state,
        exit_code=rc,
        pid=last_pid,
        pgid=last_pgid,
        failure_reason=failure_reason,
        memory_mb=final_mem_mb,
        error_summary=error_summary,
        extra_fields=final_extra,
    )
sys.exit(rc)
'''


def build_stage_command_argv(
    stage: str,
    entry_path: Path,
    profile: dict[str, Any],
    resources: dict[str, Any] | None = None,
) -> list[str]:
    """Build strict shell-free argv list for the requested pipeline stage."""
    res = resources or {}
    threads = int(res.get("threads", profile.get("max_threads", 4)))
    tools = profile.get("tools", {}) or {}
    suffix = entry_path.suffix.lower()

    if stage == "ibp_kira" or suffix in (".yaml", ".yml"):
        kira_bin = tools.get("kira") or shutil.which("kira", path=augmented_search_path()) or "kira"
        return [kira_bin, f"--parallel={threads}", str(entry_path)]

    if stage == "ibp_fire" and suffix == ".config":
        fire_bin = tools.get("fire7") or shutil.which("FIRE7", path=augmented_search_path()) or "FIRE7"
        return [fire_bin, "-c", str(entry_path.with_suffix(""))]

    if stage == "pysecdec_aux" and suffix == ".py":
        # Optional auxiliary cross-check: needs the interpreter that has pySecDec installed,
        # not the MCP server's own venv.
        from feynall_mcp.pysecdec_aux import resolve_pysecdec_python

        py = resolve_pysecdec_python(tools)
        if not py or not Path(py).is_file():
            raise RuntimeError(
                f"pySecDec interpreter not found ({py or 'unset'}). Run 'bash scripts/setup_deps.sh --with-pysecdec' "
                "or set FEYNALL_PYSECDEC_PYTHON / profile tools.pysecdec_python to an existing Python executable."
            )
        return [py, str(entry_path)]

    if suffix == ".py":
        if stage == "amflow_cpp" and tools.get("python"):
            return [str(tools["python"]), str(entry_path)]
        return [sys.executable, str(entry_path)]

    # Default: Wolfram Language script (.wl / .m)
    ws = profile.get("wolframscript", "auto")
    if not ws or ws == "auto":
        cands = discover_wolfram_candidates()
        if cands:
            ws = cands[0]["path"]
            kind = cands[0]["kind"]
        else:
            ws = "wolframscript"
            kind = "wolframscript"
    else:
        kind = wolfram_launcher_kind(ws)

    if kind == "wolframscript":
        return [ws, "-file", str(entry_path)]
    return [ws, "-noinit", "-noprompt", "-script", str(entry_path)]


def _pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    if platform.system().lower() != "windows":
        try:
            waited_pid, _ = os.waitpid(pid, os.WNOHANG)
            if waited_pid == pid:
                return False
        except ChildProcessError:
            pass
        except OSError:
            pass
        stat_path = Path(f"/proc/{pid}/stat")
        if stat_path.exists():
            try:
                raw = stat_path.read_text(encoding="utf-8", errors="ignore")
                rparen = raw.rfind(")")
                if rparen != -1:
                    fields = raw[rparen + 2 :].split()
                    if fields and fields[0] == "Z":
                        return False
            except OSError:
                pass
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _log_tail(path: Path, limit: int) -> tuple[list[str], bool, int]:
    """Read an expanding suffix, including one extra line to detect truncation."""
    with path.open("rb") as stream:
        size = stream.seek(0, os.SEEK_END)
        window = 8192
        while True:
            start = max(0, size - window)
            stream.seek(start)
            lines = stream.read(size - start).decode("utf-8", errors="replace").splitlines()
            # The first line can start in the middle of a UTF-8 sequence. Only
            # return it if we reached the beginning of the file.
            if start == 0 or len(lines) > limit:
                return lines[-limit:], len(lines) > limit, size
            window *= 2


class LocalRunner(ExecutionRunner):
    """Detached local execution runner with automatic ASCII scratch staging."""

    def submit(
        self,
        *,
        job_id: str,
        stage: str,
        entry_path: Path,
        workspace_dir: Path,
        stage_input_dir: Path,
        resources: dict[str, Any] | None = None,
        dry_run: bool = False,
    ) -> JobSubmissionResult:
        validate_identifier(job_id, "job_id")
        scratch_root = get_ascii_scratch_root(self.profile.get("ascii_scratch_root"))
        needs_ascii_stage = (
            (resources or {}).get("stage_inputs") is True
            or has_non_ascii(str(stage_input_dir))
            or stage in ("ibp_kira", "ibp_fire", "ibp_blade")
        )

        if needs_ascii_stage:
            staged_dir = scratch_root / job_id
        else:
            staged_dir = workspace_dir / ".feynall" / "jobs" / job_id

        staged_inputs = staged_dir / "work"
        logs_dir = staged_dir / "logs"
        status_file = staged_dir / "status.json"

        staged_entry = staged_inputs / entry_path.name if needs_ascii_stage else entry_path
        argv = build_stage_command_argv(stage, staged_entry, self.profile, resources)
        strict_paths = os.environ.get("FEYNALL_STRICT_TRUSTED_PATHS", "").strip() == "1"
        if strict_paths and argv:
            if not os.path.dirname(argv[0]):
                argv[0] = shutil.which(argv[0], path=augmented_search_path()) or argv[0]
            validate_trusted_executable_path(argv[0], workspace_dir=workspace_dir)
        cmd_preview = " ".join(argv)

        if dry_run:
            return JobSubmissionResult(
                job_id=job_id,
                state="DRY_RUN",
                target_type="local",
                staged_dir=normalize_posix_path(staged_dir),
                command_preview=cmd_preview,
                status_file=normalize_posix_path(status_file),
            )

        def _resolve_float_limit(res_key: str, env_key: str, default: float | None = None) -> float | None:
            res = resources or {}
            if res_key in res and res[res_key] is not None:
                val = float(res[res_key])
                return val if val > 0 else None
            raw_env = os.environ.get(env_key, "").strip()
            if raw_env:
                val = float(raw_env)
                return val if val > 0 else None
            return default

        def _resolve_int_clamped(res_key: str, env_key: str, default: int, lo: int, hi: int) -> int:
            res = resources or {}
            if res_key in res and res[res_key] is not None:
                return max(lo, min(hi, int(res[res_key])))
            raw_env = os.environ.get(env_key, "").strip()
            if raw_env:
                return max(lo, min(hi, int(raw_env)))
            return default

        def _resolve_float_clamped(res_key: str, env_key: str, default: float, lo: float, hi: float) -> float:
            res = resources or {}
            if res_key in res and res[res_key] is not None:
                return max(lo, min(hi, float(res[res_key])))
            raw_env = os.environ.get(env_key, "").strip()
            if raw_env:
                return max(lo, min(hi, float(raw_env)))
            return default

        min_free_disk_gb = _resolve_float_limit("min_free_disk_gb", "FEYNALL_MIN_FREE_DISK_GB", 0.5)
        memory_limit_gb = _resolve_float_limit("memory_limit_gb", "FEYNALL_MEMORY_LIMIT_GB", None)
        timeout_sec = _resolve_float_limit("timeout_sec", "FEYNALL_JOB_TIMEOUT_SEC", None)
        license_retry_max = _resolve_int_clamped("license_retry_max", "FEYNALL_LICENSE_RETRY_MAX", 0, 0, 10)
        license_retry_delay_sec = _resolve_float_clamped(
            "license_retry_delay_sec", "FEYNALL_LICENSE_RETRY_DELAY_SEC", 5.0, 0.05, 60.0
        )

        started_at = datetime.now(timezone.utc).isoformat()
        if min_free_disk_gb is not None:
            free_gb = free_disk_gb(staged_dir)
            if free_gb < min_free_disk_gb:
                err_msg = (
                    f"Insufficient free disk space for job {job_id}: "
                    f"{free_gb:.2f} GB available < {min_free_disk_gb:.2f} GB required."
                )
                try:
                    staged_dir.mkdir(parents=True, exist_ok=True)
                    status_file.write_text(
                        json.dumps(
                            {
                                "job_id": job_id,
                                "state": "FAILED",
                                "failure_reason": "disk",
                                "error_summary": err_msg,
                                "memory_mb": None,
                                "exit_code": None,
                                "started_at": started_at,
                                "updated_at": started_at,
                            },
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                except OSError:
                    pass
                return JobSubmissionResult(
                    job_id=job_id,
                    state="FAILED",
                    target_type="local",
                    staged_dir=normalize_posix_path(staged_dir),
                    command_preview=cmd_preview,
                    status_file=normalize_posix_path(status_file),
                    failure_reason="disk",
                    error_summary=err_msg,
                )

        selected = None
        if needs_ascii_stage and stage == "amflow_cpp":
            selected = standalone_amflow_inputs(
                entry_path, stage_input_dir, self.profile.get("tools") or {}, local_workspace=workspace_dir,
            )
        staged_dir.mkdir(parents=True, exist_ok=selected is None)
        logs_dir.mkdir(parents=True, exist_ok=True)
        if needs_ascii_stage:
            if selected is not None:
                for rel, source in selected.items():
                    dst = staged_inputs / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, dst)
            else:
                if staged_inputs.exists():
                    shutil.rmtree(staged_inputs)
                if stage_input_dir.is_dir():
                    shutil.copytree(stage_input_dir, staged_inputs)
                else:
                    staged_inputs.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(entry_path, staged_inputs / entry_path.name)
            cwd = staged_inputs
        else:
            cwd = entry_path.parent

        allow_unsafe = os.environ.get("FEYNALL_ALLOW_UNSAFE_LOCATIONS", "").strip() == "1"
        safe_env = filter_safe_path_env(
            {**os.environ, "PATH": augmented_search_path()},
            workspace_dir=workspace_dir,
            allow_unsafe=allow_unsafe,
        )
        env_extra: dict[str, str] = {"PATH": safe_env.get("PATH", "")}
        tools = self.profile.get("tools") or {}
        env_extra.update(auto_extras_env(tools, env_extra["PATH"], stage=stage))
        if stage == "amflow_cpp":
            env_extra["FEYNALL_JOB_WORKSPACE"] = str(workspace_dir.resolve())
            if needs_ascii_stage:
                env_extra["FEYNALL_AMFLOW_CPP_STAGING"] = "local"
        elif stage == "ibp_kira":
            # Fermat 6.5 locates its data relative to the first symlink target.
            fermat = env_extra.get("FERMATPATH") or os.environ.get("FERMATPATH")
            if fermat and strict_paths:
                env_extra["FERMATPATH"] = str(validate_trusted_executable_path(fermat, workspace_dir=workspace_dir))
            elif fermat and os.path.isabs(fermat):
                env_extra["FERMATPATH"] = os.path.realpath(fermat)
        polymake_bin = tools.get("polymake")
        if polymake_bin:
            env_extra["FEYNALL_POLYMAKE_PATH"] = str(polymake_bin)

        segfault_fallback_argv: list[str] | None = None
        if (
            platform.system().lower() != "windows"
            and len(argv) >= 3
            and argv[1] == "-file"
            and Path(argv[0]).name.lower() not in ("math", "wolfram", "wolframkernel", "mathkernel")
        ):
            merged_env = dict(os.environ)
            merged_env.update(env_extra)
            kernel_bin = resolve_direct_wolfram_kernel(argv[0], env=merged_env)
            if kernel_bin:
                if strict_paths:
                    validate_trusted_executable_path(kernel_bin, workspace_dir=workspace_dir)
                segfault_fallback_argv = [kernel_bin, "-noinit", "-noprompt", "-script", argv[2]]

        sup_cfg = {
            "job_id": job_id,
            "argv": argv,
            "cwd": str(cwd),
            "env": env_extra,
            "status_file": str(status_file),
            "stdout_log": str(logs_dir / "stdout.log"),
            "stderr_log": str(logs_dir / "stderr.log"),
            "started_at": started_at,
            "segfault_fallback_argv": segfault_fallback_argv,
            "timeout_sec": timeout_sec,
            "memory_limit_gb": memory_limit_gb,
            "min_free_disk_gb": min_free_disk_gb,
            "license_retry_max": license_retry_max,
            "license_retry_delay_sec": license_retry_delay_sec,
        }
        sup_cfg_path = staged_dir / "supervisor_config.json"
        sup_py_path = staged_dir / "supervisor.py"
        cfg_bytes = json.dumps(sup_cfg, indent=2).encode("utf-8")
        cfg_sha256 = hashlib.sha256(cfg_bytes).hexdigest()
        sup_cfg_path.write_bytes(cfg_bytes)
        sup_py_path.write_text(_SUPERVISOR_PY, encoding="utf-8")

        # Write initial QUEUED status
        status_file.write_text(
            json.dumps({"job_id": job_id, "state": "QUEUED", "started_at": started_at}, indent=2),
            encoding="utf-8",
        )

        popen_kwargs: dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "cwd": str(staged_dir),
        }
        if platform.system().lower() == "windows":
            popen_kwargs["creationflags"] = (
                getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
                | getattr(subprocess, "DETACHED_PROCESS", 0x008)
            )
        else:
            popen_kwargs["start_new_session"] = True

        proc = subprocess.Popen(
            [sys.executable, "-I", str(sup_py_path), str(sup_cfg_path), cfg_sha256],
            **popen_kwargs,
        )
        return JobSubmissionResult(
            job_id=job_id,
            state="RUNNING",
            target_type="local",
            staged_dir=normalize_posix_path(staged_dir),
            command_preview=cmd_preview,
            pid=proc.pid,
            pgid=proc.pid,
            status_file=normalize_posix_path(status_file),
        )

    def poll_status(self, job_record: dict[str, Any]) -> JobStatusResult:
        job_id = job_record["job_id"]
        stage = job_record.get("stage", "custom_wl")
        status_file = Path(job_record["status_file"])
        staged_dir = Path(job_record["staged_dir"])

        state_data: dict[str, Any] = {}
        if status_file.exists():
            try:
                state_data = json.loads(status_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass

        state = state_data.get("state", job_record.get("state", "RUNNING"))
        pid = state_data.get("pid") or job_record.get("pid")
        sup_pid = state_data.get("supervisor_pid") or job_record.get("pid")
        exit_code = state_data.get("exit_code")
        failure_reason = state_data.get("failure_reason")
        raw_mem = state_data.get("memory_mb")
        memory_mb = float(raw_mem) if isinstance(raw_mem, (int, float)) else None

        if state in ("QUEUED", "RUNNING", "WAITING_LICENSE") and (pid or sup_pid) and not (_pid_alive(pid) or _pid_alive(sup_pid)):
            # Re-read status file in case supervisor just exited
            time.sleep(0.05)
            if status_file.exists():
                try:
                    state_data = json.loads(status_file.read_text(encoding="utf-8"))
                    state = state_data.get("state", state)
                    exit_code = state_data.get("exit_code", exit_code)
                    failure_reason = state_data.get("failure_reason", failure_reason)
                    raw_mem = state_data.get("memory_mb", raw_mem)
                    memory_mb = float(raw_mem) if isinstance(raw_mem, (int, float)) else memory_mb
                except json.JSONDecodeError:
                    pass
            if state in ("QUEUED", "RUNNING", "WAITING_LICENSE"):
                state = "FAILED"

        elapsed: float | None = None
        started = state_data.get("started_at") or job_record.get("created_at")
        if started:
            try:
                t0 = datetime.fromisoformat(started)
                t_end = (
                    datetime.fromisoformat(state_data["updated_at"])
                    if state in ("SUCCEEDED", "FAILED", "CANCELLED") and state_data.get("updated_at")
                    else datetime.now(timezone.utc)
                )
                elapsed = round(max(0.0, (t_end - t0).total_seconds()), 2)
            except ValueError:
                pass

        log_lines = self.read_logs(job_record, stream="stdout", tail_lines=40).lines
        if state == "WAITING_LICENSE":
            att = state_data.get("license_retry_attempt", 1)
            mx = state_data.get("license_retry_max", 0)
            progress = {
                "phase": "waiting_license",
                "detail": f"Waiting for Wolfram license seat (retry {att}/{mx})",
            }
        else:
            progress = parse_tool_progress(stage, log_lines)

        err_summary = None
        if state == "FAILED":
            err_lines = self.read_logs(job_record, stream="stderr", tail_lines=15).lines
            if failure_reason is None:
                combined_tail = "\n".join(err_lines) + "\n" + "\n".join(log_lines[-20:])
                if detect_license_exhaustion(combined_tail):
                    failure_reason = "no_license_seat"
                else:
                    failure_reason = "failed"
            sup_err = state_data.get("error_summary")
            if isinstance(sup_err, str) and sup_err.strip():
                err_summary = sup_err.strip()[:500]
            else:
                err_summary = "\n".join(err_lines).strip()[:500] or f"Process exited with code {exit_code}"
        elif state == "CANCELLED" and failure_reason is None:
            failure_reason = "cancelled"

        resource_usage: dict[str, Any] = {"pid": pid, "staged_dir": normalize_posix_path(staged_dir)}
        if memory_mb is not None:
            resource_usage["memory_mb"] = memory_mb
        for retry_key in ("license_retries_attempted", "license_retry_attempt", "license_retry_max"):
            raw_val = state_data.get(retry_key)
            if isinstance(raw_val, int):
                resource_usage[retry_key] = raw_val

        return JobStatusResult(
            job_id=job_id,
            state=state,
            exit_code=exit_code,
            elapsed_sec=elapsed,
            progress=progress,
            resource_usage=resource_usage,
            error_summary=err_summary,
            failure_reason=failure_reason,
            memory_mb=memory_mb,
        )

    def read_logs(
        self,
        job_record: dict[str, Any],
        *,
        stream: Literal["stdout", "stderr", "tool"] = "stdout",
        tail_lines: int = 80,
    ) -> LogChunkResult:
        staged_dir = Path(job_record["staged_dir"])
        logs_dir = staged_dir / "logs"
        if stream == "stderr":
            log_path = logs_dir / "stderr.log"
        elif stream == "tool":
            # Prefer tool-specific log if present (e.g. kira.log / amflow.log)
            candidates = list((staged_dir / "work").glob("*.log")) if (staged_dir / "work").exists() else []
            log_path = candidates[0] if candidates else (logs_dir / "stdout.log")
        else:
            log_path = logs_dir / "stdout.log"

        try:
            lines, truncated, size = _log_tail(log_path, max(1, min(tail_lines, 500)))
        except FileNotFoundError:
            return LogChunkResult(job_id=job_record["job_id"], stream=stream, lines=[], truncated=False, total_bytes=0)

        return LogChunkResult(
            job_id=job_record["job_id"],
            stream=stream,
            lines=lines,
            truncated=truncated,
            total_bytes=size,
        )

    def fetch_outputs(
        self,
        job_record: dict[str, Any],
        dest_dir: Path,
        *,
        include_scratch: bool = False,
    ) -> FetchResult:
        staged_dir = Path(job_record["staged_dir"])
        src_work = staged_dir / "work"
        dest_dir.mkdir(parents=True, exist_ok=True)
        fetched: list[str] = []

        exclude_dirs = set() if include_scratch else {"tmp", "ff_save", "__pycache__"}
        exclude_sufs = () if include_scratch else (".db", ".db-wal", ".db-shm", ".kch")

        if src_work.exists():
            manifest = sha256_dir_manifest(src_work, exclude_dirs=exclude_dirs, exclude_suffixes=exclude_sufs)
            for rel, expected_sha in manifest.items():
                src_f = src_work / rel
                dst_f = dest_dir / rel
                dst_f.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_f, dst_f)
                fetched.append(normalize_posix_path(dst_f))
            # Verify copied checksums
            copied_manifest = sha256_dir_manifest(dest_dir, exclude_dirs=exclude_dirs, exclude_suffixes=exclude_sufs)
            checksums_ok = all(copied_manifest.get(rel) == digest for rel, digest in manifest.items())
        else:
            checksums_ok = True

        # Copy logs into dest_dir/logs
        logs_src = staged_dir / "logs"
        if logs_src.exists():
            logs_dst = dest_dir / "logs"
            logs_dst.mkdir(parents=True, exist_ok=True)
            for lf in logs_src.glob("*.log"):
                target_lf = logs_dst / lf.name
                shutil.copy2(lf, target_lf)
                fetched.append(normalize_posix_path(target_lf))

        summary: dict[str, Any] | None = None
        for cand in (dest_dir / "summary.json", *dest_dir.glob("*_summary.json")):
            if cand.exists():
                try:
                    summary = json.loads(cand.read_text(encoding="utf-8"))
                    break
                except json.JSONDecodeError:
                    pass

        return FetchResult(
            job_id=job_record["job_id"],
            fetched_files=sorted(set(fetched)),
            checksums_ok=checksums_ok,
            summary_json=summary,
        )

    def cancel(self, job_record: dict[str, Any]) -> dict[str, Any]:
        status_file = Path(job_record["status_file"])
        prev_state = job_record.get("state", "UNKNOWN")

        def _read_status() -> dict[str, Any]:
            if status_file.exists():
                try:
                    return json.loads(status_file.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    pass
            return {}

        data = _read_status()
        prev_state = data.get("state", prev_state)
        pid = data.get("pid") or job_record.get("pid")

        def _collect_targets(st: dict[str, Any]) -> tuple[list[int], list[int]]:
            pids: list[int] = []
            for cand in (st.get("pid"), st.get("supervisor_pid"), job_record.get("pid")):
                if isinstance(cand, int) and cand > 1 and cand != os.getpid() and cand not in pids:
                    pids.append(cand)
            if platform.system().lower() == "windows":
                return [], pids
            my_pgid = os.getpgrp()
            excluded = {0, 1, my_pgid}
            pgids: list[int] = []
            for cand in (st.get("pgid"), st.get("supervisor_pgid"), job_record.get("pgid")):
                if isinstance(cand, int) and cand > 1 and cand not in excluded and cand not in pgids:
                    pgids.append(cand)
            table = snapshot_process_table()
            desc = collect_descendants(table, pids, exclude_pgids=excluded)
            for dp in sorted(desc):
                if dp > 1 and dp != os.getpid() and dp not in pids:
                    pids.append(dp)
                entry = table.get(dp)
                if entry is not None and entry.pgid > 1 and entry.pgid not in excluded and entry.pgid not in pgids:
                    pgids.append(entry.pgid)
            for p in pids:
                if _pid_alive(p):
                    try:
                        g = os.getpgid(p)
                        if g > 1 and g not in excluded and g not in pgids:
                            pgids.append(g)
                    except OSError:
                        pass
            return pgids, pids

        pgids, pids = _collect_targets(data)
        sig_sent = "NONE"

        if platform.system().lower() == "windows":
            killed_any = False
            for p in pids:
                if _pid_alive(p):
                    subprocess.run(["taskkill", "/PID", str(p), "/T", "/F"], capture_output=True, check=False)
                    killed_any = True
            if killed_any:
                sig_sent = "taskkill /T /F"
        else:
            sent_term = False
            for g in pgids:
                if _pgid_alive(g):
                    try:
                        os.killpg(g, signal.SIGTERM)
                        sent_term = True
                    except OSError:
                        pass
            for p in pids:
                if _pid_alive(p):
                    try:
                        os.kill(p, signal.SIGTERM)
                        sent_term = True
                    except OSError:
                        pass

            if sent_term:
                sig_sent = "SIGTERM (pgid)" if pgids else "SIGTERM (pid)"
                deadline = time.monotonic() + 1.5
                while time.monotonic() < deadline:
                    # Re-read status.json and process table once supervisor may have recorded child pgid mid-startup
                    fresh = _read_status()
                    new_pgids, new_pids = _collect_targets(fresh)
                    for g in new_pgids:
                        if g not in pgids:
                            pgids.append(g)
                            if _pgid_alive(g):
                                try:
                                    os.killpg(g, signal.SIGTERM)
                                except OSError:
                                    pass
                    for p in new_pids:
                        if p not in pids:
                            pids.append(p)
                    if not any(_pid_alive(p) for p in pids) and not any(_pgid_alive(g) for g in pgids):
                        break
                    time.sleep(0.05)

                fresh_end = _read_status()
                end_pgids, end_pids = _collect_targets(fresh_end)
                for g in end_pgids:
                    if g not in pgids:
                        pgids.append(g)
                for p in end_pids:
                    if p not in pids:
                        pids.append(p)
                still_pids = [p for p in pids if _pid_alive(p)]
                still_pgids = [g for g in pgids if _pgid_alive(g)]
                if still_pgids or still_pids:
                    for g in still_pgids:
                        try:
                            os.killpg(g, signal.SIGKILL)
                        except OSError:
                            pass
                    for p in still_pids:
                        try:
                            os.kill(p, signal.SIGKILL)
                        except OSError:
                            pass
                    sig_sent = "SIGTERM+SIGKILL (pgid)" if still_pgids else "SIGTERM+SIGKILL (pid)"
                    kill_deadline = time.monotonic() + 0.5
                    while time.monotonic() < kill_deadline:
                        if not any(_pid_alive(p) for p in pids) and not any(_pgid_alive(g) for g in pgids):
                            break
                        time.sleep(0.02)

        if status_file.parent.exists():
            payload: dict[str, Any] = {
                "job_id": job_record["job_id"],
                "state": "CANCELLED",
                "failure_reason": "cancelled",
                "pid": pid,
                "pgid": pgids[0] if pgids else job_record.get("pgid"),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            if data.get("started_at"):
                payload["started_at"] = data["started_at"]
            if isinstance(data.get("memory_mb"), (int, float)):
                payload["memory_mb"] = float(data["memory_mb"])
            tmp = status_file.with_name(f"{status_file.name}.cancel.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            tmp.replace(status_file)
        return {
            "job_id": job_record["job_id"],
            "previous_state": prev_state,
            "state": "CANCELLED",
            "signal_sent": sig_sent,
        }
