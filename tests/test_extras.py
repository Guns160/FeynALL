"""Optional extras (FORM / Fermat / GiNaC ginsh / LoopTools / Package-X) integration tests.

Also guards the "no runtime slowdown" contract: defaults stay identical, quick doctor
does not spawn subprocesses for the extras, and FeynHelpers is never auto-loaded.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "scripts"
SETUP_SH = SCRIPTS / "setup_deps.sh"


def _dry_run(*args: str) -> str:
    proc = subprocess.run(
        ["bash", str(SETUP_SH), "--dry-run", *args],
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "FEYNALL_ENGINES_DIR": str(REPO_ROOT / ".no-engines")},
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


# ------------------------------------------------------------------ installer scripts
def test_setup_deps_extras_flags_and_defaults():
    text = SETUP_SH.read_text(encoding="utf-8")
    assert "--with-extras)" in text and "--no-extras)" in text
    for fn in ("install_form_binary", "install_fermat_binary", "build_looptools", "fermat_archive_for_platform"):
        assert f"{fn}()" in text
    # Install-time only: everything under ~/.feynall/opt + symlinks in ~/.feynall/bin
    assert 'OPT_DIR="${FEYNALL_OPT_DIR:-${HOME}/.feynall/opt}"' in text
    assert "form-dev/form/releases/download" in text
    # Brew must still never queue unavailable formulae; extras use ginac + gcc (gfortran)
    brew_block = text.split('elif [[ "${PKG_MGR}" == "brew" ]]; then')[1].split('elif [[ "${PKG_MGR}" == "dnf" ]]; then')[0]
    assert "SYS_PKGS+=(polymake)" not in brew_block and "SYS_PKGS+=(mpsolve)" not in brew_block
    assert "SYS_PKGS+=(ginac)" in brew_block and "SYS_PKGS+=(gcc)" in brew_block
    apt_block = text.split('if [[ "${PKG_MGR}" == "apt" ]]; then')[1].split('elif [[ "${PKG_MGR}" == "brew" ]]; then')[0]
    assert "SYS_PKGS+=(ginac-tools)" in apt_block and "SYS_PKGS+=(gfortran)" in apt_block


def test_setup_deps_dry_run_with_and_without_extras():
    out = _dry_run("--profile", "minimal", "--with-extras")
    assert "optional extras" in out
    for name in ("FORM", "Fermat", "ginsh", "LoopTools", "Package-X"):
        assert name in out, name
    assert "Summary:" in out and "[DRY-RUN]" in out

    out_min = _dry_run("--profile", "minimal")
    assert "optional extras" not in out_min
    assert "add --with-extras" in out_min

    out_full_no = _dry_run("--profile", "full", "--no-extras")
    assert "optional extras" not in out_full_no

    out_full = _dry_run("--profile", "full")
    assert "optional extras" in out_full  # on by default for the full profile


def test_setup_deps_ps1_forwards_extras():
    ps1 = (SCRIPTS / "setup_deps.ps1").read_text(encoding="utf-8")
    assert "[switch]$WithExtras" in ps1 and "[switch]$NoExtras" in ps1
    assert '"--with-extras"' in ps1 and '"--no-extras"' in ps1
    assert "$wslArgs += $ExtrasArgs" in ps1


def test_install_wl_packages_extras_section_is_ascii_and_optional():
    wl = (SCRIPTS / "install_wl_packages.wl").read_text(encoding="utf-8")
    wl.encode("ascii")
    assert "FEYNALL_WL_EXTRAS" in wl
    assert "OneLoopFromPackageX" in wl
    assert "mule-tools.gitlab.io/package-x" in wl
    assert "hepforge" not in wl.lower()
    extras = wl.split("(* 6. Optional extras")[1]
    assert "AppendTo[failedPkgs" not in extras  # never fatal
    for a, b in ("()", "[]", "{}"):
        assert wl.count(a) == wl.count(b)


# ------------------------------------------------------------------ doctor
def _fake_tools(home: Path) -> Path:
    b = home / ".feynall" / "bin"
    b.mkdir(parents=True)
    scripts = {
        "form": "#!/bin/sh\necho 'FORM 5.0.2 (Jun 1 2025) 64-bits'\n",
        "ginsh": "#!/bin/sh\ncat >/dev/null\necho 2\n",
        "lt": "#!/bin/sh\nexit 0\n",
        "LoopTools": "#!/bin/sh\nexit 0\n",
        "fer64": "#!/bin/sh\nexit 0\n",
    }
    for name, body in scripts.items():
        p = b / name
        p.write_text(body)
        p.chmod(0o755)
    return b


@pytest.fixture
def fake_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    bindir = _fake_tools(home)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("FERMATPATH", raising=False)
    monkeypatch.delenv("FEYNALL_LOOPTOOLS_MLINK", raising=False)
    (tmp_path / "data").mkdir()
    return bindir


def test_doctor_quick_detects_extras_without_subprocesses(fake_home, monkeypatch):
    from feynall_mcp import doctor

    calls: list[list[str]] = []
    real_run = doctor.subprocess.run

    def spy(argv, *a, **k):
        calls.append(list(argv) if isinstance(argv, (list, tuple)) else [str(argv)])
        return real_run(argv, *a, **k)

    monkeypatch.setattr(doctor.subprocess, "run", spy)
    entries = doctor._probe_extras("quick")
    assert calls == [], "quick mode must not spawn subprocesses for optional extras"
    for key in ("form", "ginsh", "looptools"):
        assert entries[key]["status"] == "ok", key
        assert entries[key]["optional"] is True
        assert entries[key]["path"].startswith(str(fake_home))
        assert entries[key]["functional_probe"]["status"] == "not_run"
    assert entries["looptools"]["mathlink_exe"] == str(fake_home / "LoopTools")

    report = doctor.run_doctor(mode="quick")
    assert report["tools"]["fermat"]["path"] == str(fake_home / "fer64")
    assert report["tools"]["form"]["status"] == "ok"


def test_doctor_verify_extras_probes(fake_home):
    from feynall_mcp import doctor

    entries = doctor._probe_extras("verify")
    assert entries["form"]["version"] == "5.0.2"
    assert entries["form"]["functional_probe"]["verified"] is True
    assert entries["ginsh"]["functional_probe"]["verified"] is True


def test_doctor_flags_old_form(fake_home):
    from feynall_mcp import doctor

    (fake_home / "form").write_text("#!/bin/sh\necho 'FORM 4.3.1 (Apr 11 2023) 64-bits'\n")
    entries = doctor._probe_extras("verify")
    assert entries["form"]["status"] == "degraded"
    assert "HyperFORM" in entries["form"]["note"]


def test_doctor_honours_fermatpath(fake_home, tmp_path, monkeypatch):
    from feynall_mcp import doctor

    custom = tmp_path / "custom_fer64"
    custom.write_text("#!/bin/sh\nexit 0\n")
    custom.chmod(0o755)
    monkeypatch.setenv("FERMATPATH", str(custom))
    report = doctor.run_doctor(mode="quick")
    assert report["tools"]["fermat"]["path"] == str(custom)


def test_wl_hep_probe_includes_extras_with_fixed_paths():
    import inspect

    from feynall_mcp import doctor

    src = inspect.getsource(doctor._probe_hep_packages_in_wolfram)
    assert '"PackageX"' in src and '"LoopTools_MathLink"' in src
    # fixed-path FileExistsQ checks, not extra recursive FileNames scans
    extras_part = src.split('"PackageX"')[1]
    assert "FileNames[" not in extras_part


# ------------------------------------------------------------------ runner env
def test_runner_auto_extras_env(fake_home, monkeypatch):
    from feynall_mcp.doctor import augmented_search_path
    from feynall_mcp.runners.local import auto_extras_env

    path = augmented_search_path()
    env = auto_extras_env({}, path)
    assert env["FERMATPATH"] == str(fake_home / "fer64")
    assert env["FEYNALL_LOOPTOOLS_MLINK"] == str(fake_home / "LoopTools")

    # profile / user settings always win
    assert "FERMATPATH" not in auto_extras_env({"fermat": "/opt/fer64"}, path)
    monkeypatch.setenv("FERMATPATH", "/elsewhere/fer64")
    assert "FERMATPATH" not in auto_extras_env({}, path)


# ------------------------------------------------------------------ templates (perf guard)
def _render(stage: str, tmp_path: Path, **opts) -> str:
    from feynall_mcp.templates import generate_stage_scripts

    ws = tmp_path / f"ws_{stage}_{len(opts)}"
    ws.mkdir()
    amp = ws / "amp.m"
    amp.write_text("{}")
    spec = {
        "process_id": "t",
        "families": [{
            "family_id": "f1", "loops": ["k1"], "external_momenta": ["p"],
            "propagators_wl": ["SFAD[{k1, m^2}]", "SFAD[{k1 - p, m^2}]"], "kinematics_wl": ["SPD[p, p] -> s"],
        }],
        "amp_file": str(amp),
    }
    sp = ws / "spec.json"
    sp.write_text(json.dumps(spec))
    res = generate_stage_scripts(stage=stage, spec_path=sp, workspace_dir=ws, options={"amp_file": str(amp), **opts})
    wl = [f for f in res["generated_files"] if f.endswith(".wl")]
    return Path(wl[0]).read_text(encoding="utf-8")


@pytest.mark.parametrize("stage", ["feyncalc", "feyncalc_auto"])
def test_feyncalc_templates_default_do_not_load_feynhelpers(stage, tmp_path):
    out = _render(stage, tmp_path)
    assert '$LoadAddOns = {"FeynArts"};' in out
    assert "FeynHelpers" not in out
    assert "FERMATPATH" not in out


@pytest.mark.parametrize("stage", ["feyncalc", "feyncalc_auto"])
def test_feyncalc_templates_opt_in_feynhelpers(stage, tmp_path):
    out = _render(stage, tmp_path, load_feynhelpers=True)
    assert '$LoadAddOns = {"FeynArts", "FeynHelpers"};' in out
    assert "FerPath" in out and "LToolsPath" in out
    assert "LToolsLoadLibrary[" not in out.replace("Options[LToolsLoadLibrary]", "").replace(
        "SetOptions[LToolsLoadLibrary", ""
    ), "LoopTools must never be loaded eagerly"
