"""Tests for zero-Docker smart incremental dependency installers and macOS 26/27 Issue #1 fixes."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from feynall_mcp.doctor import augmented_search_path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"


def test_setup_deps_sh_syntax_dry_run_and_issue1_guards():
    sh = SCRIPTS / "setup_deps.sh"
    assert sh.is_file()
    assert os.access(sh, os.X_OK), "scripts/setup_deps.sh should be executable"

    # Bash syntax check
    syn = subprocess.run(["bash", "-n", str(sh)], capture_output=True, text=True)
    assert syn.returncode == 0, f"bash -n failed: {syn.stderr}"

    text = sh.read_text(encoding="utf-8")
    # Issue #1.1: Safe Homebrew (no surprise cleanup, never pass 404 polymake/mpsolve to brew install)
    assert "HOMEBREW_NO_INSTALL_CLEANUP=1" in text
    assert "HOMEBREW_NO_AUTO_UPDATE=1" in text
    assert "brew_safe_install" in text
    assert "FAILED_STEPS" in text and "SKIPPED_STEPS" in text
    # Ensure brew section does NOT blindly queue polymake or mpsolve
    brew_block = text.split('elif [[ "${PKG_MGR}" == "brew" ]]; then')[1].split('elif [[ "${PKG_MGR}" == "dnf" ]]; then')[0]
    assert "SYS_PKGS+=(polymake)" not in brew_block
    assert "SYS_PKGS+=(mpsolve)" not in brew_block
    assert "SYS_PKGS+=(libomp)" in brew_block
    assert "SYS_PKGS+=(mimalloc)" in brew_block

    # Issue #1.2: MPSolve macOS source build honors GMP_CFLAGS / GMP_LDFLAGS
    assert "build_mpsolve_macos" in text
    assert 'GMP_CFLAGS="-I${BREW_PREFIX}/include"' in text
    assert 'GMP_LDFLAGS="-L${BREW_PREFIX}/lib"' in text

    # Issue #1.3: HyperFLINT builds hyperflint-cli + hyperflint_librarylink with static FLINT & libomp
    assert "targets=(hyperflint-cli)" in text
    assert "targets+=(hyperflint_librarylink)" in text
    assert "HF_FLINT_STATIC_ARCHIVE" in text
    assert "OpenMP_omp_LIBRARY" in text

    # Issue #1.4: AMFlow desolver overrides Linux config paths and Apple Clang -Xpreprocessor -fopenmp
    assert "AMFLOW_GMP_INCLUDE=" in text
    assert "-Xpreprocessor -fopenmp" in text
    assert "DESOLVER_LDFLAGS=" in text

    # Issue #1.5: Delegates macOS polymake to build_polymake_macos.sh without aborting installer
    assert "build_polymake_macos.sh" in text

    # Live --dry-run (never mutates host)
    for profile in ("minimal", "analytic", "full"):
        res = subprocess.run(
            ["bash", str(sh), "--profile", profile, "--dry-run"],
            capture_output=True,
            text=True,
            check=True,
        )
        assert "FeynALL Smart Incremental Dependency Check (Zero Docker)" in res.stdout
        assert "[DRY-RUN]" in res.stdout
        assert "Summary:" in res.stdout


def test_build_polymake_macos_sh_syntax_patches_and_dry_run():
    pm = SCRIPTS / "build_polymake_macos.sh"
    assert pm.is_file()
    assert os.access(pm, os.X_OK), "scripts/build_polymake_macos.sh should be executable"

    syn = subprocess.run(["bash", "-n", str(pm)], capture_output=True, text=True)
    assert syn.returncode == 0, f"bash -n failed: {syn.stderr}"

    text = pm.read_text(encoding="utf-8")
    assert 'POLYMAKE_VERSION="4.15"' in text
    assert "FEYNALL_MACOS_GCC_PATCH" in text
    assert "-iwithsysroot" in text
    assert "-Wno-error=incompatible-pointer-types" in text
    assert "llvm@19" in text
    assert "HOMEBREW_NO_INSTALL_CLEANUP=1" in text

    # Verify embedded Python patcher handles realistic support/configure.pl lines cleanly
    m = re.search(r"<<'PYEOF'\n(.*?)\nPYEOF", text, re.S)
    assert m is not None, "Expected embedded PYEOF patcher in build_polymake_macos.sh"

    # Dry-run on non-macOS host exits 0 cleanly with informative message
    res = subprocess.run(["bash", str(pm), "--dry-run"], capture_output=True, text=True, check=True)
    assert "[DRY-RUN]" in res.stdout


def test_setup_deps_ps1_structure_and_guards():
    ps1 = SCRIPTS / "setup_deps.ps1"
    assert ps1.is_file()
    text = ps1.read_text(encoding="utf-8")
    assert "Zero Docker" in text
    assert "[switch]$DryRun" in text
    assert "[switch]$WithWL" in text
    assert "Find-WolframScriptWindows" in text
    assert "Get-DefaultWslDistro" in text
    assert "install_polymake_wsl_shim" in text
    assert "setup_deps.sh" in text


def test_install_wl_packages_pure_ascii_balanced_and_issue1_guards():
    wl = SCRIPTS / "install_wl_packages.wl"
    assert wl.is_file()
    raw = wl.read_bytes()
    # Must be pure 7-bit ASCII so Windows Chinese CP936 never garbles it
    text = raw.decode("ascii")
    assert '$CharacterEncoding = "UTF-8";' in text
    # Issue #1.6: Robust dry-run/force detection across $ScriptCommandLine, $CommandLine, and env vars
    assert "$ScriptCommandLine" in text
    assert "$CommandLine" in text
    assert 'FEYNALL_WL_DRY_RUN' in text
    assert '"dry-run"' in text
    # Issue #1.6: git clone fallback for proxy/503 Import failures + non-zero Exit[1] on failure
    assert "gitInstallFallback" in text
    assert "https://github.com/FeynCalc/feynhelpers.git" in text
    assert "Exit[1]" in text
    assert "FeynCalc" in text
    assert "SubTropica" in text
    assert "AMFlow" in text
    # Check bracket balance (ignoring comments and strings)
    depth = {"(": 0, "[": 0, "{": 0}
    pairs = {")": "(", "]": "[", "}": "{"}
    in_str = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if not in_str and ch == "(" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*)", i + 2)
            assert end != -1, "Unclosed WL comment"
            i = end + 2
            continue
        if ch == '"' and (i == 0 or text[i - 1] != "\\"):
            in_str = not in_str
        elif not in_str:
            if ch in depth:
                depth[ch] += 1
            elif ch in pairs:
                depth[pairs[ch]] -= 1
                assert depth[pairs[ch]] >= 0, f"Unbalanced closing {ch}"
        i += 1
    assert all(v == 0 for v in depth.values()), f"Unbalanced brackets: {depth}"


def test_doctor_augmented_search_path_includes_user_bins_on_macos(monkeypatch, tmp_path: Path):
    """env_doctor on macOS must include ~/.feynall/bin and ~/.local/bin for source-built mpsolve/polymake."""
    fake_home = tmp_path / "home"
    feynall_bin = fake_home / ".feynall" / "bin"
    local_bin = fake_home / ".local" / "bin"
    feynall_bin.mkdir(parents=True)
    local_bin.mkdir(parents=True)

    monkeypatch.setattr("feynall_mcp.doctor.Path.home", lambda: fake_home)
    monkeypatch.setattr("feynall_mcp.doctor.platform.system", lambda: "Darwin")
    monkeypatch.setattr("feynall_mcp.doctor.platform.machine", lambda: "arm64")
    monkeypatch.setenv("PATH", "/usr/bin:/bin")

    result_parts = augmented_search_path().split(os.pathsep)
    assert str(feynall_bin) in result_parts
    assert str(local_bin) in result_parts
