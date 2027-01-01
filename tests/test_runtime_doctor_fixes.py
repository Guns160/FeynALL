"""Regression tests for runtime process-group cleanup, wolframscript SIGSEGV fallback, and doctor bundled engine detection."""

from __future__ import annotations

import json
import os
import platform
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

from feynall_mcp.accel.upstream_forks import install_fork
from feynall_mcp.doctor import (
    is_wolframscript_segfault,
    resolve_direct_wolfram_kernel,
    run_doctor,
)
from feynall_mcp.jobs import (
    cancel_job,
    get_job_logs,
    poll_job_status,
    run_wolfram_eval_quick,
    submit_job,
)
from feynall_mcp.profiles import save_workspace_routing

PLUGIN_ROOT = Path(__file__).resolve().parents[1] / "plugins" / "feynall"


@pytest.fixture(autouse=True)
def _isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The setup script installs under HOME independently of plugin data.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("FEYNALL_ENGINES_DIR", raising=False)
    monkeypatch.delenv("FEYNALL_ENGINES_ROOT", raising=False)
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "feynall_data"))
    monkeypatch.setenv("FEYNALL_PLUGIN_ROOT", str(PLUGIN_ROOT))
    monkeypatch.delenv("WOLFRAMSCRIPT_KERNELPATH", raising=False)


def _make_executable(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _pid_is_alive_strict(pid: int) -> bool:
    """Return True if pid exists and is not a Linux zombie."""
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


def _configure_ws_wolframscript(ws: Path, ws_bin: Path) -> None:
    save_workspace_routing(
        ws,
        {"custom_wl": "local", "feynarts": "local"},
        profiles={
            "local": {
                "type": "local",
                "wolframscript": str(ws_bin),
                "max_threads": 2,
                "ascii_scratch_root": "auto",
                "tools": {},
            }
        },
    )


# ---------------------------------------------------------------------------
# 1. Process-group timeout cleanup & partial stdout/stderr preservation
# ---------------------------------------------------------------------------


@pytest.mark.skipif(platform.system().lower() == "windows", reason="POSIX process-group test")
def test_wolfram_eval_quick_timeout_kills_process_group_and_preserves_partial_output(tmp_path: Path) -> None:
    ws = tmp_path / "ws_timeout"
    ws.mkdir()
    child_pid_file = tmp_path / "stubborn_child.pid"
    child_script = tmp_path / "stubborn_child.py"
    child_script.write_text(
        "import os, pathlib, signal, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"pathlib.Path({str(child_pid_file)!r}).write_text(str(os.getpid()), encoding='utf-8')\n"
        "print('DIAG_CHILD_STDOUT', flush=True)\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )

    # Fake wolframscript spawns a child process that ignores SIGTERM (simulating a hung WolframKernel)
    fake_ws = _make_executable(
        tmp_path / "bin" / "wolframscript",
        f"#!{sys.executable}\n"
        "import subprocess, sys, time\n"
        "print('DIAG_PARENT_STDOUT', flush=True)\n"
        "print('DIAG_PARENT_STDERR', file=sys.stderr, flush=True)\n"
        f"subprocess.Popen([sys.executable, {str(child_script)!r}])\n"
        "time.sleep(60)\n",
    )
    _configure_ws_wolframscript(ws, fake_ws)

    res = run_wolfram_eval_quick(workspace_dir=ws, code="Pause[60];", timeout_sec=1)

    assert res["exit_code"] == 124
    assert "DIAG_PARENT_STDOUT" in res["stdout"]
    assert "DIAG_CHILD_STDOUT" in res["stdout"]
    assert any("DIAG_PARENT_STDERR" in m for m in res["messages"])
    assert any("timed out after 1s" in m for m in res["messages"])
    assert Path(res["saved_script_path"]).is_file()

    assert child_pid_file.is_file(), "Child process never wrote its PID file before timeout"
    child_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
    assert not _pid_is_alive_strict(child_pid), f"Orphan child process {child_pid} survived timeout!"


@pytest.mark.skipif(platform.system().lower() == "windows", reason="POSIX process-group test")
def test_local_runner_cancel_kills_stubborn_child_process_group(tmp_path: Path) -> None:
    ws = tmp_path / "ws_cancel"
    stage_dir = ws / "06_report"
    stage_dir.mkdir(parents=True)
    child_pid_file = tmp_path / "cancel_child.pid"
    child_script = tmp_path / "cancel_stubborn_child.py"
    child_script.write_text(
        "import os, pathlib, signal, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"pathlib.Path({str(child_pid_file)!r}).write_text(str(os.getpid()), encoding='utf-8')\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )

    job_script = stage_dir / "spawn_stubborn.py"
    job_script.write_text(
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, {str(child_script)!r}])\n"
        "print('JOB_RUNNING', flush=True)\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )

    sub = submit_job(workspace_dir=ws, stage="custom_wl", entry_script_or_config=job_script)
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and not child_pid_file.is_file():
        time.sleep(0.05)
    assert child_pid_file.is_file(), "Child process did not start within 5s"
    child_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
    assert _pid_is_alive_strict(child_pid)

    cancel_res = cancel_job(workspace_dir=ws, job_id=sub["job_id"])
    assert cancel_res["state"] == "CANCELLED"
    assert not _pid_is_alive_strict(child_pid), f"Orphan child process {child_pid} survived cancel_job()!"

    st = poll_job_status(workspace_dir=ws, job_id=sub["job_id"])
    assert st["state"] == "CANCELLED"


# ---------------------------------------------------------------------------
# 2. wolframscript SIGSEGV (139 / -11) automatic fallback to direct kernel
# ---------------------------------------------------------------------------


def test_is_wolframscript_segfault_classification() -> None:
    assert is_wolframscript_segfault(139, "", "") is True
    assert is_wolframscript_segfault(-11, "", "") is True
    assert is_wolframscript_segfault(1, "", "Segmentation fault (core dumped)") is True
    assert is_wolframscript_segfault(0, "Segmentation fault", "") is False
    assert is_wolframscript_segfault(7, "", "normal failure") is False


def test_resolve_direct_wolfram_kernel_returns_none_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    assert resolve_direct_wolfram_kernel(r"C:\Program Files\Wolfram\wolframscript.exe") is None


@pytest.mark.skipif(platform.system().lower() == "windows", reason="POSIX SIGSEGV fallback test")
def test_wolfram_eval_quick_sigsegv_139_falls_back_to_sibling_kernel_and_cleans_orphans(tmp_path: Path) -> None:
    ws = tmp_path / "ws_segv_139"
    ws.mkdir()
    bin_dir = tmp_path / "bin"
    orphan_pid_file = tmp_path / "segv_orphan.pid"
    orphan_script = tmp_path / "segv_orphan.py"
    orphan_script.write_text(
        "import os, pathlib, time\n"
        f"pathlib.Path({str(orphan_pid_file)!r}).write_text(str(os.getpid()), encoding='utf-8')\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )

    # Fake wolframscript spawns a detached-pipe child then crashes with exit 139
    fake_ws = _make_executable(
        bin_dir / "wolframscript",
        f"#!{sys.executable}\n"
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, {str(orphan_script)!r}], "
        "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        "time.sleep(0.15)\n"
        "sys.stderr.write('MathLink connection crashed\\n')\n"
        "sys.exit(139)\n",
    )
    _make_executable(
        bin_dir / "WolframKernel",
        f"#!{sys.executable}\n"
        "import pathlib, sys\n"
        "assert sys.argv[1:4] == ['-noinit', '-noprompt', '-script'], f'unexpected argv: {sys.argv}'\n"
        "wl_text = pathlib.Path(sys.argv[4]).read_text(encoding='utf-8')\n"
        "assert 'Print[42]' in wl_text\n"
        "print('DIRECT_KERNEL_SUCCESS_42')\n",
    )
    _configure_ws_wolframscript(ws, fake_ws)

    res = run_wolfram_eval_quick(workspace_dir=ws, code="Print[42];", timeout_sec=15)

    assert res["exit_code"] == 0, res
    assert "DIRECT_KERNEL_SUCCESS_42" in res["stdout"]
    assert any("SIGSEGV" in m and "WolframKernel" in m and "-noinit -noprompt -script" in m for m in res["messages"])

    assert orphan_pid_file.is_file(), "Child helper did not write PID before simulated SIGSEGV"
    orphan_pid = int(orphan_pid_file.read_text(encoding="utf-8").strip())
    assert not _pid_is_alive_strict(orphan_pid), f"Child {orphan_pid} from crashed wolframscript leaked!"


@pytest.mark.skipif(platform.system().lower() == "windows", reason="POSIX SIGSEGV fallback test")
def test_wolfram_eval_quick_sigsegv_signal_uses_env_kernelpath_and_non_segfault_does_not_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "ws_segv_env"
    ws.mkdir()

    # 1. Real SIGSEGV signal (-11) resolved via WOLFRAMSCRIPT_KERNELPATH env var
    fake_ws_sig = _make_executable(
        tmp_path / "ws_dir" / "wolframscript",
        f"#!{sys.executable}\n"
        "import os, resource, signal\n"
        "resource.setrlimit(resource.RLIMIT_CORE, (0, 0))\n"
        "os.kill(os.getpid(), signal.SIGSEGV)\n",
    )
    env_kernel = _make_executable(
        tmp_path / "env_kernel_dir" / "WolframKernel",
        f"#!{sys.executable}\n"
        "import sys\n"
        "assert sys.argv[1:4] == ['-noinit', '-noprompt', '-script']\n"
        "print('ENV_KERNEL_FALLBACK_OK')\n",
    )
    monkeypatch.setenv("WOLFRAMSCRIPT_KERNELPATH", str(env_kernel))
    _configure_ws_wolframscript(ws, fake_ws_sig)

    res = run_wolfram_eval_quick(workspace_dir=ws, code="Print[1];", timeout_sec=15)
    assert res["exit_code"] == 0, res
    assert "ENV_KERNEL_FALLBACK_OK" in res["stdout"]
    assert any("SIGSEGV" in m and str(env_kernel) in m for m in res["messages"])

    # 2. Normal non-zero exit (code 7) must NOT trigger fallback retry
    marker = tmp_path / "fallback_was_called"
    _make_executable(
        tmp_path / "env_kernel_dir" / "WolframKernel",
        f"#!{sys.executable}\n"
        f"import pathlib; pathlib.Path({str(marker)!r}).write_text('called')\n",
    )
    fake_ws_err = _make_executable(
        tmp_path / "ws_err_dir" / "wolframscript",
        f"#!{sys.executable}\n"
        "import sys\n"
        "print('EXPECTED_USER_ERROR')\n"
        "sys.exit(7)\n",
    )
    _configure_ws_wolframscript(ws, fake_ws_err)

    res2 = run_wolfram_eval_quick(workspace_dir=ws, code="Exit[7];", timeout_sec=15)
    assert res2["exit_code"] == 7
    assert "EXPECTED_USER_ERROR" in res2["stdout"]
    assert not marker.exists(), "Non-SIGSEGV exit code must not trigger direct-kernel fallback!"


@pytest.mark.skipif(platform.system().lower() == "windows", reason="POSIX SIGSEGV fallback test")
def test_local_runner_supervisor_sigsegv_fallback_succeeds(tmp_path: Path) -> None:
    ws = tmp_path / "ws_sup_segv"
    stage_dir = ws / "02_diagrams"
    stage_dir.mkdir(parents=True)
    bin_dir = tmp_path / "sup_bin"

    fake_ws = _make_executable(
        bin_dir / "wolframscript",
        f"#!{sys.executable}\n"
        "import sys\n"
        "print('PARTIAL_CRASH_OUTPUT', flush=True)\n"
        "sys.exit(139)\n",
    )
    _make_executable(
        bin_dir / "WolframKernel",
        f"#!{sys.executable}\n"
        "import json, pathlib, sys\n"
        "assert sys.argv[1:4] == ['-noinit', '-noprompt', '-script']\n"
        "print('SUPERVISOR_DIRECT_KERNEL_OK', flush=True)\n"
        "pathlib.Path('summary.json').write_text(json.dumps({'retried': True}), encoding='utf-8')\n",
    )
    _configure_ws_wolframscript(ws, fake_ws)

    wl_script = stage_dir / "run_fa.wl"
    wl_script.write_text('Print["hi"];\n', encoding="utf-8")

    sub = submit_job(workspace_dir=ws, stage="feynarts", entry_script_or_config=wl_script)
    st = poll_job_status(workspace_dir=ws, job_id=sub["job_id"], wait_seconds=10)
    assert st["state"] == "SUCCEEDED", st
    assert st["exit_code"] == 0

    stdout_logs = get_job_logs(workspace_dir=ws, job_id=sub["job_id"], stream="stdout")["lines"]
    stderr_logs = get_job_logs(workspace_dir=ws, job_id=sub["job_id"], stream="stderr")["lines"]
    assert any("SUPERVISOR_DIRECT_KERNEL_OK" in ln for ln in stdout_logs)
    assert not any("PARTIAL_CRASH_OUTPUT" in ln for ln in stdout_logs)
    assert any("SIGSEGV" in ln and "WolframKernel" in ln for ln in stderr_logs)


# ---------------------------------------------------------------------------
# 3. doctor.py bundled & configured engine detection + AMFlow reducer warnings
# ---------------------------------------------------------------------------


def _mock_wolfram_verify(monkeypatch: pytest.MonkeyPatch, pkg_map: dict[str, bool | str], cli_bins: dict[str, str] | None = None) -> None:
    bins = cli_bins or {}
    monkeypatch.setattr(
        "feynall_mcp.doctor.discover_wolfram_candidates",
        lambda **kw: [{"path": "/fake/wolframscript", "kind": "wolframscript", "source": "mock"}],
    )
    monkeypatch.setattr(
        "feynall_mcp.doctor.probe_wolfram_candidate",
        lambda cand: {
            "ok": True,
            "path": cand["path"],
            "kind": cand["kind"],
            "version_number": "14.3",
            "user_base_directory": "",
            "user_base_paclets_directory": "",
        },
    )
    monkeypatch.setattr("feynall_mcp.doctor._probe_hep_packages_in_wolfram", lambda _wl: dict(pkg_map))
    monkeypatch.setattr("feynall_mcp.doctor.which_augmented", lambda name, search_path=None: bins.get(name))
    monkeypatch.setattr(
        "feynall_mcp.doctor.run_polymake_geometry_probe",
        lambda _p: {"verified": True, "status": "ok", "exit_code": 0, "detail": "mock ok"},
    )
    monkeypatch.setattr("feynall_mcp.doctor.run_kira_arm64_correctness_probe", lambda _k, _f=None: {"verified": True, "status": "ok", "detail": "mock ok"})


@pytest.mark.parametrize("full_x", [False, True])
def test_standalone_feynhelpers_warns_without_masking_full_package_x(tmp_path, monkeypatch, full_x):
    _mock_wolfram_verify(monkeypatch, {
        "FeynHelpers": True, "FeynHelpersStandalone": True, "LoopTools_MathLink": True,
        "PackageX": True, "PackageXFull": full_x,
    })
    report = run_doctor(mode="verify", workspace_dir=tmp_path)
    tools = report["tools"]
    assert tools["feynhelpers"]["status"] == tools["looptools_mathlink"]["status"] == "degraded"
    assert tools["packagex"]["status"] == ("ok" if full_x else "degraded")
    assert any("--with-wl" in warning and "FeynCalc/AddOns" in warning for warning in report["warnings"])
    assert "feynhelpersstandalone" not in tools and "packagexfull" not in tools


def test_quick_doctor_cache_round_trip(tmp_path, monkeypatch):
    from feynall_mcp import doctor

    _mock_wolfram_verify(monkeypatch, {})
    report = run_doctor(mode="quick", workspace_dir=tmp_path / "计算")
    cache = tmp_path / "feynall_data/doctor_cache.json"
    assert len(cache.read_text(encoding="utf-8").splitlines()) == 1
    monkeypatch.setattr(doctor, "run_doctor", lambda **kw: pytest.fail("cache unexpectedly recomputed"))
    assert doctor.load_cached_doctor() == report


def test_quick_doctor_avoids_wolfram_user_base_and_gatekeeper_probes(tmp_path, monkeypatch):
    from feynall_mcp import doctor

    _mock_wolfram_verify(monkeypatch, {})
    calls = []
    monkeypatch.setattr(doctor, "check_user_base_dir_split", lambda _: calls.append("base") or [])
    monkeypatch.setattr(doctor, "check_macos_hyperflint_quarantine", lambda _: calls.append("xattr") or [])
    run_doctor(mode="quick", workspace_dir=tmp_path)
    assert calls == []
    run_doctor(mode="verify", workspace_dir=tmp_path)
    assert calls == ["base", "xattr"]


def test_doctor_reports_blade_directory_without_claiming_a_reduction(tmp_path, monkeypatch):
    from feynall_mcp import doctor

    _mock_wolfram_verify(monkeypatch, {}, cli_bins={"kira": "/opt/kira"})
    monkeypatch.delenv("FERMATPATH", raising=False)
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    monkeypatch.setattr(doctor, "run_kira_arm64_correctness_probe",
                        lambda *_: {"verified": False, "status": "degraded", "detail": "Fermat missing"})
    root = tmp_path / ".feynall/engines/blade/apple-silicon"
    path = (root / "blade").as_posix()
    (root / "dep/mathlink").mkdir(parents=True)
    (root / "dep/mathlink/FiniteFlow.m").touch()
    (root / "dep/fflowmlink.dylib").touch()
    litered = "/Users/test/Library/Mathematica/Applications/LiteRed2/Source/LiteRed2026.m"
    calls = []

    def probe(wolfram):
        calls.append(wolfram)
        return {"AMFlow": True, "Blade": True, "BladePath": path, "BladeLegacy": False,
                "LiteRed": True, "LiteRedPath": litered, "FiniteFlow": False}

    monkeypatch.setattr(doctor, "_probe_hep_packages_in_wolfram", probe)
    monkeypatch.setattr(doctor, "run_blade_correctness_probe", lambda *_: pytest.fail("unexpected live reduction"))
    run_doctor(mode="quick", workspace_dir=tmp_path)
    assert not calls
    report = run_doctor(mode="verify", workspace_dir=tmp_path)
    assert doctor.load_cached_doctor() == report
    assert len(calls) == 1
    assert not {"bladepath", "bladelegacy", "literedpath"} & report["tools"].keys()
    assert report["tools"]["litered"]["path"] == litered
    blade = report["tools"]["blade"]
    assert blade["status"] == "ok" and blade["path"] == path
    assert blade["finiteflow"] == {"package": (root / "dep/mathlink/FiniteFlow.m").as_posix(),
                                   "library": (root / "dep/fflowmlink.dylib").as_posix()}
    assert report["tools"]["finiteflow"]["status"] == "missing"
    assert report["tools"]["kira"]["status"] == "degraded"
    assert blade["functional_probe"] == {"verified": False, "status": "not_run"}
    assert not any("no IBP reducer" in w for w in report["warnings"])
    assert any("FERMATPATH" in cmd and "fer64" in cmd and "Blade" in cmd for cmd in report["fix_commands"])


@pytest.mark.parametrize("version", ["1.2.16", "2.0.0", None])
def test_doctor_checks_hyperflint_abi_only_for_selected_library(tmp_path, monkeypatch, version):
    from feynall_mcp import doctor

    _mock_wolfram_verify(monkeypatch, {"HyperFLINT": False})
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    checkout = tmp_path / "feynall_data/engines/subtropica/feynall-fast"
    lib = checkout / "HyperFLINT/bin/libhyperflint_librarylink.dylib"
    lib.parent.mkdir(parents=True)
    (checkout / "SubTropica.wl").touch()
    calls = []

    def check(wolfram, filename, env, timeout):
        calls.append(filename)
        assert env["FEYNALL_CHECK_SUBTROPICA"] == checkout.as_posix()
        if version is None:
            return 134, "", "library failed to load", False
        info = {"matched": version == "2.0.0", "verified": version == "2.0.0", "version": version,
                "spqr": False, "spqr_verified": False,
                "required_version": "2.0.0", "path": lib.as_posix()}
        return 0, "startup\nFEYNALL_HF|" + json.dumps(info), "", False

    monkeypatch.setattr(doctor, "_run_wolfram_check", check)
    run_doctor(mode="verify", workspace_dir=tmp_path)
    lib.touch()
    run_doctor(mode="quick", workspace_dir=tmp_path)
    assert not calls
    report = run_doctor(mode="verify", workspace_dir=tmp_path)
    assert calls == ["hyperflint_check.wl"]
    result = report["tools"]["hyperflint"]
    good = version == "2.0.0"
    assert result["status"] == ("ok" if good else "degraded")
    if good:
        assert result["verified"]
        assert report["tools"]["subtropica"]["partial_fractions"]["backend"] == "PolynomialQuotient"
    assert any("--rebuild-hyperflint" in cmd for cmd in report["fix_commands"]) == (not good)
    if version:
        assert result["version"] == version and result["required_version"] == "2.0.0"
        assert result["path"] == lib.as_posix()
    if version == "1.2.16":
        assert any("1.2.16" in w and "2.0.0" in w for w in report["warnings"])


def test_hyperflint_macos_dist_lfs_and_old_namespace_warning(tmp_path, monkeypatch):
    from feynall_mcp import doctor

    _mock_wolfram_verify(monkeypatch, {})
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    checkout = tmp_path / "feynall_data/engines/subtropica/feynall-fast"
    lib = checkout / "HyperFLINT/dist/macos-arm64/libhyperflint_librarylink.dylib"
    lib.parent.mkdir(parents=True)
    (checkout / "SubTropica.wl").touch()
    lib.write_text("version https://git-lfs.github.com/spec/v1\noid sha256:" + "0" * 64 + "\nsize 14536144\n")
    calls = []

    def check(wolfram, filename, env, timeout):
        calls.append(filename)
        info = {"matched": False, "verified": False, "version": "", "required_version": "1.2.16",
                "spqr": True, "spqr_verified": True,
                "path": lib.as_posix(), "namespace_leak": True}
        return 0, "FEYNALL_HF|" + json.dumps(info), "", False

    monkeypatch.setattr(doctor, "_run_wolfram_check", check)
    run_doctor(mode="quick", workspace_dir=tmp_path)
    assert not calls
    report = run_doctor(mode="verify", workspace_dir=tmp_path)
    assert calls == ["hyperflint_check.wl"]
    hf = report["tools"]["hyperflint"]
    assert hf["status"] == "degraded" and hf["path"] == lib.as_posix()
    assert hf["lfs_pointer"] and "Git LFS" in hf["note"]
    assert report["tools"]["subtropica"]["partial_fractions"] == {"backend": "SPQR", "verified": True}
    assert any("General::stnsleak" in note for note in report["warnings"])
    assert any("repair_hyperflint.py" in cmd for cmd in report["fix_commands"])
    lib.write_bytes(b"\xcf\xfa\xed\xfe" + b"bad binary")
    broken = doctor._probe_hyperflint_library({}, checkout)
    assert broken["status"] == "degraded" and "failed to load" in broken["note"]
    assert "Git LFS" not in broken["note"]
    monkeypatch.setattr(platform, "machine", lambda: "x86_64")
    assert doctor._probe_hyperflint_library({}, checkout) is None


def test_failed_macos_library_reports_quarantine_without_removing_it(tmp_path, monkeypatch):
    from feynall_mcp import doctor

    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    checkout = tmp_path / "custom checkout"
    lib = checkout / "HyperFLINT/dist/macos-arm64/libhyperflint_librarylink.dylib"
    lib.parent.mkdir(parents=True)
    lib.write_bytes(b"bad binary")
    monkeypatch.setattr(doctor, "_run_wolfram_check", lambda *_: (1, "", "failed to load", False))
    calls = []

    def xattr(command, **kwargs):
        assert command[:3] == ["/usr/bin/xattr", "-p", "com.apple.quarantine"]
        assert kwargs.get("timeout") and not kwargs.get("shell")
        calls.append(command[3])
        return subprocess.CompletedProcess(command, 0, stdout=b"0081;...", stderr=b"")

    monkeypatch.setattr(doctor.subprocess, "run", xattr)
    report = doctor._probe_hyperflint_library({}, checkout)
    assert report["status"] == "degraded" and report["quarantined_paths"] == [lib.as_posix()]
    assert "quarantine" in report["note"] and "xattr -d" not in report["note"]
    assert calls == [str(lib)]

    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    paclets = tmp_path / "Library/Wolfram/Paclets"
    paclet = paclets / "Repository/HyperFLINT-1.2.16"
    paclet.mkdir(parents=True)
    alerts = doctor.check_macos_hyperflint_quarantine(str(paclets))
    assert len(alerts) == 1 and str(paclet) in alerts[0] and "xattr -d" not in alerts[0]
    assert calls == [str(lib), str(paclet)]

    def missing_xattr(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(doctor.subprocess, "run", missing_xattr)
    assert "quarantined_paths" not in doctor._probe_hyperflint_library({}, checkout)


@pytest.mark.parametrize("verified", [True, False])
def test_hyperflint_native_call_takes_precedence_over_unused_lfs_pointer(tmp_path, monkeypatch, verified):
    from feynall_mcp import doctor

    monkeypatch.setattr(platform, "system", lambda: "Linux")
    monkeypatch.setattr(platform, "machine", lambda: "aarch64")
    dist = tmp_path / "HyperFLINT/dist/linux-arm64/libhyperflint_librarylink.so"
    dist.parent.mkdir(parents=True)
    dist.write_text("version https://git-lfs.github.com/spec/v1\n")
    built = tmp_path / "HyperFLINT/build-release" / dist.name
    built.parent.mkdir()
    built.write_bytes(b"\x7fELF")
    info = {"matched": True, "verified": verified, "version": "2.0.0", "required_version": "2.0.0",
            "path": built.as_posix()}
    monkeypatch.setattr(doctor, "_run_wolfram_check", lambda *_: (0, "FEYNALL_HF|" + json.dumps(info), "", False))
    result = doctor._probe_hyperflint_library({}, tmp_path)
    assert result["path"] == built.as_posix() and "lfs_pointer" not in result
    assert result["status"] == ("ok" if verified else "degraded")
    if not verified:
        assert "hf_find_lr_orders" in result["note"]


def test_doctor_warns_if_old_external_amflow_overrides_bundled_fix(tmp_path, monkeypatch):
    _mock_wolfram_verify(monkeypatch, {})
    src = tmp_path / "feynall_data/engines/amflow/feynall-fast/AMFlow.m"
    src.parent.mkdir(parents=True)
    src.write_text('RunCommand[{$WolframPath, "-noprompt", "-script", name}];')
    report = run_doctor(mode="verify", workspace_dir=tmp_path)
    assert "Kernel/init.m" in report["tools"]["amflow"]["note"]
    assert any("amflow_dir" in cmd and "feynall-v2.0-r3" in cmd for cmd in report["fix_commands"])
    src.write_text('RunCommand[{$WolframPath, "-noinit", "-noprompt", "-script", name}];')
    report = run_doctor(mode="verify", workspace_dir=tmp_path)
    assert not any("Kernel/init.m" in w for w in report["warnings"])


@pytest.mark.parametrize(("rc", "output", "timeout", "expected"), [
    (0, "FEYNALL_BLADE_OK", False, "ok"),
    (0, "", False, "degraded"),
    (2, "FEYNALL_BLADE_OK", False, "degraded"),
    (3, "FEYNALL_BLADE_MISMATCH", False, "unsafe"),
    (0, "FEYNALL_BLADE_OK", True, "degraded"),
])
def test_opt_in_blade_probe_validates_identity_and_warns_on_failure(
    tmp_path, monkeypatch, rc, output, timeout, expected,
):
    from feynall_mcp import doctor, server

    path = str(tmp_path / "Blade with spaces")
    _mock_wolfram_verify(monkeypatch, {"AMFlow": True, "Blade": True, "BladePath": path})
    monkeypatch.setattr(doctor, "resolve_direct_wolfram_kernel", lambda _: "/fake/WolframKernel")
    workdirs = []

    def run(argv, *, cwd, env, timeout_sec):
        assert argv[:-1] == ["/fake/WolframKernel", "-noinit", "-noprompt", "-script"]
        assert env["FEYNALL_BLADE_DIR"] == path and timeout_sec == 120
        assert Path(argv[-1]).parent == Path(cwd) and "BLReduce[" in Path(argv[-1]).read_text()
        workdirs.append(Path(cwd))
        return rc, output, "", timeout

    monkeypatch.setattr(doctor, "_run_isolated_subprocess", run)
    with pytest.raises(ValueError, match="verify"):
        server.env_doctor(mode="quick", verify_blade=True)
    report = server.env_doctor(mode="verify", workspace_dir=str(tmp_path), verify_blade=True)
    assert len(workdirs) == 1 and not workdirs[0].exists()
    blade = report["tools"]["blade"]
    assert blade["status"] == blade["functional_probe"]["status"] == expected
    assert blade["functional_probe"]["verified"] is (expected == "ok")
    assert any("no IBP reducer" in w for w in report["warnings"]) is (expected != "ok")
    assert bool(report["unsafe_alerts"]) is (expected == "unsafe")


def test_legacy_blade_search_never_executes_an_unconfigured_checkout(tmp_path, monkeypatch):
    from feynall_mcp import doctor

    _mock_wolfram_verify(monkeypatch, {"Blade": True, "BladePath": str(tmp_path), "BladeLegacy": True})
    monkeypatch.setattr(doctor, "run_blade_correctness_probe", lambda *_: pytest.fail("unexpected execution"))
    report = run_doctor(mode="verify", verify_blade=True)
    assert report["tools"]["blade"]["functional_probe"]["status"] == "not_run"
    assert any("FEYNALL_BLADE_DIR" in warning for warning in report["warnings"])


def test_doctor_detects_bundled_subtropica_and_amflow_and_warns_missing_ibp_reducer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_wolfram_verify(
        monkeypatch,
        {
            "FeynCalc": True,
            "FeynArts": True,
            "FeynRules": True,
            "FeynHelpers": False,
            "SubTropica": False,
            "HyperFLINT": False,
            "AMFlow": False,
            "Blade": False,
            "FiniteFlow": False,
            "LiteRed": False,
        },
        cli_bins={"polymake": "/usr/bin/polymake", "mpsolve": "/usr/bin/mpsolve"},
    )

    report = run_doctor(mode="verify", workspace_dir=tmp_path)
    tools = report["tools"]

    assert tools["subtropica"]["status"] == "ok"
    assert tools["subtropica"]["backend"] == "bundled"
    assert tools["subtropica"]["bundled_available"] is True
    assert tools["subtropica"]["path"].endswith("engines/subtropica")

    assert tools["amflow"]["status"] == "ok"
    assert tools["amflow"]["backend"] == "bundled"
    assert tools["amflow"]["bundled_available"] is True
    assert tools["amflow"]["path"].endswith("engines/amflow")

    assert any(
        "AMFlow" in w and "SolveIntegrals" in w and "FiniteFlow+LiteRed" in w and "Kira+Fermat" in w
        for w in report["warnings"]
    ), report["warnings"]


def test_doctor_preserves_wolfram_native_when_globally_installed_with_bundled_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_wolfram_verify(
        monkeypatch,
        {
            "FeynCalc": True,
            "SubTropica": True,
            "AMFlow": True,
            "Blade": False,
            "FiniteFlow": False,
            "LiteRed": False,
        },
    )

    report = run_doctor(mode="verify", workspace_dir=tmp_path)
    tools = report["tools"]

    assert tools["subtropica"]["status"] == "ok"
    assert tools["subtropica"]["backend"] == "wolfram_native"
    assert tools["subtropica"]["bundled_available"] is True
    assert tools["subtropica"]["bundled_path"].endswith("engines/subtropica")

    assert tools["amflow"]["status"] == "ok"
    assert tools["amflow"]["backend"] == "wolfram_native"
    assert tools["amflow"]["bundled_available"] is True
    assert tools["amflow"]["bundled_path"].endswith("engines/amflow")


def test_doctor_quick_mode_detects_bundled_and_configured_fork_engines(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("feynall_mcp.doctor.discover_wolfram_candidates", lambda **kw: [])
    monkeypatch.setattr("feynall_mcp.doctor.which_augmented", lambda _name, search_path=None: None)

    # 1. Default quick mode detects bundled engines
    quick_rep = run_doctor(mode="quick", workspace_dir=tmp_path)
    assert quick_rep["tools"]["subtropica"]["status"] == "ok"
    assert quick_rep["tools"]["subtropica"]["backend"] == "bundled"
    assert quick_rep["tools"]["amflow"]["status"] == "ok"
    assert quick_rep["tools"]["amflow"]["backend"] == "bundled"

    # 2. Registering external local fork checkouts via install_fork is recognized as configured_fork
    st_fork = tmp_path / "ext_subtropica"
    st_fork.mkdir()
    (st_fork / "SubTropica.wl").write_text("(* mock *)\n", encoding="utf-8")
    (st_fork / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (st_fork / "LICENSE-DATA").write_text("CC\n", encoding="utf-8")
    install_fork("subtropica", "feynall-fast", local_source_path=st_fork)

    amf_fork = tmp_path / "ext_amflow"
    amf_fork.mkdir()
    (amf_fork / "AMFlow.m").write_text("(* mock *)\n", encoding="utf-8")
    (amf_fork / "LICENSE.md").write_text("MIT\n", encoding="utf-8")
    install_fork("amflow", "feynall-fast", local_source_path=amf_fork)

    fork_rep = run_doctor(mode="quick", workspace_dir=tmp_path)
    assert fork_rep["tools"]["subtropica"]["status"] == "ok"
    assert fork_rep["tools"]["subtropica"]["backend"] == "configured_fork"
    assert Path(fork_rep["tools"]["subtropica"]["path"]).resolve() == st_fork.resolve()
    assert fork_rep["tools"]["subtropica"]["bundled_available"] is True

    assert fork_rep["tools"]["amflow"]["status"] == "ok"
    assert fork_rep["tools"]["amflow"]["backend"] == "configured_fork"
    assert Path(fork_rep["tools"]["amflow"]["path"]).resolve() == amf_fork.resolve()
    assert fork_rep["tools"]["amflow"]["bundled_available"] is True


@pytest.mark.parametrize(
    ("pkg_overrides", "cli_bins", "expect_warning"),
    [
        ({}, {"kira": "/usr/bin/kira", "fer64": "/usr/bin/fer64"}, False),
        ({}, {"kira": "/usr/bin/kira"}, True),  # Kira without Fermat is insufficient
        ({}, {"FIRE7": "/usr/bin/FIRE7"}, False),
        ({"Blade": True}, {}, False),
        ({"FiniteFlow": True, "LiteRed": True}, {}, False),
        ({"FiniteFlow": True, "LiteRed": False}, {}, True),  # FiniteFlow without LiteRed is insufficient
        ({}, {}, True),
    ],
)
def test_doctor_amflow_ibp_reducer_warning_matrix(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pkg_overrides: dict[str, bool],
    cli_bins: dict[str, str],
    expect_warning: bool,
) -> None:
    pkgs = {
        "FeynCalc": True,
        "SubTropica": False,
        "AMFlow": False,
        "Blade": False,
        "FiniteFlow": False,
        "LiteRed": False,
        **pkg_overrides,
    }
    _mock_wolfram_verify(monkeypatch, pkgs, cli_bins=cli_bins)

    report = run_doctor(mode="verify", workspace_dir=tmp_path)
    has_amf_warn = any("SolveIntegrals" in w and "IBP reducer" in w for w in report["warnings"])
    assert has_amf_warn is expect_warning, report["warnings"]


def test_doctor_reports_missing_when_bundled_engines_absent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_plugin = tmp_path / "empty_plugin"
    empty_plugin.mkdir()
    monkeypatch.setenv("FEYNALL_PLUGIN_ROOT", str(empty_plugin))
    _mock_wolfram_verify(
        monkeypatch,
        {"FeynCalc": True, "SubTropica": False, "AMFlow": False, "Blade": False, "FiniteFlow": False, "LiteRed": False},
    )

    report = run_doctor(mode="verify", workspace_dir=tmp_path)
    assert report["tools"]["subtropica"]["status"] == "missing"
    assert report["tools"]["subtropica"]["bundled_available"] is False
    assert report["tools"]["amflow"]["status"] == "missing"
    assert report["tools"]["amflow"]["bundled_available"] is False
    assert not any("SolveIntegrals" in w for w in report["warnings"])
