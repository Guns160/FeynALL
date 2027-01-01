"""Persistent SQLite job ledger, non-blocking async compute orchestration, and bounded wolfram_eval_quick."""

from __future__ import annotations

import json
import os
import platform
import select
import shutil
import signal
import sqlite3
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from feynall_mcp.doctor import (
    _run_isolated_subprocess,
    augmented_search_path,
    discover_wolfram_candidates,
    is_wolframscript_segfault,
    resolve_direct_wolfram_kernel,
    wolfram_launcher_kind,
)
from feynall_mcp.encoding import (
    normalize_posix_path,
    resolve_data_dir,
    validate_identifier,
    validate_workspace_path,
)
from feynall_mcp.profiles import resolve_profile_for_stage
from feynall_mcp.runners import get_runner
from feynall_mcp.runners.local import auto_extras_env

_TERMINAL_STATES = frozenset({"SUCCEEDED", "FAILED", "CANCELLED", "DRY_RUN"})
_STAGE_OUTPUT_DIR = {
    "feynrules": "01_model",
    "feynarts": "02_diagrams",
    "feyncalc": "03_amplitude",
    "ibp_kira": "04_ibp",
    "ibp_fire": "04_ibp",
    "ibp_blade": "04_ibp",
    "subtropica": "05_analytic",
    "amflow": "05_numeric",
    "amflow_cpp": "05_numeric",
    "pysecdec_aux": "05_numeric",
    "assemble": "06_report",
    "physics_invariants": "06_report",
    "custom_wl": "06_report",
}


def _db_path(workspace_dir: Path) -> Path:
    db = workspace_dir / ".feynall" / "jobs.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    return db


def _connect_db(workspace_dir: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path(workspace_dir))
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS jobs (
            job_id TEXT PRIMARY KEY,
            stage TEXT NOT NULL,
            profile TEXT NOT NULL,
            target_type TEXT NOT NULL,
            state TEXT NOT NULL,
            entry_script TEXT NOT NULL,
            staged_dir TEXT NOT NULL,
            status_file TEXT,
            pid INTEGER,
            pgid INTEGER,
            remote_id TEXT,
            command_preview TEXT,
            output_files_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            error_summary TEXT,
            failure_reason TEXT,
            memory_mb REAL
        )
        """
    )
    existing_cols = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}
    if "failure_reason" not in existing_cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN failure_reason TEXT")
    if "memory_mb" not in existing_cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN memory_mb REAL")
    conn.commit()
    return conn


def _global_index_path() -> Path:
    return resolve_data_dir() / "registry_index.json"


def register_workspace_index(workspace_id: str, workspace_dir: Path) -> None:
    """Record workspace_id -> workspace_dir mapping for MCP resources."""
    idx_path = _global_index_path()
    data: dict[str, Any] = {"workspaces": {}, "jobs": {}}
    if idx_path.exists():
        try:
            data = json.loads(idx_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    data.setdefault("workspaces", {})[workspace_id] = normalize_posix_path(workspace_dir)
    idx_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def register_job_index(job_id: str, workspace_dir: Path) -> None:
    """Record job_id -> workspace_dir mapping so feynall://jobs/{job_id} resolves globally."""
    idx_path = _global_index_path()
    data: dict[str, Any] = {"workspaces": {}, "jobs": {}}
    if idx_path.exists():
        try:
            data = json.loads(idx_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    data.setdefault("jobs", {})[job_id] = normalize_posix_path(workspace_dir)
    idx_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def lookup_workspace_by_id(workspace_id: str) -> Path | None:
    idx_path = _global_index_path()
    if not idx_path.exists():
        return None
    data = json.loads(idx_path.read_text(encoding="utf-8"))
    ws = (data.get("workspaces") or {}).get(workspace_id)
    return Path(ws) if ws else None


def lookup_job_workspace(job_id: str) -> Path | None:
    idx_path = _global_index_path()
    if not idx_path.exists():
        return None
    data = json.loads(idx_path.read_text(encoding="utf-8"))
    ws = (data.get("jobs") or {}).get(job_id)
    return Path(ws) if ws else None


def get_job_record(workspace_dir: Path, job_id: str) -> dict[str, Any]:
    validate_identifier(job_id, "job_id")
    with _connect_db(workspace_dir) as conn:
        row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        if row is None:
            raise KeyError(f"Job {job_id!r} not found in workspace {workspace_dir}")
        rec = dict(row)
        rec["output_files"] = json.loads(rec.pop("output_files_json") or "[]")
        return rec


def list_jobs(workspace_dir: Path, limit: int = 50) -> list[dict[str, Any]]:
    with _connect_db(workspace_dir) as conn:
        rows = conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            rec = dict(r)
            rec["output_files"] = json.loads(rec.pop("output_files_json") or "[]")
            out.append(rec)
        return out


def submit_job(
    *,
    workspace_dir: str | Path,
    stage: str,
    entry_script_or_config: str | Path,
    profile: str | None = None,
    resources: dict[str, Any] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Stage inputs, launch detached compute job, record in SQLite ledger, and return immediately."""
    validate_identifier(stage, "stage")
    ws = Path(workspace_dir).expanduser().resolve()
    entry_path = validate_workspace_path(entry_script_or_config, ws, write=False)
    if not entry_path.exists():
        raise FileNotFoundError(f"Entry script or config does not exist: {entry_path}")

    prof_name, prof_cfg = resolve_profile_for_stage(stage, explicit_profile=profile, workspace_dir=ws)
    runner = get_runner(prof_cfg)

    job_id = f"{stage}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    validate_identifier(job_id, "job_id")

    sub = runner.submit(
        job_id=job_id,
        stage=stage,
        entry_path=entry_path,
        workspace_dir=ws,
        stage_input_dir=entry_path.parent,
        resources=resources,
        dry_run=dry_run,
    )

    now = datetime.now(timezone.utc).isoformat()
    with _connect_db(ws) as conn:
        conn.execute(
            """
            INSERT INTO jobs (
                job_id, stage, profile, target_type, state, entry_script,
                staged_dir, status_file, pid, pgid, remote_id,
                command_preview, output_files_json, created_at, updated_at,
                error_summary, failure_reason, memory_mb
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sub.job_id,
                stage,
                prof_name,
                sub.target_type,
                sub.state,
                normalize_posix_path(entry_path),
                sub.staged_dir,
                sub.status_file,
                sub.pid,
                sub.pgid,
                sub.remote_id,
                sub.command_preview,
                "[]",
                now,
                now,
                sub.error_summary,
                sub.failure_reason,
                None,
            ),
        )
        conn.commit()
    register_job_index(sub.job_id, ws)

    result: dict[str, Any] = {
        "job_id": sub.job_id,
        "state": sub.state,
        "profile": prof_name,
        "target_type": sub.target_type,
        "remote_id": sub.remote_id,
        "staged_dir": sub.staged_dir,
        "script_path": normalize_posix_path(entry_path),
        "command_preview": sub.command_preview,
    }
    if sub.failure_reason is not None:
        result["failure_reason"] = sub.failure_reason
    if sub.error_summary is not None:
        result["error_summary"] = sub.error_summary
    return result


def _wait_for_local_supervisor(pid: int | None, timeout: float) -> bool:
    """Wait for the detached supervisor to exit on Linux, without reaping it.

    It writes the terminal status just before exiting. A pidfd works even
    when another MCP process submitted the job. Fall back to portable
    polling if the kernel or sandbox doesn't support process descriptors.
    """
    if not pid or timeout <= 0 or not hasattr(os, "pidfd_open"):
        return False
    try:
        fd = os.pidfd_open(pid)
        try:
            poller = select.poll()
            poller.register(fd, select.POLLIN)
            poller.poll(timeout * 1000)
        finally:
            os.close(fd)
    except ProcessLookupError:
        # The supervisor exited between the initial status read and pidfd_open.
        return True
    except OSError:
        return False
    return True


def poll_job_status(
    *,
    workspace_dir: str | Path,
    job_id: str,
    wait_seconds: int = 0,
) -> dict[str, Any]:
    """Non-blocking job status poll (with capped <=25s short-poll)."""
    ws = Path(workspace_dir).expanduser().resolve()
    rec = get_job_record(ws, job_id)
    capped_wait = max(0, min(int(wait_seconds), 25))

    if rec["state"] in _TERMINAL_STATES:
        usage = {"profile": rec["profile"], "target_type": rec["target_type"]}
        exit_code = None
        # The database persists state, while the local supervisor also records
        # an exit code and seat retries. Keep those visible on later polls.
        if rec["target_type"] == "local" and rec.get("status_file"):
            try:
                final = json.loads(Path(rec["status_file"]).read_bytes())
            except (OSError, ValueError):
                final = {}
            if isinstance(final, dict) and final.get("state") == rec["state"]:
                exit_code = final.get("exit_code")
                for key in ("license_retries_attempted", "license_retry_max"):
                    if type(final.get(key)) is int:
                        usage[key] = final[key]
        return {
            "job_id": job_id,
            "state": rec["state"],
            "elapsed_sec": None,
            "progress": {"phase": rec["stage"], "detail": f"Job in terminal state {rec['state']}"},
            "resource_usage": usage,
            "exit_code": exit_code,
            "output_files": rec["output_files"],
            "error_summary": rec["error_summary"],
            "failure_reason": rec.get("failure_reason"),
            "memory_mb": rec.get("memory_mb"),
        }

    _, prof_cfg = resolve_profile_for_stage(rec["stage"], explicit_profile=rec["profile"], workspace_dir=ws)
    runner = get_runner(prof_cfg)

    deadline = time.monotonic() + capped_wait
    status_res = runner.poll_status(rec)
    if (
        capped_wait and rec["target_type"] == "local" and status_res.state not in _TERMINAL_STATES
        and _wait_for_local_supervisor(rec["pid"], deadline - time.monotonic())
    ):
        status_res = runner.poll_status(rec)
    # Avoid half a second of fixed latency for newly launched local jobs.
    # Remote polling may itself launch SSH/WSL commands, so keep its cadence.
    new_local = rec["target_type"] == "local" and (status_res.elapsed_sec or 0) < 0.5
    delay = 0.05 if new_local else 0.5
    while status_res.state not in _TERMINAL_STATES:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(delay, remaining))
        status_res = runner.poll_status(rec)
        delay = min(delay * 2, 0.5)

    now = datetime.now(timezone.utc).isoformat()
    with _connect_db(ws) as conn:
        conn.execute(
            "UPDATE jobs SET state = ?, updated_at = ?, error_summary = ?, failure_reason = ?, memory_mb = ? WHERE job_id = ?",
            (
                status_res.state,
                now,
                status_res.error_summary,
                status_res.failure_reason,
                status_res.memory_mb,
                job_id,
            ),
        )
        conn.commit()

    return {
        "job_id": job_id,
        "state": status_res.state,
        "exit_code": status_res.exit_code,
        "elapsed_sec": status_res.elapsed_sec,
        "progress": status_res.progress,
        "resource_usage": status_res.resource_usage,
        "output_files": rec["output_files"],
        "error_summary": status_res.error_summary,
        "failure_reason": status_res.failure_reason,
        "memory_mb": status_res.memory_mb,
    }


def get_job_logs(
    *,
    workspace_dir: str | Path,
    job_id: str,
    stream: Literal["stdout", "stderr", "tool"] = "stdout",
    tail_lines: int = 80,
) -> dict[str, Any]:
    """Fetch bounded tail of stdout/stderr/tool logs from local, WSL2, or SSH/Slurm."""
    ws = Path(workspace_dir).expanduser().resolve()
    rec = get_job_record(ws, job_id)
    _, prof_cfg = resolve_profile_for_stage(rec["stage"], explicit_profile=rec["profile"], workspace_dir=ws)
    runner = get_runner(prof_cfg)
    chunk = runner.read_logs(rec, stream=stream, tail_lines=tail_lines)
    return {
        "job_id": chunk.job_id,
        "stream": chunk.stream,
        "lines": chunk.lines,
        "truncated": chunk.truncated,
        "total_bytes": chunk.total_bytes,
    }


def fetch_job_outputs(
    *,
    workspace_dir: str | Path,
    job_id: str,
    include_scratch: bool = False,
) -> dict[str, Any]:
    """Pull outputs from staged_dir back into the local workspace stage directory."""
    ws = Path(workspace_dir).expanduser().resolve()
    rec = get_job_record(ws, job_id)
    _, prof_cfg = resolve_profile_for_stage(rec["stage"], explicit_profile=rec["profile"], workspace_dir=ws)
    runner = get_runner(prof_cfg)

    stage_sub = _STAGE_OUTPUT_DIR.get(rec["stage"], "outputs")
    dest_dir = validate_workspace_path(ws / stage_sub / "outputs" / job_id, ws, write=True)
    res = runner.fetch_outputs(rec, dest_dir, include_scratch=include_scratch)

    now = datetime.now(timezone.utc).isoformat()
    with _connect_db(ws) as conn:
        conn.execute(
            "UPDATE jobs SET output_files_json = ?, updated_at = ? WHERE job_id = ?",
            (json.dumps(res.fetched_files), now, job_id),
        )
        conn.commit()

    return {
        "job_id": res.job_id,
        "dest_dir": normalize_posix_path(dest_dir),
        "fetched_files": res.fetched_files,
        "checksums_ok": res.checksums_ok,
        "summary_json": res.summary_json,
    }


def cancel_job(*, workspace_dir: str | Path, job_id: str) -> dict[str, Any]:
    """Cancel a running/queued job cleanly and update the SQLite ledger."""
    ws = Path(workspace_dir).expanduser().resolve()
    rec = get_job_record(ws, job_id)
    _, prof_cfg = resolve_profile_for_stage(rec["stage"], explicit_profile=rec["profile"], workspace_dir=ws)
    runner = get_runner(prof_cfg)
    res = runner.cancel(rec)

    now = datetime.now(timezone.utc).isoformat()
    with _connect_db(ws) as conn:
        conn.execute(
            "UPDATE jobs SET state = 'CANCELLED', failure_reason = 'cancelled', updated_at = ? WHERE job_id = ?",
            (now, job_id),
        )
        conn.commit()
    return res


def run_wolfram_eval_quick(
    *,
    workspace_dir: str | Path,
    code: str | None = None,
    script_path: str | Path | None = None,
    profile: str | None = None,
    timeout_sec: int = 30,
) -> dict[str, Any]:
    """Execute bounded (<=60s) Wolfram Language code/script and always save reproducible .wl copy."""
    if not code and not script_path:
        raise ValueError("Either 'code' or 'script_path' must be provided.")
    ws = Path(workspace_dir).expanduser().resolve()
    capped_timeout = max(1, min(int(timeout_sec), 60))

    if script_path is not None:
        wl_file = validate_workspace_path(script_path, ws, write=False)
        if not wl_file.exists():
            raise FileNotFoundError(f"Wolfram script not found: {wl_file}")
    else:
        quick_dir = validate_workspace_path(ws / ".feynall" / "quick_evals", ws, write=True)
        quick_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        wl_file = quick_dir / f"quick_{stamp}_{uuid.uuid4().hex[:6]}.wl"
        body = '$CharacterEncoding = "UTF-8";\n' + (code or "") + "\n"
        wl_file.write_text(body, encoding="utf-8")

    _, prof_cfg = resolve_profile_for_stage("custom_wl", explicit_profile=profile, workspace_dir=ws)
    search_path = augmented_search_path()
    ws_bin = prof_cfg.get("wolframscript", "auto")
    if not ws_bin or ws_bin == "auto":
        cands = discover_wolfram_candidates(search_path=search_path)
        if not cands:
            return {
                "exit_code": 127,
                "stdout": "",
                "messages": ["No local Mathematica / Wolfram Engine installation found. Run env_doctor()."],
                "timing_sec": 0.0,
                "saved_script_path": normalize_posix_path(wl_file),
            }
        ws_bin = cands[0]["path"]
        kind = cands[0]["kind"]
    else:
        kind = wolfram_launcher_kind(ws_bin)

    argv = (
        [ws_bin, "-file", str(wl_file)]
        if kind == "wolframscript"
        else [ws_bin, "-noinit", "-noprompt", "-script", str(wl_file)]
    )
    env = dict(os.environ)
    env["PATH"] = search_path
    env.update(auto_extras_env(prof_cfg.get("tools") or {}, search_path))
    env["PYTHONUTF8"] = "1"

    t0 = time.monotonic()
    rc, stdout, stderr, timed_out = _run_isolated_subprocess(
        argv,
        cwd=ws,
        env=env,
        timeout_sec=capped_timeout,
    )
    messages = [ln for ln in stderr.splitlines() if ln.strip()]

    # Linux/POSIX wolframscript 1.13 can intermittently SIGSEGV (exit 139 / -11) over MathLink.
    # Automatically retry once with a direct kernel binary (-noinit -noprompt -script).
    if (
        not timed_out
        and kind == "wolframscript"
        and platform.system().lower() != "windows"
        and is_wolframscript_segfault(rc, stdout, stderr)
    ):
        kernel = resolve_direct_wolfram_kernel(ws_bin, env=env)
        if kernel:
            elapsed_so_far = time.monotonic() - t0
            retry_timeout = max(
                1.0,
                min(
                    float(capped_timeout),
                    max(float(capped_timeout) - elapsed_so_far, min(float(capped_timeout), 30.0)),
                ),
            )
            retry_argv = [kernel, "-noinit", "-noprompt", "-script", str(wl_file)]
            rc2, stdout2, stderr2, timed_out2 = _run_isolated_subprocess(
                retry_argv,
                cwd=ws,
                env=env,
                timeout_sec=retry_timeout,
            )
            note = (
                f"wolframscript exited with SIGSEGV (code {rc}); "
                f"retried directly with {kernel} -noinit -noprompt -script."
            )
            rc = rc2
            stdout = stdout2
            timed_out = timed_out2
            messages = [note] + [ln for ln in stderr2.splitlines() if ln.strip()]
        else:
            messages.append(
                f"wolframscript exited with SIGSEGV (code {rc}) and no direct WolframKernel/wolfram/math binary was found for fallback."
            )

    elapsed = round(time.monotonic() - t0, 3)
    if timed_out:
        messages.append(
            f"wolfram_eval_quick timed out after {capped_timeout}s. Use submit_job() for long computations."
        )
        return {
            "exit_code": 124,
            "stdout": stdout,
            "messages": messages,
            "timing_sec": elapsed,
            "saved_script_path": normalize_posix_path(wl_file),
        }

    return {
        "exit_code": rc,
        "stdout": stdout,
        "messages": messages,
        "timing_sec": elapsed,
        "saved_script_path": normalize_posix_path(wl_file),
    }
