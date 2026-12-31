"""Regression tests for the v0.6.0 review findings (pySecDec aux hardening, generic pipeline Stage 3/4)."""

from __future__ import annotations

import hashlib
import json
import math
import py_compile
from pathlib import Path

import pytest

from feynall_mcp import server
from feynall_mcp.accel.pak_canon import build_external_gram_matrix, compute_symanzik_uf
from feynall_mcp.pysecdec_aux import (
    _numeric_value,
    assert_safe_sympy_expr,
    compare_amflow_pysecdec,
    compare_pysecdec_aux_files,
    wl_to_sympy,
)
from feynall_mcp.templates import generate_stage_scripts
from feynall_mcp.verifier import compare_numeric_files, export_calculation_report

REPO_ROOT = Path(__file__).resolve().parent.parent
PIPELINE_PY = REPO_ROOT / "plugins/feynall/skills/feynall-run/scripts/pipeline.py"

BUBBLE = {
    "family_id": "bub",
    "loops": ["k"],
    "external_momenta": ["p"],
    "conservation": [],
    "kinematics_wl": ["p^2 -> psq"],
    "mass_dimensions": {"psq": 2},
    "propagators_wl": ["k^2", "(k + p)^2"],
}

PHI4_FAMILY = {
    "family_id": "phi4L2",
    "loops": ["k1", "k2"],
    "external_momenta": ["p"],
    "kinematics_wl": ["p^2 -> -1"],
    "propagators_wl": ["k1^2 - 1", "k2^2 - 1", "(k1 + k2 - p)^2 - 1", "(k1 - p)^2", "(k2 - p)^2"],
    "isps": [4, 5],
    "amplitude_terms": [
        {"indices": [2, 1, 0, 0, 0], "coeff_wl": "lam^2/4"},
        {"indices": [1, 1, 1, 0, 0], "coeff_wl": "lam^2/6"},
    ],
}


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("FEYNALL_PYSECDEC_PYTHON", raising=False)


# --------------------------------------------------------------------------- S-1: parse_expr sandbox escape


@pytest.mark.parametrize(
    "payload",
    [
        "k1^2 + 0*().__class__.__base__.__subclasses__().__len__()",
        "k^2 + __import__",
        "m.__class__",
    ],
)
def test_wl_to_sympy_rejects_attribute_and_dunder_escapes(payload: str) -> None:
    with pytest.raises(ValueError):
        wl_to_sympy(payload)


def test_safe_expr_whitelist() -> None:
    for ok in ("k**2 - m**2", "(k + p)**2", "sqrt(s)*2/3", "-psq", "1e-3*x", "k_1*p_2"):
        assert_safe_sympy_expr(ok)
    for bad in ("f(x)", "sqrt(x, y)", "x[0]", "a.b", "_x", "lambda: 1", "x if y else z", "'s'", "x == y"):
        with pytest.raises(ValueError):
            assert_safe_sympy_expr(bad)
    # Ordinary FeynALL expressions still translate.
    assert wl_to_sympy("(k + p)^2 - m^2 + I*0") == "(k + p)**2 - m**2"
    assert wl_to_sympy("CenterDot[k, p] - Sqrt[s]") == "((k)*(p)) - sqrt(s)"
    # The i0 stripper no longer eats part of identifiers such as mI0x.
    assert wl_to_sympy("k^2 - mI0x[1]") == "k**2 - mI0x_1"


def _write_ws(ws: Path) -> Path:
    (ws / "05_numeric").mkdir(parents=True, exist_ok=True)
    spec = ws / "spec.json"
    spec.write_text(json.dumps({"families": [BUBBLE], "conventions": {"dimension": "4 - 2*eps"}}))
    (ws / "05_numeric/master_integrals_numeric.json").write_text(json.dumps({
        "stage": "amflow_numeric", "family_id": "bub", "target_max_eps_order": 0,
        "msbar_factor_applied": True, "kin_point": {"psq": "-1"},
        "integrals": [{"id": "M1", "indices": [1, 1], "eps_coefficients": {
            "-1": {"re": "1", "im": "0"}, "0": {"re": "2", "im": "0"}}}],
    }))
    return spec


def test_generated_header_comment_cannot_break_out_of_comment(tmp_path: Path) -> None:
    spec = _write_ws(tmp_path)
    out = generate_stage_scripts(
        stage="pysecdec_aux", workspace_dir=tmp_path, spec_path=spec,
        options={"amflow_only": {"M1": "nolr"}, "header_comment": "x\rimport os\x0bos.system('true')\u2028y"},
    )
    script = Path(out["entry_script_path"])
    py_compile.compile(str(script), doraise=True)
    text = script.read_text()
    lines = text.splitlines()
    # The whole payload stays inside the single header comment line.
    assert lines[3].startswith("#") and "import os" in lines[3] and "os.system" in lines[3]
    assert lines[4].startswith("#  Reference")
    assert "system" not in compile(text, str(script), "exec").co_names
    assert "check_expr(text)" in text and "import ast" in text


# --------------------------------------------------------------------------- S-7: float kinematic values


def test_small_float_kinematics_are_not_rounded_to_zero() -> None:
    assert _numeric_value(1e-15) == "1/1000000000000000"
    assert _numeric_value(3.3e-13) != "0"
    assert _numeric_value(0.25) == "1/4"
    with pytest.raises(ValueError):
        _numeric_value(float("nan"))


# --------------------------------------------------------------------------- S-2 / S-8: comparison orders


def _psd(coeffs: dict[str, tuple[str, str]], err: str = "1e-6", **extra) -> dict:
    return {"stage": "pysecdec_aux", **extra, "integrals": [{
        "id": "M1", "indices": [1, 1], "reason": "nolr", "status": "ok",
        "eps_coefficients": {k: {"re": re, "im": im, "re_err": err, "im_err": err} for k, (re, im) in coeffs.items()},
    }]}


AMFLOW_FINITE = {"integrals": [{"id": "M1", "indices": [1, 1], "eps_coefficients": {
    "0": {"re": "2", "im": "0"}, "1": {"re": "3", "im": "0"}}}]}


def test_extra_pysecdec_pole_missing_from_amflow_is_inconsistent() -> None:
    psd = _psd({"-1": ("0.7", "0"), "0": ("2", "0"), "1": ("3", "0")})
    rep = compare_amflow_pysecdec(AMFLOW_FINITE, psd)
    assert rep["verdict"] == "inconsistent"
    pole = next(o for o in rep["integrals"][0]["orders"] if o["eps_power"] == -1)
    assert pole["verdict"] == "inconsistent"
    # A pole compatible with zero stays consistent.
    psd_zero = _psd({"-1": ("0", "0"), "0": ("2", "0"), "1": ("3", "0")})
    assert compare_amflow_pysecdec(AMFLOW_FINITE, psd_zero)["verdict"] == "consistent"


def test_missing_top_pysecdec_order_is_skipped_not_compared_to_zero() -> None:
    psd = _psd({"0": ("2", "0")}, target_max_eps_order=1)
    rep = compare_amflow_pysecdec(AMFLOW_FINITE, psd)
    assert rep["verdict"] == "consistent"
    assert rep["integrals"][0]["skipped_higher_orders"] == [1]


# --------------------------------------------------------------------------- S-4 / S-6: report and export gate


def _pass_workspace(ws: Path) -> tuple[Path, Path, Path]:
    master = {"id": "M1", "indices": [1], "family_id": "f"}
    a = ws / "05_analytic/master_integrals_analytic.json"
    n = ws / "05_numeric/master_integrals_numeric.json"
    a.parent.mkdir(parents=True)
    n.parent.mkdir(parents=True)
    a.write_text(json.dumps({"integrals": [{**master, "eps_coefficients_symbolic": {"0": "1"}}]}))
    n.write_text(json.dumps({"integrals": [{**master, "eps_coefficients": {"0": {"re": "1"}}}]}))
    (ws / "project.json").write_text(json.dumps({"project_name": "aux_gate", "kin_point": {"s": -1}, "target_max_eps_order": 0}))
    verif = ws / "06_report/verification_report.json"
    assert compare_numeric_files(a, n, output_report_path=verif)["passed"]
    return a, n, verif


def _write_psd_file(ws: Path, n: Path, sha: str | None = "auto") -> Path:
    out = ws / "05_numeric/pysecdec_aux/master_integrals_pysecdec.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    data = {"stage": "pysecdec_aux", "integrals": [{
        "id": "M1", "indices": [1], "reason": "nolr", "status": "ok",
        "eps_coefficients": {"0": {"re": "1", "im": "0", "re_err": "1e-6", "im_err": "1e-6"}},
    }]}
    if sha == "auto":
        data["amflow_numeric_sha256"] = hashlib.sha256(n.read_bytes()).hexdigest()
    elif sha is not None:
        data["amflow_numeric_sha256"] = sha
    out.write_text(json.dumps(data))
    return out


def test_stale_aux_report_keeps_pending_instead_of_pass(tmp_path: Path) -> None:
    a, n, verif = _pass_workspace(tmp_path)
    assert export_calculation_report(tmp_path, formats=["markdown"])["verification_status"] == "PASS"

    psd = _write_psd_file(tmp_path, n)
    rep = compare_pysecdec_aux_files(workspace_dir=tmp_path)
    assert rep["verdict"] == "consistent" and not rep["blocks_pass"]
    # A current, consistent auxiliary report never changes PASS.
    assert export_calculation_report(tmp_path, formats=["markdown"])["verification_status"] == "PASS"

    # Editing the pySecDec file after the report was written: the report no longer vouches for it.
    psd.write_text(psd.read_text() + " ")
    out = export_calculation_report(tmp_path, formats=["markdown"])
    assert out["auxiliary_status"] == "stale"
    assert out["verification_status"] == "PENDING/CHECK"

    # Whitespace edit to the AMFlow file + re-verification used to drop an inconsistent verdict.
    _write_psd_file(tmp_path, n)
    compare_pysecdec_aux_files(workspace_dir=tmp_path)
    n.write_text(n.read_text() + " ")
    assert compare_numeric_files(a, n, output_report_path=verif)["passed"]
    out = export_calculation_report(tmp_path, formats=["markdown"])
    assert out["auxiliary_status"] == "stale"
    assert out["verification_status"] == "PENDING/CHECK"
    assert any("re-run compare_pysecdec_aux" in r for r in out["invalidation_reasons"])


def test_pysecdec_result_without_sha_is_stale_and_blocks(tmp_path: Path) -> None:
    _, n, _ = _pass_workspace(tmp_path)
    _write_psd_file(tmp_path, n, sha=None)
    rep = compare_pysecdec_aux_files(workspace_dir=tmp_path)
    assert rep["verdict"] == "stale" and rep["blocks_pass"]
    assert "provenance" in rep["error"]
    assert export_calculation_report(tmp_path, formats=["markdown"])["verification_status"] == "PENDING/CHECK"


@pytest.mark.parametrize("missing_sha", [True, False], ids=["unbound", "missed-pole"])
def test_legacy_consistent_report_cannot_restore_pass(tmp_path: Path, missing_sha: bool) -> None:
    _, numeric, _ = _pass_workspace(tmp_path)
    psd = _write_psd_file(tmp_path, numeric, sha=None if missing_sha else "auto")
    if not missing_sha:
        data = json.loads(psd.read_text())
        data["integrals"][0]["eps_coefficients"]["-1"] = {"re": "0.7", "re_err": "1e-6"}
        psd.write_text(json.dumps(data))

    # The v0.6.0 comparator reported consistency in both cases, with matching file hashes.
    legacy = {
        "schema_version": "1.0", "role": "auxiliary_crosscheck", "verdict": "consistent",
        "blocks_pass": False, "sigma_tolerance": 5, "integrals": [],
        "provenance": {
            "numeric_source": str(numeric), "pysecdec_source": str(psd),
            "numeric_sha256": hashlib.sha256(numeric.read_bytes()).hexdigest(),
            "pysecdec_sha256": hashlib.sha256(psd.read_bytes()).hexdigest(),
        },
    }
    (tmp_path / "06_report/pysecdec_aux_report.json").write_text(json.dumps(legacy))
    out = export_calculation_report(tmp_path, formats=["markdown"])
    assert out["verification_status"] == "PENDING/CHECK"
    assert out["auxiliary_status"] == "stale"
    assert any("comparison version" in reason for reason in out["invalidation_reasons"])

    fresh = compare_pysecdec_aux_files(workspace_dir=tmp_path)
    assert fresh["verdict"] == ("stale" if missing_sha else "inconsistent")
    assert export_calculation_report(tmp_path, formats=["markdown"])["verification_status"] == "PENDING/CHECK"


@pytest.mark.parametrize("field", ["version", "tolerance"])
def test_incompatible_cached_comparison_requires_refresh(tmp_path: Path, field: str) -> None:
    _, numeric, _ = _pass_workspace(tmp_path)
    _write_psd_file(tmp_path, numeric)
    report = compare_pysecdec_aux_files(workspace_dir=tmp_path)
    path = Path(report["report_path"])
    cached = json.loads(path.read_text())
    if field == "version":
        cached["provenance"]["comparison_version"] = "unknown"
    else:
        cached["sigma_tolerance"] = 1e6
    path.write_text(json.dumps(cached))
    out = export_calculation_report(tmp_path, formats=["markdown"])
    assert (out["verification_status"], out["auxiliary_status"]) == ("PENDING/CHECK", "stale")
    compare_pysecdec_aux_files(workspace_dir=tmp_path)
    assert export_calculation_report(tmp_path, formats=["markdown"])["verification_status"] == "PASS"


@pytest.mark.parametrize("tol", [
    0, 0.5, 11, 1e6, math.inf, -math.inf, math.nan, True, "5", None, pytest.param(10**400, id="huge-int"),
])
def test_sigma_tolerance_bounds(tmp_path: Path, tol) -> None:
    _, n, _ = _pass_workspace(tmp_path)
    _write_psd_file(tmp_path, n)
    with pytest.raises(ValueError, match="sigma_tolerance"):
        compare_pysecdec_aux_files(workspace_dir=tmp_path, sigma_tolerance=tol)
    with pytest.raises(ValueError, match="sigma_tolerance"):
        compare_amflow_pysecdec(AMFLOW_FINITE, _psd({"0": ("2.5", "0")}), sigma_tolerance=tol)


@pytest.mark.parametrize(("tol", "expected"), [(1, "inconsistent"), (10.0, "consistent")])
def test_sigma_tolerance_endpoints(tol: float, expected: str) -> None:
    psd = _psd({"0": ("2.000005", "0")})
    assert compare_amflow_pysecdec(AMFLOW_FINITE, psd, sigma_tolerance=tol)["verdict"] == expected


# --------------------------------------------------------------------------- P-1: scaleless filtering


def test_pak_canonicalize_marks_scaleless_with_scaleless_zero_key(tmp_path: Path) -> None:
    fam_spec = tmp_path / "fam.json"
    fam_spec.write_text(json.dumps({"families": [PHI4_FAMILY]}))
    info = server.pak_canonicalize(str(fam_spec), [[1, 0, 0, 0, 0], [1, 1, 1, 0, 0]], str(tmp_path))
    flags = {tuple(item["indices"]): item["scaleless_zero"] for item in info["canonical_integrals"]}
    assert flags == {(1, 0, 0, 0, 0): True, (1, 1, 1, 0, 0): False}
    # pipeline.py must filter on the key pak_canon actually emits.
    src = PIPELINE_PY.read_text(encoding="utf-8")
    assert 'item.get("scaleless_zero", False)' in src and "is_scaleless" not in src.replace("``is_scaleless``", "")


@pytest.mark.parametrize("claim", [[1, 0], [True, 0, 0, 0, 0], [2, 1, 0, 0, 0]])
def test_blade_rejects_invalid_or_massive_scaleless_claims(tmp_path: Path, claim: list[int]) -> None:
    fam_spec = tmp_path / "fam.json"
    fam_spec.write_text(json.dumps({"families": [PHI4_FAMILY]}))
    # [2,1,0,0,0] is a product of two massive tadpoles. Never drop it from the amplitude.
    with pytest.raises(ValueError, match="scaleless_zero_integrals"):
        server.generate_script(
            stage="ibp_blade", workspace_dir=str(tmp_path), spec_path=str(fam_spec),
            options={"integrals": [[1, 1, 1, 0, 0]], "scaleless_zero_integrals": [[1, 0, 0, 0, 0], claim]},
        )
    assert not (tmp_path / "04_ibp/run_blade_phi4L2.wl").exists()


def test_blade_template_preserves_only_proven_scaleless_exceptions(tmp_path: Path) -> None:
    fam_spec = tmp_path / "fam.json"
    family = {**PHI4_FAMILY, "amplitude_terms": [
        *PHI4_FAMILY["amplitude_terms"], {"indices": [1, 0, 0, 0, 0], "coeff_wl": "1"},
    ]}
    fam_spec.write_text(json.dumps({"families": [family]}))
    gen = server.generate_script(
        stage="ibp_blade", workspace_dir=str(tmp_path), spec_path=str(fam_spec),
        options={"integrals": [t["indices"] for t in PHI4_FAMILY["amplitude_terms"]],
                 "scaleless_zero_integrals": [[1, 0, 0, 0, 0]], "threads": 2},
    )
    code = Path(gen["entry_script_path"]).read_text(encoding="utf-8")
    assert "scalelessZero = ImportString[" in code and "[[1, 0, 0, 0, 0]]" in code
    assert "not reduced by Blade and not proven scaleless" in code


# --------------------------------------------------------------------------- P-2: complete-basis count


@pytest.mark.parametrize("name", ["higgs", "magnetic"])
def test_stage3_external_aliases_reach_pak_and_blade(tmp_path: Path, name: str) -> None:
    spec = PIPELINE_PY.parents[1] / "specs" / f"{name}.json"
    stage3 = json.loads(spec.read_text())["stage3"]
    ext = stage3["external_momenta"]
    kin = stage3["kinematics_wl"]
    cons = stage3["conservation"]
    props = ["k^2", f"(k + {ext[0]})^2", f"(k + {ext[0]} + {ext[1]})^2"]
    family = {
        "family_id": name, "loops": ["k"], "external_momenta": ext, "conservation": cons,
        "kinematics_wl": kin, "propagators_wl": props,
        "amplitude_terms": [{"indices": [1, 1, 1], "coeff_wl": "1"}, {"indices": [1, 0, 0], "coeff_wl": "2"}],
    }
    path = tmp_path / "family.json"
    path.write_text(json.dumps({"diagram_label": name, "families": [family]}))
    result = server.spec_validate(schema_type="amplitude_family", path=str(path), workspace_dir=str(tmp_path))
    assert result["valid"] and not result["warnings"]
    pak = server.pak_canonicalize(str(path), [[1, 1, 1], [1, 0, 0]], str(tmp_path))
    assert [v["scaleless_zero"] for v in pak["canonical_integrals"]] == [False, True]
    assert build_external_gram_matrix(ext, kin, cons) == build_external_gram_matrix(ext, kin)
    alias = cons[0].split("->")[0].strip()
    assert compute_symanzik_uf(["k"], ext, [*props[:2], f"(k + {alias})^2"], kin, [1, 1, 1], cons) == (
        compute_symanzik_uf(["k"], ext, props, kin, [1, 1, 1])
    )
    gen = server.generate_script(
        stage="ibp_blade", workspace_dir=str(tmp_path), spec_path=str(path),
        options={"integrals": [[1, 1, 1]], "scaleless_zero_integrals": [[1, 0, 0]]},
    )
    assert "[[1, 0, 0]]" in Path(gen["entry_script_path"]).read_text()


def test_pak_preserves_listed_constraints() -> None:
    kin = ["p1^2 -> 0", "p2^2 -> 0", "p1*p2 -> s/2"]
    gram = build_external_gram_matrix(["p1", "p2", "p3"], kin, ["p3 -> -p1 - p2"])
    assert gram[2, 2] == {(("s", 1),): 1}


@pytest.mark.parametrize("rhs", ["p1 + unknown", "p1*p2", "1", "(p2", "p1*", "p2/0", ""])
def test_pak_rejects_invalid_alias_rhs(rhs: str) -> None:
    with pytest.raises(ValueError):
        build_external_gram_matrix(["p1", "p2"], [], [f"pH -> {rhs}"])


def test_pak_resolves_chained_aliases_in_kinematics_without_adding_a_momentum() -> None:
    kin = ["p1^2 -> 0", "p2^2 -> 0", "q^2 -> s"]
    cons = ["q -> 2*r", "r -> (p1 + p2)/2"]
    gram = build_external_gram_matrix(["p1", "p2"], kin, cons)
    assert gram == build_external_gram_matrix(["p1", "p2"], [*kin[:2], "p1*p2 -> s/2"])
    with pytest.raises(ValueError):
        build_external_gram_matrix(["p1", "p2"], kin, ["q -> r", "r -> q"])
    with pytest.raises(ValueError, match="distinct"):
        compute_symanzik_uf(["k"], ["p"], ["k^2"], [], [1], ["k -> p"])


@pytest.mark.parametrize(
    ("ext", "cons"),
    [
        (["p1", "p2"], ["pH -> p1 + p2"]),  # higgs.json: LHS is not a listed external momentum
        (["p1", "q"], ["p2 -> p1 + q"]),  # magnetic.json
        (["p1", "p2", "p3"], ["p3 -> -p1 - p2"]),  # LHS listed: removes one momentum
    ],
)
def test_spec_validate_counts_independent_momenta_like_template(tmp_path: Path, ext, cons) -> None:
    n_e = len([e for e in ext if e not in {c.split("->")[0].strip() for c in cons}])
    n_props = 3 + 2 * n_e  # L = 2
    path = tmp_path / "amplitude_family.json"
    path.write_text(json.dumps({
        "diagram_label": "t", "auto_discovered": True,
        "families": [{
            "family_id": "f", "loops": ["k1", "k2"], "external_momenta": ext, "conservation": cons,
            "kinematics_wl": [], "propagators_wl": [f"D{i}" for i in range(n_props)],
        }],
    }))
    res = server.spec_validate(schema_type="amplitude_family", path=str(path), workspace_dir=str(tmp_path))
    assert res["valid"] is True
    assert res["warnings"] == []
