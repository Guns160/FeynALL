"""Tests for zero-Docker smart incremental dependency installers (setup_deps.sh, setup_deps.ps1, install_wl_packages.wl)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"


def test_setup_deps_sh_syntax_and_dry_run():
    sh = SCRIPTS / "setup_deps.sh"
    assert sh.is_file()
    assert os.access(sh, os.X_OK), "scripts/setup_deps.sh should be executable"

    # Bash syntax check
    syn = subprocess.run(["bash", "-n", str(sh)], capture_output=True, text=True)
    assert syn.returncode == 0, f"bash -n failed: {syn.stderr}"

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


def test_install_wl_packages_pure_ascii_and_balanced():
    wl = SCRIPTS / "install_wl_packages.wl"
    assert wl.is_file()
    raw = wl.read_bytes()
    # Must be pure 7-bit ASCII so Windows Chinese CP936 never garbles it
    raw.decode("ascii")
    text = raw.decode("ascii")
    assert '$CharacterEncoding = "UTF-8";' in text
    assert "--dry-run" in text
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
