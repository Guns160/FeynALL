"""Execution runners for local, WSL2, remote SSH, and Slurm backends."""

from __future__ import annotations

from feynall_mcp.runners.base import (
    ExecutionRunner,
    FetchResult,
    JobStatusResult,
    JobSubmissionResult,
    LogChunkResult,
    parse_tool_progress,
)
from feynall_mcp.runners.local import LocalRunner
from feynall_mcp.runners.slurm import SlurmRunner
from feynall_mcp.runners.ssh import SSHRunner
from feynall_mcp.runners.wsl2 import WSL2Runner


def get_runner(profile: dict) -> ExecutionRunner:
    """Factory returning the appropriate ExecutionRunner for a compute profile."""
    ptype = profile.get("type", "local")
    if ptype == "local":
        return LocalRunner(profile)
    if ptype == "wsl2":
        return WSL2Runner(profile)
    if ptype == "ssh":
        return SSHRunner(profile)
    if ptype == "slurm":
        return SlurmRunner(profile)
    raise ValueError(f"Unsupported profile type: {ptype!r}")


__all__ = [
    "ExecutionRunner",
    "FetchResult",
    "JobStatusResult",
    "JobSubmissionResult",
    "LocalRunner",
    "LogChunkResult",
    "SSHRunner",
    "SlurmRunner",
    "WSL2Runner",
    "get_runner",
    "parse_tool_progress",
]
