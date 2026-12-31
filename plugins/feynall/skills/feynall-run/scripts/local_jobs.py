"""Dispatch isolated local jobs, keeping the workspace ledger single-writer."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

from feynall_mcp import server

DEFAULT_TIMEOUT_SEC = 2400
_TERMINAL = {"SUCCEEDED", "FAILED", "CANCELLED"}


def run_jobs(
    ws: Path,
    requests: list[tuple[str, Path, dict[str, Any]]],
    jobs: list[dict[str, Any]],
    *,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
) -> list[Path]:
    """Submit independent stages together and return verified outputs in submission order."""
    if type(timeout_sec) is not int or timeout_sec <= 0:
        raise ValueError("timeout_sec must be a positive integer")
    pending: dict[str, float] = {}
    stages: dict[str, str] = {}
    outputs: dict[str, Path] = {}
    records: dict[str, dict[str, Any]] = {}
    start = len(jobs)
    try:
        # submit_job is already asynchronous. Keep submission, SQLite polling
        # and jobs.json writes on one thread, with a separate scratch dir per job.
        for stage, entry, resources in requests:
            submission = server.submit_job(str(ws), stage, str(entry), profile="local", resources=resources)
            jid = submission["job_id"]
            pending[jid] = time.monotonic() + timeout_sec
            stages[jid] = stage
            print(f"[pipeline] {stage}: {entry.name} ({jid})", flush=True)

        while pending:
            for jid in list(pending):
                remaining = min(pending.values()) - time.monotonic()
                wait = min(1 if len(pending) > 1 else 15, max(0, int(remaining)))
                ticket = {"workspace_dir": str(ws), "job_id": jid}
                state = server.job_status(**ticket, wait_seconds=wait)["state"]
                if state not in _TERMINAL:
                    if time.monotonic() >= pending[jid]:
                        raise TimeoutError(f"Job timed out after {timeout_sec}s: {jid}")
                    if not wait:
                        time.sleep(0.05)
                    continue
                del pending[jid]
                fetched = server.job_fetch_outputs(**ticket)
                dest = Path(fetched["dest_dir"])
                records[jid] = {
                    "id": jid, "stage": stages[jid], "state": state, "path": str(dest.relative_to(ws)),
                    "checksums_ok": fetched["checksums_ok"],
                }
                jobs[start:] = [records[key] for key in stages if key in records]
                (ws / "jobs.json").write_text(json.dumps(jobs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                if state != "SUCCEEDED" or not fetched["checksums_ok"]:
                    tail = server.job_logs(**ticket, tail_lines=25)
                    raise RuntimeError(f"Stage {stages[jid]} failed: {records[jid]}\n{tail}")
                outputs[jid] = dest
    finally:
        # A failed submission, interruption, timeout or bad checksum must not
        # leave the other backend running or cancel an unrelated kernel.
        for jid in pending:
            try:
                if server.job_status(str(ws), jid, wait_seconds=0)["state"] in _TERMINAL:
                    continue
            except Exception as exc:
                print(f"[pipeline] Could not check {jid} before cancellation: {exc}", file=sys.stderr)
            try:
                server.job_cancel(str(ws), jid)
            except Exception as exc:
                print(f"[pipeline] Could not clean up {jid}: {exc}", file=sys.stderr)
    return [outputs[jid] for jid in stages]


def run_job(
    ws: Path, entry: Path, jobs: list[dict[str, Any]], resources: dict[str, Any] | None = None,
    *, stage: str = "custom_wl", timeout_sec: int = DEFAULT_TIMEOUT_SEC, threads: int = 1,
) -> Path:
    settings = resources or {"threads": threads, "stage_inputs": True}
    return run_jobs(ws, [(stage, entry, settings)], jobs, timeout_sec=timeout_sec)[0]
