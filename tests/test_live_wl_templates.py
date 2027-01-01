"""Regression tests for WL templates (H2, H3, H4, M2, M3, M4) including live Wolfram 14.x checks."""

from __future__ import annotations

from decimal import Decimal
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

import pytest

from feynall_mcp.templates import generate_stage_scripts, render_template

PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "feynall"
BUNDLED_AMFLOW = PLUGIN / "engines" / "amflow"
BUNDLED_SUBTROPICA = PLUGIN / "engines" / "subtropica"


def _find_wolfram_kernel() -> str | None:
    for name in ("WolframKernel", "wolfram", "math"):
        found = shutil.which(name)
        if found:
            return found
    for candidate in (
        Path.home() / ".local" / "bin" / "WolframKernel",
        Path("/Applications/Mathematica.app/Contents/MacOS/WolframKernel"),
        Path("/Applications/Wolfram.app/Contents/MacOS/WolframKernel"),
    ):
        if candidate.is_file():
            return str(candidate)
    return None


WOLFRAM_KERNEL = _find_wolfram_kernel()


@pytest.fixture(autouse=True)
def isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEYNALL_PLUGIN_ROOT", str(PLUGIN))
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OMP_NUM_THREADS", "1")


def _write_tadpole_spec(ws: Path, family_id: str = "tad1m") -> Path:
    spec = ws / "family.json"
    spec.write_text(
        json.dumps(
            {
                "family_id": family_id,
                "loops": ["k1"],
                "external_momenta": [],
                "kinematics_wl": [],
                "propagators_wl": ["k1^2 - m2"],
                "mass_dimensions": {"m2": 2},
                "target_max_eps_order": 2,
            }
        ),
        encoding="utf-8",
    )
    return spec


def _run_wl(script: Path, cwd: Path, *, env_updates: dict[str, str | None] | None = None, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    assert WOLFRAM_KERNEL is not None
    env = os.environ.copy()
    env.setdefault("OMP_NUM_THREADS", "1")
    for key, value in (env_updates or {}).items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return subprocess.run(
        [WOLFRAM_KERNEL, "-noinit", "-noprompt", "-script", str(script)],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout,
    )


# ---------------------------------------------------------------------------
# Fast offline template rendering & contract tests
# ---------------------------------------------------------------------------


def test_amflow_template_strict_reducer_gates_blade_fallback_and_ascii(tmp_path: Path) -> None:
    spec = _write_tadpole_spec(tmp_path)

    res_default = generate_stage_scripts(
        stage="amflow",
        workspace_dir=tmp_path,
        spec_path=spec,
        options={"amflow_dir": str(BUNDLED_AMFLOW), "threads": 1},
    )
    wl_default = Path(res_default["entry_script_path"]).read_text(encoding="utf-8")
    assert wl_default.isascii()
    assert '"SkipReduction" -> True' not in wl_default
    assert 'If[!TrueQ[AMFlow`Private`$SkipReduction],' in wl_default
    assert 'FileType[FileNameJoin[{d, f}]] === File' in wl_default
    assert 'FileType[p] === File' in wl_default
    assert 'Missing FiniteFlow+LiteRed dependencies' in wl_default
    assert 'Missing FIRE+LiteRed dependencies' in wl_default
    assert 'Missing Kira dependencies' in wl_default
    assert 'kiraMode =!= "FireFly"' in wl_default
    assert 'If[MemberQ[{"", "Blade"}, reducer] && !StringQ[bladeDir],' in wl_default
    assert 'StringTrim[bladeDir] =!= ""' in wl_default
    assert 'FileNameJoin[{$HomeDirectory, ".feynall", "engines", "blade"}]' in wl_default
    assert 'FileNameJoin[{$HomeDirectory, ".feynall", "engines", "blade", "linux", "blade"}]' in wl_default
    assert 'FileNameJoin[{$HomeDirectory, ".feynall", "engines", "blade", "apple-silicon", "blade"}]' in wl_default
    assert 'If[IntegerQ[$MaxLicenseProcesses] && $MaxLicenseProcesses <= 2, 1, 1]' in wl_default

    res_4t = generate_stage_scripts(
        stage="amflow",
        workspace_dir=tmp_path,
        spec_path=spec,
        options={"amflow_dir": str(BUNDLED_AMFLOW), "threads": 4},
    )
    wl_4t = Path(res_4t["entry_script_path"]).read_text(encoding="utf-8")
    assert 'AMFlowInfo["NThread"]      = If[IntegerQ[$MaxLicenseProcesses] && $MaxLicenseProcesses <= 2, 1, 4];' in wl_4t

    res_skip = generate_stage_scripts(
        stage="amflow",
        workspace_dir=tmp_path,
        spec_path=spec,
        options={"amflow_dir": str(BUNDLED_AMFLOW), "skip_reduction": True, "threads": 1},
    )
    wl_skip = Path(res_skip["entry_script_path"]).read_text(encoding="utf-8")
    assert 'SetAMFOptions["SkipReduction" -> True];' in wl_skip

    res_non_ascii_blade = generate_stage_scripts(
        stage="amflow",
        workspace_dir=tmp_path,
        spec_path=spec,
        options={"amflow_dir": str(BUNDLED_AMFLOW), "blade_dir": "/opt/模型/Blade", "threads": 1},
    )
    assert res_non_ascii_blade["ascii_safe_encoded"] is True
    wl_blade = Path(res_non_ascii_blade["entry_script_path"]).read_text(encoding="utf-8")
    assert wl_blade.isascii()
    assert r'\:6a21\:578b' in wl_blade


def test_feynrules_template_wolfram14_unprotect_and_parallel_guard(tmp_path: Path) -> None:
    spec = tmp_path / "model.json"
    spec.write_text(
        json.dumps({"model_name": "Demo", "source_fr": str(tmp_path / "Demo.fr"), "lagrangian_symbol": "LTotal"}),
        encoding="utf-8",
    )
    res = generate_stage_scripts(stage="feynrules", workspace_dir=tmp_path, spec_path=spec)
    src = Path(res["entry_script_path"]).read_text(encoding="utf-8")
    assert src.isascii()
    unprotect_idx = src.index("Quiet[Unprotect[System`Commutator, System`MatrixSymbol]];")
    parallel_idx = src.index("If[!ValueQ[FR$Parallel], FR$Parallel = False];")
    needs_idx = src.index('Needs["FeynRules`"]')
    assert unprotect_idx < needs_idx
    assert parallel_idx < needs_idx


def test_feynarts_template_headless_unix_paint_skip_and_override(tmp_path: Path) -> None:
    spec = tmp_path / "model.json"
    spec.write_text(
        json.dumps(
            {
                "model_name": "Demo",
                "feynarts_model_prefix": "SM",
                "process": {"incoming": ["S[1]"], "outgoing": ["S[1]"]},
            }
        ),
        encoding="utf-8",
    )
    res_default = generate_stage_scripts(stage="feynarts", workspace_dir=tmp_path, spec_path=spec)
    src_default = Path(res_default["entry_script_path"]).read_text(encoding="utf-8")
    assert src_default.isascii()
    assert "forcePaintPdf = False;" in src_default
    assert '$OperatingSystem === "Unix" && $FrontEnd === Null && !forcePaintPdf' in src_default
    assert "tPaint = 0.;" in src_default
    assert "TimeConstrained[" in src_default

    res_forced = generate_stage_scripts(
        stage="feynarts", workspace_dir=tmp_path, spec_path=spec, options={"paint_pdf": True}
    )
    src_forced = Path(res_forced["entry_script_path"]).read_text(encoding="utf-8")
    assert "forcePaintPdf = True;" in src_forced


def test_subtropica_template_tristate_hyperflint_and_postprocess_rules(tmp_path: Path) -> None:
    spec = _write_tadpole_spec(tmp_path)

    wl_auto = Path(
        generate_stage_scripts(stage="subtropica", workspace_dir=tmp_path, spec_path=spec)["entry_script_path"]
    ).read_text(encoding="utf-8")
    assert wl_auto.isascii()
    assert "FEYNALL_FORM_PATH" not in wl_auto and "HyperFORM" not in wl_auto
    assert 'hfAvailable = (stHasBuiltinPropSign || $SystemID =!= "MacOSX-ARM64") && TrueQ[SubTropica`$HyperFLINTAvailable];' in wl_auto
    assert 'lrBackend = If[hfAvailable && (stHasBuiltinPropSign || $SystemID =!= "MacOSX-ARM64"), "HyperFLINT", "HyperIntica"];' in wl_auto
    assert "PolyGamma[1] -> -EulerGamma" in wl_auto
    assert "PolyGamma[0, 1] -> -EulerGamma" in wl_auto
    assert "PolyGamma[n_Integer?Positive, 1] :> (-1)^(n + 1) * Factorial[n] * Zeta[n + 1]" in wl_auto
    assert 'SymbolName[h] === "mzv" && n > 1' in wl_auto
    assert "AllTrue[Values[cMap], TrueQ[PossibleZeroQ[#]] &]" in wl_auto
    assert "[FeynALL][SubTropica][INFO]" in wl_auto
    # Scaleless / UV-finite zeros must NOT be rejected inside the error gate.
    err_gate = wl_auto.split("[FeynALL][ERROR] Missing or unevaluated Laurent coefficients")[0].splitlines()[-1]
    assert "PossibleZeroQ" not in err_gate

    wl_true = Path(
        generate_stage_scripts(
            stage="subtropica", workspace_dir=tmp_path, spec_path=spec, options={"use_hyperflint": True}
        )["entry_script_path"]
    ).read_text(encoding="utf-8")
    assert "If[!TrueQ[SubTropica`$HyperFLINTAvailable]," in wl_true
    assert "hfAvailable = True;" in wl_true

    wl_false = Path(
        generate_stage_scripts(
            stage="subtropica", workspace_dir=tmp_path, spec_path=spec, options={"use_hyperflint": False}
        )["entry_script_path"]
    ).read_text(encoding="utf-8")
    assert "hfAvailable = False;" in wl_false
    assert "Requested HyperFLINT is unavailable" not in wl_false


@pytest.mark.skipif(WOLFRAM_KERNEL is None or os.name == "nt", reason="needs a POSIX Wolfram kernel")
def test_subtropica_hyperform_uses_worker_path(tmp_path: Path):
    form = tmp_path / "bin" / "form"
    form.parent.mkdir()
    form.write_text("#!/bin/sh\nexit 0\n")
    form.chmod(0o755)
    result = generate_stage_scripts(
        stage="subtropica", workspace_dir=tmp_path, spec_path=_write_tadpole_spec(tmp_path),
        options={"integrator": "HyperFORM", "subtropica_dir": str(BUNDLED_SUBTROPICA)},
    )
    wl = Path(result["entry_script_path"]).read_text()
    assert '"Integrator" -> "HyperFORM"' in wl and '"engine" -> "HyperFORM"' in wl
    # Run the real loader and path setup, stopping before the polymake dependency gate.
    script = tmp_path / "check-path.wl"
    script.write_text(wl.split("requestedPolymake =", 1)[0] + """
If[SubTropica`stHyperFormBinary[] === Environment["EXPECTED_FORM"], Print["FORM_PATH_OK"], Exit[2]];
""")
    proc = _run_wl(script, tmp_path, env_updates={
        "PATH": str(form.parent) + os.pathsep + os.environ["PATH"],
        "FEYNALL_FORM_PATH": None, "EXPECTED_FORM": str(form),
    })
    assert proc.returncode == 0 and "FORM_PATH_OK" in proc.stdout, proc.stdout + proc.stderr


@pytest.mark.skipif(WOLFRAM_KERNEL is None or os.name == "nt", reason="needs a POSIX Wolfram kernel")
@pytest.mark.parametrize(("system_id", "build", "override", "expected"), [
    ("MacOSX-ARM64", "apple-silicon/blade", None, "apple-silicon/blade"),
    ("Linux-x86-64", "linux/blade", None, "linux/blade"),
    ("Linux-ARM64", "linux", None, "linux"),
    ("MacOSX-x86-64", ".", None, "."),
    ("Linux-x86-64", "apple-silicon/blade", None, None),
    ("MacOSX-ARM64", "linux/blade", None, None),
    ("MacOSX-x86-64", "apple-silicon/blade", None, None),
    ("MacOSX-ARM64", "apple-silicon/blade", "custom build", "custom build"),
    ("MacOSX-ARM64", "apple-silicon/blade", "", None),
    ("MacOSX-ARM64", "apple-silicon/blade", "incomplete", None),
    ("Linux-x86-64", "incomplete", None, None),
    ("Linux-x86-64", "Applications/Blade", None, "Applications/Blade"),
])
def test_doctor_blade_discovery(tmp_path, monkeypatch, system_id, build, override, expected):
    from feynall_mcp import doctor

    home = tmp_path / "home"
    root = home / ".feynall/engines/blade"
    paths = {
        "Applications/Blade": home / "Applications/Blade",
        "incomplete": home / "unbuilt",
        "custom build": tmp_path / "custom build",
    }

    def build_path(name):
        return paths.get(name, root / name)

    for name in (build, override):
        if not name:
            continue
        directory = build_path(name)
        directory.mkdir(parents=True, exist_ok=True)
        # Discovery must never execute code from a candidate.
        (directory / "Blade.wl").write_text("Exit[9];")
        if name != "incomplete":
            (directory / "install.m").write_text("Exit[9];")
    monkeypatch.delenv("FEYNALL_BLADE_DIR", raising=False)
    if override is not None:
        monkeypatch.setenv("FEYNALL_BLADE_DIR", str(build_path(override)) if override else "")
    monkeypatch.setenv("DOCTOR_TEST_HOME", str(home))
    os_name = "MacOSX" if system_id.startswith("MacOSX") else "Unix"
    monkeypatch.delenv("FEYNALL_LITERED_DIR", raising=False)
    if os_name == "MacOSX":
        litered = home / "Library/Mathematica/Applications/LiteRed2/Source/LiteRed2026.m"
    else:
        litered = home / "Applications/LiteRed/LiteRed.m"
    litered.parent.mkdir(parents=True)
    litered.write_text("Exit[9];")
    (litered.parent / "LiteRedExample.m").touch()
    prefix = ('With[{$UserBaseDirectory=Environment["DOCTOR_TEST_HOME"],'
              '$BaseDirectory=Environment["DOCTOR_TEST_HOME"],$HomeDirectory=Environment["DOCTOR_TEST_HOME"],'
              f'$SystemID="{system_id}",$OperatingSystem="{os_name}"}},\n')
    isolated = doctor._run_isolated_subprocess

    def probe(argv, **kwargs):
        return isolated([*argv[:-1], prefix + argv[-1] + "]"], **kwargs)

    monkeypatch.setattr(doctor, "_run_isolated_subprocess", probe)
    result = doctor._probe_hep_packages_in_wolfram({"path": WOLFRAM_KERNEL, "kind": "kernel"})
    assert result["Blade"] is (expected is not None)
    assert result["BladePath"] == (str(build_path(expected)) if expected else "")
    assert (result["Blade"] and result["BladeLegacy"]) is (build == "Applications/Blade")
    assert result["LiteRed"] and result["LiteRedPath"] == str(litered)


@pytest.mark.skipif(WOLFRAM_KERNEL is None or os.name == "nt", reason="needs a POSIX Wolfram kernel")
def test_wl_installer_and_doctor_agree_on_addons(tmp_path, monkeypatch):
    from feynall_mcp import doctor

    apps = tmp_path / "Applications"
    (apps / "FeynCalc").mkdir(parents=True)
    (apps / "FeynCalc/FeynCalc.m").touch()
    legacy = apps / "FeynHelpers"
    core = legacy / "ExternalTools/OneLoopFromPackageX/OneLoop.m"
    core.parent.mkdir(parents=True)
    core.touch()
    (legacy / "FeynHelpers.m").touch()
    (apps / "X").mkdir()
    st = tmp_path / ".feynall/engines/subtropica/feynall-fast"
    st.mkdir(parents=True)
    (st / "SubTropica.wl").touch()
    source = tmp_path / ".feynall/bin/LoopTools"
    source.parent.mkdir()
    source.write_text("test executable")
    nested = apps / "FeynCalc/AddOns/FeynHelpers"
    target = nested / "ExternalTools/LoopTools/LoopTools"
    # Bind all Wolfram application roots to the fixture for both scripts.
    monkeypatch.setenv("TEST_APPS_ROOT", str(tmp_path))
    monkeypatch.delenv("FEYNALL_LOOPTOOLS_MLINK", raising=False)
    prefix = ('With[{$UserBaseDirectory=Environment["TEST_APPS_ROOT"],'
              '$BaseDirectory=Environment["TEST_APPS_ROOT"],$HomeDirectory=Environment["TEST_APPS_ROOT"]},\n')
    script = tmp_path / "installer.wl"
    source_wl = (PLUGIN.parents[1] / "scripts/install_wl_packages.wl").read_text(encoding="ascii")
    script.write_text(prefix + source_wl + "\n];")
    isolated = doctor._run_isolated_subprocess

    def probe(argv, **kwargs):
        return isolated([*argv[:-1], prefix + argv[-1] + "]"], **kwargs)

    monkeypatch.setattr(doctor, "_run_isolated_subprocess", probe)
    kernel = {"path": WOLFRAM_KERNEL, "kind": "kernel"}
    before = doctor._probe_hep_packages_in_wolfram(kernel)
    assert before["FeynHelpersStandalone"] and before["FeynCalc"]
    for enabled, dry_run in (("0", "0"), ("1", "1"), ("1", "0")):
        proc = _run_wl(script, tmp_path, env_updates={
            "FEYNALL_WL_EXTRAS": enabled, "FEYNALL_WL_DRY_RUN": dry_run, "FEYNALL_WL_FORCE": None,
        })
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert core.exists() and (nested / "FeynHelpers.m").exists()
        assert target.exists() == (enabled == "1" and dry_run == "0")
    assert target.read_text() == source.read_text() and os.access(target, os.X_OK)
    (apps / "X").rmdir()
    report = doctor._probe_hep_packages_in_wolfram(kernel)
    assert report["FeynCalc"] and report["FeynHelpers"] and not report["FeynHelpersStandalone"]
    assert report["PackageX"] and report["LoopTools_MathLink"]


def test_subtropica_template_v2_subtraction_route_messages_and_50k_guard(tmp_path: Path) -> None:
    spec = _write_tadpole_spec(tmp_path)

    # Default subtraction -> Automatic symbol, guarded by Options[STIntegrate]
    wl_auto = Path(
        generate_stage_scripts(stage="subtropica", workspace_dir=tmp_path, spec_path=spec)["entry_script_path"]
    ).read_text(encoding="utf-8")
    assert wl_auto.isascii()
    assert "subtractionOpt = Automatic;" in wl_auto
    assert 'MemberQ[First /@ Options[SubTropica`STIntegrate], "Subtraction"]' in wl_auto
    assert '"Subtraction" -> subtractionOpt' in wl_auto
    assert '"subtraction" -> If[subtractionOpt === Automatic, "Automatic", subtractionOpt]' in wl_auto
    assert '"subtraction_supported" -> hasSubtraction' in wl_auto
    assert 'Names["SubTropica`$SubTropicaVersion"]' in wl_auto
    assert 'Names["SubTropica`Private`stPropagatorSignPhase"]' in wl_auto
    assert "stHasBuiltinPropSign =" in wl_auto
    assert "extMult = If[useUniversalSign && !stHasBuiltinPropSign, (-1)^Total[a], 1];" in wl_auto
    assert '"external_sign_multiplier" ->' in wl_auto
    assert '"subtropica_builtin_propagator_sign" -> stHasBuiltinPropSign' in wl_auto
    assert '"subtropica_version" -> stVersion' in wl_auto
    assert 'Names["SubTropica`$STLastRoute"]' in wl_auto
    assert '"last_route" -> lastRoute' in wl_auto
    assert '"last_route" -> If[Length[resultsList] > 0, Lookup[Last[resultsList], "last_route", ""], ""]' in wl_auto

    # Message handler & wolfram_messages output
    assert 'Internal`AddHandler["Message",' in wl_auto
    assert '"wolfram_messages" -> feynallCollectMessages[]' in wl_auto
    assert 'Tally[feynallMsgLog]' in wl_auto
    load_marker = '"Kernel", "init.m"' if '"Kernel", "init.m"' in wl_auto else 'Needs["SubTropica`"]'
    assert wl_auto.index('Internal`AddHandler["Message",') < wl_auto.index(load_marker)

    # 50,000-leaf Simplify guard
    assert "LeafCount[expr] > 50000" in wl_auto
    assert "Collect[expr, {_Hlog, _Log, _mzv, _Zeta}, Together]" in wl_auto
    assert "TimeConstrained[Simplify[collected], 120, collected]" in wl_auto
    assert "safeSimplify[SeriesCoefficient[ser, {eps, 0, k}] /. cleanRules]" in wl_auto
    assert "safeSimplify[Total[KeyValueMap[#2 * eps^ToExpression[#1] &, cMap]] /. cleanRules]" in wl_auto

    # Explicit Damped and Undamped modes
    for mode in ("Damped", "Undamped"):
        wl_mode = Path(
            generate_stage_scripts(
                stage="subtropica",
                workspace_dir=tmp_path,
                spec_path=spec,
                options={"subtraction": mode},
            )["entry_script_path"]
        ).read_text(encoding="utf-8")
        assert wl_mode.isascii()
        assert f'subtractionOpt = "{mode}";' in wl_mode

    # Direct template render with no subtraction key defaults to Automatic
    direct = render_template(
        "subtropica_eval.wl.j2",
        {
            "header_comment": "direct",
            "family_id": "tad1m",
            "loops_wl": ["k1"],
            "prop_centerdot_wl": ["CenterDot[k1, k1] - m2"],
            "kin_centerdot_wl": [],
            "exponents_list": ["{1}"],
            "gauge_wl": "",
            "output_json_wl": '"05_analytic/master_integrals_analytic.json"',
        },
    )
    assert direct.isascii()
    assert "subtractionOpt = Automatic;" in direct
    assert direct.index('Internal`AddHandler["Message",') < direct.index('Needs["SubTropica`"]')

    # Invalid subtraction mode rejected cleanly
    with pytest.raises(ValueError, match="Unsupported SubTropica subtraction mode"):
        generate_stage_scripts(
            stage="subtropica",
            workspace_dir=tmp_path,
            spec_path=spec,
            options={"subtraction": "InvalidMode"},
        )


def test_amflow_template_message_handler_capture(tmp_path: Path) -> None:
    spec = _write_tadpole_spec(tmp_path)
    wl = Path(
        generate_stage_scripts(
            stage="amflow",
            workspace_dir=tmp_path,
            spec_path=spec,
            options={"amflow_dir": str(BUNDLED_AMFLOW), "threads": 4},
        )["entry_script_path"]
    ).read_text(encoding="utf-8")
    assert wl.isascii()
    assert 'Internal`AddHandler["Message",' in wl
    assert '"wolfram_messages" -> feynallCollectMessages[]' in wl
    assert 'Tally[feynallMsgLog]' in wl
    assert wl.index('Internal`AddHandler["Message",') < wl.index('"AMFlow.m"')
    # Preserve $MaxLicenseProcesses <= 2 NThread=1 guard
    assert 'AMFlowInfo["NThread"]      = If[IntegerQ[$MaxLicenseProcesses] && $MaxLicenseProcesses <= 2, 1, 4];' in wl


def test_blade_template_fallback_cut_slot_threads_and_ascii(tmp_path: Path) -> None:
    spec = tmp_path / "family.json"
    spec.write_text(
        json.dumps(
            {
                "family_id": "fam2",
                "loops": ["k1"],
                "external_momenta": ["p1"],
                "kinematics_wl": ["p1^2 -> s"],
                "propagators_wl": ["k1^2 - m^2", "(k1 + p1)^2"],
            }
        ),
        encoding="utf-8",
    )
    res = generate_stage_scripts(
        stage="ibp_blade",
        workspace_dir=tmp_path,
        spec_path=spec,
        options={"blade_dir": "/opt/刀片/Blade", "threads": 2},
    )
    assert res["ascii_safe_encoded"] is True
    src = Path(res["entry_script_path"]).read_text(encoding="utf-8")
    assert src.isascii()
    assert "BLNthreads = 2;" in src
    assert '"threads" -> BLNthreads,' in src
    assert r'\:5200\:7247' in src

    # Direct template render without cut_wl or threads: prescriptions must not shift into cut slot,
    # and threads default must stay consistent between BLNthreads and JSON summary.
    direct = render_template(
        "blade_run.wl.j2",
        {
            "header_comment": "direct",
            "family_id": "fam2",
            "loops_wl": ["k1"],
            "external_momenta_wl": ["p1"],
            "kinematics_wl": ["p1^2 -> s"],
            "propagators_wl": ["k1^2 - m^2", "(k1 + p1)^2"],
            "targets_wl": ["{1, 1}"],
            "blade_prescriptions_wl": ["1", "-1"],
            "output_dir_wl": '"04_ibp"',
        },
    )
    assert direct.isascii()
    assert 'If[explicit =!= "" || StringQ[override],' in direct
    assert "BLNthreads = 1;" in direct
    assert '"threads" -> BLNthreads,' in direct
    assert "{}, ConstantArray[0, Length[{k1^2 - m^2, (k1 + p1)^2}]], {1, -1}" in direct
    assert 'FileNameJoin[{$HomeDirectory, ".feynall", "engines", "blade", "linux", "blade"}]' in direct
    assert 'FileNameJoin[{$HomeDirectory, ".feynall", "engines", "blade", "apple-silicon", "blade"}]' in direct


# ---------------------------------------------------------------------------
# Live Wolfram Engine execution tests
# ---------------------------------------------------------------------------


@pytest.mark.skipif(WOLFRAM_KERNEL is None or os.name == "nt", reason="needs a POSIX Wolfram kernel")
def test_amflow_child_ignores_init_and_returns_stderr_tail(tmp_path):
    base = tmp_path / "user base"
    (base / "Kernel").mkdir(parents=True)
    marker = base / "unexpected-init"
    (base / "Kernel/init.m").write_text(
        'Put[$CommandLine, FileNameJoin[{$UserBaseDirectory, "unexpected-init"}]]; Exit[86];'
    )
    # Exercise a real generated AMFlow child. Empty masters use the trivial
    # solution path and need neither a numerical solver nor an IBP installation.
    script = tmp_path / "child.wl"
    script.write_text(r'''
Get[FileNameJoin[{Environment["TEST_AMFLOW"], "AMFlow.m"}]];
AMFlowInfo["NThread"] = 1;
Put[{{}, {j[tad, 1] -> 0}}, "reduction"];
Put[{{}, {}, {}}, "diffeq"];
Put[{{}, {1, 2}, {}}, "boundary"];
If[AMFlow`Private`ExpandGaugeX[Directory[]] =!= {j[tad, 1] -> {0, 0}}, Exit[3]];
res = AMFlow`Private`RunProcessWithLog[{Environment["TEST_PYTHON"], "-c",
    "import sys; sys.stderr.write('x'*9000 + 'end-marker'); sys.exit(17)"}, "example.log"];
If[res["ExitCode"] =!= 17 || StringLength[res["StandardError"]] =!= 4096 ||
   !StringEndsQ[res["StandardError"], "end-marker"], Exit[4]];
Print["CHILD_TEST_OK"];
''')
    proc = _run_wl(script, tmp_path, env_updates={
        "MATHEMATICA_USERBASE": str(base), "TEST_AMFLOW": str(BUNDLED_AMFLOW), "TEST_PYTHON": sys.executable,
    })
    assert not marker.exists(), marker.read_text()
    assert proc.returncode == 0 and "CHILD_TEST_OK" in proc.stdout, proc.stdout + proc.stderr
    assert (tmp_path / "example.log.err").read_text() == "x" * 9000 + "end-marker"


@pytest.mark.skipif(WOLFRAM_KERNEL is None, reason="requires local WolframKernel")
@pytest.mark.parametrize("omit_massive", [False, True])
def test_live_blade_assembly_only_omits_proven_zeros(tmp_path: Path, omit_massive: bool) -> None:
    # Identity reduction isolates the generated WL assembly from the native Blade solver.
    blade = tmp_path / "blade"
    blade.mkdir()
    (blade / "install.m").touch()
    (blade / "Blade.wl").write_text(
        'BLFamilyDefine[id_, ___] := If[Head[id] =!= Symbol, Exit[33]];\n'
        'BLReduce[ts_, ___] := (testMasters = ts);\n'
        'BLFamilyInf[_] := <|"MastersRules" -> {}, "Masters" -> testMasters|>;\n'
    )
    spec = tmp_path / "family.json"
    spec.write_text(json.dumps({
        "family_id": "bub1l_m0", "loops": ["k"], "external_momenta": ["p"],
        "kinematics_wl": ["p^2 -> -1"], "propagators_wl": ["k^2", "(k + p)^2 - 1"],
        "amplitude_terms": [
            {"indices": [1, 0], "coeff_wl": "7"},
            {"indices": [0, 1], "coeff_wl": "3"},
            {"indices": [1, 1], "coeff_wl": "5"},
        ],
    }))
    entry = generate_stage_scripts(
        stage="ibp_blade", workspace_dir=tmp_path, spec_path=spec,
        options={"blade_dir": str(blade), "integrals": [[1, 1]] if omit_massive else [[0, 1], [1, 1]],
                 "scaleless_zero_integrals": [[1, 0]]},
    )
    proc = _run_wl(Path(entry["entry_script_path"]), tmp_path)
    result = tmp_path / "04_ibp/ibp_reduction.json"
    if omit_massive:
        assert proc.returncode != 0 and "not proven scaleless" in proc.stdout
        assert not result.exists()
    else:
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert json.loads(result.read_text())["reduced_amplitude"] == [
            {"master_id": "M1", "coeff_wl": "3"}, {"master_id": "M2", "coeff_wl": "5"},
        ]


@pytest.mark.skipif(WOLFRAM_KERNEL is None, reason="requires local WolframKernel")
def test_live_amflow_missing_reducers_fail_and_skip_reduction_works(tmp_path: Path) -> None:
    # 1. Default FiniteFlow+LiteRed missing -> must exit non-zero (no silent 0!)
    ws1 = tmp_path / "ff_missing"
    ws1.mkdir()
    spec1 = _write_tadpole_spec(ws1)
    entry1 = Path(
        generate_stage_scripts(
            stage="amflow",
            workspace_dir=ws1,
            spec_path=spec1,
            options={"amflow_dir": str(BUNDLED_AMFLOW), "threads": 1, "precision_digits": 20},
        )["entry_script_path"]
    )
    proc1 = _run_wl(
        entry1,
        ws1,
        env_updates={
            "FEYNALL_BLADE_DIR": "",
            "FEYNALL_FFLOW_DIR": None,
            "FEYNALL_FFLOW_LIBRARY_DIR": None,
            "FEYNALL_LITEIBP_DIR": None,
            "FEYNALL_LITERED_DIR": None,
        },
    )
    assert proc1.returncode != 0, proc1.stdout + proc1.stderr
    assert "[FeynALL][ERROR] Missing FiniteFlow+LiteRed dependencies" in proc1.stdout
    assert not (ws1 / "05_numeric" / "master_integrals_numeric.json").exists()

    # 2. Directory-spoofing FiniteFlow.m -> FileType === File must reject directories!
    spoof = tmp_path / "spoof_ff"
    for name in ("FiniteFlow.m", "fflowmlink.so", "LiteIBP.m", "LiteRed.m"):
        (spoof / name).mkdir(parents=True)
    proc_spoof = _run_wl(
        entry1,
        ws1,
        env_updates={
            "FEYNALL_BLADE_DIR": "",
            "FEYNALL_FFLOW_DIR": str(spoof),
            "FEYNALL_FFLOW_LIBRARY_DIR": str(spoof),
            "FEYNALL_LITEIBP_DIR": str(spoof),
            "FEYNALL_LITERED_DIR": str(spoof),
        },
    )
    assert proc_spoof.returncode != 0, proc_spoof.stdout + proc_spoof.stderr
    assert "[FeynALL][ERROR] Missing FiniteFlow+LiteRed dependencies" in proc_spoof.stdout

    # 3. FIRE+LiteRed missing -> must exit non-zero (no silent 0!)
    ws2 = tmp_path / "fire_missing"
    ws2.mkdir()
    spec2 = _write_tadpole_spec(ws2)
    entry2 = Path(
        generate_stage_scripts(
            stage="amflow",
            workspace_dir=ws2,
            spec_path=spec2,
            options={
                "amflow_dir": str(BUNDLED_AMFLOW),
                "ibp_reducer": "FIRE+LiteRed",
                "threads": 1,
                "precision_digits": 20,
            },
        )["entry_script_path"]
    )
    proc2 = _run_wl(entry2, ws2, env_updates={"FIRE_PATH": None})
    assert proc2.returncode != 0, proc2.stdout + proc2.stderr
    assert "[FeynALL][ERROR] Missing FIRE+LiteRed dependencies" in proc2.stdout
    assert not (ws2 / "05_numeric" / "master_integrals_numeric.json").exists()

    # 4. Kira with fake Kira 3.0 binary (passes KiraVersion[]) but missing FERMATPATH -> must fail gate!
    ws3 = tmp_path / "kira_no_fermat"
    ws3.mkdir()
    fake_kira = ws3 / "fake_kira"
    fake_kira.write_text("#!/bin/sh\necho 'Kira version: 3.0'\n", encoding="utf-8")
    fake_kira.chmod(fake_kira.stat().st_mode | stat.S_IXUSR)
    spec3 = _write_tadpole_spec(ws3)
    entry3 = Path(
        generate_stage_scripts(
            stage="amflow",
            workspace_dir=ws3,
            spec_path=spec3,
            options={
                "amflow_dir": str(BUNDLED_AMFLOW),
                "ibp_reducer": "Kira",
                "threads": 1,
                "precision_digits": 20,
            },
        )["entry_script_path"]
    )
    proc3 = _run_wl(
        entry3,
        ws3,
        env_updates={"FEYNALL_KIRA_EXECUTABLE": str(fake_kira), "FERMATPATH": None},
    )
    assert proc3.returncode != 0, proc3.stdout + proc3.stderr
    assert "[FeynALL][ERROR] Missing Kira dependencies (Fermat executable)" in proc3.stdout
    assert not (ws3 / "05_numeric" / "master_integrals_numeric.json").exists()

    # 5. Explicit skip_reduction=True on unit-mass vacuum tadpole (k1^2 - 1) -> AMFlow SingleMass
    # ending scheme solves accurately without any IBP reducer!
    ws4 = tmp_path / "skip_reduction_tadpole"
    ws4.mkdir()
    spec4 = ws4 / "family.json"
    spec4.write_text(
        json.dumps(
            {
                "family_id": "tad1u",
                "loops": ["k1"],
                "external_momenta": [],
                "kinematics_wl": [],
                "propagators_wl": ["k1^2 - 1"],
                "target_max_eps_order": 2,
            }
        ),
        encoding="utf-8",
    )
    entry4 = Path(
        generate_stage_scripts(
            stage="amflow",
            workspace_dir=ws4,
            spec_path=spec4,
            options={
                "amflow_dir": str(BUNDLED_AMFLOW),
                "skip_reduction": True,
                "threads": 1,
                "precision_digits": 20,
                "target_max_eps_order": 2,
            },
        )["entry_script_path"]
    )
    proc4 = _run_wl(
        entry4,
        ws4,
        env_updates={"FEYNALL_BLADE_DIR": ""},
        timeout=90,
    )
    assert proc4.returncode == 0, proc4.stdout + proc4.stderr
    out4 = json.loads((ws4 / "05_numeric" / "master_integrals_numeric.json").read_text(encoding="utf-8"))
    coeffs = out4["integrals"][0]["eps_coefficients"]
    # Exact MSbar 1-loop unit-mass tadpole: Exp[EulerGamma*eps] * (-Gamma[-1 + eps])
    expected = {
        "-1": Decimal("1"),
        "0": Decimal("1"),
        "1": Decimal("1.82246703342411321823620758"),
        "2": Decimal("1.42178139903758178976962820"),
    }
    for k, exp_val in expected.items():
        actual = Decimal(coeffs[k]["re"])
        assert abs(actual - exp_val) < Decimal("1e-17"), (k, actual, exp_val)


@pytest.mark.skipif(WOLFRAM_KERNEL is None, reason="requires local WolframKernel")
def test_live_amflow_valid_scaleless_zero_preserved_when_reducer_present(tmp_path: Path) -> None:
    mock_amf = tmp_path / "mock_amflow"
    mock_amf.mkdir()
    fake_ff = tmp_path / "fake_ff"
    fake_ff.mkdir()
    for fname in ("FiniteFlow.m", "fflowmlink.so", "LiteIBP.m", "LiteRed.m"):
        (fake_ff / fname).write_text("(* mock *)\n", encoding="utf-8")
    (mock_amf / "AMFlow.m").write_text(
        f"""
        AMFlow`Private`$IBPReducer = "FiniteFlow+LiteRed";
        AMFlow`Private`$SkipReduction = False;
        FiniteFlow`$FFPath = "{fake_ff.as_posix()}";
        FiniteFlow`$FFLibraryPath = "{fake_ff.as_posix()}";
        FiniteFlow`$LiteIBPPath = "{fake_ff.as_posix()}";
        FiniteFlow`$LiteRedPath = "{fake_ff.as_posix()}";
        SetAMFOptions[___] := Null;
        SetReductionOptions[___] := Null;
        SolveIntegrals[targets_List, _, _] := Thread[targets -> ConstantArray[0, Length[targets]]];
        """,
        encoding="utf-8",
    )
    ws = tmp_path / "ws"
    ws.mkdir()
    spec = _write_tadpole_spec(ws, family_id="scaleless1l")
    entry = Path(
        generate_stage_scripts(
            stage="amflow",
            workspace_dir=ws,
            spec_path=spec,
            options={"amflow_dir": str(mock_amf), "threads": 1, "target_max_eps_order": 1},
        )["entry_script_path"]
    )
    proc = _run_wl(entry, ws, env_updates={"FEYNALL_BLADE_DIR": ""})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "evaluated to exact 0 (scaleless/vanishing)." in proc.stdout
    data = json.loads((ws / "05_numeric" / "master_integrals_numeric.json").read_text(encoding="utf-8"))
    coeffs = data["integrals"][0]["eps_coefficients"]
    assert set(coeffs.keys()) == {"-2", "-1", "0", "1"}
    assert all(Decimal(v["re"]) == 0 and Decimal(v["im"]) == 0 for v in coeffs.values())


@pytest.mark.skipif(WOLFRAM_KERNEL is None, reason="requires local WolframKernel")
def test_live_feynrules_and_feynarts_headless_wolfram14(tmp_path: Path) -> None:
    fr_pkg = Path.home() / ".WolframEngine" / "Applications" / "FeynRules" / "FeynRules.m"
    if not fr_pkg.is_file():
        pytest.skip("requires local FeynRules installation")

    fr = tmp_path / "LoopScalar.fr"
    fr.write_text(
        'M$ModelName = "LoopScalar";\n'
        'M$ClassesDescription = {S[1] == {ClassName -> ph, SelfConjugate -> True, '
        'Mass -> {mp, 1}, Width -> 0, PDG -> 9000001, PropagatorLabel -> "s", '
        'PropagatorType -> ScalarDash, PropagatorArrow -> None}};\n'
        'M$Parameters = {lam == {ParameterType -> External, Value -> 1, '
        'ComplexParameter -> False, BlockName -> SCALAR, OrderBlock -> 1}};\n'
        'LTotal := del[ph, mu] del[ph, mu]/2 - mp^2 ph^2/2 - lam ph^4/24;\n',
        encoding="utf-8",
    )
    spec = tmp_path / "model.json"
    spec.write_text(
        json.dumps(
            {
                "model_name": "LoopScalar",
                "source_fr": str(fr),
                "lagrangian_symbol": "LTotal",
                "process": {"incoming": ["S[1]", "S[1]"], "outgoing": ["S[1]", "S[1]"]},
            }
        ),
        encoding="utf-8",
    )

    fr_entry = Path(
        generate_stage_scripts(stage="feynrules", workspace_dir=tmp_path, spec_path=spec)["entry_script_path"]
    )
    proc_fr = _run_wl(fr_entry, tmp_path, timeout=45)
    assert proc_fr.returncode == 0, proc_fr.stdout + proc_fr.stderr
    assert "Protected" not in proc_fr.stdout and "Protected" not in proc_fr.stderr
    fr_summary = json.loads((tmp_path / "01_model" / "feynrules_summary.json").read_text(encoding="utf-8"))
    assert fr_summary["hermiticity"] == "passed"
    prefix = tmp_path / "01_model" / "LoopScalar" / "LoopScalar"
    assert all(prefix.with_suffix(ext).is_file() for ext in (".mod", ".gen", ".pars"))

    fa_entry = Path(
        generate_stage_scripts(
            stage="feynarts",
            workspace_dir=tmp_path,
            spec_path=spec,
            options={"loop_order": 1, "exclude_list_wl": ["Reducible"]},
        )["entry_script_path"]
    )
    proc_fa = _run_wl(fa_entry, tmp_path, timeout=45)
    assert proc_fa.returncode == 0, proc_fa.stdout + proc_fa.stderr
    assert "Qt issued a fatal error" not in (proc_fa.stdout + proc_fa.stderr)
    manifest = json.loads((tmp_path / "02_diagrams" / "diagrams_manifest.json").read_text(encoding="utf-8"))
    assert manifest["total_diagrams"] == 3
    assert manifest["phase_timings"]["paint_export_sec"] == 0.0


@pytest.mark.skipif(WOLFRAM_KERNEL is None, reason="requires local WolframKernel")
def test_live_subtropica_polygamma_scaleless_and_uv_finite_postprocess(tmp_path: Path) -> None:
    # Fast mock SubTropica kernel that returns controlled SeriesData / 0 / Gamma expressions
    # to test subtropica_eval.wl.j2 post-processing end-to-end on real WolframKernel.
    fake_polymake = tmp_path / "fake_polymake"
    fake_polymake.write_text("#!/bin/sh\n", encoding="utf-8")
    pm_str = fake_polymake.as_posix()
    mock_st = tmp_path / "mock_st"
    (mock_st / "Kernel").mkdir(parents=True)
    (mock_st / "Kernel" / "init.m").write_text(
        f"""
        BeginPackage["HyperIntica`"];
        EndPackage[];
        BeginPackage["SubTropica`"];
        eps::usage = "eps";
        mzv::usage = "mzv";
        $PolymakeCommand = "{pm_str}";
        $HyperFLINTAvailable = False;
        $STDependencies = <|"polymake" -> <|"status" -> "ok", "resolvedPath" -> "{pm_str}"|>|>;
        stTestOneDependency["polymake"] := "ok";
        stResolvePath[p_] := p;
        STNewton[___] := <|"vertices" -> {{1,2,3,4}}, "facets" -> {{1,2,3,4}}, "rays" -> {{1,2,3,4}}|>;
        STIntegrate[props_, opts___] := Module[{{exps = "Exponents" /. {{opts}}}},
          Switch[exps,
            {{1}}, -Exp[EulerGamma * eps] * Gamma[-1 + eps] + 0*PolyGamma[1] + 0*PolyGamma[0, 1],
            {{2}}, 0,
            {{3}}, SeriesData[eps, 0, {{1, 2}}, 0, 2, 1],
            {{4}}, SeriesData[eps, 0, {{mzv[3] + mzv[1], 0, 0}}, 0, 3, 1],
            _, 0
          ]
        ];
        EndPackage[];
        """,
        encoding="utf-8",
    )

    # Case A: PolyGamma[2, 1] generated by Series[Gamma[-1 + eps]] + scaleless 0 + mzv[1] guard
    ws_a = tmp_path / "ws_a"
    ws_a.mkdir()
    spec_a = _write_tadpole_spec(ws_a)
    entry_a = Path(
        generate_stage_scripts(
            stage="subtropica",
            workspace_dir=ws_a,
            spec_path=spec_a,
            options={
                "subtropica_dir": str(mock_st),
                "polymake_path": pm_str,
                "integrals": [[1], [2], [4]],
                "order": 2,
                "apply_universal_sign": False,
            },
        )["entry_script_path"]
    )
    proc_a = _run_wl(entry_a, ws_a)
    assert proc_a.returncode == 0, proc_a.stdout + proc_a.stderr
    out_a = json.loads((ws_a / "05_analytic" / "master_integrals_analytic.json").read_text(encoding="utf-8"))
    # Integral 1: -Exp[EulerGamma*eps]*Gamma[-1+eps] -> O(eps^2) must simplify PolyGamma[2,1] -> -2*Zeta[3]
    c1 = out_a["integrals"][0]["eps_coefficients_symbolic"]
    assert "PolyGamma" not in c1["2"] and "Zeta[3]" in c1["2"]
    assert "PolyGamma" not in out_a["integrals"][0]["expression_wl"]
    # Integral 2: scaleless 0 -> succeeds with explicit zeros
    c2 = out_a["integrals"][1]["eps_coefficients_symbolic"]
    assert set(c2.keys()) == {"-2", "-1", "0", "1", "2"}
    assert all(v == "0" for v in c2.values())
    assert "[FeynALL][SubTropica][INFO]" in proc_a.stdout
    # Integral 3 (exponents {4}): mzv[3] -> Zeta[3], mzv[1] is NOT turned into ComplexInfinity
    c4 = out_a["integrals"][2]["eps_coefficients_symbolic"]
    assert "Zeta[3]" in c4["0"] and "ComplexInfinity" not in c4["0"] and "mzv[1]" in c4["0"]

    # Case B: UV-finite SeriesData (leading order 0) evaluated at order = -1 (lo > hi)
    ws_b = tmp_path / "ws_b"
    ws_b.mkdir()
    spec_b = _write_tadpole_spec(ws_b)
    entry_b = Path(
        generate_stage_scripts(
            stage="subtropica",
            workspace_dir=ws_b,
            spec_path=spec_b,
            options={
                "subtropica_dir": str(mock_st),
                "polymake_path": pm_str,
                "integrals": [[3]],
                "order": -1,
                "apply_universal_sign": False,
            },
        )["entry_script_path"]
    )
    proc_b = _run_wl(entry_b, ws_b)
    assert proc_b.returncode == 0, proc_b.stdout + proc_b.stderr
    out_b = json.loads((ws_b / "05_analytic" / "master_integrals_analytic.json").read_text(encoding="utf-8"))
    c3 = out_b["integrals"][0]["eps_coefficients_symbolic"]
    assert c3 == {"-2": "0", "-1": "0"}
    assert out_b["integrals"][0]["expression_wl"] == "0"


@pytest.mark.skipif(
    WOLFRAM_KERNEL is None or shutil.which("polymake") is None,
    reason="requires local WolframKernel and polymake",
)
def test_live_bundled_subtropica_tadpole_eliminates_polygamma(tmp_path: Path) -> None:
    spec = tmp_path / "family.json"
    spec.write_text(
        json.dumps(
            {
                "family_id": "tad1",
                "loops": ["k1"],
                "external_momenta": [],
                "kinematics_wl": [],
                "propagators_wl": ["k1^2 - 1"],
            }
        ),
        encoding="utf-8",
    )
    entry = Path(
        generate_stage_scripts(
            stage="subtropica",
            workspace_dir=tmp_path,
            spec_path=spec,
            options={
                "subtropica_dir": str(BUNDLED_SUBTROPICA),
                "integrals": [[1]],
                "order": 2,
            },
        )["entry_script_path"]
    )
    proc = _run_wl(entry, tmp_path, timeout=90)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = json.loads((tmp_path / "05_analytic" / "master_integrals_analytic.json").read_text(encoding="utf-8"))
    assert out["subtropica_builtin_propagator_sign"] is True
    row = out["integrals"][0]
    assert row["subtropica_builtin_propagator_sign"] is True
    assert row["external_sign_multiplier"] == 1
    assert row["sign_factor_applied"] == -1
    assert row["eps_coefficients_symbolic"]["-1"] == "1"
    assert row["eps_coefficients_symbolic"]["0"] == "1"
    assert "PolyGamma" not in row["expression_wl"]
    assert "PolyGamma" not in row["eps_coefficients_symbolic"]["2"]
    assert "Zeta[3]" in row["eps_coefficients_symbolic"]["2"]


@pytest.mark.skipif(
    not os.getenv("FEYNALL_TEST_HYPERFLINT"),
    reason="set FEYNALL_TEST_HYPERFLINT to a trusted SubTropica checkout built with LibraryLink",
)
def test_live_subtropica_native_lr_orders(tmp_path: Path) -> None:
    checkout = Path(os.environ["FEYNALL_TEST_HYPERFLINT"]).expanduser().resolve(strict=True)
    probe = tmp_path / "native_lr.wl"
    probe.write_text(
        r"""
root = Environment["FEYNALL_TEST_HYPERFLINT"];
If[Get[FileNameJoin[{root, "Kernel", "init.m"}]] === $Failed, Exit[1]];
info = SubTropica`STVersionInfo[];
If[!TrueQ[info["UseLibraryLink"]] || !TrueQ[info["LibraryVersionMatch"]], Exit[2]];
Print["LIBRARY|", info["HyperFlintLibraryPath"]];
SubTropica`Private`$STHyperFlintAllowCLI = False;
vars = {x1, x2, x3};
box = SubTropica`STFindLROrdersHF[{1+x1+x2+x3, x1*x3+2*x2}, vars, "Threads" -> 1];
If[!MatchQ[box, {_List, _?NumericQ}] || Sort[First[box]] =!= vars, Exit[3]];
conic = SubTropica`STFindLROrdersHF[{1+x1^2+x2^2}, {x1, x2}, "Threads" -> 1];
If[!MatchQ[conic, {_, Infinity}], Exit[4]];
WriteString["stdout", "\nNATIVE_LR_OK\n"];
""", encoding="utf-8")
    proc = _run_wl(probe, tmp_path, env_updates={"FEYNALL_TEST_HYPERFLINT": str(checkout)}, timeout=90)
    log = proc.stdout + proc.stderr
    assert proc.returncode == 0 and "NATIVE_LR_OK" in log, log
    assert "General::stnsleak" not in log and "no usable library" not in log
    assert str(checkout / "HyperFLINT") in log
