"""Regression tests for SubTropica stnsLedger (H1), live benchmark skip handling (M1),
OS-aware Blade fallback discovery (M2), and HQET run_subtropica.wl ginsh handling (L1).
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "feynall"
SUBTROPICA_WL = PLUGIN_ROOT / "engines" / "subtropica" / "SubTropica.wl"
SUBTROPICA_INIT = PLUGIN_ROOT / "engines" / "subtropica" / "Kernel" / "init.m"
BENCHMARKS_DIR = REPO_ROOT / "benchmarks"
HQET_DIR = BENCHMARKS_DIR / "papers" / "04_linear_propagator_hqet"
RUN_SUBTROPICA_WL = HQET_DIR / "run_subtropica.wl"
RUN_AMFLOW_WL = HQET_DIR / "run_amflow.wl"
VERIFY_J9_PY = HQET_DIR / "verify_j9.py"
MASTERS_PY = PLUGIN_ROOT / "skills" / "feynall-run" / "scripts" / "masters.py"


def _find_wolframscript() -> str | None:
    for candidate in (
        os.environ.get("FEYNALL_WOLFRAMSCRIPT"),
        shutil.which("wolframscript"),
        str(Path.home() / ".local" / "bin" / "wolframscript"),
    ):
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_valid_blade_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "Blade.wl").write_text("(* stub *)\n", encoding="utf-8")
    (path / "install.m").write_text("(* stub *)\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# H1: SubTropica.wl stnsLedger membership & zero General::stnsleak on load
# ---------------------------------------------------------------------------


def test_h1_stnsledger_includes_feynall_runtime_helpers() -> None:
    text = SUBTROPICA_WL.read_text(encoding="utf-8")
    m = re.search(r"stnsLedger\s*=\s*\{(.*?)\}\}", text, flags=re.DOTALL)
    assert m is not None, "stnsLedger block not found in SubTropica.wl"
    ledger_body = m.group(1)
    assert '"stIsolateHFLRQ"' in ledger_body
    assert '"stDefaultLRBackend"' in ledger_body


@pytest.mark.parametrize("subkernel_mode", [False, True], ids=["interactive", "subkernel"])
def test_h1_live_subtropica_load_emits_zero_stnsleak(subkernel_mode: bool, tmp_path: Path) -> None:
    ws = _find_wolframscript()
    if not ws:
        pytest.skip("wolframscript not installed")
    init_escaped = str(SUBTROPICA_INIT).replace("\\", "\\\\").replace('"', '\\"')
    if subkernel_mode:
        code = f'Block[{{Global`$STSubkernelMode = True}}, Get["{init_escaped}"]]; Print["OK"]'
    else:
        code = f'Get["{init_escaped}"]; Print["OK"]'
    proc = subprocess.run(
        [ws, "-code", code],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr}\nstdout={proc.stdout}"
    assert "OK" in proc.stdout
    combined = proc.stdout + "\n" + proc.stderr
    assert "stnsleak" not in combined, f"Unexpected stnsleak warning:\n{combined}"


# ---------------------------------------------------------------------------
# M1: benchmarks/run_benchmarks.py live-mode skipped runs completion logic
# ---------------------------------------------------------------------------


def test_m1_paper_live_completed_handles_skipped_runs() -> None:
    rb = _load_module("run_benchmarks_m1_unit", BENCHMARKS_DIR / "run_benchmarks.py")

    # Executed run succeeded + explicitly skipped AMFlow -> completed
    assert rb._paper_live_completed(
        {
            "id": "01_shape_qcd_n11",
            "runs": {
                "run_subtropica.wl": {"exit_code": 0, "fresh_output": True},
                "run_amflow.wl": {"skipped": True, "reason": "AMFLOW_PATH not set"},
            },
        }
    )

    # Both runs executed and fresh -> completed
    assert rb._paper_live_completed(
        {
            "id": "01_shape_qcd_n11",
            "runs": {
                "run_subtropica.wl": {"exit_code": 0, "fresh_output": True},
                "run_amflow.wl": {"exit_code": 0, "fresh_output": True},
            },
        }
    )

    # All runs skipped (zero executed) -> NOT completed
    assert not rb._paper_live_completed(
        {
            "id": "01_shape_qcd_n11",
            "runs": {
                "run_amflow.wl": {"skipped": True, "reason": "AMFLOW_PATH not set"},
            },
        }
    )

    # Empty runs -> NOT completed
    assert not rb._paper_live_completed({"id": "01_shape_qcd_n11", "runs": {}})

    # Non-skipped run failed -> NOT completed even if sibling was skipped
    assert not rb._paper_live_completed(
        {
            "id": "01_shape_qcd_n11",
            "runs": {
                "run_subtropica.wl": {"exit_code": 1, "fresh_output": False},
                "run_amflow.wl": {"skipped": True, "reason": "AMFLOW_PATH not set"},
            },
        }
    )


def test_m1_live_cli_exits_zero_when_amflow_skipped_and_subtropica_fresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rb = _load_module("run_benchmarks_m1_cli", BENCHMARKS_DIR / "run_benchmarks.py")

    paper_dir = tmp_path / "papers" / "01_shape_qcd_n11"
    paper_dir.mkdir(parents=True)
    (paper_dir / "benchmark.json").write_text(
        json.dumps({"id": "01_shape_qcd_n11", "paper": {"arxiv": "2401.00000"}}),
        encoding="utf-8",
    )
    (paper_dir / "run_subtropica.wl").write_text('$CharacterEncoding = "UTF-8";\n', encoding="utf-8")
    (paper_dir / "run_amflow.wl").write_text('$CharacterEncoding = "UTF-8";\n', encoding="utf-8")

    fake_ws = tmp_path / "fake_wolframscript.sh"
    fake_ws.write_text(
        "#!/bin/sh\n"
        'printf \'{"ok": true}\\n\' > out_subtropica.json\n'
        "exit 0\n",
        encoding="utf-8",
    )
    fake_ws.chmod(fake_ws.stat().st_mode | stat.S_IXUSR)

    monkeypatch.setattr(rb, "PAPERS_DIR", tmp_path / "papers")
    monkeypatch.setenv("FEYNALL_WOLFRAMSCRIPT", str(fake_ws))
    monkeypatch.delenv("AMFLOW_PATH", raising=False)

    out_json = tmp_path / "live_report.json"
    rc = rb.main(["--mode", "live", "--paper", "01_shape_qcd_n11", "--json-out", str(out_json)])
    assert rc == 0

    report = json.loads(out_json.read_text(encoding="utf-8"))
    runs = report["papers"][0]["runs"]
    assert runs["run_subtropica.wl"]["fresh_output"] is True
    assert runs["run_amflow.wl"]["skipped"] is True


def test_m1_live_cli_exits_one_when_all_runs_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rb = _load_module("run_benchmarks_m1_all_skipped", BENCHMARKS_DIR / "run_benchmarks.py")

    paper_dir = tmp_path / "papers" / "02_only_amflow"
    paper_dir.mkdir(parents=True)
    (paper_dir / "benchmark.json").write_text(
        json.dumps({"id": "02_only_amflow", "paper": {"arxiv": "2401.00001"}}),
        encoding="utf-8",
    )
    (paper_dir / "run_amflow.wl").write_text('$CharacterEncoding = "UTF-8";\n', encoding="utf-8")

    monkeypatch.setattr(rb, "PAPERS_DIR", tmp_path / "papers")
    monkeypatch.setenv("FEYNALL_WOLFRAMSCRIPT", "/bin/true")
    monkeypatch.delenv("AMFLOW_PATH", raising=False)

    rc = rb.main(["--mode", "live", "--paper", "02_only_amflow"])
    assert rc == 1


def test_m1_live_cli_preserves_exit_code_three_for_unverified_j9(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rb = _load_module("run_benchmarks_m1_j9", BENCHMARKS_DIR / "run_benchmarks.py")

    monkeypatch.setenv("FEYNALL_WOLFRAMSCRIPT", "/bin/true")
    monkeypatch.setattr(rb, "discover_paper_dirs", lambda _sel=None: [tmp_path / "04_linear_propagator_hqet"])
    monkeypatch.setattr(
        rb,
        "run_paper_live",
        lambda _d, _ws, timeout_sec=600: {
            "id": "04_linear_propagator_hqet",
            "arxiv": "2201.11636",
            "timing_sec": 1.0,
            "runs": {
                "run_subtropica.wl": {"exit_code": 0, "fresh_output": True},
                "run_amflow.wl": {"exit_code": 0, "fresh_output": True},
            },
            "j9": {"target_verified": False, "status": "computed_unverified", "reason": "needs verify_j9.py"},
        },
    )

    assert rb.main(["--mode", "live"]) == 3


# ---------------------------------------------------------------------------
# M2: OS-aware Blade fallback discovery (masters.py, verify_j9.py, run_amflow.wl)
# ---------------------------------------------------------------------------


def _load_blade_resolvers():
    scripts_dir = str(MASTERS_PY.parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    masters_mod = _load_module("masters_m2_test", MASTERS_PY)
    verify_j9_mod = _load_module("verify_j9_m2_test", VERIFY_J9_PY)
    return [
        pytest.param(masters_mod, id="masters.py"),
        pytest.param(verify_j9_mod, id="verify_j9.py"),
    ]


@pytest.mark.parametrize("mod", _load_blade_resolvers())
def test_m2_blade_discovery_linux_and_macos(mod, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FEYNALL_BLADE_DIR", raising=False)

    # 1. Linux: finds ~/.feynall/engines/blade/linux/blade and ignores apple-silicon/blade
    home_linux = tmp_path / "home_linux"
    _make_valid_blade_dir(home_linux / ".feynall/engines/blade/apple-silicon/blade")
    linux_blade = _make_valid_blade_dir(home_linux / ".feynall/engines/blade/linux/blade")
    assert mod.resolve_blade_dir(home=home_linux, system="Linux", machine="x86_64") == linux_blade.resolve()

    # 2. Linux: does NOT pick apple-silicon/blade when no Linux or generic build exists
    home_linux_only_mac = tmp_path / "home_linux_only_mac"
    _make_valid_blade_dir(home_linux_only_mac / ".feynall/engines/blade/apple-silicon/blade")
    resolved_missing = mod.resolve_blade_dir(home=home_linux_only_mac, system="Linux", machine="x86_64")
    assert not mod._is_valid_blade_dir(resolved_missing)
    assert "apple-silicon" not in str(resolved_missing)

    # 3. Linux: falls back to generic ~/.feynall/engines/blade when platform dir absent
    home_generic = tmp_path / "home_generic"
    generic_blade = _make_valid_blade_dir(home_generic / ".feynall/engines/blade")
    assert mod.resolve_blade_dir(home=home_generic, system="Linux", machine="x86_64") == generic_blade.resolve()
    assert mod.resolve_blade_dir(home=home_generic, system="Darwin", machine="arm64") == generic_blade.resolve()
    assert mod.resolve_blade_dir(home=home_generic, system="Darwin", machine="x86_64") == generic_blade.resolve()

    # 4. macOS ARM64: finds apple-silicon/blade and ignores linux/blade
    home_mac = tmp_path / "home_mac"
    _make_valid_blade_dir(home_mac / ".feynall/engines/blade/linux/blade")
    mac_blade = _make_valid_blade_dir(home_mac / ".feynall/engines/blade/apple-silicon/blade")
    assert mod.resolve_blade_dir(home=home_mac, system="Darwin", machine="arm64") == mac_blade.resolve()

    # 5. Incomplete platform subdir (missing install.m) falls back to valid generic dir
    home_incomplete = tmp_path / "home_incomplete"
    (home_incomplete / ".feynall/engines/blade/linux/blade").mkdir(parents=True)
    (home_incomplete / ".feynall/engines/blade/linux/blade/Blade.wl").write_text("(* incomplete *)\n", encoding="utf-8")
    fallback_generic = _make_valid_blade_dir(home_incomplete / ".feynall/engines/blade")
    assert mod.resolve_blade_dir(home=home_incomplete, system="Linux", machine="x86_64") == fallback_generic.resolve()

    # 6. Explicit FEYNALL_BLADE_DIR and explicit arg take precedence (never silently overridden)
    env_dir = tmp_path / "env_blade"
    explicit_dir = tmp_path / "explicit_blade"
    monkeypatch.setenv("FEYNALL_BLADE_DIR", str(env_dir))
    assert mod.resolve_blade_dir(home=home_linux, system="Linux", machine="x86_64") == env_dir.resolve()
    assert mod.resolve_blade_dir(explicit_dir, home=home_linux, system="Linux", machine="x86_64") == explicit_dir.resolve()


def test_m2_run_amflow_wl_blade_discovery_os_aware(tmp_path: Path) -> None:
    source = RUN_AMFLOW_WL.read_text(encoding="utf-8")
    assert '$SystemID === "MacOSX-ARM64"' in source
    assert 'StringStartsQ[$SystemID, "Linux"]' in source
    assert '"linux"' in source and '"apple-silicon"' in source

    ws = _find_wolframscript()
    if not ws:
        pytest.skip("wolframscript not installed")

    # Extract the exact bladeDir discovery block from run_amflow.wl (before the Missing Blade Exit[1])
    start = source.index('bladeDir = Environment["FEYNALL_BLADE_DIR"];')
    end = source.index('If[!StringQ[bladeDir] || bladeDir === "" ||')
    discovery_block = source[start:end]

    home_dir = tmp_path / "fake_home"
    linux_blade = _make_valid_blade_dir(home_dir / ".feynall/engines/blade/linux/blade")
    mac_blade = _make_valid_blade_dir(home_dir / ".feynall/engines/blade/apple-silicon/blade")
    generic_home = tmp_path / "generic_home"
    generic_blade = _make_valid_blade_dir(generic_home / ".feynall/engines/blade")
    mac_only_home = tmp_path / "mac_only_home"
    _make_valid_blade_dir(mac_only_home / ".feynall/engines/blade/apple-silicon/blade")

    sim_block = discovery_block.replace("$HomeDirectory", "mockHome").replace("$SystemID", "mockSystemID")
    harness = tmp_path / "test_blade_discovery.wl"
    harness.write_text(
        f"""
testCase[mockHome_, mockSystemID_] := Module[{{bladeDir}},
{sim_block}
  bladeDir
];
rLinux = testCase[{json.dumps(str(home_dir))}, "Linux-x86-64"];
rMac = testCase[{json.dumps(str(home_dir))}, "MacOSX-ARM64"];
rGeneric = testCase[{json.dumps(str(generic_home))}, "Linux-x86-64"];
rLinuxMacOnly = testCase[{json.dumps(str(mac_only_home))}, "Linux-x86-64"];
rIntelMac = testCase[{json.dumps(str(generic_home))}, "MacOSX-x86-64"];
Print["LINUX=", rLinux];
Print["MAC=", rMac];
Print["GENERIC=", rGeneric];
Print["LINUX_MAC_ONLY_EMPTY=", rLinuxMacOnly === ""];
Print["INTEL_MAC=", rIntelMac];
""",
        encoding="utf-8",
    )
    env = {k: v for k, v in os.environ.items() if k != "FEYNALL_BLADE_DIR"}
    proc = subprocess.run(
        [ws, "-file", str(harness)],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr}\nstdout={proc.stdout}"
    assert f"LINUX={linux_blade}" in proc.stdout, proc.stdout
    assert f"MAC={mac_blade}" in proc.stdout, proc.stdout
    assert f"GENERIC={generic_blade}" in proc.stdout, proc.stdout
    assert "LINUX_MAC_ONLY_EMPTY=True" in proc.stdout, proc.stdout
    assert f"INTEL_MAC={generic_blade}" in proc.stdout, proc.stdout

    # Also verify unmodified discovery_block honors FEYNALL_BLADE_DIR override live
    override_dir = tmp_path / "override_blade"
    override_harness = tmp_path / "test_blade_override.wl"
    override_harness.write_text(f"{discovery_block}\nPrint[\"OVERRIDE=\", bladeDir];\n", encoding="utf-8")
    env_override = {**env, "FEYNALL_BLADE_DIR": str(override_dir)}
    proc2 = subprocess.run(
        [ws, "-file", str(override_harness)],
        cwd=str(tmp_path),
        env=env_override,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc2.returncode == 0, f"stderr={proc2.stderr}\nstdout={proc2.stdout}"
    assert f"OVERRIDE={override_dir}" in proc2.stdout, proc2.stdout


# ---------------------------------------------------------------------------
# L1: run_subtropica.wl ginsh resolution, cleanup, and exact zero regex
# ---------------------------------------------------------------------------


def test_l1_run_subtropica_source_and_regex_precision() -> None:
    source = RUN_SUBTROPICA_WL.read_text(encoding="utf-8")
    assert "SubTropica`$GinshCommand" in source
    assert "WithCleanup[" in source and "DeleteFile[inputPath]" in source
    assert "SetDirectory[scratchDir]" in source and "DeleteDirectory[scratchDir" in source

    m = re.search(r'AllTrue\[rows,\s*StringMatchQ\[#,\s*RegularExpression\["([^"]+)"\]\]', source)
    assert m is not None, "ginsh output regex not found in run_subtropica.wl"
    pattern = re.compile(m.group(1))

    # Exact zero forms allowed
    for valid_zero in ("0", "-0", "0.0", "-0.0", "0.000"):
        assert pattern.fullmatch(valid_zero), f"Should accept exact zero {valid_zero!r}"

    # High-precision (>=35 fractional digits) non-zero forms allowed
    assert pattern.fullmatch("1." + "2" * 35)
    assert pattern.fullmatch("-0." + "0" * 34 + "1")
    assert pattern.fullmatch("-1." + "3" * 50 + "E-12")
    assert pattern.fullmatch("2." + "4" * 40 + "e+3")

    # Low-precision non-zero or garbage outputs must STILL be rejected
    for invalid in (
        "1",
        "-1",
        "1.0",
        "0.1",
        "-0.5",
        "0." + "1" * 34,
        "1.234567890123456789E-5",
        "NaN",
        "G({0,1},1)",
        "",
    ):
        assert not pattern.fullmatch(invalid), f"Should reject low-precision/invalid output {invalid!r}"


def test_l1_live_fixed_point_numbers_ginsh_fallback_zero_and_cleanup(tmp_path: Path) -> None:
    ws = _find_wolframscript()
    if not ws:
        pytest.skip("wolframscript not installed")

    source = RUN_SUBTROPICA_WL.read_text(encoding="utf-8")
    wl_string_line = next(line for line in source.splitlines() if line.startswith("wlString["))
    fp_start = source.index("fixedPointNumbers[values_, e_] := Module[")
    fp_end = source.index("\nfixedPointPoles[")
    fp_def = source[fp_start:fp_end]

    # Create mock ginsh scripts NOT on PATH to verify SubTropica`$GinshCommand fallback
    mock_ok = tmp_path / "custom_dir" / "mock_ginsh_ok.sh"
    mock_ok.parent.mkdir(parents=True)
    val_45 = "1.234567890123456789012345678901234567890123456"
    mock_ok.write_text(
        "#!/bin/sh\n"
        'printf "0\\n0.0\\n%s\\n" "' + val_45 + '"\n'
        "exit 0\n",
        encoding="utf-8",
    )
    mock_ok.chmod(mock_ok.stat().st_mode | stat.S_IXUSR)

    mock_lowprec = tmp_path / "custom_dir" / "mock_ginsh_lowprec.sh"
    mock_lowprec.write_text(
        "#!/bin/sh\n"
        'printf "0\\n0.12345\\n%s\\n" "' + val_45 + '"\n'
        "exit 0\n",
        encoding="utf-8",
    )
    mock_lowprec.chmod(mock_lowprec.stat().st_mode | stat.S_IXUSR)

    work_ok = tmp_path / "work_ok"
    work_ok.mkdir()
    work_fail = tmp_path / "work_fail"
    work_fail.mkdir()

    init_escaped = str(SUBTROPICA_INIT).replace("\\", "\\\\").replace('"', '\\"')
    harness = tmp_path / "test_l1_ginsh.wl"
    harness.write_text(
        f"""
Block[{{Global`$STSubkernelMode = True}}, Get["{init_escaped}"]];
{wl_string_line}
{fp_def}

e = SubTropica`eps;
vals = {{Hlog[1, {{2}}], Hlog[1, {{3}}], Hlog[1, {{4}}], 1}};

(* Case 1: resolves via SubTropica`$GinshCommand, accepts "0", "0.0", and 45-digit float, cleans up temp file *)
work = {json.dumps(str(work_ok))};
SubTropica`$GinshCommand = {json.dumps(str(mock_ok))};
resOk = fixedPointNumbers[vals, e];
Print["OK_ASSOC=", AssociationQ[resOk]];
Print["OK_M4=", If[AssociationQ[resOk], resOk["-4"]["re"], "FAIL"]];
Print["OK_M3=", If[AssociationQ[resOk], resOk["-3"]["re"], "FAIL"]];
Print["OK_M2=", If[AssociationQ[resOk], StringTake[resOk["-2"]["re"], UpTo[16]], "FAIL"]];

(* Case 2: rejects low-precision non-zero output and still cleans up temp file *)
work = {json.dumps(str(work_fail))};
SubTropica`$GinshCommand = {json.dumps(str(mock_lowprec))};
resFail = fixedPointNumbers[vals, e];
Print["FAIL_IS_FAILED=", resFail === $Failed];
""",
        encoding="utf-8",
    )

    proc = subprocess.run(
        [ws, "-file", str(harness)],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr}\nstdout={proc.stdout}"
    assert "OK_ASSOC=True" in proc.stdout, proc.stdout
    assert "OK_M4=0" in proc.stdout, proc.stdout
    assert "OK_M3=0" in proc.stdout, proc.stdout
    assert "OK_M2=1.23456789012345" in proc.stdout, proc.stdout
    assert "FAIL_IS_FAILED=True" in proc.stdout, proc.stdout
    assert list(work_ok.glob("j9-*.ginsh")) == []
    assert list(work_fail.glob("j9-*.ginsh")) == []
