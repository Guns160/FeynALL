"""pySecDec auxiliary cross-check: gate, translation, comparison, report, runner wiring.

pySecDec must only ever run for AMFlow-only masters; these tests pin that policy.
The live test runs only when a pySecDec interpreter is installed
(``setup_deps.sh --with-pysecdec`` or ``FEYNALL_PYSECDEC_PYTHON``).
"""

from __future__ import annotations

import cmath
import hashlib
import json
import math
import os
import py_compile
import subprocess
from pathlib import Path

import pytest

from feynall_mcp import server
from feynall_mcp.pysecdec_aux import (
    build_pysecdec_spec,
    compare_amflow_pysecdec,
    compare_pysecdec_aux_files,
    resolve_pysecdec_python,
    select_amflow_only_masters,
    wl_to_sympy,
)
from feynall_mcp.runners.local import build_stage_command_argv
from feynall_mcp.runners.ssh import build_remote_tool_command
from feynall_mcp.runners.wsl2 import _build_wsl_tool_cmd
from feynall_mcp.templates import generate_stage_scripts
from feynall_mcp.verifier import export_calculation_report

LIVE_PY = os.environ.get("FEYNALL_PYSECDEC_PYTHON") or str(Path.home() / ".feynall/venvs/pysecdec/bin/python")

BUBBLE = {
    "family_id": "bub",
    "loops": ["k"],
    "external_momenta": ["p"],
    "conservation": [],
    "kinematics_wl": ["p^2 -> psq"],
    "mass_dimensions": {"psq": 2},
    "propagators_wl": ["k^2", "(k + p)^2"],
}


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FEYNALL_PLUGIN_ROOT", str(Path(__file__).resolve().parents[1] / "plugins/feynall"))
    monkeypatch.delenv("FEYNALL_PYSECDEC_PYTHON", raising=False)


def bubble_coeffs(psq: float) -> dict[str, dict[str, str]]:
    """Exact MS-bar massless bubble: 1/eps + (2 - L) + (4 - pi^2/12 - 2L + L^2/2) eps, L = log(-psq - i0)."""
    L = complex(math.log(-psq), 0) if psq < 0 else complex(math.log(psq), -math.pi)
    c0, c1 = 2 - L, 4 - math.pi**2 / 12 - 2 * L + L * L / 2
    return {
        "-1": {"re": "1", "im": "0"},
        "0": {"re": repr(c0.real), "im": repr(c0.imag)},
        "1": {"re": repr(c1.real), "im": repr(c1.imag)},
    }


def write_ws(ws: Path, psq: float = -1, family: dict | None = None, analytic: bool = False, extra: list | None = None) -> Path:
    (ws / "05_numeric").mkdir(parents=True, exist_ok=True)
    spec = ws / "spec.json"
    spec.write_text(json.dumps({"families": [family or BUBBLE], "conventions": {"dimension": "4 - 2*eps"}}))
    entries = [{"id": "M1", "indices": [1, 1], "leading_order": -1, "max_eps_order": 1,
                "msbar_factor_applied": True, "eps_coefficients": bubble_coeffs(psq)}] + (extra or [])
    (ws / "05_numeric/master_integrals_numeric.json").write_text(json.dumps({
        "stage": "amflow_numeric", "family_id": "bub", "target_max_eps_order": 1,
        "msbar_factor_applied": True, "kin_point": {"psq": str(psq)}, "integrals": entries,
    }))
    if analytic:
        (ws / "05_analytic").mkdir(exist_ok=True)
        (ws / "05_analytic/master_integrals_analytic.json").write_text(json.dumps({
            "family_id": "bub",
            "integrals": [{"id": "A1", "indices": [1, 1], "eps_coefficients_symbolic": {"-1": "1", "0": "2"}}],
        }))
    return spec


# --------------------------------------------------------------------------- gate


def test_gate_disabled_without_declaration(tmp_path):
    spec = write_ws(tmp_path)
    out = generate_stage_scripts(stage="pysecdec_aux", workspace_dir=tmp_path, spec_path=spec, options={})
    assert out["applicable"] is False and out["generated_files"] == []
    assert not (tmp_path / "05_numeric/pysecdec_aux").exists()
    assert out["selection"]["not_declared"] == ["M1"]


def test_gate_refuses_masters_with_analytic_result(tmp_path):
    spec = write_ws(tmp_path, analytic=True)
    out = generate_stage_scripts(stage="pysecdec_aux", workspace_dir=tmp_path, spec_path=spec,
                                 options={"amflow_only": {"M1": "nolr"}})
    assert out["applicable"] is False
    assert "analytic result exists" in out["selection"]["rejected"][0]["reason"]
    # ...unless the analytic result is declared invalid at this physical point.
    out = generate_stage_scripts(stage="pysecdec_aux", workspace_dir=tmp_path, spec_path=spec,
                                 options={"amflow_only": {"M1": "physicalpoint"}})
    assert out["applicable"] is True


def test_gate_reasons_and_missing_entries():
    numeric = {"family_id": "f", "integrals": [
        {"id": "M1", "indices": [1, 1], "eps_coefficients": {"0": {"re": "1"}}},
        {"id": "M2", "indices": [1, 2], "eps_coefficients": {}},
    ]}
    sel = select_amflow_only_masters(numeric, None, {"M1": "Elliptic", "M2": "nolr", "M3": "nolr", "M4": "because"})
    assert [s["id"] for s in sel["selected"]] == ["M1"] and sel["selected"][0]["reason"] == "elliptic"
    rejected = {r["id"]: r["reason"] for r in sel["rejected"]}
    assert "no AMFlow eps_coefficients" in rejected["M2"] and "no AMFlow eps_coefficients" in rejected["M3"]
    assert "unsupported reason" in rejected["M4"]
    # Analytic results of a different family do not block.
    other = {"family_id": "g", "integrals": [{"id": "A", "indices": [1, 1], "eps_coefficients_symbolic": {"0": "1"}}]}
    assert select_amflow_only_masters(numeric, other, {"M1": "nolr"})["applicable"]


def test_linear_propagators_refused(tmp_path):
    fam = {**BUBBLE, "external_momenta": ["v"], "kinematics_wl": ["v^2 -> 1"], "mass_dimensions": {"w": 1},
           "propagators_wl": ["k^2", "2*k*v + w"]}
    spec = write_ws(tmp_path, family=fam)
    out = generate_stage_scripts(stage="pysecdec_aux", workspace_dir=tmp_path, spec_path=spec,
                                 options={"amflow_only": {"M1": "nolr"}, "numeric_point": {"w": -1}})
    assert out["applicable"] is False and "linear propagators" in out["reason"]
    assert out["generated_files"] == []


# --------------------------------------------------------------------------- translation / spec


def test_wl_to_sympy():
    assert wl_to_sympy("(k1 + p)^2 - mb^2 + I*0") == "(k1 + p)**2 - mb**2"
    assert wl_to_sympy("CenterDot[k[1], p] - Sqrt[s]") == "((k_1)*(p)) - sqrt(s)"
    assert wl_to_sympy("k1 . p") == "k1*p"
    for bad in ("Log[s]", "s + I*m", "k1 @ p"):
        with pytest.raises(ValueError):
            wl_to_sympy(bad)


def test_spec_rejects_cuts_and_prescriptions():
    sel = {"selected": [{"id": "M1", "indices": [1, 1], "reason": "nolr"}]}
    numeric = {"integrals": [{"id": "M1", "indices": [1, 1], "eps_coefficients": {"0": {"re": "1"}}}]}
    kw = dict(numeric_data=numeric, numeric_point={"psq": -1}, d0=4, options={})
    with pytest.raises(ValueError, match="prescription"):
        build_pysecdec_spec({**BUBBLE, "feynman_prescriptions": [-1]}, sel, **kw)
    with pytest.raises(ValueError, match="cut"):
        build_pysecdec_spec({**BUBBLE, "cut_vector": [1, 0]}, sel, **kw)
    spec = build_pysecdec_spec(BUBBLE, sel, **kw)
    assert spec["contour_deformation"] is False and spec["propagators"] == ["k**2", "(k + p)**2"]
    spec = build_pysecdec_spec(BUBBLE, sel, **{**kw, "numeric_point": {"psq": 4}})
    assert spec["contour_deformation"] is True and spec["kinematic_region"] == "physical"


def test_generated_script_compiles_and_point_mismatch(tmp_path):
    spec = write_ws(tmp_path)
    out = generate_stage_scripts(stage="pysecdec_aux", workspace_dir=tmp_path, spec_path=spec,
                                 options={"amflow_only": {"M1": "nolr"}})
    script = Path(out["entry_script_path"])
    py_compile.compile(str(script), doraise=True)
    text = script.read_text()
    assert hashlib.sha256((tmp_path / "05_numeric/master_integrals_numeric.json").read_bytes()).hexdigest() in text
    assert (script.parent / "selection.json").is_file()
    with pytest.raises(ValueError, match="differs"):
        generate_stage_scripts(stage="pysecdec_aux", workspace_dir=tmp_path, spec_path=spec,
                               options={"amflow_only": {"M1": "nolr"}, "numeric_point": {"psq": 2}})


# --------------------------------------------------------------------------- comparison


def psd_result(coeffs: dict, err: float = 1e-6, status: str = "ok") -> dict:
    return {"stage": "pysecdec_aux", "integrals": [{
        "id": "M1", "indices": [1, 1], "reason": "nolr", "status": status,
        "eps_coefficients": {k: {**v, "re_err": repr(err), "im_err": repr(err)} for k, v in coeffs.items()},
    }]}


def test_compare_verdicts():
    amflow = {"integrals": [{"id": "M1", "indices": [1, 1], "eps_coefficients": bubble_coeffs(4.0)}]}
    assert compare_amflow_pysecdec(amflow, psd_result(bubble_coeffs(4.0)))["verdict"] == "consistent"
    shifted = bubble_coeffs(4.0)
    shifted["0"] = {"re": repr(float(shifted["0"]["re"]) + 1e-3), "im": shifted["0"]["im"]}
    assert compare_amflow_pysecdec(amflow, psd_result(shifted))["verdict"] == "inconsistent"
    assert compare_amflow_pysecdec(amflow, psd_result(bubble_coeffs(4.0), err=0.5))["verdict"] == "inconclusive"
    assert compare_amflow_pysecdec(amflow, psd_result({}, status="failed"))["verdict"] == "failed"
    # AMFlow orders below pySecDec's leading pole must vanish.
    padded = {"integrals": [{"id": "M1", "indices": [1, 1],
                             "eps_coefficients": {"-2": {"re": "1e-35", "im": "0"}, **bubble_coeffs(4.0)}}]}
    assert compare_amflow_pysecdec(padded, psd_result(bubble_coeffs(4.0)))["verdict"] == "consistent"
    padded["integrals"][0]["eps_coefficients"]["-2"] = {"re": "0.3", "im": "0"}
    assert compare_amflow_pysecdec(padded, psd_result(bubble_coeffs(4.0)))["verdict"] == "inconsistent"


def _write_psd(ws: Path, coeffs: dict, sha: str | None = None) -> None:
    out = ws / "05_numeric/pysecdec_aux/master_integrals_pysecdec.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    data = psd_result(coeffs)
    numeric = ws / "05_numeric/master_integrals_numeric.json"
    data["amflow_numeric_sha256"] = sha or hashlib.sha256(numeric.read_bytes()).hexdigest()
    out.write_text(json.dumps(data))


def test_report_blocks_pass_and_detects_staleness(tmp_path):
    write_ws(tmp_path, psq=4.0)
    _write_psd(tmp_path, bubble_coeffs(4.0))
    rep = server.compare_pysecdec_aux(workspace_dir=str(tmp_path))
    assert rep["verdict"] == "consistent" and not rep["blocks_pass"]
    out = export_calculation_report(tmp_path, formats=["markdown"])
    assert out["auxiliary_status"] == "consistent"
    assert "pySecDec auxiliary check" in Path(out["output_files"][0]).read_text()

    bad = bubble_coeffs(4.0)
    bad["1"] = {"re": "0", "im": "0"}
    _write_psd(tmp_path, bad)
    assert compare_pysecdec_aux_files(workspace_dir=tmp_path)["blocks_pass"]
    out = export_calculation_report(tmp_path, formats=["markdown"])
    assert out["auxiliary_status"] == "inconsistent" and out["verification_status"] != "PASS"

    # Changing the AMFlow file invalidates the stored aux report.
    numeric = tmp_path / "05_numeric/master_integrals_numeric.json"
    numeric.write_text(numeric.read_text() + " ")
    out = export_calculation_report(tmp_path, formats=["markdown"])
    assert out["auxiliary_status"] == "stale"
    assert any("pysecdec_aux_report.json" in r for r in out["invalidation_reasons"])
    _write_psd(tmp_path, bubble_coeffs(4.0), sha="0" * 64)
    assert compare_pysecdec_aux_files(workspace_dir=tmp_path)["verdict"] == "stale"


# --------------------------------------------------------------------------- runners / doctor


def test_runner_uses_pysecdec_interpreter(tmp_path, monkeypatch):
    entry = tmp_path / "run_pysecdec_aux_bub.py"
    entry.write_text("")
    fake = tmp_path / "psd/bin/python"
    fake.parent.mkdir(parents=True)
    fake.write_text("")
    argv = build_stage_command_argv("pysecdec_aux", entry, {"tools": {"pysecdec_python": str(fake)}})
    assert argv == [str(fake), str(entry)]
    with pytest.raises(RuntimeError, match="pySecDec interpreter not found"):
        build_stage_command_argv("pysecdec_aux", entry, {})
    monkeypatch.setenv("FEYNALL_PYSECDEC_PYTHON", str(fake))
    assert build_stage_command_argv("pysecdec_aux", entry, {})[0] == str(fake)
    assert resolve_pysecdec_python() == str(fake)
    prof = {"tools": {"pysecdec_python": "/opt/psd/bin/python"}}
    assert build_remote_tool_command("pysecdec_aux", "run.py", prof, {}) == "/opt/psd/bin/python run.py"
    assert _build_wsl_tool_cmd("pysecdec_aux", "run.py", {}, {}) == "python3 run.py"
    assert build_remote_tool_command("amflow", "run.wl", {}, {}).endswith("-file run.wl")


def test_doctor_reports_optional_pysecdec(tmp_path, monkeypatch):
    from feynall_mcp.doctor import _probe_pysecdec

    entry = _probe_pysecdec("quick")
    assert entry["optional"] is True and entry["status"] == "missing" and "--with-pysecdec" in entry["install_hint"]


# --------------------------------------------------------------------------- live


@pytest.mark.skipif(not Path(LIVE_PY).is_file(), reason="pySecDec interpreter not installed")
@pytest.mark.parametrize("psq", [-1.0, 4.0])
def test_live_bubble_crosscheck(tmp_path, psq):
    spec = write_ws(tmp_path, psq=psq)
    out = generate_stage_scripts(stage="pysecdec_aux", workspace_dir=tmp_path, spec_path=spec,
                                 options={"amflow_only": {"M1": "nolr"}, "threads": 2, "timeout_sec": 300})
    run = subprocess.run([LIVE_PY, out["entry_script_path"]], capture_output=True, text=True, timeout=600,
                         cwd=tmp_path)
    assert run.returncode == 0, run.stdout[-2000:] + run.stderr[-2000:]
    rep = compare_pysecdec_aux_files(workspace_dir=tmp_path)
    assert rep["verdict"] == "consistent", json.dumps(rep["integrals"], indent=1)
    assert rep["pysecdec_settings"]["contour_deformation"] is (psq > 0)
    # A deliberately wrong AMFlow value must be caught.
    numeric = json.loads((tmp_path / "05_numeric/master_integrals_numeric.json").read_text())
    numeric["integrals"][0]["eps_coefficients"]["0"]["re"] = repr(float(cmath.pi))
    psd = json.loads((tmp_path / "05_numeric/pysecdec_aux/master_integrals_pysecdec.json").read_text())
    assert compare_amflow_pysecdec(numeric, psd)["verdict"] == "inconsistent"
