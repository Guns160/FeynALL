"""A staged repair must not replace a working install with a fallback or a stale library."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/repair_hyperflint.py"
spec = importlib.util.spec_from_file_location("repair_hyperflint", SCRIPT.parents[1] / "plugins/feynall/scripts/repair_hyperflint.py")
repair = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repair)


def test_dry_run_does_not_fetch_or_change_managed_tree(tmp_path):
    root = tmp_path / "custom engines"
    proc = subprocess.run([sys.executable, str(SCRIPT), "--dry-run"],
                          env=dict(os.environ, FEYNALL_ENGINES_DIR=str(root)),
                          check=True, capture_output=True, text=True)
    assert str(root / "subtropica/feynall-fast") in proc.stdout
    assert json.loads(repair.MANIFEST.read_text())["fork_commit"] in proc.stdout
    assert not root.exists()


@pytest.mark.skipif(not shutil.which("git"), reason="requires Git")
def test_repair_refuses_moved_release_tag_before_checkout(tmp_path):
    repo = tmp_path / "source"
    repo.mkdir()
    git = ["git", "-C", str(repo)]
    subprocess.run([*git, "init", "--quiet"], check=True)
    (repo / "SubTropica.wl").touch()
    subprocess.run([*git, "add", "SubTropica.wl"], check=True)
    subprocess.run([*git, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "--quiet", "-m", "Fixture"], check=True)
    subprocess.run([*git, "tag", "test-tag"], check=True)
    dest = tmp_path / "staging"
    with pytest.raises(RuntimeError, match="Unexpected commit"):
        repair.fetch_pinned(dest, {"fork_commit": "0" * 40, "fork_tag": "test-tag"}, repo)
    assert not (dest / "SubTropica.wl").exists()


@pytest.mark.parametrize("kind", ["symlink", "linked-worktree", "unrelated"])
def test_repair_leaves_unmanaged_directories_in_place(tmp_path, monkeypatch, kind):
    target = tmp_path / "subtropica/feynall-fast"
    actual = tmp_path / "custom" if kind == "symlink" else target
    actual.mkdir(parents=True)
    if kind == "symlink":
        target.parent.mkdir()
        try:
            target.symlink_to(actual, target_is_directory=True)
        except OSError as exc:
            pytest.skip(f"Directory symlinks unavailable: {exc}")
    if kind != "unrelated":
        (actual / "SubTropica.wl").touch()
    if kind == "linked-worktree":
        (actual / ".git").write_text("gitdir: /custom/worktree")
    (actual / "notes.wl").write_text("keep")
    monkeypatch.setattr(repair, "fetch_pinned", lambda *_: pytest.fail("unexpected fetch"))
    with pytest.raises(RuntimeError, match="Refusing to move"):
        repair.repair(tmp_path, {}, tmp_path / "WolframKernel", None)
    assert (target / "notes.wl").read_text() == "keep"
    assert target.is_symlink() == (kind == "symlink")


@pytest.mark.parametrize("failure", ["build", "staging", "other_library", "activation", "partial_fractions", None])
def test_repair_preserves_previous_checkout(tmp_path, monkeypatch, failure):
    root = tmp_path / "custom engines"
    active = root / "subtropica/feynall-fast"
    active.mkdir(parents=True)
    (active / "SubTropica.wl").write_text("old installation")
    (active / "uncommitted").write_text("keep this")
    name = "libhyperflint_librarylink.dylib"
    other = tmp_path / name
    other.touch()
    calls = []

    def fetch(new, pin, source):
        new.mkdir()
        if failure == "partial_fractions":
            (new / "SPQR").mkdir()
            (new / "SPQR/noupdate").touch()
        (new / "SubTropica.wl").write_text("new installation")

    def run(command, *, env=None, **kwargs):
        if command[1] == "--version":
            return subprocess.CompletedProcess(command, 0, stdout="HF_VERSION: 2.0.0\n")
        if command[0] == "bash":
            assert Path(command[1]).name == "build_hyperflint.sh"
            assert Path(command[2]) == Path(env["FEYNALL_ENGINES_DIR"]) / "subtropica/feynall-fast"
            if failure == "build":
                raise subprocess.CalledProcessError(1, command)
            build = Path(env["FEYNALL_ENGINES_DIR"]) / "subtropica/feynall-fast/HyperFLINT/build-release"
            build.mkdir(parents=True)
            (build / name).touch()
            (build / "hyperflint").touch(mode=0o700)
            (build.parent / "data").mkdir()
            (build.parent / "data/mzv_reductions.json").touch()
            (build / "CMakeCache.txt").write_text("old absolute paths")
            return subprocess.CompletedProcess(command, 0)
        assert command[1:4] == ["-noinit", "-noprompt", "-script"]
        checked = Path(env["FEYNALL_CHECK_SUBTROPICA"])
        calls.append(checked)
        assert (checked / "SubTropica.wl").read_text() == "new installation"
        if checked != active:
            assert (active / "SubTropica.wl").read_text() == "old installation"
        lib = checked / "HyperFLINT/build-release" / name
        info = {"version": "2.0.0", "required_version": "2.0.0", "matched": True,
                "path": str(other if failure == "other_library" else lib),
                "verified": failure != "staging", "namespace_leak": failure == "activation" and checked == active}
        return subprocess.CompletedProcess(command, 0, stdout="FEYNALL_HF|" + json.dumps(info), stderr="")

    monkeypatch.setattr(repair, "fetch_pinned", fetch)
    monkeypatch.setattr(repair.subprocess, "run", run)
    monkeypatch.setattr(repair.sys, "platform", "darwin")
    args = (root, {"upstream_version": "2.0.0"}, tmp_path / "WolframKernel", None)
    if failure:
        with pytest.raises((RuntimeError, subprocess.CalledProcessError)):
            repair.repair(*args)
        assert sorted(active.parent.iterdir()) == [active]
        old = active
    else:
        repair.repair(*args)
        assert len(calls) == 2 and calls[0] != active and calls[1] == active
        assert (active / "SubTropica.wl").read_text() == "new installation"
        assert not (active / "HyperFLINT/build-release/CMakeCache.txt").exists()
        old, = active.parent.glob("feynall-fast.backup-*")
    assert (old / "SubTropica.wl").read_text() == "old installation"
    assert (old / "uncommitted").read_text() == "keep this"


@pytest.mark.parametrize("platform_name,platform_dir,suffix", [("darwin", "apple-silicon", "dylib"), ("linux", "linux", "so")])
def test_optional_spqr_uses_matching_blade_dependency(tmp_path, monkeypatch, platform_name, platform_dir, suffix):
    monkeypatch.setattr(repair.sys, "platform", platform_name)
    monkeypatch.delenv("FEYNALL_BLADE_DIR", raising=False)
    dep = tmp_path / "blade" / platform_dir / "dep"
    (dep / "mathlink").mkdir(parents=True)
    (dep / "mathlink/FiniteFlow.m").touch()
    with pytest.raises(RuntimeError, match="FEYNALL_BLADE_DIR"):
        repair.paired_finiteflow(tmp_path)
    (dep / f"fflowmlink.{suffix}").touch()
    assert repair.paired_finiteflow(tmp_path) == dep
    checkout = tmp_path / "staged"
    checkout.mkdir()

    def fetch(src, pin, source):
        assert pin == repair.SPQR_PIN
        (src / "Kernel").mkdir(parents=True)
        (src / "Kernel/SPQR.wl").touch()
        (src / "PacletInfo.wl").touch()

    monkeypatch.setattr(repair, "fetch_pinned", fetch)
    repair.install_spqr(checkout, dep)
    assert (checkout / "FiniteFlow/dep").samefile(dep)
    assert (checkout / "SPQR/noupdate").is_file()
    assert (checkout / "SPQR/Kernel/SPQR.wl").is_file()
    assert (checkout / "SPQR/Kernel/init.m").is_file()
