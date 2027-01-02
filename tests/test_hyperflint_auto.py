"""Automatic maintenance must be cheap on healthy hosts and safe on shared installs."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from feynall_mcp import hyperflint_auto as auto
from feynall_mcp.accel import upstream_forks as forks

spec = importlib.util.spec_from_file_location("plugin_repair", auto.SCRIPT)
repair = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repair)
PIN = json.loads(auto.MANIFEST.read_text())
pytestmark = pytest.mark.skipif(sys.platform not in ("linux", "darwin"), reason="native POSIX maintenance")


@pytest.fixture
def managed(tmp_path, monkeypatch):
    root = tmp_path / "引擎 dir"
    active = root / "subtropica/feynall-fast"
    shutil.copytree(auto.MANIFEST.parent, active)
    for directory in (root, active.parent, active):
        directory.chmod(0o700)
    for name in ("FEYNALL_AUTO_HYPERFLINT", "FEYNALL_ENGINES_ROOT", "FEYNALL_PROJECT_DIR", "FEYNALL_BLADE_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "host"))
    monkeypatch.setenv("FEYNALL_ENGINES_DIR", str(root))
    monkeypatch.setattr(os, "nice", lambda _: None)
    return active


def test_selected_managed_tree_only(managed, tmp_path, monkeypatch):
    assert forks.managed_fast_checkout() == managed
    config = forks.engines_config_path()
    config.write_text("accel:\n  subtropica_channel: upstream\n")
    assert forks.managed_fast_checkout() is None
    config.write_text(json.dumps({"installed": {"subtropica": {"feynall-fast": {"path": str(managed)}}}}))
    assert forks.managed_fast_checkout() is None
    config.unlink()
    spawn = Mock(side_effect=AssertionError("must not spawn"))
    monkeypatch.setattr(subprocess, "Popen", spawn)
    monkeypatch.setenv("FEYNALL_AUTO_HYPERFLINT", "off")
    auto.schedule()
    monkeypatch.delenv("FEYNALL_AUTO_HYPERFLINT")
    monkeypatch.setenv("FEYNALL_PROJECT_DIR", str(tmp_path))
    auto.schedule()
    monkeypatch.delenv("FEYNALL_PROJECT_DIR")
    (managed / ".git").write_text("gitdir: somewhere")
    auto.schedule()
    (managed / ".git").unlink()
    managed.chmod(0o777)
    auto.schedule()
    private = tmp_path / "private"
    managed.rename(private)
    managed.symlink_to(private, target_is_directory=True)
    auto.schedule()
    managed.unlink()
    monkeypatch.setenv("HOME", str(tmp_path))
    auto.schedule()
    spawn.assert_not_called()
    assert not (managed.parent / auto.STATE).exists()


def test_only_server_startup_schedules_maintenance(managed, monkeypatch):
    from feynall_mcp import server, stdio

    events = []
    monkeypatch.setattr(auto, "schedule", lambda: events.append("scheduled"))
    monkeypatch.setattr(stdio, "serve", lambda *_: events.append("serving"))
    server.main()
    for _ in range(3):
        assert server.env_doctor(mode="quick")["mode"] == "quick"
    assert events == ["scheduled", "serving"]


def test_warm_state_never_executes_or_scans_sources(managed, monkeypatch):
    auto.record(managed, "verified")
    spawn = Mock()
    monkeypatch.setattr(subprocess, "Popen", spawn)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", lambda *_: pytest.fail("read an engine payload"))
        auto.schedule()
        auto.schedule()
    spawn.assert_not_called()
    assert not auto.due(managed)
    (managed / "scratch.log").touch()
    assert not auto.due(managed)
    monkeypatch.setattr(auto, "__version__", "future-release")
    assert auto.due(managed)
    auto.record(managed, "verified")
    lib = repair.native_library(managed)
    lib.parent.mkdir(parents=True)
    lib.write_bytes(b"changed library")
    assert auto.due(managed)
    auto.record(managed, "verified")
    lib.unlink()
    assert auto.due(managed)


def test_failure_backoff_and_invalid_state_recovery(managed, monkeypatch):
    monkeypatch.setattr(auto.time, "time", lambda: 100)
    auto.record(managed, "failed")
    assert not auto.due(managed)
    monkeypatch.setattr(auto.time, "time", lambda: 100 + auto.RETRY_SECONDS)
    assert auto.due(managed)
    for data in ("{", "[]", "x" * 9000, "[" * 3000 + "]" * 3000,
                 json.dumps({"status": [], "fingerprint": auto.fingerprint(managed)})):
        (managed.parent / auto.STATE).write_text(data)
        assert not auto.read_state(managed)
        assert auto.due(managed)
    auto.record(managed, "failed")
    (managed / "SubTropica.wl").touch()
    assert auto.due(managed)


@pytest.mark.parametrize("change", ["edited", "linked", "fake-version", "git-edit"])
def test_unrecognized_installation_never_loaded_or_replaced(managed, tmp_path, monkeypatch, change):
    entry = managed / "SubTropica.wl"
    if change == "edited":
        (managed / "Kernel/init.m").write_text("custom")
    elif change == "linked":
        other = tmp_path / "outside"
        entry.rename(other)
        entry.symlink_to(other)
    elif change == "fake-version":
        entry.write_text('$SubTropicaVersion = "1.2.16";')
    else:
        (managed / ".git").mkdir()
        monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: PIN["fork_commit"])
        monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1))
    before = entry.read_bytes()
    monkeypatch.setattr(repair, "find_kernel", lambda *_: pytest.fail("untrusted checkout executed"))
    monkeypatch.setattr(repair, "repair", lambda *_: pytest.fail("custom directory replaced"))
    assert repair.maintain(managed.parent.parent, PIN) == 0
    assert auto.read_state(managed)["status"] == "unmanaged"
    assert not auto.due(managed) and entry.read_bytes() == before


def test_real_background_worker_and_cross_host_lock(managed, monkeypatch, tmp_path):
    """Run the actual isolated worker with a deterministic fake kernel and no Git access."""
    kernel = tmp_path / "Wolfram/Executables/WolframKernel"
    kernel.parent.mkdir(parents=True)
    monkeypatch.setenv("WOLFRAM_ROOT", str(kernel.parents[1]))
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "unrelated"))
    lib = repair.native_library(managed)
    lib.parent.mkdir(parents=True)
    lib.touch()
    (lib.parent.parent / "data").mkdir()
    (lib.parent.parent / "data/mzv_reductions.json").touch()
    cli = lib.parent / "hyperflint"
    cli.write_text("#!/bin/sh\necho 'HF_VERSION: 2.0.0'\n")
    cli.chmod(0o700)
    result = {"matched": True, "verified": True, "namespace_leak": False, "path": str(lib),
              "version": PIN["upstream_version"], "required_version": PIN["upstream_version"]}
    kernel.write_text("#!/bin/sh\n[ \"$1\" = -noinit ] || exit 3\n"
                      "test -z \"$GIT_DIR\" || exit 4\n"
                      f"echo 'FEYNALL_HF|{json.dumps(result)}'\n")
    kernel.chmod(0o700)
    started = []
    real_popen = subprocess.Popen

    def start(args, **kwargs):
        assert args[:3] == [sys.executable, "-I", str(auto.SCRIPT)]
        assert kwargs["start_new_session"]
        assert all(kwargs[k] == subprocess.DEVNULL for k in ("stdin", "stdout", "stderr"))
        assert kwargs["env"]["GIT_TERMINAL_PROMPT"] == "0"
        proc = real_popen(args, **kwargs)
        started.append(proc)
        return proc

    monkeypatch.setattr(subprocess, "Popen", start)
    with auto.exclusive(managed.parent):
        auto.schedule()
        assert not started
    auto.schedule()
    assert len(started) == 1 and started[0].wait(timeout=15) == 0
    assert auto.read_state(managed)["status"] == "verified"
    auto.schedule()
    assert len(started) == 1
    assert not list(managed.parent.glob("feynall-fast.backup-*"))


@pytest.mark.parametrize("issue", ["license", "build", "changed", "failed_activation", "success"])
def test_automatic_repair_is_transactional(managed, monkeypatch, tmp_path, issue):
    marker = managed / "private.txt"
    marker.write_text("keep")
    calls = []
    monkeypatch.setattr(repair, "find_kernel", lambda *_: tmp_path / "kernel")
    monkeypatch.setattr(shutil, "which", lambda name: "/tools/" + name)

    def fetch(stage, pin, source):
        assert pin == PIN
        if issue == "build":
            raise subprocess.CalledProcessError(1, "git")
        shutil.copytree(auto.MANIFEST.parent, stage)

    def build(cmd, **kwargs):
        if "-run" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout=b"FEYNALL_KERNEL_OK")
        assert cmd[0] == "bash"
        stage = Path(cmd[-1])
        lib = repair.native_library(stage)
        lib.parent.mkdir(parents=True)
        lib.write_bytes(b"new")
        return subprocess.CompletedProcess(cmd, 0)

    def probe(tree, kernel, version, *, existing=False):
        calls.append(tree)
        if existing:
            if issue == "license":
                raise RuntimeError("unavailable kernel")
            raise repair.NativeFailure("bad library")
        if tree != managed:
            assert marker.read_text() == "keep"
            if issue == "changed":
                (managed / "Kernel/init.m").write_text("concurrent edit")
        elif issue == "failed_activation":
            raise repair.NativeFailure("failed after swap")

    monkeypatch.setattr(repair, "fetch_pinned", fetch)
    monkeypatch.setattr(repair, "verify", probe)
    monkeypatch.setattr(subprocess, "run", build)
    if issue == "success":
        assert repair.maintain(managed.parent.parent, PIN) == 0
        assert calls[0] == calls[2] == managed and calls[1] != managed
        assert repair.native_library(managed).read_bytes() == b"new"
        backup, = managed.parent.glob("feynall-fast.backup-*")
        assert (backup / marker.name).read_text() == "keep"
        assert auto.read_state(managed)["status"] == "repaired"
    else:
        with pytest.raises((RuntimeError, subprocess.CalledProcessError)):
            repair.maintain(managed.parent.parent, PIN)
        assert marker.read_text() == "keep"
        assert not list(managed.parent.glob("feynall-fast.backup-*"))
        assert auto.read_state(managed)["status"] == "failed"
        if issue == "changed":
            assert (managed / "Kernel/init.m").read_text() == "concurrent edit"
    assert not list(managed.parent.glob(".repair-*"))
    assert not auto.due(managed)


def test_stale_verification_evicted_after_switch(managed, monkeypatch):
    from feynall_mcp import doctor

    old = {"mode": "verify", "tools": {"subtropica": {"channel": "feynall-fast", "path": str(managed)},
                                      "hyperflint": {"status": "degraded"}}}
    (forks.engines_config_path().parent / "doctor_cache.json").write_text(json.dumps(old))
    auto.record(managed, "repaired")
    refresh = Mock(return_value={"mode": "quick", "tools": {"subtropica": {}}})
    monkeypatch.setattr(doctor, "run_doctor", refresh)
    result = doctor.load_cached_doctor()
    refresh.assert_called_once_with(mode="quick")
    assert "hyperflint" not in result["tools"]
    assert result["tools"]["subtropica"]["hyperflint_maintenance"]["status"] == "repaired"


def test_warm_library_does_not_hide_stale_or_missing_cli(managed):
    build = managed / "HyperFLINT/build-release"
    build.mkdir(parents=True)
    cli = build / "hyperflint"
    (build.parent / "data").mkdir()
    (build.parent / "data/mzv_reductions.json").touch()
    with pytest.raises(repair.NativeFailure, match="Missing"):
        repair.verify_cli(managed, "2.0.0")
    cli.write_text("#!/bin/sh\necho 'HF_VERSION: 1.2.16'\n")
    cli.chmod(0o700)
    with pytest.raises(repair.NativeFailure, match="version mismatch"):
        repair.verify_cli(managed, "2.0.0")


def test_macos_static_build_rejects_wrong_digest_before_extracting(tmp_path):
    bins = tmp_path / "bin"
    bins.mkdir()
    for name, content in {"curl": "echo corrupt > flint.tar.gz", "tar": 'touch "$SEEN_TAR"'}.items():
        exe = bins / name
        exe.write_text("#!/bin/sh\n" + content + "\n")
        exe.chmod(0o700)
    marker = tmp_path / "tar-ran"
    cmd = ['bash', '-c', 'source "$1"; build_staged_flint "$2"', 'test',
           str(auto.SCRIPT.parent / "build_hyperflint.sh"), str(tmp_path / "static")]
    env = dict(os.environ, PATH=f"{bins}:{os.environ['PATH']}", SEEN_TAR=str(marker))
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=10)
    assert proc.returncode != 0 and not marker.exists()
    assert "FAILED" in proc.stdout + proc.stderr
