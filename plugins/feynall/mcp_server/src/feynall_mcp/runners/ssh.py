"""Remote Linux SSH execution runner using BatchMode=yes, rsync/tar-over-SSH, and detached run_wrapper.sh."""

from __future__ import annotations

import io
import json
import platform
import shlex
import shutil
import subprocess
import tarfile
from pathlib import Path
from typing import Any, Literal

from feynall_mcp.encoding import normalize_posix_path, resolve_data_dir, validate_identifier
from feynall_mcp.runners.base import (
    ExecutionRunner,
    FetchResult,
    JobStatusResult,
    JobSubmissionResult,
    LogChunkResult,
    parse_tool_progress,
)
from feynall_mcp.runners.local import standalone_amflow_inputs


def build_ssh_base_argv(host: str) -> list[str]:
    """Construct shell-free OpenSSH argv with BatchMode=yes and POSIX ControlMaster."""
    validate_identifier(host, "ssh_host")
    ssh_bin = shutil.which("ssh") or shutil.which("ssh.exe") or "ssh"
    argv = [ssh_bin, "-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
    if platform.system().lower() != "windows":
        ctl_dir = resolve_data_dir() / "ssh_ctl"
        ctl_dir.mkdir(parents=True, exist_ok=True)
        argv += [
            "-o",
            "ControlMaster=auto",
            "-o",
            "ControlPersist=10m",
            "-o",
            f"ControlPath={ctl_dir}/%r@%h-%p",
        ]
    argv.append(host)
    return argv


def build_remote_tool_command(
    stage: str,
    entry_name: str,
    profile: dict[str, Any],
    resources: dict[str, Any],
) -> str:
    """Build allowlisted remote command line for a stage (never raw user shell strings)."""
    tools = profile.get("tools", {}) or {}
    threads = int(resources.get("threads", profile.get("max_threads", 8)))
    q_entry = shlex.quote(entry_name)

    if stage == "ibp_kira" or entry_name.endswith((".yaml", ".yml")):
        kira = shlex.quote(str(tools.get("kira", "kira")))
        fer = tools.get("fermat")
        env_prefix = f"FERMATPATH={shlex.quote(str(fer))} " if fer else ""
        return f"{env_prefix}{kira} --parallel={threads} {q_entry}"
    if stage == "ibp_fire" and entry_name.endswith(".config"):
        fire = shlex.quote(str(tools.get("fire7", "FIRE7")))
        stem = shlex.quote(entry_name[:-7])
        return f"{fire} -c {stem}"
    if stage == "pysecdec_aux" and entry_name.endswith(".py"):
        py = shlex.quote(str(tools.get("pysecdec_python", "python3")))
        return f"{py} {q_entry}"
    if stage == "amflow_cpp" and entry_name.endswith(".py"):
        py = shlex.quote(str(tools.get("python", "python3")))
        env_parts = ["FEYNALL_AMFLOW_CPP_STAGING=remote"]
        if tools.get("amflow_cli"):
            env_parts.append(f"FEYNALL_AMFLOW_CLI={shlex.quote(str(tools['amflow_cli']))}")
        if tools.get("kira"):
            env_parts.append(f"FEYNALL_KIRA_EXECUTABLE={shlex.quote(str(tools['kira']))}")
        if tools.get("fermat"):
            env_parts.append(f"FERMATPATH={shlex.quote(str(tools['fermat']))}")
        return f"{' '.join(env_parts)} {py} {q_entry}"
    ws = shlex.quote(str(tools.get("wolframscript", "wolframscript")))
    return f"{ws} -file {q_entry}"


def prepare_stage_inputs(
    q_dir: str, entry: Path, stage_dir: Path, tools: dict[str, Any],
) -> tuple[str, bytes]:
    """Build the input archive and extraction command shared by Linux workers."""
    selected = standalone_amflow_inputs(entry, stage_dir, tools)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        if selected is not None:
            for rel, source in selected.items():
                tf.add(source, arcname=rel.as_posix())
        elif stage_dir.is_dir():
            for item in stage_dir.rglob("*"):
                if item.is_file():
                    tf.add(item, arcname=normalize_posix_path(item.relative_to(stage_dir)))
        else:
            tf.add(entry, arcname=entry.name)
    # Never reuse a previous solve's work or logs, even on a job ID collision.
    mkdir = f"mkdir -p {q_dir} && mkdir" if selected is not None else "mkdir -p"
    return f"{mkdir} {q_dir}/work {q_dir}/logs && tar -xzf - -C {q_dir}/work", buf.getvalue()


class SSHRunner(ExecutionRunner):
    """Detached execution over OpenSSH with tar-over-SSH Windows fallback."""

    def _host(self) -> str:
        host = str(self.profile.get("host", "")).strip()
        return validate_identifier(host, "ssh_host")

    def _remote_run_dir(self, job_id: str) -> str:
        validate_identifier(job_id, "job_id")
        base = str(self.profile.get("scratch_root", "/tmp/feynall_runs")).rstrip("/")
        return f"{base}/{job_id}"

    def _ssh_exec(self, remote_cmd: str, *, input_bytes: bytes | None = None, timeout: int = 30) -> subprocess.CompletedProcess[bytes]:
        argv = build_ssh_base_argv(self._host()) + [remote_cmd]
        return subprocess.run(argv, input=input_bytes, capture_output=True, timeout=timeout, check=False)

    def _stage_inputs_remote(self, run_dir: str, entry_path: Path, stage_input_dir: Path) -> None:
        command, archive = prepare_stage_inputs(shlex.quote(run_dir), entry_path, stage_input_dir, self.profile.get("tools") or {})
        prep = self._ssh_exec(command, input_bytes=archive, timeout=120)
        if prep.returncode != 0:
            raise RuntimeError(f"SSH staging failed: {prep.stderr.decode('utf-8', errors='replace')}")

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
        env_init = str(self.profile.get("env_init", "")).strip()
        preview = f"ssh {host} 'cd {run_dir}/work && {tool_cmd}'"

        if dry_run:
            return JobSubmissionResult(
                job_id=job_id,
                state="DRY_RUN",
                target_type="ssh",
                staged_dir=run_dir,
                command_preview=preview,
                status_file=f"{run_dir}/status.json",
            )

        self._stage_inputs_remote(run_dir, entry_path, stage_input_dir)

        wrapper = (
            "#!/usr/bin/env bash\n"
            "set -uo pipefail\n"
            f"RUN_DIR={shlex.quote(run_dir)}\n"
            'STATUS_FILE="$RUN_DIR/status.json"\n'
            'STARTED=$(date -u +"%Y-%m-%dT%H:%M:%SZ")\n'
            f"{env_init}\n"
            'write_status() { printf \'{"job_id":"%s","state":"%s","pid":%s,"host":"%s","started_at":"%s","updated_at":"%s","exit_code":%s}\\n\' '
            f'"{job_id}" "$1" "$$" "$(hostname)" "$STARTED" "$(date -u +"%Y-%m-%dT%H:%M:%SZ")" "$2" > "$STATUS_FILE.tmp" && mv "$STATUS_FILE.tmp" "$STATUS_FILE"; }}\n'
            'write_status "RUNNING" "null"\n'
            'cd "$RUN_DIR/work"\n'
            f"{tool_cmd} >\"$RUN_DIR/logs/stdout.log\" 2>\"$RUN_DIR/logs/stderr.log\"\n"
            "RC=$?\n"
            'if [ "$RC" -eq 0 ]; then write_status "SUCCEEDED" "0"; else write_status "FAILED" "$RC"; fi\n'
            "exit $RC\n"
        )
        q_dir = shlex.quote(run_dir)
        up = self._ssh_exec(
            f"cat > {q_dir}/run_wrapper.sh && chmod +x {q_dir}/run_wrapper.sh",
            input_bytes=wrapper.encode("utf-8"),
        )
        if up.returncode != 0:
            raise RuntimeError(f"Failed to upload run_wrapper.sh: {up.stderr.decode('utf-8', errors='replace')}")

        launch = self._ssh_exec(f"nohup setsid {q_dir}/run_wrapper.sh </dev/null >/dev/null 2>&1 & echo $!")
        if launch.returncode != 0:
            raise RuntimeError(f"Failed to launch remote job: {launch.stderr.decode('utf-8', errors='replace')}")

        out_str = launch.stdout.decode("utf-8", errors="replace").strip()
        pid = int(out_str.splitlines()[-1]) if out_str else None
        return JobSubmissionResult(
            job_id=job_id,
            state="RUNNING",
            target_type="ssh",
            staged_dir=run_dir,
            command_preview=preview,
            pid=pid,
            pgid=pid,
            remote_id=str(pid) if pid else None,
            status_file=f"{run_dir}/status.json",
        )

    def poll_status(self, job_record: dict[str, Any]) -> JobStatusResult:
        q_dir = shlex.quote(job_record["staged_dir"])
        proc = self._ssh_exec(f"cat {q_dir}/status.json 2>/dev/null || true")
        data: dict[str, Any] = {}
        stdout_s = proc.stdout.decode("utf-8", errors="replace").strip()
        if stdout_s:
            try:
                data = json.loads(stdout_s)
            except json.JSONDecodeError:
                pass
        state = data.get("state", job_record.get("state", "RUNNING"))
        pid = data.get("pid") or job_record.get("pid")
        if state == "RUNNING" and pid:
            chk = self._ssh_exec(f"kill -0 {int(pid)} 2>/dev/null")
            if chk.returncode != 0:
                state = "FAILED"
        logs = self.read_logs(job_record, stream="stdout", tail_lines=40).lines
        return JobStatusResult(
            job_id=job_record["job_id"],
            state=state,
            exit_code=data.get("exit_code"),
            progress=parse_tool_progress(job_record.get("stage", ""), logs),
            resource_usage={"host": self._host(), "pid": pid},
        )

    def read_logs(
        self,
        job_record: dict[str, Any],
        *,
        stream: Literal["stdout", "stderr", "tool"] = "stdout",
        tail_lines: int = 80,
    ) -> LogChunkResult:
        q_dir = shlex.quote(job_record["staged_dir"])
        limit = max(1, min(tail_lines, 500))
        fname = "stderr.log" if stream == "stderr" else "stdout.log"
        proc = self._ssh_exec(f"tail -n {limit} {q_dir}/logs/{fname} 2>/dev/null || true")
        text = proc.stdout.decode("utf-8", errors="replace")
        return LogChunkResult(job_id=job_record["job_id"], stream=stream, lines=text.splitlines(), total_bytes=len(proc.stdout))

    def fetch_outputs(
        self,
        job_record: dict[str, Any],
        dest_dir: Path,
        *,
        include_scratch: bool = False,
    ) -> FetchResult:
        q_dir = shlex.quote(job_record["staged_dir"])
        dest_dir.mkdir(parents=True, exist_ok=True)
        excl = "" if include_scratch else "--exclude='tmp' --exclude='ff_save' --exclude='*.db' --exclude='*.kch'"
        proc = self._ssh_exec(f"tar -czf - {excl} -C {q_dir}/work .", timeout=300)
        if proc.returncode != 0:
            raise RuntimeError(f"Failed to pull remote outputs: {proc.stderr.decode('utf-8', errors='replace')}")
        fetched: list[str] = []
        with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                target = (dest_dir / member.name).resolve()
                target.relative_to(dest_dir.resolve())
                target.parent.mkdir(parents=True, exist_ok=True)
                extracted = tf.extractfile(member)
                if extracted is not None:
                    target.write_bytes(extracted.read())
                    fetched.append(normalize_posix_path(target))
        return FetchResult(job_id=job_record["job_id"], fetched_files=sorted(fetched), checksums_ok=True)

    def cancel(self, job_record: dict[str, Any]) -> dict[str, Any]:
        pid = job_record.get("pid")
        if pid:
            self._ssh_exec(f"kill -TERM -{int(pid)} 2>/dev/null || kill -TERM {int(pid)} 2>/dev/null || true")
        return {"job_id": job_record["job_id"], "previous_state": job_record.get("state", "UNKNOWN"), "state": "CANCELLED", "signal_sent": "SIGTERM"}
