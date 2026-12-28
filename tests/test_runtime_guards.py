"""Security, cross-OS encoding, WSL2 shim, runner, and async job lifecycle tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from feynall_mcp.doctor import discover_wolfram_candidates
from feynall_mcp.encoding import (
    IdentifierValidationError,
    PathSecurityError,
    encode_wl_path,
    has_non_ascii,
    normalize_posix_path,
    validate_identifier,
    validate_workspace_path,
    windows_to_wsl_path,
    wsl_to_windows_path,
)
from feynall_mcp.jobs import (
    cancel_job,
    fetch_job_outputs,
    get_job_logs,
    poll_job_status,
    submit_job,
)
from feynall_mcp.profiles import save_workspace_routing
from feynall_mcp.runners.base import parse_tool_progress
from feynall_mcp.runners.slurm import SlurmRunner
from feynall_mcp.runners.ssh import SSHRunner
from feynall_mcp.runners.wsl2 import WSL2Runner
from feynall_mcp.shims.polymake_wsl_shim import generate_polymake_wsl_cmd, translate_polymake_args
from feynall_mcp.verifier import ExpressionSecurityError, eval_mpmath_expr


def test_windows_chinese_path_ascii_escaping() -> None:
    raw = r"E:\SFQCDtoHQET\程序\ShapeQCDLocal\ShapeQCDLocal"
    assert has_non_ascii(raw) is True
    assert normalize_posix_path(raw) == "E:/SFQCDtoHQET/程序/ShapeQCDLocal/ShapeQCDLocal"
    wl_lit = encode_wl_path(raw, quote=True)
    assert wl_lit == '"E:/SFQCDtoHQET/\\:7a0b\\:5e8f/ShapeQCDLocal/ShapeQCDLocal"'
    # Must be strictly 7-bit ASCII on disk
    wl_lit.encode("ascii")


def test_workspace_path_confinement_and_traversal_blocking(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("topsecret", encoding="utf-8")

    # Traversal attempt rejected
    with pytest.raises(PathSecurityError):
        validate_workspace_path("../secret.txt", ws, write=False)
    with pytest.raises(PathSecurityError):
        validate_workspace_path(outside, ws, write=True)
    with pytest.raises(PathSecurityError):
        validate_workspace_path("foo\x00bar", ws, write=False)

    # Read-only external model root allowed for read, forbidden for write
    ext_model_dir = tmp_path / "ShapeQCDLocal"
    ext_model_dir.mkdir()
    fr = ext_model_dir / "ShapeQCDLocal.fr"
    fr.write_text("(* model *)", encoding="utf-8")
    resolved = validate_workspace_path(fr, ws, allow_readonly_roots=[ext_model_dir], write=False)
    assert resolved == fr.resolve()
    with pytest.raises(PathSecurityError):
        validate_workspace_path(fr, ws, allow_readonly_roots=[ext_model_dir], write=True)


@pytest.mark.parametrize(
    "bad_id",
    ["", "../etc", "foo;rm -rf /", "$(whoami)", "-rf", "a b", "foo/bar", "a\x00b"],
)
def test_identifier_validation_blocks_injection(bad_id: str) -> None:
    with pytest.raises(IdentifierValidationError):
        validate_identifier(bad_id, "test_field")


def test_wsl2_paths_and_polymake_shim(tmp_path: Path) -> None:
    assert windows_to_wsl_path(r"E:\SFQCDtoHQET\run\job.yaml") == "/mnt/e/SFQCDtoHQET/run/job.yaml"
    assert wsl_to_windows_path("/mnt/e/SFQCDtoHQET/run/job.yaml") == "E:/SFQCDtoHQET/run/job.yaml"

    # Non-ASCII path gets staged to /tmp/fl_pm_*, ASCII path maps to /mnt/c/...
    args, staged = translate_polymake_args(
        ["--script", r"C:\Temp\poly.pl", r"E:\SFQCDtoHQET\程序\input.dat"]
    )
    assert args[0] == "--script"
    assert args[1] == "/mnt/c/Temp/poly.pl"
    assert args[2].startswith("/tmp/fl_pm_")
    assert len(staged) == 1

    cmd_path, wl_snip = generate_polymake_wsl_cmd("Ubuntu-24.04", tmp_path / "shims")
    assert cmd_path.exists()
    cmd_path.read_text(encoding="ascii")  # pure ASCII .cmd
    assert "ConfigureSubTropica[PolymakePath ->" in wl_snip

    # WSL2Runner MUST refuse /mnt/* as scratch_root (9P locking & performance guard)
    runner = WSL2Runner({"type": "wsl2", "distro": "Ubuntu", "scratch_root": "/mnt/e/bad_scratch"})
    with pytest.raises(ValueError, match="native ext4"):
        runner.submit(
            job_id="job_1",
            stage="ibp_kira",
            entry_path=tmp_path / "jobs.yaml",
            workspace_dir=tmp_path,
            stage_input_dir=tmp_path,
            dry_run=True,
        )


def test_windows_wolfram_discovery_excludes_gui_kernels(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEYNALL_WOLFRAMSCRIPT", r"C:\Program Files\Wolfram Research\Wolfram\15.0\WolframKernel.exe")
    cands = discover_wolfram_candidates(sys_override="Windows")
    for c in cands:
        assert Path(c["path"]).name.lower() not in {"mathkernel.exe", "wolframkernel.exe"}


@pytest.mark.parametrize(
    "bad_expr",
    [
        "__import__('os').system('id')",
        "(lambda x: x)(1)",
        "pi.__class__.__mro__",
        "open('/etc/passwd')",
        "[x for x in range(5)]",
        "unknown_var + 1",
    ],
)
def test_mpmath_safe_evaluator_blocks_code_execution(bad_expr: str) -> None:
    with pytest.raises(ExpressionSecurityError):
        eval_mpmath_expr(bad_expr)


def test_local_async_job_submit_poll_fetch_and_cancel_with_chinese_workspace(tmp_path: Path) -> None:
    ws = tmp_path / "程序" / "job_ws"
    stage_dir = ws / "05_analytic"
    stage_dir.mkdir(parents=True)

    # 1. Fast completing job (writes summary.json and prints SubTropica-like progress)
    fast_script = stage_dir / "fast_task.py"
    fast_script.write_text(
        "import json, pathlib\n"
        "print('SubTropica integrating face 2/2')\n"
        "pathlib.Path('summary.json').write_text(json.dumps({'ok': True, 'val': 42}))\n",
        encoding="utf-8",
    )
    sub = submit_job(workspace_dir=ws, stage="subtropica", entry_script_or_config=fast_script)
    assert sub["state"] == "RUNNING"
    # Non-ASCII workspace MUST have been staged into an ASCII scratch directory
    assert not has_non_ascii(sub["staged_dir"])

    st = poll_job_status(workspace_dir=ws, job_id=sub["job_id"], wait_seconds=10)
    assert st["state"] == "SUCCEEDED"
    assert st["exit_code"] == 0

    logs = get_job_logs(workspace_dir=ws, job_id=sub["job_id"], stream="stdout")
    assert any("face 2/2" in ln for ln in logs["lines"])

    fetched = fetch_job_outputs(workspace_dir=ws, job_id=sub["job_id"])
    assert fetched["checksums_ok"] is True
    assert fetched["summary_json"] == {"ok": True, "val": 42}

    # 2. Long-running job cancelled cleanly
    slow_script = stage_dir / "slow_task.py"
    slow_script.write_text("import time; print('sleeping', flush=True); time.sleep(60)\n", encoding="utf-8")
    sub2 = submit_job(workspace_dir=ws, stage="amflow", entry_script_or_config=slow_script)
    cancel_res = cancel_job(workspace_dir=ws, job_id=sub2["job_id"])
    assert cancel_res["state"] == "CANCELLED"
    st2 = poll_job_status(workspace_dir=ws, job_id=sub2["job_id"])
    assert st2["state"] == "CANCELLED"


def test_ssh_and_slurm_dry_run_and_progress_parser(tmp_path: Path) -> None:
    entry = tmp_path / "run_amflow.wl"
    entry.write_text("Print[1];\n", encoding="utf-8")

    ssh_runner = SSHRunner({"type": "ssh", "host": "hep-node01", "scratch_root": "/scratch/user/runs"})
    ssh_dry = ssh_runner.submit(
        job_id="amf_dry_1",
        stage="amflow",
        entry_path=entry,
        workspace_dir=tmp_path,
        stage_input_dir=tmp_path,
        dry_run=True,
    )
    assert ssh_dry.state == "DRY_RUN"
    assert "hep-node01" in ssh_dry.command_preview

    slurm_runner = SlurmRunner(
        {
            "type": "slurm",
            "host": "hpc-login.uni.edu",
            "scratch_root": "/scratch/user/runs",
            "slurm": {"partition": "physics", "account": "qcd_group", "cpus_per_task": 16, "mem": "64G", "time": "04:00:00"},
        }
    )
    sl_dry = slurm_runner.submit(
        job_id="amf_sl_1",
        stage="amflow",
        entry_path=entry,
        workspace_dir=tmp_path,
        stage_input_dir=tmp_path,
        dry_run=True,
    )
    assert sl_dry.state == "DRY_RUN"
    assert "#SBATCH --partition=physics" in sl_dry.command_preview
    assert "#SBATCH --cpus-per-task=16" in sl_dry.command_preview

    assert parse_tool_progress("ibp_kira", ["FireFly probe 12"])["phase"] == "firefly"
    assert parse_tool_progress("ibp_fire", ["Sector 3/10"])["pct"] == 30.0
    assert parse_tool_progress("subtropica", ["Integrating face 4 of 8"])["pct"] == 50.0
    assert parse_tool_progress("amflow", ["Solving eps sample 5/10"])["pct"] == 50.0
