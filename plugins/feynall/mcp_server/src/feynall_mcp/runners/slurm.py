"""Remote Slurm HPC cluster runner built atop SSH transport (sbatch, squeue/sacct, scancel)."""

from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any, Literal

from feynall_mcp.encoding import validate_identifier
from feynall_mcp.runners.base import (
    JobStatusResult,
    JobSubmissionResult,
    LogChunkResult,
    parse_tool_progress,
)
from feynall_mcp.runners.ssh import SSHRunner, build_remote_tool_command

_SLURM_STATE_MAP: dict[str, str] = {
    "PENDING": "QUEUED",
    "CONFIGURING": "QUEUED",
    "RUNNING": "RUNNING",
    "COMPLETING": "RUNNING",
    "COMPLETED": "SUCCEEDED",
    "FAILED": "FAILED",
    "TIMEOUT": "FAILED",
    "OUT_OF_MEMORY": "FAILED",
    "NODE_FAIL": "FAILED",
    "CANCELLED": "CANCELLED",
}


class SlurmRunner(SSHRunner):
    """Submit, monitor, and cancel detached HPC jobs via Slurm over OpenSSH."""

    def _render_sbatch(self, job_id: str, run_dir: str, tool_cmd: str, resources: dict[str, Any]) -> str:
        sl = dict(self.profile.get("slurm", {}) or {})
        partition = str(resources.get("partition") or sl.get("partition", "standard"))
        account = str(resources.get("account") or sl.get("account", "")).strip()
        cpus = int(resources.get("threads") or sl.get("cpus_per_task", 8))
        mem = str(resources.get("mem") or (f"{resources['mem_gb']}G" if "mem_gb" in resources else sl.get("mem", "32G")))
        walltime = str(resources.get("walltime") or sl.get("time", "04:00:00"))
        modules = list(sl.get("modules", []))
        extra_sbatch = list(sl.get("extra_sbatch", []))
        env_init = str(self.profile.get("env_init", "")).strip()

        validate_identifier(partition, "slurm_partition")
        if account:
            validate_identifier(account, "slurm_account")

        lines = [
            "#!/usr/bin/env bash",
            f"#SBATCH --job-name=feynall_{job_id}",
            f"#SBATCH --partition={partition}",
            f"#SBATCH --cpus-per-task={cpus}",
            f"#SBATCH --mem={mem}",
            f"#SBATCH --time={walltime}",
            f"#SBATCH --output={run_dir}/logs/stdout.log",
            f"#SBATCH --error={run_dir}/logs/stderr.log",
        ]
        if account:
            lines.append(f"#SBATCH --account={account}")
        for extra in extra_sbatch:
            lines.append(f"#SBATCH {extra}")
        lines.append("")
        lines.append("set -uo pipefail")
        for mod in modules:
            lines.append(f"module load {shlex.quote(str(mod))}")
        if env_init:
            lines.append(env_init)
        lines += [
            f"RUN_DIR={shlex.quote(run_dir)}",
            'STATUS_FILE="$RUN_DIR/status.json"',
            'STARTED=$(date -u +"%Y-%m-%dT%H:%M:%SZ")',
            'write_status() { printf \'{"job_id":"%s","state":"%s","slurm_job_id":"%s","started_at":"%s","updated_at":"%s","exit_code":%s}\\n\' '
            f'"{job_id}" "$1" "${{SLURM_JOB_ID:-}}" "$STARTED" "$(date -u +"%Y-%m-%dT%H:%M:%SZ")" "$2" > "$STATUS_FILE.tmp" && mv "$STATUS_FILE.tmp" "$STATUS_FILE"; }}',
            'write_status "RUNNING" "null"',
            'cd "$RUN_DIR/work"',
            tool_cmd,
            "RC=$?",
            'if [ "$RC" -eq 0 ]; then write_status "SUCCEEDED" "0"; else write_status "FAILED" "$RC"; fi',
            "exit $RC",
        ]
        return "\n".join(lines) + "\n"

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
        host = self._host()
        run_dir = self._remote_run_dir(job_id)
        tool_cmd = build_remote_tool_command(stage, entry_path.name, self.profile, resources or {})
        sbatch_text = self._render_sbatch(job_id, run_dir, tool_cmd, resources or {})
        preview = f"ssh {host} 'sbatch --parsable {run_dir}/job.sbatch'  # {tool_cmd}"

        if dry_run:
            return JobSubmissionResult(
                job_id=job_id,
                state="DRY_RUN",
                target_type="slurm",
                staged_dir=run_dir,
                command_preview=preview + "\n---\n" + sbatch_text,
                status_file=f"{run_dir}/status.json",
            )

        self._stage_inputs_remote(run_dir, entry_path, stage_input_dir)
        q_dir = shlex.quote(run_dir)
        up = self._ssh_exec(f"cat > {q_dir}/job.sbatch", input_bytes=sbatch_text.encode("utf-8"))
        if up.returncode != 0:
            raise RuntimeError(f"Failed to upload job.sbatch: {up.stderr.decode('utf-8', errors='replace')}")

        sub = self._ssh_exec(f"sbatch --parsable {q_dir}/job.sbatch")
        if sub.returncode != 0:
            raise RuntimeError(f"sbatch submission failed: {sub.stderr.decode('utf-8', errors='replace')}")

        slurm_id = sub.stdout.decode("utf-8", errors="replace").strip().split(";")[0]
        validate_identifier(slurm_id, "slurm_job_id")
        return JobSubmissionResult(
            job_id=job_id,
            state="QUEUED",
            target_type="slurm",
            staged_dir=run_dir,
            command_preview=preview,
            remote_id=slurm_id,
            status_file=f"{run_dir}/status.json",
        )

    def poll_status(self, job_record: dict[str, Any]) -> JobStatusResult:
        slurm_id = str(job_record.get("remote_id") or "")
        state = job_record.get("state", "QUEUED")
        resource_usage: dict[str, Any] = {"host": self._host(), "slurm_job_id": slurm_id}
        exit_code: int | None = None

        if slurm_id:
            validate_identifier(slurm_id, "slurm_job_id")
            sq = self._ssh_exec(f'squeue -j {shlex.quote(slurm_id)} -h -o "%T|%M|%R" 2>/dev/null || true')
            sq_out = sq.stdout.decode("utf-8", errors="replace").strip()
            if sq_out:
                parts = sq_out.splitlines()[0].split("|")
                raw_state = parts[0].strip().split()[0]
                state = _SLURM_STATE_MAP.get(raw_state, "RUNNING")
                resource_usage["slurm_state"] = raw_state
                if len(parts) > 1:
                    resource_usage["slurm_elapsed"] = parts[1].strip()
                if len(parts) > 2:
                    resource_usage["slurm_reason_or_node"] = parts[2].strip()
            else:
                sa = self._ssh_exec(
                    f'sacct -j {shlex.quote(slurm_id)} --format=State,ExitCode,Elapsed,MaxRSS --parsable2 -n 2>/dev/null | head -n 1 || true'
                )
                sa_out = sa.stdout.decode("utf-8", errors="replace").strip()
                if sa_out:
                    parts = sa_out.split("|")
                    raw_state = parts[0].strip().split()[0]
                    state = _SLURM_STATE_MAP.get(raw_state, "FAILED")
                    resource_usage["slurm_state"] = raw_state
                    if len(parts) > 1 and ":" in parts[1]:
                        try:
                            exit_code = int(parts[1].split(":")[0])
                        except ValueError:
                            pass
                    if len(parts) > 2:
                        resource_usage["slurm_elapsed"] = parts[2]
                    if len(parts) > 3:
                        resource_usage["max_rss"] = parts[3]

        logs = self.read_logs(job_record, stream="stdout", tail_lines=40).lines
        return JobStatusResult(
            job_id=job_record["job_id"],
            state=state,
            exit_code=exit_code,
            progress=parse_tool_progress(job_record.get("stage", ""), logs),
            resource_usage=resource_usage,
        )

    def cancel(self, job_record: dict[str, Any]) -> dict[str, Any]:
        slurm_id = str(job_record.get("remote_id") or "")
        if slurm_id:
            validate_identifier(slurm_id, "slurm_job_id")
            self._ssh_exec(f"scancel {shlex.quote(slurm_id)}")
        return {
            "job_id": job_record["job_id"],
            "previous_state": job_record.get("state", "UNKNOWN"),
            "state": "CANCELLED",
            "signal_sent": f"scancel {slurm_id}",
        }
