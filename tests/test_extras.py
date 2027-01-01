"""Optional extras (FORM / Fermat / GiNaC ginsh / LoopTools / Package-X) integration tests.

Also guards the "no runtime slowdown" contract: defaults stay identical, quick doctor
does not spawn subprocesses for the extras, and FeynHelpers is never auto-loaded.
"""

from __future__ import annotations

import json
import os
import shutil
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
    assert "EXTRA_PKGS+=(ginac)" in brew_block and "EXTRA_PKGS+=(gcc)" in brew_block
    apt_block = text.split('if [[ "${PKG_MGR}" == "apt" ]]; then')[1].split('elif [[ "${PKG_MGR}" == "brew" ]]; then')[0]
    assert "EXTRA_PKGS+=(ginac-tools)" in apt_block and "EXTRA_PKGS+=(gfortran)" in apt_block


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
    assert "$env:FEYNALL_WL_EXTRAS" in ps1 and "finally {" in ps1


@pytest.mark.skipif(not shutil.which("pwsh"), reason="requires PowerShell")
@pytest.mark.parametrize("options,inherited,expected", [
    ("-Profile full", "0", "1"),
    ("-Profile full -NoExtras", "1", "0"),
    ("-Profile minimal -WithExtras", None, "1"),
    ("-Profile analytic", "1", "0"),
])
def test_powershell_extras_consistent_in_wsl_and_native_wl(tmp_path, options, inherited, expected):
    wolfram = tmp_path / "wolfram.ps1"
    wolfram.write_text('Write-Output "NATIVE=$env:FEYNALL_WL_EXTRAS"\n')
    env = dict(os.environ, FEYNALL_WOLFRAMSCRIPT=str(wolfram), TEST_SETUP=str(SCRIPTS / "setup_deps.ps1"))
    if inherited is None:
        env.pop("FEYNALL_WL_EXTRAS", None)
    else:
        env["FEYNALL_WL_EXTRAS"] = inherited
    run = subprocess.run(
        ["pwsh", "-NoProfile", "-NonInteractive", "-Command", """
        $ErrorActionPreference = 'Stop'
        function uv {}
        function wsl.exe {
            if ($args[0] -eq '-l') { 'Ubuntu' } else { "WSL=$args" }
        }
        & $env:TEST_SETUP -Yes -WithWL """ + options + """
        if (Test-Path Env:FEYNALL_WL_EXTRAS) { "AFTER=$env:FEYNALL_WL_EXTRAS" } else { 'AFTER=unset' }
        """],
        env=env, text=True, capture_output=True, timeout=30,
    )
    assert run.returncode == 0, run.stderr
    assert f"NATIVE={expected}" in run.stdout
    assert f"AFTER={inherited or 'unset'}" in run.stdout
    wsl = next(line for line in run.stdout.splitlines() if line.startswith("WSL="))
    assert ("--with-extras" if expected == "1" else "--no-extras") in wsl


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
        "lt": '#!/bin/sh\n[ "$*" = "1 1 1" ] || exit 1\necho " bb0  = (0.1862006358,0)"\n',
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
    for var in ("FEYNALL_BLADE_DIR", "FEYNALL_BLADE_CLI", "FEYNALL_AMFLOW_CLI",
                "FEYNALL_ENGINES_DIR", "FEYNALL_ENGINES_ROOT", "FERMATPATH", "FEYNALL_LOOPTOOLS_MLINK"):
        monkeypatch.delenv(var, raising=False)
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
    assert entries["looptools"]["functional_probe"]["verified"] is True


@pytest.mark.parametrize("name,key,body", [
    ("form", "form", "echo 'FORM 5.0.2'; exit 1"),
    ("form", "form", "echo 'unrelated program'"),
    ("form", "form", r"printf '\377'; exit 1"),
    ("ginsh", "ginsh", "echo 2; exit 1"),
    ("ginsh", "ginsh", "echo 'error on line 2'"),
    ("lt", "looptools", "echo localtunnel"),
    ("lt", "looptools", "echo 'bb0 = (0.9,0)'"),
    ("lt", "looptools", "echo 'bb0 = (0.1862,0)'; exit 1"),
])
def test_doctor_rejects_broken_or_unrelated_programs(fake_home, name, key, body):
    from feynall_mcp import doctor

    (fake_home / name).write_text("#!/bin/sh\n" + body + "\n")
    entry = doctor._probe_extras("verify")[key]
    assert entry["status"] == entry["functional_probe"]["status"] == "degraded"
    assert not entry["functional_probe"]["verified"]


def test_extra_timeout_is_local_to_the_failing_tool(fake_home, monkeypatch):
    from feynall_mcp import doctor

    run = subprocess.run

    def stalled_form(argv, **kwargs):
        if argv[0] == str(fake_home / "form"):
            raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
        return run(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", stalled_form)
    report = doctor._probe_extras("verify")
    assert report["form"]["status"] == "degraded"
    assert report["ginsh"]["status"] == report["looptools"]["status"] == "ok"


def test_quick_doctor_reuses_path_only_within_one_report(fake_home, monkeypatch):
    from feynall_mcp import doctor

    paths = []
    build_path = doctor.augmented_search_path

    def snapshot():
        paths.append(build_path())
        return paths[-1]

    monkeypatch.setattr(doctor, "augmented_search_path", snapshot)
    assert doctor.run_doctor(mode="quick")["tools"]["form"]["path"] == str(fake_home / "form")
    assert len(paths) == 1
    (fake_home / "form").unlink()
    replacement = fake_home.parents[1] / ".local/bin"
    replacement.mkdir(parents=True)
    shutil.copy2(fake_home / "lt", replacement / "form")
    assert doctor.run_doctor(mode="quick")["tools"]["form"]["path"] == str(replacement / "form")
    assert len(paths) == 2


def test_wsl_probe_finds_user_binaries_outside_login_path(fake_home, monkeypatch):
    from feynall_mcp import doctor

    run = subprocess.run

    def wsl(argv, **kwargs):
        if argv[1:] == ["-l", "-q"]:
            return subprocess.CompletedProcess(argv, 0, "Ubuntu\n".encode("utf-16-le"))
        assert argv[1:6] == ["-d", "Ubuntu", "--", "bash", "-lc"]
        # Emulate a login shell whose profile just reset PATH.
        return run(["bash", "-c", argv[-1]], env={"HOME": str(Path.home()), "PATH": "/usr/bin:/bin"}, **kwargs)

    monkeypatch.setattr(doctor.platform, "system", lambda: "Windows")
    monkeypatch.setattr(doctor.shutil, "which", lambda name: "wsl.exe")
    monkeypatch.setattr(doctor.subprocess, "run", wsl)
    tools = doctor._probe_wsl2_environment()["tools"]
    for name in ("fer64", "lt", "form", "LoopTools"):
        assert tools[name] == str(fake_home / name)


def test_wsl_extras_verify_in_selected_distro_only(fake_home, monkeypatch):
    from feynall_mcp import doctor

    tools = {name: str(fake_home / name) for name in ("form", "ginsh", "lt", "LoopTools", "fer64")}
    monkeypatch.setattr(doctor.platform, "system", lambda: "Windows")
    monkeypatch.setattr(doctor, "discover_wolfram_candidates", lambda **kwargs: [])
    monkeypatch.setattr(doctor, "_probe_wsl2_environment", lambda: {
        "available": True, "default_distro": "Ubuntu", "tools": tools,
    })
    probe = doctor._probe_cli_version
    calls = []

    def verify(argv, **kwargs):
        assert argv[:4] == ["wsl.exe", "-d", "Ubuntu", "--"]
        calls.append(argv[4])
        return probe(argv[4:], **kwargs)

    monkeypatch.setattr(doctor, "_probe_cli_version", verify)
    monkeypatch.setattr(doctor, "augmented_search_path", lambda: "/missing")
    quick = doctor.run_doctor(mode="quick")["tools"]
    assert not calls and quick["form"]["backend"] == quick["fermat"]["backend"] == "wsl2"
    assert not quick["looptools"]["functional_probe"]["verified"]
    (fake_home / "lt").write_text("#!/bin/sh\necho localtunnel\n")
    verified = doctor.run_doctor(mode="verify")["tools"]
    assert set(calls) == {tools[name] for name in ("form", "ginsh", "lt")}
    assert verified["form"]["functional_probe"]["verified"] and verified["ginsh"]["status"] == "ok"
    assert verified["looptools"]["status"] == "degraded"
    assert verified["looptools"]["mathlink_exe"] == tools["LoopTools"]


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
@pytest.mark.skipif(os.name == "nt", reason="uses Unix worker symlinks")
def test_local_kira_receives_fermat_installation_path(fake_home, tmp_path, monkeypatch):
    from feynall_mcp import server

    monkeypatch.delenv("FEYNALL_STRICT_TRUSTED_PATHS", raising=False)
    (fake_home / "link").symlink_to("fer64")
    (fake_home / "second").symlink_to("link")
    monkeypatch.setenv("FERMATPATH", str(fake_home / "second"))
    kira = fake_home / "kira"
    kira.write_text('#!/bin/sh\nprintf "%s" "$FERMATPATH" > fermat-path\n')
    kira.chmod(0o755)
    ws = tmp_path / "bubble"
    entry = ws / "04_ibp/jobs.yaml"
    entry.parent.mkdir(parents=True)
    entry.write_text("jobs: []\n")
    job = server.submit_job(str(ws), "ibp_kira", str(entry), profile="local", resources={"stage_inputs": True})
    status = server.job_status(str(ws), job["job_id"], wait_seconds=15)
    assert status["state"] == "SUCCEEDED", status
    path = Path(job["staged_dir"]) / "work/fermat-path"
    assert path.read_text() == str((fake_home / "fer64").resolve())


@pytest.mark.skipif(os.name == "nt", reason="uses Unix worker symlinks")
def test_local_kira_checks_configured_fermat_link_before_resolution(tmp_path, monkeypatch):
    from feynall_mcp.runners.local import LocalRunner
    from feynall_mcp.wl_guard import WLSecurityError

    monkeypatch.setenv("FEYNALL_STRICT_TRUSTED_PATHS", "1")
    monkeypatch.delenv("FEYNALL_ALLOW_UNSAFE_LOCATIONS", raising=False)
    ws = tmp_path / "workspace"
    entry = ws / "04_ibp/jobs.yaml"
    entry.parent.mkdir(parents=True)
    entry.write_text("jobs: []\n")
    link = ws / "fer64"
    link.symlink_to("/bin/true")
    runner = LocalRunner({
        "type": "local", "ascii_scratch_root": str(tmp_path / "scratch"),
        "tools": {"kira": "/bin/true", "fermat": str(link)},
    })
    with pytest.raises(WLSecurityError, match="inside workspace"):
        runner.submit(job_id="untrusted_link", stage="ibp_kira", entry_path=entry,
                      workspace_dir=ws, stage_input_dir=entry.parent)


def test_runner_auto_extras_env(fake_home, monkeypatch):
    from feynall_mcp.doctor import augmented_search_path
    from feynall_mcp.runners.local import auto_extras_env

    path = augmented_search_path()
    env = auto_extras_env({}, path)
    assert env["FERMATPATH"] == str(fake_home / "fer64")
    assert env["FEYNALL_LOOPTOOLS_MLINK"] == str(fake_home / "LoopTools")

    # profile / user settings always win
    assert auto_extras_env({"fermat": "/opt/fer64"}, path)["FERMATPATH"] == "/opt/fer64"
    monkeypatch.setenv("FERMATPATH", "/elsewhere/fer64")
    assert "FERMATPATH" not in auto_extras_env({}, path)


def test_quick_eval_supplies_same_paths_and_respects_overrides(fake_home, monkeypatch, tmp_path):
    from feynall_mcp import jobs

    seen = {}

    def launch(argv, *, env, **kwargs):
        seen.update(env)
        return 0, "", "", False

    monkeypatch.setattr(jobs, "_run_isolated_subprocess", launch)
    profile = {"type": "local", "wolframscript": "WolframKernel"}
    cfg = tmp_path / ".feynall.json"
    cfg.write_text(json.dumps({"profiles": {"local": profile}}))
    jobs.run_wolfram_eval_quick(workspace_dir=tmp_path, code='Get["generated-stage.wl"]')
    assert seen["FERMATPATH"] == str(fake_home / "fer64")
    assert seen["FEYNALL_LOOPTOOLS_MLINK"] == str(fake_home / "LoopTools")
    assert "FERMATPATH" not in os.environ

    profile["tools"] = {"looptools_mathlink": "/custom/LoopTools"}
    cfg.write_text(json.dumps({"profiles": {"local": profile}}))
    monkeypatch.setenv("FERMATPATH", "/custom/fer64")
    jobs.run_wolfram_eval_quick(workspace_dir=tmp_path, code="1+1")
    assert seen["FERMATPATH"] == "/custom/fer64"
    assert seen["FEYNALL_LOOPTOOLS_MLINK"] == "/custom/LoopTools"


def test_unrelated_stages_do_not_search_for_extras(monkeypatch):
    from feynall_mcp.runners.local import auto_extras_env

    monkeypatch.setattr(shutil, "which", lambda *a, **kw: pytest.fail("unexpected tool lookup"))
    for stage in ("pysecdec_aux", "ibp_blade", "feynrules", "feynarts", "assemble", "subtropica"):
        assert auto_extras_env({}, os.environ["PATH"], stage=stage) == {}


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
