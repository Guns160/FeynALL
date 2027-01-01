"""Windows -> WSL2 execution runner staging Kira/FIRE7/SubTropica/AMFlow onto native ext4."""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import tarfile
import io
from pathlib import Path
from typing import Any, Literal

from feynall_mcp.encoding import normalize_posix_path, validate_identifier
from feynall_mcp.runners.base import (
    ExecutionRunner,
    FetchResult,
    JobStatusResult,
    JobSubmissionResult,
    LogChunkResult,
    parse_tool_progress,
)


def _wsl_argv(distro: str, bash_cmd: str) -> list[str]:
    validate_identifier(distro, "wsl_distro")
    return ["wsl.exe", "-d", distro, "--", "bash", "-lc", bash_cmd]


def _build_wsl_tool_cmd(stage: str, entry_name: str, profile: dict[str, Any], resources: dict[str, Any]) -> str:
    tools = profile.get("tools", {}) or {}
    threads = int(resources.get("threads", profile.get("max_threads", 4)))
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
        env_parts: list[str] = []
        if tools.get("amflow_cli"):
            env_parts.append(f"FEYNALL_AMFLOW_CLI={shlex.quote(str(tools['amflow_cli']))}")
        if tools.get("kira"):
            env_parts.append(f"FEYNALL_KIRA_EXECUTABLE={shlex.quote(str(tools['kira']))}")
        if tools.get("fermat"):
            env_parts.append(f"FERMATPATH={shlex.quote(str(tools['fermat']))}")
        env_prefix = (" ".join(env_parts) + " ") if env_parts else ""
        return f"{env_prefix}{py} {q_entry}"
    ws = shlex.quote(str(tools.get("wolframscript", "wolframscript")))
    return f"{ws} -file {q_entry}"


class WSL2Runner(ExecutionRunner):
    """Run Linux-only HEP tools (Kira, FIRE7, polymake, AMFlow) inside WSL2 native ext4."""

    def _distro(self) -> str:
        distro = str(self.profile.get("distro", "Ubuntu"))
        return validate_identifier(distro, "wsl_distro")

    def _remote_run_dir(self, job_id: str) -> str:
        validate_identifier(job_id, "job_id")
        base = str(self.profile.get("scratch_root", "~/.feynall/runs")).rstrip("/")
        # Enforce native ext4 path, never slow/broken-locking /mnt/* 9P mounts
        if base.startswith("/mnt/"):
            raise ValueError(
                f"WSL2 scratch_root must reside on native ext4 (e.g. ~/.feynall/runs), not {base!r}"
            )
        return f"{base}/{job_id}"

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
        distro = self._distro()
        run_dir = self._remote_run_dir(job_id)
        tool_cmd = _build_wsl_tool_cmd(stage, entry_path.name, self.profile, resources or {})
        preview = f"wsl.exe -d {distro} -- (cd {run_dir}/work && {tool_cmd})"

        if dry_run:
            return JobSubmissionResult(
                job_id=job_id,
                state="DRY_RUN",
                target_type="wsl2",
                staged_dir=run_dir,
                command_preview=preview,
                status_file=f"{run_dir}/status.json",
            )

        if not shutil.which("wsl.exe"):
            raise RuntimeError("wsl.exe is not available on this host.")

        # Stream tar.gz of stage_input_dir into WSL2 native ext4 (handles Unicode Windows paths cleanly!)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            if stage_input_dir.exists() and stage_input_dir.is_dir():
                for item in stage_input_dir.rglob("*"):
                    if item.is_file():
                        tf.add(item, arcname=normalize_posix_path(item.relative_to(stage_input_dir)))
            else:
                tf.add(entry_path, arcname=entry_path.name)

        prep_cmd = f"mkdir -p {run_dir}/work {run_dir}/logs && tar -xzf - -C {run_dir}/work"
        subprocess.run(_wsl_argv(distro, prep_cmd), input=buf.getvalue(), check=True)

        wrapper = (
            "#!/usr/bin/env bash\n"
            "set -uo pipefail\n"
            f"RUN_DIR={run_dir}\n"
            'STATUS_FILE="$RUN_DIR/status.json"\n'
            'STARTED=$(date -u +"%Y-%m-%dT%H:%M:%SZ")\n'
            'write_status() { printf \'{"job_id":"%s","state":"%s","pid":%s,"started_at":"%s","updated_at":"%s","exit_code":%s}\\n\' '
            f'"{job_id}" "$1" "$$" "$STARTED" "$(date -u +"%Y-%m-%dT%H:%M:%SZ")" "$2" > "$STATUS_FILE.tmp" && mv "$STATUS_FILE.tmp" "$STATUS_FILE"; }}\n'
            'write_status "RUNNING" "null"\n'
            'export PATH="$HOME/.feynall/bin:$HOME/.local/bin:$PATH"\n'
            'cd "$RUN_DIR/work"\n'
            f"{tool_cmd} >\"$RUN_DIR/logs/stdout.log\" 2>\"$RUN_DIR/logs/stderr.log\"\n"
            "RC=$?\n"
            'if [ "$RC" -eq 0 ]; then write_status "SUCCEEDED" "0"; else write_status "FAILED" "$RC"; fi\n'
            "exit $RC\n"
        )
        subprocess.run(
            _wsl_argv(distro, f"cat > {run_dir}/run_wrapper.sh && chmod +x {run_dir}/run_wrapper.sh"),
            input=wrapper.encode("utf-8"),
            check=True,
        )

        launch = subprocess.run(
            _wsl_argv(distro, f"nohup setsid {run_dir}/run_wrapper.sh </dev/null >/dev/null 2>&1 & echo $!"),
            capture_output=True,
            text=True,
            check=True,
        )
        pid = int(launch.stdout.strip().splitlines()[-1]) if launch.stdout.strip() else None
        return JobSubmissionResult(
            job_id=job_id,
            state="RUNNING",
            target_type="wsl2",
            staged_dir=run_dir,
            command_preview=preview,
            pid=pid,
            pgid=pid,
            status_file=f"{run_dir}/status.json",
        )

    def poll_status(self, job_record: dict[str, Any]) -> JobStatusResult:
        distro = self._distro()
        run_dir = job_record["staged_dir"]
        proc = subprocess.run(
            _wsl_argv(distro, f"cat {run_dir}/status.json 2>/dev/null || true"),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        data: dict[str, Any] = {}
        if proc.stdout.strip():
            try:
                data = json.loads(proc.stdout)
            except json.JSONDecodeError:
                pass
        state = data.get("state", job_record.get("state", "RUNNING"))
        pid = data.get("pid") or job_record.get("pid")
        if state == "RUNNING" and pid:
            alive = subprocess.run(_wsl_argv(distro, f"kill -0 {int(pid)} 2>/dev/null"), check=False)
            if alive.returncode != 0:
                state = "FAILED"
        logs = self.read_logs(job_record, stream="stdout", tail_lines=40).lines
        return JobStatusResult(
            job_id=job_record["job_id"],
            state=state,
            exit_code=data.get("exit_code"),
            progress=parse_tool_progress(job_record.get("stage", ""), logs),
            resource_usage={"distro": distro, "pid": pid},
        )

    def read_logs(
        self,
        job_record: dict[str, Any],
        *,
        stream: Literal["stdout", "stderr", "tool"] = "stdout",
        tail_lines: int = 80,
    ) -> LogChunkResult:
        distro = self._distro()
        run_dir = job_record["staged_dir"]
        limit = max(1, min(tail_lines, 500))
        fname = "stderr.log" if stream == "stderr" else "stdout.log"
        proc = subprocess.run(
            _wsl_argv(distro, f"tail -n {limit} {run_dir}/logs/{fname} 2>/dev/null || true"),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        lines = proc.stdout.splitlines()
        return LogChunkResult(job_id=job_record["job_id"], stream=stream, lines=lines, total_bytes=len(proc.stdout))

    def fetch_outputs(
        self,
        job_record: dict[str, Any],
        dest_dir: Path,
        *,
        include_scratch: bool = False,
    ) -> FetchResult:
        distro = self._distro()
        run_dir = job_record["staged_dir"]
        dest_dir.mkdir(parents=True, exist_ok=True)
        excl = "" if include_scratch else "--exclude='tmp' --exclude='ff_save' --exclude='*.db' --exclude='*.kch'"
        proc = subprocess.run(
            _wsl_argv(distro, f"tar -czf - {excl} -C {run_dir}/work ."),
            capture_output=True,
            check=True,
        )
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
        distro = self._distro()
        pid = job_record.get("pid")
        if pid:
            subprocess.run(_wsl_argv(distro, f"kill -TERM -{int(pid)} 2>/dev/null || kill -TERM {int(pid)} 2>/dev/null || true"), check=False)
        return {"job_id": job_record["job_id"], "previous_state": job_record.get("state", "UNKNOWN"), "state": "CANCELLED", "signal_sent": "SIGTERM"}
