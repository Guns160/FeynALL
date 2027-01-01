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
    find_gnu_make,
    resolve_pysecdec_python,
    select_amflow_only_masters,
    wl_to_sympy,
)
from feynall_mcp.runners.local import build_stage_command_argv
from feynall_mcp.runners.slurm import SlurmRunner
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
        {"id": "M0", "indices": [0, -1], "eps_coefficients": {"0": {"re": "0"}}},
    ]}
    sel = select_amflow_only_masters(
        numeric, None, {"M1": "Elliptic", "M2": "nolr", "M3": "nolr", "M4": "because", "M0": "nolr"}
    )
    assert [s["id"] for s in sel["selected"]] == ["M1"] and sel["selected"][0]["reason"] == "elliptic"
    rejected = {r["id"]: r["reason"] for r in sel["rejected"]}
    assert "no AMFlow eps_coefficients" in rejected["M2"] and "no AMFlow eps_coefficients" in rejected["M3"]
    assert "unsupported reason" in rejected["M4"]
    assert "no positive propagator power" in rejected["M0"]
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
    assert wl_to_sympy("Global`k[1]^2 + 2 Global`k[1] Global`p") == "k_1**2 + 2*k_1*p"
    assert wl_to_sympy("Sqrt[s + Sqrt[t]] + (k + p) (k - p)") == "sqrt(s + sqrt(t)) + (k + p)*(k - p)"
    assert wl_to_sympy("2 (k + p)^2 - 1e-5") == "2*(k + p)**2 - 1e-5"
    for bad in ("Log[s]", "s + I*m", "k1 @ p", "Sqrt[s]]", "s + ]", "Sqrt[]"):
        with pytest.raises(ValueError):
            wl_to_sympy(bad)


def test_spec_rejects_cuts_prescriptions_scaleless_and_allows_scale_one(tmp_path):
    sel = {"selected": [{"id": "M1", "indices": [1, 1], "reason": "nolr"}]}
    numeric = {"integrals": [{"id": "M1", "indices": [1, 1], "eps_coefficients": {"0": {"re": "1"}}}]}
    kw = dict(numeric_data=numeric, numeric_point={"psq": -1}, d0=4, options={})
    with pytest.raises(ValueError, match="prescription"):
        build_pysecdec_spec({**BUBBLE, "feynman_prescriptions": [-1]}, sel, **kw)
    with pytest.raises(ValueError, match="cut"):
        build_pysecdec_spec({**BUBBLE, "cut_vector": [1, 0]}, sel, **kw)
    with pytest.raises(ValueError, match="no positive propagator power"):
        build_pysecdec_spec(BUBBLE, {"selected": [{"id": "M0", "indices": [0, -1], "reason": "nolr"}]}, **kw)
    with pytest.raises(ValueError, match="missing kinematic parameters"):
        build_pysecdec_spec(BUBBLE, sel, **{**kw, "numeric_point": {}})

    spec = build_pysecdec_spec(BUBBLE, sel, **kw)
    assert spec["contour_deformation"] is False and spec["propagators"] == ["k**2", "(k + p)**2"]
    spec = build_pysecdec_spec(BUBBLE, sel, **{**kw, "numeric_point": {"psq": 4}})
    assert spec["contour_deformation"] is True and spec["kinematic_region"] == "physical"

    # Scale-1 / parameter-free families legitimately have numeric_point == {}.
    scale1 = {
        "family_id": "scale1",
        "loops": ["k"],
        "external_momenta": ["p"],
        "conservation": [],
        "kinematics_wl": ["p^2 -> 1"],
        "propagators_wl": ["Global`k^2 - 1", "(k + p)^2 - 1"],
    }
    s1_spec = build_pysecdec_spec(scale1, sel, numeric_data=numeric, numeric_point={}, d0=4, options={})
    assert s1_spec["numeric_point"] == {} and s1_spec["kinematic_region"] == "physical"
    # Also verify end-to-end script generation with empty kin_point on a scale-1 family.
    ws = tmp_path / "s1"
    (ws / "05_numeric").mkdir(parents=True)
    spec_file = ws / "spec.json"
    spec_file.write_text(json.dumps({"families": [scale1], "conventions": {"dimension": "4 - 2*eps"}}))
    (ws / "05_numeric/master_integrals_numeric.json").write_text(json.dumps({
        "stage": "amflow_numeric", "family_id": "scale1", "target_max_eps_order": 0,
        "msbar_factor_applied": True, "kin_point": {},
        "integrals": [{"id": "M1", "indices": [1, 1], "eps_coefficients": {"-1": {"re": "1", "im": "0"}, "0": {"re": "2", "im": "0"}}}],
    }))
    out = generate_stage_scripts(
        stage="pysecdec_aux",
        workspace_dir=ws,
        spec_path=spec_file,
        options={"amflow_only": {"M1": "nolr"}, "output_json_path": "05_numeric/pysecdec_aux/custom.json"},
    )
    assert out["applicable"] is True and out["output_json_path"].endswith("05_numeric/pysecdec_aux/custom.json")
    py_compile.compile(out["entry_script_path"], doraise=True)


def test_generated_script_compiles_and_point_mismatch(tmp_path):
    spec = write_ws(tmp_path)
    out = generate_stage_scripts(stage="pysecdec_aux", workspace_dir=tmp_path, spec_path=spec,
                                 options={"amflow_only": {"M1": "nolr"}})
    script = Path(out["entry_script_path"])
    py_compile.compile(str(script), doraise=True)
    text = script.read_text()
    assert hashlib.sha256((tmp_path / "05_numeric/master_integrals_numeric.json").read_bytes()).hexdigest() in text
    assert "find_gnu_make" in text and "parse_expr" in text and 'getattr(lib, "close", None)' in text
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

    # AMFlow orders strictly above pySecDec's truncation order must be skipped, not compared against 0.
    trunc_psd = psd_result({k: v for k, v in bubble_coeffs(4.0).items() if int(k) <= 0})
    trunc_rep = compare_amflow_pysecdec(amflow, trunc_psd)
    assert trunc_rep["verdict"] == "consistent"
    assert trunc_rep["integrals"][0]["skipped_higher_orders"] == [1]

    # Component-wise Re/Im check catches spurious imaginary part on Euclidean integrals.
    eucl_amflow = {"integrals": [{"id": "M1", "indices": [1, 1], "eps_coefficients": {
        "0": {"re": "2.0", "im": "0.004"},
    }}]}
    eucl_psd = {"stage": "pysecdec_aux", "integrals": [{
        "id": "M1", "indices": [1, 1], "reason": "nolr", "status": "ok",
        "eps_coefficients": {"0": {"re": "2.0", "im": "0.0", "re_err": "0.001", "im_err": "0.0"}},
    }]}
    assert compare_amflow_pysecdec(eucl_amflow, eucl_psd)["verdict"] == "inconsistent"

    # Huge uncertainty on a vanishing order (0 +/- 100) must be inconclusive, not consistent.
    zero_amflow = {"integrals": [{"id": "M1", "indices": [1, 1], "eps_coefficients": {
        "-1": {"re": "0", "im": "0"}, "0": {"re": "2.0", "im": "0"},
    }}]}
    noisy_zero_psd = {"stage": "pysecdec_aux", "integrals": [{
        "id": "M1", "indices": [1, 1], "reason": "nolr", "status": "ok",
        "eps_coefficients": {
            "-1": {"re": "0", "im": "0", "re_err": "100", "im_err": "0"},
            "0": {"re": "2.0", "im": "0", "re_err": "1e-6", "im_err": "0"},
        },
    }]}
    assert compare_amflow_pysecdec(zero_amflow, noisy_zero_psd)["verdict"] == "inconclusive"

    # Non-finite pySecDec values fail cleanly.
    nan_psd = {"stage": "pysecdec_aux", "integrals": [{
        "id": "M1", "indices": [1, 1], "reason": "nolr", "status": "ok",
        "eps_coefficients": {"0": {"re": "nan", "im": "0", "re_err": "1e-6", "im_err": "0"}},
    }]}
    assert compare_amflow_pysecdec(eucl_amflow, nan_psd)["verdict"] == "failed"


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

    # Deleting the pySecDec source file invalidates the stored aux report.
    psd_file = tmp_path / "05_numeric/pysecdec_aux/master_integrals_pysecdec.json"
    psd_file.unlink()
    out = export_calculation_report(tmp_path, formats=["markdown"])
    assert out["auxiliary_status"] == "stale"
    assert any("missing pySecDec result file" in r for r in out["invalidation_reasons"])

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


def _one_order_pair(radius="1e-7"):
    coeffs = {"0": {"re": "2", "im": "0"}}
    amflow = {"family_id": "bub", "D0": 4, "msbar_factor_applied": True, "kin_point": {"s": "-1/2"},
              "integrals": [{"id": "M1", "indices": [1, 1], "eps_coefficients": coeffs,
                             "eps_absolute_uncertainty": {"0": radius}}]}
    psd = psd_result(coeffs)
    psd.update(family_id="bub", d0=4, msbar_factor_applied=True, kin_point={"s": -0.5})
    return amflow, psd


@pytest.mark.parametrize(("offset", "radius", "expected"), [
    ("0", "1e-7", "consistent"),
    ("0", "1e-4", "inconclusive"),
    ("5e-6", "1e-6", "inconclusive"),
    ("8e-6", "1e-6", "inconsistent"),
])
def test_aux_component_bands_include_amflow_interval(offset, radius, expected):
    numeric, psd = _one_order_pair(radius)
    psd["integrals"][0]["eps_coefficients"]["0"]["im"] = offset
    result = compare_amflow_pysecdec(numeric, psd)
    assert result["verdict"] == expected
    order = result["integrals"][0]["orders"][0]
    assert float(order["amflow_abs_uncertainty"]) == float(radius)


@pytest.mark.parametrize("bad", [{}, {"0": "-1"}, {"0": "inf"}, {"0": "nan"}, {"0": "1", "+0": "0"}])
def test_aux_rejects_bad_interval_bounds(bad):
    numeric, psd = _one_order_pair()
    numeric["integrals"][0]["eps_absolute_uncertainty"] = bad
    with pytest.raises(ValueError, match="uncertainty|Duplicate"):
        compare_amflow_pysecdec(numeric, psd)


@pytest.mark.parametrize("field,value", [
    ("d0", 6), ("family_id", "other"), ("msbar_factor_applied", False), ("kin_point", {"s": 1}),
])
def test_aux_rejects_conflicting_physical_data(field, value):
    numeric, psd = _one_order_pair()
    psd[field] = value
    with pytest.raises(ValueError, match="Conflicting"):
        compare_amflow_pysecdec(numeric, psd)


@pytest.mark.parametrize("source", ["amflow", "pysecdec"])
def test_aux_no_implicit_zeros_or_duplicate_orders_and_ids(source):
    numeric, psd = _one_order_pair()
    entries = (numeric if source == "amflow" else psd)["integrals"]
    coeffs = entries[0]["eps_coefficients"]
    original = coeffs["0"]
    coeffs["0"] = {}
    with pytest.raises(ValueError, match="real component"):
        compare_amflow_pysecdec(numeric, psd)
    coeffs["0"] = original
    coeffs["+0"] = original
    with pytest.raises(ValueError, match="Duplicate epsilon"):
        compare_amflow_pysecdec(numeric, psd)
    del coeffs["+0"]
    entries.append(entries[0])
    with pytest.raises(ValueError, match="duplicate integral"):
        compare_amflow_pysecdec(numeric, psd)


def test_aux_validates_declared_limits_but_allows_requested_truncation():
    numeric, psd = _one_order_pair()
    numeric["requested_max_eps_order"] = -1
    assert compare_amflow_pysecdec(numeric, psd)["verdict"] == "consistent"
    numeric["max_eps_order"] = -1
    with pytest.raises(ValueError, match="max_eps_order"):
        compare_amflow_pysecdec(numeric, psd)
    del numeric["max_eps_order"]
    psd["integrals"][0]["leading_order"] = 1
    with pytest.raises(ValueError, match="leading_order"):
        compare_amflow_pysecdec(numeric, psd)


def test_aux_large_uncompared_order_cannot_hide_a_discrepancy():
    numeric, psd = _one_order_pair()
    item = numeric["integrals"][0]
    item["eps_coefficients"]["1"] = {"re": "1e30"}
    item["eps_absolute_uncertainty"]["1"] = "1e-6"
    psd["integrals"][0]["eps_coefficients"]["0"]["re"] = "3"
    assert compare_amflow_pysecdec(numeric, psd)["verdict"] == "inconsistent"


def test_aux_rejects_invalid_component_errors():
    numeric, psd = _one_order_pair()
    pv = psd["integrals"][0]["eps_coefficients"]["0"]
    pv["im_err"] = "-20"
    with pytest.raises(ValueError, match="Negative pySecDec"):
        compare_amflow_pysecdec(numeric, psd)
    del pv["im_err"]
    with pytest.raises(ValueError, match="Missing pySecDec"):
        compare_amflow_pysecdec(numeric, psd)


def test_aux_duplicate_json_key_is_detected_before_decoding(tmp_path):
    write_ws(tmp_path)
    _write_psd(tmp_path, bubble_coeffs(-1))
    path = tmp_path / "05_numeric/pysecdec_aux/master_integrals_pysecdec.json"
    path.write_text(path.read_text().replace('"re":', '"re":"1000", "re":', 1))
    with pytest.raises(ValueError, match="Duplicate JSON key"):
        compare_pysecdec_aux_files(workspace_dir=tmp_path)


def test_editing_aux_verdict_cannot_restore_pass(tmp_path):
    from feynall_mcp.verifier import compare_numeric_files

    n = tmp_path / "05_numeric/master_integrals_numeric.json"
    a = tmp_path / "05_analytic/master_integrals_analytic.json"
    n.parent.mkdir()
    a.parent.mkdir()
    master = {"id": "M1", "indices": [1, 1]}
    a.write_text(json.dumps({"integrals": [{**master, "eps_coefficients_symbolic": {"0": "2"}}]}))
    n.write_text(json.dumps({"integrals": [{**master, "eps_coefficients": {"0": {"re": "2"}}}]}))
    (tmp_path / "project.json").write_text(json.dumps({"target_max_eps_order": 0}))
    verify = tmp_path / "06_report/verification_report.json"
    assert compare_numeric_files(a, n, output_report_path=verify)["passed"]
    assert export_calculation_report(tmp_path, formats=["markdown"])["verification_status"] == "PASS"
    _write_psd(tmp_path, {"0": {"re": "3", "im": "0"}})
    aux = compare_pysecdec_aux_files(workspace_dir=tmp_path)
    assert aux["blocks_pass"]
    path = Path(aux.pop("report_path"))
    for change in (
        {"verdict": "consistent", "blocks_pass": False}, {"integrals": []}, {"sigma_tolerance": 7},
    ):
        path.write_text(json.dumps({**aux, **change}))
        out = export_calculation_report(tmp_path, formats=["markdown"])
        assert (out["auxiliary_status"], out["verification_status"]) == ("stale", "PENDING/CHECK")
    path.write_text("{")
    assert export_calculation_report(tmp_path, formats=["markdown"])["auxiliary_status"] == "stale"
    _write_psd(tmp_path, {"0": {"re": "2", "im": "0"}})
    compare_pysecdec_aux_files(workspace_dir=tmp_path)
    assert export_calculation_report(tmp_path, formats=["markdown"])["verification_status"] == "PASS"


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
    # Configured but nonexistent path must fail fast instead of staging a broken job.
    with pytest.raises(RuntimeError, match="pySecDec interpreter not found"):
        build_stage_command_argv("pysecdec_aux", entry, {"tools": {"pysecdec_python": str(tmp_path / "missing/python")}})
    monkeypatch.setenv("FEYNALL_PYSECDEC_PYTHON", str(fake))
    assert build_stage_command_argv("pysecdec_aux", entry, {})[0] == str(fake)
    assert resolve_pysecdec_python() == str(fake)
    prof = {"tools": {"pysecdec_python": "/opt/psd/bin/python"}}
    assert build_remote_tool_command("pysecdec_aux", "run.py", prof, {}) == "/opt/psd/bin/python run.py"
    assert _build_wsl_tool_cmd("pysecdec_aux", "run.py", {}, {}) == "python3 run.py"
    assert build_remote_tool_command("amflow", "run.wl", {}, {}).endswith("-file run.wl")
    # Slurm dry-run uses the configured pySecDec interpreter.
    slurm = SlurmRunner({
        "type": "slurm",
        "host": "cluster.example.org",
        "remote_workdir": "/scratch/feynall",
        "tools": {"pysecdec_python": "/opt/psd/bin/python"},
        "slurm": {"partition": "compute", "cpus_per_task": 4, "mem": "16G", "time": "01:00:00"},
    })
    sub = slurm.submit(
        job_id="job_psd_1",
        stage="pysecdec_aux",
        entry_path=entry,
        workspace_dir=tmp_path,
        stage_input_dir=tmp_path,
        dry_run=True,
    )
    assert sub.state == "DRY_RUN" and "/opt/psd/bin/python run_pysecdec_aux_bub.py" in sub.command_preview


def test_find_gnu_make_prefers_gmake_ge4(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    old_make = bin_dir / "make"
    old_make.write_text("#!/bin/sh\necho 'GNU Make 3.81'\n")
    old_make.chmod(0o755)
    # Only GNU Make 3.81 on search_path -> returns (None, "3.81") unless Homebrew gmake exists on host.
    if not any(Path(p).is_file() for p in (
        "/opt/homebrew/opt/make/libexec/gnubin/make",
        "/usr/local/opt/make/libexec/gnubin/make",
        "/opt/homebrew/bin/gmake",
        "/usr/local/bin/gmake",
    )):
        assert find_gnu_make(str(bin_dir)) == (None, "3.81")
    gmake = bin_dir / "gmake"
    gmake.write_text("#!/bin/sh\necho 'GNU Make 4.4.1'\n")
    gmake.chmod(0o755)
    found_path, found_ver = find_gnu_make(str(bin_dir))
    assert found_path == str(gmake) and found_ver == "4.4"


def test_doctor_reports_optional_pysecdec(tmp_path, monkeypatch):
    from feynall_mcp.doctor import _probe_pysecdec

    entry = _probe_pysecdec("quick")
    assert entry["optional"] is True and entry["status"] == "missing" and "--with-pysecdec" in entry["install_hint"]

    # Verify mode degrades cleanly when GNU Make < 4 even if pySecDec imports succeed.
    fake_py = tmp_path / "python"
    fake_py.write_text("#!/bin/sh\necho '1.6.4'\n")
    fake_py.chmod(0o755)
    monkeypatch.setenv("FEYNALL_PYSECDEC_PYTHON", str(fake_py))
    monkeypatch.setattr("feynall_mcp.pysecdec_aux.find_gnu_make", lambda _p=None: (None, "3.81"))
    degraded = _probe_pysecdec("verify")
    assert degraded["status"] == "degraded" and "GNU Make >= 4" in degraded["functional_probe"]["detail"]
    assert "3.81" in degraded["functional_probe"]["detail"]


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
