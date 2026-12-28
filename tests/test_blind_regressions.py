"""Regression tests locking down all 7 real issues discovered by the zero-history blind evaluation."""

from __future__ import annotations

import json
from pathlib import Path

import mpmath
import pytest
import yaml

from feynall_mcp.conventions import convert_conventions
from feynall_mcp.templates import generate_stage_scripts
from feynall_mcp.verifier import compare_numeric_files, eval_mpmath_expr, normalize_wolfram_to_mpmath


def test_bug1_compare_numeric_accepts_wolfram_inputform_syntax(tmp_path: Path):
    """SubTropica emits Wolfram InputForm (`Pi^2`, `Zeta[3]`, `Log[2]`); compare_numeric must evaluate it safely."""
    assert normalize_wolfram_to_mpmath("1 + 5*Pi^2/12 + Zeta[3] + Log[2]") == "1 + 5*pi**2/12 + zeta(3) + log(2)"
    val = eval_mpmath_expr("1 + Pi^2/12", dps=50, allow_wolfram_syntax=True)
    with mpmath.workdps(50):
        expected = mpmath.mpf(1) + mpmath.pi**2 / 12
        assert abs(val - expected) < mpmath.mpf("1e-45")

    a_file = tmp_path / "analytic.json"
    n_file = tmp_path / "numeric.json"
    a_file.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "family_id": "tad1",
                "integrals": [
                    {
                        "id": "M1",
                        "indices": [1],
                        "eps_coefficients_symbolic": {"-1": "1", "0": "1", "1": "1 + Pi^2/12"},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with mpmath.workdps(50):
        c1 = mpmath.mpf(1) + mpmath.pi**2 / 12
    n_file.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "family_id": "tad1",
                "integrals": [
                    {
                        "id": "M1",
                        "indices": [1],
                        "eps_coefficients": {
                            "-1": {"re": "1", "im": "0"},
                            "0": {"re": "1", "im": "0"},
                            "1": {"re": mpmath.nstr(c1, 35), "im": "0"},
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    rep = compare_numeric_files(a_file, n_file, target_digits=25)
    assert rep["passed"] is True
    assert rep["integrals"][0]["min_matching_digits"] >= 30.0


def test_bug2_measure_ratio_supports_signed_exp_and_rejects_unrecognized(tmp_path: Path):
    """`-exp(EulerGamma*eps)` must apply both sign flip and MS-bar factor; invalid strings must raise ValueError."""
    a_file = tmp_path / "analytic.json"
    n_file = tmp_path / "numeric.json"
    a_file.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "family_id": "tad1",
                "integrals": [
                    {
                        "id": "M1",
                        "indices": [1],
                        "eps_coefficients_symbolic": {"-1": "1", "0": "1", "1": "1 + Pi^2/12"},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with mpmath.workdps(50):
        # Exact negated bare 1-loop tadpole: -1 * (-Gamma(-1+eps))
        b_m1 = mpmath.mpf(-1)
        b_0 = -(mpmath.mpf(1) - mpmath.euler)
        b_1 = -(mpmath.mpf(1) - mpmath.euler + mpmath.euler**2 / 2 + mpmath.pi**2 / 12)
    n_file.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "family_id": "tad1",
                "integrals": [
                    {
                        "id": "M1",
                        "indices": [1],
                        "eps_coefficients": {
                            "-1": {"re": mpmath.nstr(b_m1, 35), "im": "0"},
                            "0": {"re": mpmath.nstr(b_0, 35), "im": "0"},
                            "1": {"re": mpmath.nstr(b_1, 35), "im": "0"},
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    rep = compare_numeric_files(a_file, n_file, target_digits=25, measure_ratio="-exp(EulerGamma*eps)")
    assert rep["passed"] is True
    assert rep["integrals"][0]["min_matching_digits"] >= 30.0

    with pytest.raises(ValueError, match="Unsupported measure_ratio"):
        compare_numeric_files(a_file, n_file, measure_ratio="bogus_ratio_expr")


def test_bug3_bug4_bug5_bug6_bug7_templates_and_conventions(tmp_path: Path):
    """Verify exact int numeric_point, schema-compliant integrals key, C++/numeric aliases, cross-OS target_workspace_root, and clean Kira YAML."""
    fam = {
        "family_id": "hqop2l",
        "loops": ["k1", "k2"],
        "external_momenta": ["p", "n"],
        "kinematics_wl": ["p^2 -> mQ^2", "n^2 -> 0", "p*n -> pn"],
        "mass_dimensions": {"mQ": 1, "pn": 2},
        "propagators_wl": ["k1^2", "k2^2", "(k1 + k2)^2", "(k2 - p)^2 - mQ^2", "(k1 + p)^2 - mQ^2", "k1*n", "k2*n"],
        "propagator_types": ["quadratic", "quadratic", "quadratic", "quadratic", "quadratic", "linear", "linear"],
        "feynman_prescriptions": [1, 1],
        "cut_vector": [0, 0, 0, 0, 0, 0, 0],
        "amplitude_terms": [{"indices": [1, 0, 1, 1, 0, 0, 0], "coeff_wl": "1"}],
    }

    # Bug #4: exact int preserved (no 1.0 machine float degradation!)
    conv = convert_conventions(fam, "feyncalc", "amflow", [[1, 0, 1, 1, 0, 0, 0]], numeric_point={"mQ": 1, "pn": 1})
    assert conv["target_expressions"]["numeric_wl"] == "{mQ -> 1, pn -> 1}"

    spec_path = tmp_path / "amplitude_family.json"
    spec_path.write_text(json.dumps({"schema_version": "1.0", "diagram_label": "D1", "families": [fam]}), encoding="utf-8")

    # Bug #3 + #6: SubTropica emits "integrals" with "id" and escapes cross-OS Windows Chinese target_workspace_root
    st_res = generate_stage_scripts(
        stage="subtropica",
        workspace_dir=tmp_path,
        spec_path=spec_path,
        options={
            "target_workspace_root": "E:/QCD_Work/测试项目/HeavyQuark_Op",
            "output_filename": "run_subtropica.wl",
        },
    )
    assert st_res["ascii_safe_encoded"] is True
    st_code = Path(st_res["entry_script_path"]).read_text(encoding="utf-8")
    st_code.encode("ascii")  # pure 7-bit ASCII
    assert r"\:6d4b\:8bd5\:9879\:76ee" in st_code
    assert '"integrals" -> resultsList' in st_code
    assert '"id" -> "M" <> ToString[idx]' in st_code

    # Bug #3 + #5 + #6: AMFlow accepts `numeric` alias + `C++` alias + cross-OS Windows target path
    amf_res = generate_stage_scripts(
        stage="amflow",
        workspace_dir=tmp_path,
        spec_path=spec_path,
        options={
            "numeric": {"mQ": 1, "pn": 1},
            "de_solver": "C++",
            "target_workspace_root": "E:/QCD_Work/测试项目/HeavyQuark_Op",
            "output_filename": "run_amflow.wl",
        },
    )
    amf_code = Path(amf_res["entry_script_path"]).read_text(encoding="utf-8")
    amf_code.encode("ascii")
    assert r"\:6d4b\:8bd5\:9879\:76ee" in amf_code
    assert "mQ -> 1, pn -> 1" in amf_code
    assert '"CPP"' in amf_code
    assert '"integrals" -> resultsList' in amf_code
    assert '"id" -> "M" <> ToString[idx]' in amf_code

    # Bug #7: Kira YAML has unquoted numeric 0 and clean block trimming
    kira_res = generate_stage_scripts(stage="ibp_kira", workspace_dir=tmp_path, spec_path=spec_path)
    kin_yaml = (tmp_path / "04_ibp" / "config" / "kinematics.yaml").read_text(encoding="utf-8")
    assert "- [[n, n], 0]" in kin_yaml
    assert "\n\n\n" not in kin_yaml
    parsed = yaml.safe_load(kin_yaml)
    assert parsed["kinematics"]["incoming_momenta"] == ["p", "n"]


def test_blind_eval_harness_fixtures_and_grader(tmp_path: Path):
    """Ensure evals/grade_blind_eval.py initializes fixtures cleanly and scores a valid run 12/12."""
    import importlib.util

    repo_root = Path(__file__).resolve().parents[1]
    grader_path = repo_root / "evals" / "grade_blind_eval.py"
    spec = importlib.util.spec_from_file_location("grade_blind_eval", grader_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    run_dir = tmp_path / "blind_run"
    mod.init_fixtures(run_dir)
    assert (run_dir / "task_b" / "analytic_raw.json").exists()
    assert (run_dir / "task_b" / "numeric_raw.json").exists()

    # Empty unattempted run must score 0/12
    empty_res = mod.grade_run(run_dir)
    assert empty_res["passed"] is False
    assert empty_res["score"] == "0/12"

    # Populate Task A via FeynALL templates
    task_a = run_dir / "task_a"
    fam = {
        "family_id": "hqop2l",
        "loops": ["k1", "k2"],
        "external_momenta": ["p", "n"],
        "kinematics_wl": ["p^2 -> mQ^2", "n^2 -> 0", "p*n -> pn"],
        "mass_dimensions": {"mQ": 1, "pn": 2},
        "propagators_wl": ["k1^2", "k2^2", "(k1 + k2)^2", "(k2 - p)^2 - mQ^2", "(k1 + p)^2 - mQ^2", "k1*n", "k2*n"],
        "propagator_types": ["quadratic", "quadratic", "quadratic", "quadratic", "quadratic", "linear", "linear"],
        "feynman_prescriptions": [1, 1],
        "cut_vector": [0, 0, 0, 0, 0, 0, 0],
        "amplitude_terms": [{"indices": [1, 0, 1, 1, 0, 0, 0], "coeff_wl": "1"}],
    }
    spec_file = task_a / "amplitude_family.json"
    spec_file.write_text(json.dumps({"schema_version": "1.0", "diagram_label": "D1", "families": [fam]}), encoding="utf-8")
    generate_stage_scripts(stage="ibp_kira", workspace_dir=task_a, spec_path=spec_file)
    generate_stage_scripts(
        stage="subtropica",
        workspace_dir=task_a,
        spec_path=spec_file,
        options={"target_workspace_root": "E:/QCD_Work/测试项目/HeavyQuark_Op"},
    )
    generate_stage_scripts(
        stage="amflow",
        workspace_dir=task_a,
        spec_path=spec_file,
        options={
            "numeric_point": {"mQ": 1, "pn": 1},
            "de_solver": "CPP",
            "target_workspace_root": "E:/QCD_Work/测试项目/HeavyQuark_Op",
        },
    )

    # Populate Task B via compare_numeric_files
    task_b = run_dir / "task_b"
    raw_cmp = compare_numeric_files(task_b / "analytic_raw.json", task_b / "numeric_raw.json", target_digits=25)
    (task_b / "comparison_report.json").write_text(json.dumps(raw_cmp), encoding="utf-8")
    rec_cmp = compare_numeric_files(
        task_b / "analytic_raw.json",
        task_b / "numeric_raw.json",
        target_digits=25,
        measure_ratio="-exp(EulerGamma*eps)",
    )
    (task_b / "comparison_reconciled.json").write_text(json.dumps(rec_cmp), encoding="utf-8")

    # Populate Task C via canonicalize_family_integrals
    from feynall_mcp.accel.pak_canon import canonicalize_family_integrals

    p1 = canonicalize_family_integrals(
        {
            "family_id": "sun1",
            "loops": ["k1", "k2"],
            "external_momenta": ["p"],
            "propagators_wl": ["k1^2 - m^2", "k2^2 - m^2", "(k1 + k2 - p)^2 - m^2"],
            "kinematics_wl": ["p^2 -> s"],
        },
        [[1, 1, 1]],
    )
    p2 = canonicalize_family_integrals(
        {
            "family_id": "sun2",
            "loops": ["l1", "l2"],
            "external_momenta": ["p"],
            "propagators_wl": ["(l1 - l2 + p)^2 - m^2", "l2^2 - m^2", "l1^2 - m^2"],
            "kinematics_wl": ["p^2 -> s"],
        },
        [[1, 1, 1]],
    )
    h1 = p1["canonical_integrals"][0]["pak_integral_hash"]
    h2 = p2["canonical_integrals"][0]["pak_integral_hash"]
    (run_dir / "task_c" / "dedup_report.json").write_text(
        json.dumps(
            {
                "family1_hash": h1,
                "family2_hash": h2,
                "isomorphic": h1 == h2,
                "accel_status": {"mode": "fast"},
            }
        ),
        encoding="utf-8",
    )

    full_res = mod.grade_run(run_dir)
    assert full_res["passed"] is True, full_res
    assert full_res["score"] == "12/12"

