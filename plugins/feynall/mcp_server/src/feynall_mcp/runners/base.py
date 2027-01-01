"""Abstract base runner and shared log progress parser for HEP compute tools."""

from __future__ import annotations

import abc
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Sequence

JobState = Literal["QUEUED", "STAGING", "RUNNING", "WAITING_LICENSE", "PULLING", "SUCCEEDED", "FAILED", "CANCELLED", "DRY_RUN"]


@dataclass
class JobSubmissionResult:
    """Returned immediately by ExecutionRunner.submit."""

    job_id: str
    state: JobState
    target_type: str
    staged_dir: str
    command_preview: str
    pid: int | None = None
    pgid: int | None = None
    remote_id: str | None = None
    status_file: str | None = None
    failure_reason: str | None = None
    error_summary: str | None = None


@dataclass
class JobStatusResult:
    """Returned by ExecutionRunner.poll_status (non-blocking)."""

    job_id: str
    state: JobState
    exit_code: int | None = None
    elapsed_sec: float | None = None
    progress: dict[str, Any] = field(default_factory=dict)
    resource_usage: dict[str, Any] = field(default_factory=dict)
    error_summary: str | None = None
    failure_reason: str | None = None
    memory_mb: float | None = None


@dataclass
class LogChunkResult:
    """Bounded log tail returned by ExecutionRunner.read_logs."""

    job_id: str
    stream: str
    lines: list[str]
    truncated: bool = False
    total_bytes: int = 0


@dataclass
class FetchResult:
    """Result of pulling completed artifacts back into the local workspace."""

    job_id: str
    fetched_files: list[str]
    checksums_ok: bool
    summary_json: dict[str, Any] | None = None


def parse_tool_progress(stage: str, lines: Sequence[str]) -> dict[str, Any]:
    """Extract lightweight progress indicators from the tail of Kira/FIRE/SubTropica/AMFlow logs."""
    if not lines:
        return {"phase": stage, "detail": "No log output yet"}

    tail_text = "\n".join(lines[-80:])

    # Kira progress patterns
    if "kira" in stage:
        ff_probes = re.findall(r"(?:FireFly|probe|prime)\D*(\d+)", tail_text, re.IGNORECASE)
        if "Back substitution" in tail_text or "back substitution" in tail_text:
            return {"phase": "back_substitution", "detail": "Kira back-substitution running"}
        if "Triangular" in tail_text or "triangular" in tail_text:
            return {"phase": "triangular", "detail": "Kira forward elimination / triangular system"}
        if ff_probes:
            return {"phase": "firefly", "detail": f"Kira FireFly probe #{ff_probes[-1]}"}
        if "Generate" in tail_text or "seeding" in tail_text.lower():
            return {"phase": "seeding", "detail": "Kira generating IBP equations"}

    # FIRE7 progress patterns
    if "fire" in stage:
        m = re.findall(r"Sector\s+(\d+)\s*/\s*(\d+)", tail_text, re.IGNORECASE)
        if m:
            cur, tot = int(m[-1][0]), int(m[-1][1])
            pct = round(100.0 * cur / max(tot, 1), 1)
            return {"phase": "sector_reduction", "detail": f"FIRE sector {cur}/{tot}", "pct": pct}

    # SubTropica progress patterns
    if "subtropica" in stage:
        m = re.findall(r"face\s+(\d+)\s*(?:/|of)\s*(\d+)", tail_text, re.IGNORECASE)
        if m:
            cur, tot = int(m[-1][0]), int(m[-1][1])
            pct = round(100.0 * cur / max(tot, 1), 1)
            return {"phase": "tropical_faces", "detail": f"SubTropica integrating face {cur}/{tot}", "pct": pct}
        if "HyperFLINT" in tail_text:
            return {"phase": "hyperflint", "detail": "SubTropica running HyperFLINT C++ integrator"}
        if "polymake" in tail_text.lower() or "polytope" in tail_text.lower():
            return {"phase": "newton_polytope", "detail": "SubTropica computing Newton polytope via polymake"}

    # AMFlow progress patterns
    if "amflow" in stage:
        m = re.findall(r"(?:eps|sample|point)\s*[:#]?\s*(\d+)\s*/\s*(\d+)", tail_text, re.IGNORECASE)
        if m:
            cur, tot = int(m[-1][0]), int(m[-1][1])
            pct = round(100.0 * cur / max(tot, 1), 1)
            return {"phase": "eps_sampling", "detail": f"AMFlow sample {cur}/{tot}", "pct": pct}
        if "DESolver" in tail_text or "differential equation" in tail_text.lower():
            return {"phase": "ode_solver", "detail": "AMFlow solving differential equations"}

    last_nonempty = next((ln.strip() for ln in reversed(lines) if ln.strip()), "")
    return {"phase": stage, "detail": last_nonempty[:160] or "Running"}


class ExecutionRunner(abc.ABC):
    """Unified execution interface across local, WSL2, SSH, and Slurm backends."""

    def __init__(self, profile: dict[str, Any]) -> None:
        self.profile = profile

    @abc.abstractmethod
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
        """Stage inputs and launch job detached (or return preview when dry_run=True)."""

    @abc.abstractmethod
    def poll_status(self, job_record: dict[str, Any]) -> JobStatusResult:
        """Check job status without blocking."""

    @abc.abstractmethod
    def read_logs(
        self,
        job_record: dict[str, Any],
        *,
        stream: Literal["stdout", "stderr", "tool"] = "stdout",
        tail_lines: int = 80,
    ) -> LogChunkResult:
        """Read bounded tail of stdout/stderr/tool logs."""

    @abc.abstractmethod
    def fetch_outputs(
        self,
        job_record: dict[str, Any],
        dest_dir: Path,
        *,
        include_scratch: bool = False,
    ) -> FetchResult:
        """Pull completed outputs into workspace dest_dir and verify checksums."""

    @abc.abstractmethod
    def cancel(self, job_record: dict[str, Any]) -> dict[str, Any]:
        """Terminate running or queued job cleanly."""
