"""Local cross-OS execution runner with ASCII scratch staging and detached process-group lifecycle."""

from __future__ import annotations

import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from feynall_mcp.doctor import (
    _pgid_alive,
    augmented_search_path,
    discover_wolfram_candidates,
    resolve_direct_wolfram_kernel,
)
from feynall_mcp.encoding import (
    get_ascii_scratch_root,
    has_non_ascii,
    normalize_posix_path,
    sha256_dir_manifest,
    validate_identifier,
)
from feynall_mcp.runners.base import (
    ExecutionRunner,
    FetchResult,
    JobStatusResult,
    JobSubmissionResult,
    LogChunkResult,
    parse_tool_progress,
)

# Tiny cross-OS Python supervisor script written inside staged_dir to guarantee atomic status.json
_SUPERVISOR_PY = '''"""FeynALL detached local job supervisor."""
import json, os, platform, signal, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

cfg = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
status_path = Path(cfg["status_file"])
stdout_path = Path(cfg["stdout_log"])
stderr_path = Path(cfg["stderr_log"])
stdout_path.parent.mkdir(parents=True, exist_ok=True)
is_windows = platform.system().lower() == "windows"
sup_pid = os.getpid()
sup_pgid = None if is_windows else os.getpgrp()

active_proc = None
active_pgid = None
cancelled = False


def write_status(state, exit_code=None, pid=None, pgid=None):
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
    }
    tmp = status_path.with_name(f"{status_path.name}.{sup_pid}.tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(status_path)


def _pgid_alive(pgid):
    if is_windows or not pgid or pgid <= 0:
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


def _terminate_child_tree(proc, pgid, grace_sec=0.5):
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

    safe_pgid = pgid if (pgid and pgid > 0 and pgid != sup_pgid) else None
    if safe_pgid is not None:
        try:
            os.killpg(safe_pgid, signal.SIGTERM)
        except OSError:
            pass
    elif proc is not None and proc.poll() is None:
        try:
            proc.terminate()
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
            if safe_pgid is None or not _pgid_alive(safe_pgid):
                return
            time.sleep(0.05)

    if safe_pgid is not None:
        try:
            os.killpg(safe_pgid, signal.SIGKILL)
        except OSError:
            pass
    elif proc is not None and proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass
    if proc is not None:
        try:
            proc.wait(timeout=2.0)
        except Exception:
            pass
    if safe_pgid is not None:
        end_wait = time.monotonic() + 0.5
        while time.monotonic() < end_wait and _pgid_alive(safe_pgid):
            time.sleep(0.02)


def _handle_cancel(signum, _frame):
    global cancelled
    cancelled = True
    _terminate_child_tree(active_proc, active_pgid, grace_sec=0.5)
    write_status(
        "CANCELLED",
        exit_code=-int(signum),
        pid=active_proc.pid if active_proc is not None else sup_pid,
        pgid=active_pgid,
    )
    sys.exit(128 + int(signum))


if not is_windows:
    signal.signal(signal.SIGTERM, _handle_cancel)
    signal.signal(signal.SIGINT, _handle_cancel)


def _is_segfault(rc):
    sigsegv = int(getattr(signal, "SIGSEGV", 11))
    if rc in (128 + sigsegv, -sigsegv):
        return True
    if rc != 0:
        for p in (stderr_path, stdout_path):
            try:
                if p.exists():
                    tail = p.read_text(encoding="utf-8", errors="replace")[-4096:].lower()
                    if "segmentation fault" in tail:
                        return True
            except OSError:
                pass
    return False


env = dict(os.environ)
env.update(cfg.get("env", {}))
env["PYTHONUTF8"] = "1"


def _run_once(argv, out_f, err_f):
    global active_proc, active_pgid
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
    write_status("RUNNING", pid=proc.pid, pgid=active_pgid)
    rc = proc.wait()
    if not cancelled and not is_windows and active_pgid and _pgid_alive(active_pgid):
        _terminate_child_tree(proc, active_pgid, grace_sec=0.5)
    return proc, active_pgid, rc


with stdout_path.open("wb") as out_f, stderr_path.open("wb") as err_f:
    proc, child_pgid, rc = _run_once(cfg["argv"], out_f, err_f)
    out_f.flush()
    err_f.flush()
    fallback_argv = cfg.get("segfault_fallback_argv")
    if not cancelled and fallback_argv and _is_segfault(rc):
        out_f.seek(0)
        out_f.truncate(0)
        note = (
            f"[FeynALL] wolframscript exited with SIGSEGV (code {rc}); "
            f"retrying directly with {fallback_argv[0]} -noinit -noprompt -script.\\n"
        )
        err_f.write(note.encode("utf-8"))
        err_f.flush()
        proc, child_pgid, rc = _run_once(fallback_argv, out_f, err_f)

if not cancelled:
    write_status("SUCCEEDED" if rc == 0 else "FAILED", exit_code=rc, pid=proc.pid, pgid=child_pgid)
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

    if suffix == ".py":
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
        low_name = Path(ws).name.lower()
        kind = (
            "kernel"
            if low_name in ("math", "math.exe", "wolfram", "wolfram.exe", "wolframkernel", "mathkernel")
            else "wolframscript"
        )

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

        staged_dir.mkdir(parents=True, exist_ok=True)
        logs_dir.mkdir(parents=True, exist_ok=True)
        if needs_ascii_stage:
            if staged_inputs.exists():
                shutil.rmtree(staged_inputs)
            if stage_input_dir.exists() and stage_input_dir.is_dir():
                shutil.copytree(stage_input_dir, staged_inputs)
            else:
                staged_inputs.mkdir(parents=True, exist_ok=True)
                shutil.copy2(entry_path, staged_inputs / entry_path.name)
            cwd = staged_inputs
        else:
            cwd = entry_path.parent

        env_extra: dict[str, str] = {"PATH": augmented_search_path()}
        tools = self.profile.get("tools") or {}
        fermat_bin = tools.get("fermat")
        if fermat_bin:
            env_extra["FERMATPATH"] = str(fermat_bin)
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
                segfault_fallback_argv = [kernel_bin, "-noinit", "-noprompt", "-script", argv[2]]

        started_at = datetime.now(timezone.utc).isoformat()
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
        }
        sup_cfg_path = staged_dir / "supervisor_config.json"
        sup_py_path = staged_dir / "supervisor.py"
        sup_cfg_path.write_text(json.dumps(sup_cfg, indent=2), encoding="utf-8")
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

        proc = subprocess.Popen([sys.executable, str(sup_py_path), str(sup_cfg_path)], **popen_kwargs)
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

        if state in ("QUEUED", "RUNNING") and (pid or sup_pid) and not (_pid_alive(pid) or _pid_alive(sup_pid)):
            # Re-read status file in case supervisor just exited
            time.sleep(0.05)
            if status_file.exists():
                try:
                    state_data = json.loads(status_file.read_text(encoding="utf-8"))
                    state = state_data.get("state", state)
                    exit_code = state_data.get("exit_code", exit_code)
                except json.JSONDecodeError:
                    pass
            if state in ("QUEUED", "RUNNING"):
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
        progress = parse_tool_progress(stage, log_lines)

        err_summary = None
        if state == "FAILED":
            err_lines = self.read_logs(job_record, stream="stderr", tail_lines=15).lines
            err_summary = "\n".join(err_lines).strip()[:500] or f"Process exited with code {exit_code}"

        return JobStatusResult(
            job_id=job_id,
            state=state,
            exit_code=exit_code,
            elapsed_sec=elapsed,
            progress=progress,
            resource_usage={"pid": pid, "staged_dir": normalize_posix_path(staged_dir)},
            error_summary=err_summary,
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

        if not log_path.exists():
            return LogChunkResult(job_id=job_record["job_id"], stream=stream, lines=[], truncated=False, total_bytes=0)

        size = log_path.stat().st_size
        all_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        limit = max(1, min(tail_lines, 500))
        truncated = len(all_lines) > limit
        return LogChunkResult(
            job_id=job_record["job_id"],
            stream=stream,
            lines=all_lines[-limit:],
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
                if isinstance(cand, int) and cand > 0 and cand not in pids:
                    pids.append(cand)
            if platform.system().lower() == "windows":
                return [], pids
            my_pgid = os.getpgrp()
            pgids: list[int] = []
            for cand in (st.get("pgid"), st.get("supervisor_pgid"), job_record.get("pgid")):
                if isinstance(cand, int) and cand > 0 and cand != my_pgid and cand not in pgids:
                    pgids.append(cand)
            for p in pids:
                if _pid_alive(p):
                    try:
                        g = os.getpgid(p)
                        if g > 0 and g != my_pgid and g not in pgids:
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
                    # Re-read status.json once supervisor may have recorded child pgid mid-startup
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
            payload = {
                "job_id": job_record["job_id"],
                "state": "CANCELLED",
                "pid": pid,
                "pgid": pgids[0] if pgids else job_record.get("pgid"),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            tmp = status_file.with_name(f"{status_file.name}.cancel.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            tmp.replace(status_file)
        return {
            "job_id": job_record["job_id"],
            "previous_state": prev_state,
            "state": "CANCELLED",
            "signal_sent": sig_sent,
        }
