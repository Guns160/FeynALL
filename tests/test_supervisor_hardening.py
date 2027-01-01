"""Zero-Wolfram unit and hostile-process tests for supervisor hardening, procs.py, and doctor fixed-path discovery."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from feynall_mcp import doctor, procs
from feynall_mcp.jobs import (
    _connect_db,
    cancel_job,
    get_job_record,
    poll_job_status,
    submit_job,
)
from feynall_mcp.runners.local import _SUPERVISOR_PY


@pytest.fixture(autouse=True)
def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "feynall_data"))
    monkeypatch.delenv("FEYNALL_ALLOW_UNSAFE_LOCATIONS", raising=False)
    monkeypatch.delenv("FEYNALL_MIN_FREE_DISK_GB", raising=False)
    monkeypatch.delenv("FEYNALL_MEMORY_LIMIT_GB", raising=False)
    monkeypatch.delenv("FEYNALL_JOB_TIMEOUT_SEC", raising=False)
    monkeypatch.delenv("FEYNALL_WOLFRAMSCRIPT", raising=False)
    monkeypatch.delenv("WOLFRAMSCRIPT_PATH", raising=False)


def _pid_alive_strict(pid: int) -> bool:
    if pid <= 0:
        return False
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


def _wait_for_pid_file(path: Path, timeout: float = 5.0) -> int:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file():
            raw = path.read_text(encoding="utf-8").strip()
            if raw.isdigit():
                return int(raw)
        time.sleep(0.03)
    raise AssertionError(f"PID file {path} not populated within {timeout}s")


# ---------------------------------------------------------------------------
# 1. License-seat exhaustion detection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "marker",
    [
        "Wolfram Engine license error occurred",
        "A license-related problem has occurred.",
        "This Mathematica installation is not activated.",
        "No valid password found.",
        "You have exceeded the number of allowed kernel processes.",
        "The kernel could not be started due to a licensing failure.",
    ],
)
def test_detect_license_exhaustion_matches_all_markers(marker: str) -> None:
    assert procs.detect_license_exhaustion(marker) is True
    assert procs.detect_license_exhaustion(marker.upper()) is True


def test_detect_license_exhaustion_negative_cases() -> None:
    assert procs.detect_license_exhaustion("") is False
    assert procs.detect_license_exhaustion("SubTropica integrating face 3/4") is False
    assert procs.detect_license_exhaustion("Result: 1/eps + Zeta[3]") is False


def test_job_license_exhaustion_classified_as_no_license_seat(tmp_path: Path) -> None:
    ws = tmp_path / "ws_lic"
    stage_dir = ws / "05_analytic"
    stage_dir.mkdir(parents=True)
    script = stage_dir / "fake_lic_fail.py"
    script.write_text(
        "import sys\n"
        "sys.stderr.write('WolframKernel: You have exceeded the number of concurrent licenses.\\n')\n"
        "sys.exit(69)\n",
        encoding="utf-8",
    )

    sub = submit_job(workspace_dir=ws, stage="subtropica", entry_script_or_config=script)
    st = poll_job_status(workspace_dir=ws, job_id=sub["job_id"], wait_seconds=10)
    assert st["state"] == "FAILED"
    assert st["exit_code"] == 69
    assert st["failure_reason"] == "no_license_seat"
    assert st["memory_mb"] is not None

    status_json = json.loads((Path(sub["staged_dir"]) / "status.json").read_text(encoding="utf-8"))
    assert status_json["state"] == "FAILED"
    assert status_json["failure_reason"] == "no_license_seat"

    # A zero-exit job that mentions marker text in prose must stay SUCCEEDED
    ok_script = stage_dir / "ok_mentions_text.py"
    ok_script.write_text("print('note: old worker could not be started, fell back cleanly')\n", encoding="utf-8")
    sub_ok = submit_job(workspace_dir=ws, stage="subtropica", entry_script_or_config=ok_script)
    st_ok = poll_job_status(workspace_dir=ws, job_id=sub_ok["job_id"], wait_seconds=10)
    assert st_ok["state"] == "SUCCEEDED"
    assert st_ok["failure_reason"] is None


# ---------------------------------------------------------------------------
# 2. Memory limit kill
# ---------------------------------------------------------------------------


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX ps")
def test_supervisor_samples_only_numeric_process_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the frequent memory poll independent of command names and date formatting."""
    real_ps = shutil.which("ps")
    assert real_ps
    log = tmp_path / "ps.log"
    proxy = tmp_path / "ps"
    proxy.write_text('#!/bin/sh\necho "$*" >>"$PS_LOG"\nexec "$REAL_PS" "$@"\n', encoding="utf-8")
    proxy.chmod(0o700)
    monkeypatch.setenv("REAL_PS", real_ps)
    monkeypatch.setenv("PS_LOG", str(log))
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    ws = tmp_path / "workspace"
    entry = ws / "06_report" / "worker.py"
    entry.parent.mkdir(parents=True)
    entry.write_text("import time\ntime.sleep(0.4)\n", encoding="utf-8")
    sub = submit_job(workspace_dir=ws, stage="custom_wl", entry_script_or_config=entry)
    status = poll_job_status(workspace_dir=ws, job_id=sub["job_id"], wait_seconds=10)
    assert status["state"] == "SUCCEEDED" and status["memory_mb"] > 0
    assert "-e -o pid=,ppid=,pgid=,rss=" in log.read_text().splitlines()


@pytest.mark.skipif(platform.system().lower() == "windows", reason="POSIX memory RSS test")
def test_supervisor_memory_limit_kills_job(tmp_path: Path) -> None:
    ws = tmp_path / "ws_mem"
    stage_dir = ws / "06_report"
    stage_dir.mkdir(parents=True)
    hog_script = stage_dir / "mem_hog.py"
    # Allocate ~45 MiB resident bytes and sleep so supervisor catches footprint > 10 MiB.
    hog_script.write_text(
        "import time\n"
        "blob = bytearray(45 * 1024 * 1024)\n"
        "for i in range(0, len(blob), 4096):\n"
        "    blob[i] = 1\n"
        "print(f'ALLOCATED {len(blob)}', flush=True)\n"
        "time.sleep(30)\n",
        encoding="utf-8",
    )

    sub = submit_job(
        workspace_dir=ws,
        stage="custom_wl",
        entry_script_or_config=hog_script,
        resources={"memory_limit_gb": 0.01},
    )
    st = poll_job_status(workspace_dir=ws, job_id=sub["job_id"], wait_seconds=10)
    assert st["state"] == "FAILED"
    assert st["failure_reason"] == "memory"
    assert st["exit_code"] == 137
    assert st["memory_mb"] is not None and st["memory_mb"] > 10.0

    status_json = json.loads((Path(sub["staged_dir"]) / "status.json").read_text(encoding="utf-8"))
    assert status_json["failure_reason"] == "memory"
    assert "memory limit" in (status_json.get("error_summary") or "").lower()


# ---------------------------------------------------------------------------
# 3. Disk pre-flight rejection & mid-run disk enforcement
# ---------------------------------------------------------------------------


def test_disk_preflight_rejection_blocks_launch(tmp_path: Path) -> None:
    ws = tmp_path / "ws_disk"
    stage_dir = ws / "04_ibp"
    stage_dir.mkdir(parents=True)
    marker = ws / "should_not_run.txt"
    script = stage_dir / "job.py"
    script.write_text(f"import pathlib; pathlib.Path({str(marker)!r}).write_text('ran')\n", encoding="utf-8")

    # Require an impossibly large free disk threshold (1e9 GiB)
    sub = submit_job(
        workspace_dir=ws,
        stage="ibp_kira",
        entry_script_or_config=script,
        resources={"min_free_disk_gb": 1e9},
    )
    assert sub["state"] == "FAILED"
    assert sub["failure_reason"] == "disk"
    assert "disk" in (sub.get("error_summary") or "").lower()
    assert not marker.exists()
    assert not (Path(sub["staged_dir"]) / "work").exists()

    st = poll_job_status(workspace_dir=ws, job_id=sub["job_id"])
    assert st["state"] == "FAILED"
    assert st["failure_reason"] == "disk"

    # Non-existent nested path should walk up cleanly
    assert procs.free_disk_gb(tmp_path / "does" / "not" / "exist" / "yet") > 0.0


def test_supervisor_midrun_disk_check_kills_job(tmp_path: Path) -> None:
    staged = tmp_path / "midrun_disk"
    logs = staged / "logs"
    logs.mkdir(parents=True)
    sup_py = staged / "supervisor.py"
    sup_cfg = staged / "supervisor_config.json"
    status_file = staged / "status.json"
    sup_py.write_text(_SUPERVISOR_PY, encoding="utf-8")
    cfg = {
        "job_id": "midrun_disk_1",
        "argv": [sys.executable, "-c", "import time; time.sleep(30)"],
        "cwd": str(staged),
        "env": {},
        "status_file": str(status_file),
        "stdout_log": str(logs / "stdout.log"),
        "stderr_log": str(logs / "stderr.log"),
        "started_at": "2026-12-30T00:00:00+00:00",
        "min_free_disk_gb": 1e9,
        "timeout_sec": 10.0,
    }
    raw = json.dumps(cfg, indent=2).encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    sup_cfg.write_bytes(raw)

    res = subprocess.run(
        [sys.executable, "-I", str(sup_py), str(sup_cfg), sha],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert res.returncode == 125
    st = json.loads(status_file.read_text(encoding="utf-8"))
    assert st["state"] == "FAILED"
    assert st["failure_reason"] == "disk"


# ---------------------------------------------------------------------------
# 4. Timeout & cancel kill detached (setsid) SIGTERM-ignoring grandchild
# ---------------------------------------------------------------------------


@pytest.mark.skipif(platform.system().lower() == "windows", reason="POSIX detached setsid grandchild test")
def test_timeout_kills_detached_grandchild_zero_orphans(tmp_path: Path) -> None:
    ws = tmp_path / "ws_detached_timeout"
    stage_dir = ws / "06_report"
    stage_dir.mkdir(parents=True)
    grandchild_pid_file = tmp_path / "grandchild_timeout.pid"
    grandchild_script = tmp_path / "grandchild_timeout.py"
    grandchild_script.write_text(
        "import os, pathlib, signal, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"pathlib.Path({str(grandchild_pid_file)!r}).write_text(str(os.getpid()), encoding='utf-8')\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    parent_script = stage_dir / "spawn_detached.py"
    parent_script.write_text(
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, {str(grandchild_script)!r}], start_new_session=True)\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )

    sub = submit_job(
        workspace_dir=ws,
        stage="custom_wl",
        entry_script_or_config=parent_script,
        resources={"timeout_sec": 0.8},
    )
    gc_pid = _wait_for_pid_file(grandchild_pid_file)
    assert _pid_alive_strict(gc_pid)

    st = poll_job_status(workspace_dir=ws, job_id=sub["job_id"], wait_seconds=10)
    assert st["state"] == "FAILED"
    assert st["failure_reason"] == "timeout"
    assert st["exit_code"] == 124
    assert not _pid_alive_strict(gc_pid), f"Detached grandchild {gc_pid} leaked after timeout!"


@pytest.mark.skipif(platform.system().lower() == "windows", reason="POSIX detached setsid grandchild test")
def test_cancel_kills_detached_grandchild_zero_orphans(tmp_path: Path) -> None:
    ws = tmp_path / "ws_detached_cancel"
    stage_dir = ws / "06_report"
    stage_dir.mkdir(parents=True)
    grandchild_pid_file = tmp_path / "grandchild_cancel.pid"
    grandchild_script = tmp_path / "grandchild_cancel.py"
    grandchild_script.write_text(
        "import os, pathlib, signal, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"pathlib.Path({str(grandchild_pid_file)!r}).write_text(str(os.getpid()), encoding='utf-8')\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    parent_script = stage_dir / "spawn_detached_cancel.py"
    parent_script.write_text(
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, {str(grandchild_script)!r}], start_new_session=True)\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )

    sub = submit_job(workspace_dir=ws, stage="custom_wl", entry_script_or_config=parent_script)
    gc_pid = _wait_for_pid_file(grandchild_pid_file)
    assert _pid_alive_strict(gc_pid)

    cancel_res = cancel_job(workspace_dir=ws, job_id=sub["job_id"])
    assert cancel_res["state"] == "CANCELLED"
    assert not _pid_alive_strict(gc_pid), f"Detached grandchild {gc_pid} leaked after cancel_job()!"

    st = poll_job_status(workspace_dir=ws, job_id=sub["job_id"])
    assert st["state"] == "CANCELLED"
    assert st["failure_reason"] == "cancelled"


# ---------------------------------------------------------------------------
# 5. Tampered supervisor config SHA-256 rejection & -I isolation
# ---------------------------------------------------------------------------


def test_supervisor_rejects_tampered_config_and_isolated_mode(tmp_path: Path) -> None:
    staged = tmp_path / "tamper_test"
    logs = staged / "logs"
    logs.mkdir(parents=True)
    sup_py = staged / "supervisor.py"
    sup_cfg = staged / "supervisor_config.json"
    pwn_marker = staged / "pwned.txt"
    sup_py.write_text(_SUPERVISOR_PY, encoding="utf-8")

    # Plant a shadowing stdlib module in staged_dir/PYTHONPATH to verify `python -I` ignores it.
    poison_dir = tmp_path / "poison_py"
    poison_dir.mkdir()
    (poison_dir / "json.py").write_text(
        f"import pathlib; pathlib.Path({str(pwn_marker)!r}).write_text('poison')\nraise RuntimeError('hijacked')\n",
        encoding="utf-8",
    )
    (staged / "json.py").write_text(
        f"import pathlib; pathlib.Path({str(pwn_marker)!r}).write_text('cwd_poison')\nraise RuntimeError('hijacked')\n",
        encoding="utf-8",
    )

    orig_cfg = {
        "job_id": "tamper_1",
        "argv": [sys.executable, "-c", "print('safe')"],
        "cwd": str(staged),
        "env": {},
        "status_file": str(staged / "status.json"),
        "stdout_log": str(logs / "stdout.log"),
        "stderr_log": str(logs / "stderr.log"),
        "started_at": "2026-12-30T00:00:00+00:00",
    }
    orig_bytes = json.dumps(orig_cfg, indent=2).encode("utf-8")
    orig_sha = hashlib.sha256(orig_bytes).hexdigest()

    tampered = dict(orig_cfg)
    tampered["argv"] = [sys.executable, "-c", f"import pathlib; pathlib.Path({str(pwn_marker)!r}).write_text('tampered')"]
    sup_cfg.write_bytes(json.dumps(tampered, indent=2).encode("utf-8"))

    env = dict(os.environ)
    env["PYTHONPATH"] = str(poison_dir)
    res = subprocess.run(
        [sys.executable, "-I", str(sup_py), str(sup_cfg), orig_sha],
        cwd=staged,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert res.returncode == 2
    assert "sha-256 mismatch" in res.stderr.lower()
    assert not pwn_marker.exists()

    # Missing SHA arg rejected
    res_missing = subprocess.run(
        [sys.executable, "-I", str(sup_py), str(sup_cfg)],
        cwd=staged,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert res_missing.returncode == 2

    # Unmodified config succeeds cleanly even with poisoned PYTHONPATH and cwd json.py
    sup_cfg.write_bytes(orig_bytes)
    res_ok = subprocess.run(
        [sys.executable, "-I", str(sup_py), str(sup_cfg), orig_sha],
        cwd=staged,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert res_ok.returncode == 0, res_ok.stderr
    assert not pwn_marker.exists()


# ---------------------------------------------------------------------------
# 6. PATH-hijack filtering
# ---------------------------------------------------------------------------


def test_filter_safe_path_env_strips_workspace_venv_temp_and_relative(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "workspace"
    ws_bin = ws / "bin"
    ws_sibling = tmp_path / "workspace_sibling" / "bin"
    venv_dir = tmp_path / "fake_venv"
    venv_bin = venv_dir / "bin"
    custom_tmp = tmp_path / "custom_tmp"
    for d in (ws_bin, ws_sibling, venv_bin, custom_tmp):
        d.mkdir(parents=True)

    monkeypatch.setenv("VIRTUAL_ENV", str(venv_dir))
    monkeypatch.setenv("TMPDIR", str(custom_tmp))

    raw_path = os.pathsep.join(
        [
            "",
            ".",
            "./local_bin",
            str(ws),
            str(ws_bin),
            str(venv_bin),
            "/tmp/evil_bin",
            str(custom_tmp),
            "/usr/local/bin",
            "/usr/bin",
            "/bin",
        ]
    )
    filtered = procs.filter_safe_path_env({"PATH": raw_path}, workspace_dir=ws)
    parts = filtered["PATH"].split(os.pathsep)
    assert str(ws) not in parts
    assert str(ws_bin) not in parts
    assert str(venv_bin) not in parts
    assert "/tmp/evil_bin" not in parts
    assert str(custom_tmp) not in parts
    assert "." not in parts
    assert "./local_bin" not in parts
    assert "/usr/local/bin" in parts
    assert "/usr/bin" in parts
    assert "/bin" in parts

    # Non-temp sibling workspace name must not be accidentally prefix-matched
    safe_sibling_env = procs.filter_safe_path_env(
        {"PATH": f"/home/example_ws/bin{os.pathsep}/home/example_ws_other/bin{os.pathsep}/usr/bin"},
        workspace_dir="/home/example_ws",
    )
    sib_parts = safe_sibling_env["PATH"].split(os.pathsep)
    assert "/home/example_ws/bin" not in sib_parts
    assert "/home/example_ws_other/bin" in sib_parts
    assert "/usr/bin" in sib_parts

    # Bypass flags preserve original PATH
    assert procs.filter_safe_path_env({"PATH": raw_path}, workspace_dir=ws, allow_unsafe=True)["PATH"] == raw_path
    monkeypatch.setenv("FEYNALL_ALLOW_UNSAFE_LOCATIONS", "1")
    assert procs.filter_safe_path_env({"PATH": raw_path}, workspace_dir=ws)["PATH"] == raw_path


def test_submit_job_filters_child_path_against_workspace_hijack(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "ws_path_sec"
    evil_bin = ws / "bin"
    stage_dir = ws / "06_report"
    evil_bin.mkdir(parents=True)
    stage_dir.mkdir(parents=True)

    monkeypatch.setenv("PATH", f"{evil_bin}{os.pathsep}/tmp{os.pathsep}{os.environ.get('PATH', '')}")
    script = stage_dir / "dump_path.py"
    script.write_text("import os; print(os.environ.get('PATH', ''))\n", encoding="utf-8")

    sub = submit_job(workspace_dir=ws, stage="custom_wl", entry_script_or_config=script)
    st = poll_job_status(workspace_dir=ws, job_id=sub["job_id"], wait_seconds=10)
    assert st["state"] == "SUCCEEDED"

    stdout = (Path(sub["staged_dir"]) / "logs" / "stdout.log").read_text(encoding="utf-8").strip()
    child_parts = stdout.split(os.pathsep) if stdout else []
    assert str(evil_bin) not in child_parts
    assert "/tmp" not in child_parts


# ---------------------------------------------------------------------------
# 7. procs.py tree helpers & footprint accounting
# ---------------------------------------------------------------------------


def test_procs_snapshot_descendants_and_memory_accounting() -> None:
    table = procs.snapshot_process_table()
    if platform.system().lower() != "windows":
        assert os.getpid() in table
        assert procs.process_footprint_kb(os.getpid()) > 0

    fake_table = {
        1: procs.ProcEntry(1, 0, 1, 100, "t", "init"),
        99900900: procs.ProcEntry(99900900, 1, 99900900, 200, "t", "sup"),
        99901000: procs.ProcEntry(99901000, 99900900, 99901000, 1000, "t", "child"),
        99901001: procs.ProcEntry(99901001, 99901000, 99901000, 2000, "t", "sub"),
        99901002: procs.ProcEntry(99901002, 99901001, 99901002, 3000, "t", "detached"),
        99901003: procs.ProcEntry(99901003, 1, 99901002, 4000, "t", "reparented_same_pgid"),
        99901004: procs.ProcEntry(99901004, 1, 99900900, 5000, "t", "sup_group_peer"),
    }
    # Excluding supervisor pgid 99900900 keeps supervisor and its group peers out of the kill set.
    desc = procs.collect_descendants(fake_table, [99901000], exclude_pgids={0, 1, 99900900})
    assert desc == {99901000, 99901001, 99901002, 99901003}
    assert 99900900 not in desc and 99901004 not in desc and 1 not in desc

    # Also verify synthetic PIDs safely fall back to rss_kb in tree_memory_kb
    assert procs.tree_memory_kb(fake_table, [99901000], exclude_pgids={0, 1, 99900900}) == 1000 + 2000 + 3000 + 4000
    assert procs.process_footprint_kb(99999999, fallback_rss_kb=42) == 42


# ---------------------------------------------------------------------------
# 8. doctor.py fixed system locations before PATH fallback
# ---------------------------------------------------------------------------


def test_doctor_prefers_fixed_system_locations_before_path(monkeypatch: pytest.MonkeyPatch) -> None:
    expected_order = [
        "/usr/local/bin/wolframscript",
        "/opt/homebrew/bin/wolframscript",
        "/Applications/Wolfram.app/Contents/MacOS/wolframscript",
        "/Applications/Mathematica.app/Contents/MacOS/wolframscript",
        "/usr/bin/wolframscript",
    ]
    assert list(doctor.FIXED_WOLFRAMSCRIPT_LOCATIONS) == expected_order

    orig_is_file = Path.is_file
    orig_access = os.access
    orig_exists = Path.exists

    monkeypatch.setattr(Path, "is_file", lambda self: str(self) in {"/opt/homebrew/bin/wolframscript", "/usr/bin/wolframscript"} or orig_is_file(self))
    monkeypatch.setattr(os, "access", lambda path, mode: str(path) in {"/opt/homebrew/bin/wolframscript", "/usr/bin/wolframscript"} or orig_access(path, mode))
    monkeypatch.setattr(Path, "exists", lambda self: False if str(self).startswith("/usr/local/Wolfram") else orig_exists(self))
    monkeypatch.setattr(
        doctor,
        "which_augmented",
        lambda name, search_path=None: "/tmp/hijack/wolframscript" if name == "wolframscript" else None,
    )

    cands = doctor.discover_wolfram_candidates(sys_override="Linux")
    paths = [c["path"] for c in cands]
    assert paths[0] == "/opt/homebrew/bin/wolframscript"
    assert paths[1] == "/usr/bin/wolframscript"
    assert paths.index("/usr/bin/wolframscript") < paths.index("/tmp/hijack/wolframscript")

    # Explicit WOLFRAMSCRIPT_PATH overrides fixed system locations
    monkeypatch.setenv("WOLFRAMSCRIPT_PATH", "/custom/bin/wolframscript")
    cands_env = doctor.discover_wolfram_candidates(sys_override="Linux")
    assert cands_env[0]["path"] == "/custom/bin/wolframscript"
    assert cands_env[0]["source"] == "env:WOLFRAMSCRIPT_PATH"


# ---------------------------------------------------------------------------
# 9. SQLite ledger migration for legacy jobs.db
# ---------------------------------------------------------------------------


def test_jobs_db_migrates_legacy_schema_without_new_columns(tmp_path: Path) -> None:
    ws = tmp_path / "ws_legacy_db"
    db_path = ws / ".feynall" / "jobs.db"
    db_path.parent.mkdir(parents=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE jobs (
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
                error_summary TEXT
            )
            """
        )
        conn.execute(
            """
            INSERT INTO jobs VALUES (
                'legacy_job_1', 'custom_wl', 'local', 'local', 'SUCCEEDED',
                '/tmp/a.wl', '/tmp/s', '/tmp/s/status.json', 1, 1, NULL,
                'cmd', '[]', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:01+00:00', NULL
            )
            """
        )
        conn.commit()

    with _connect_db(ws) as conn:
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}
    assert "failure_reason" in cols
    assert "memory_mb" in cols

    rec = get_job_record(ws, "legacy_job_1")
    assert rec["state"] == "SUCCEEDED"
    assert rec["failure_reason"] is None
    assert rec["memory_mb"] is None
