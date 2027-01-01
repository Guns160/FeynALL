"""Tests for deterministic HEP convention translation, Diagram N11 30-digit verification, and template rendering."""

from __future__ import annotations

import json
from pathlib import Path

import mpmath
import pytest
import yaml

from feynall_mcp.conventions import (
    choose_amflow_recursion_mode,
    compute_amflow_epsorder,
    convert_conventions,
    detect_kinematic_region,
    detect_linear_propagators,
    kinematics_to_centerdot,
    qft_to_msbar_factor,
    subtropica_universal_sign,
    to_centerdot_expr,
)
from feynall_mcp.templates import generate_stage_scripts
from feynall_mcp.verifier import (
    apply_exp_euler_series_factor,
    compare_numeric_files,
    eval_mpmath_expr,
)

N11_FAMILY = {
    "family_id": "n11fam",
    "loops": ["k1", "k2"],
    "external_momenta": ["p", "n"],
    "conservation": [],
    "kinematics_wl": ["p^2 -> mb^2", "n^2 -> 0", "p*n -> pn"],
    "mass_dimensions": {"mb": 1, "pn": 2},
    "propagators_wl": [
        "k1^2",
        "k2^2",
        "(k1 + k2)^2",
        "(k2 - p)^2 - mb^2",
        "(k1 + p)^2 - mb^2",
        "k1*n",
        "k2*n",
    ],
    "feynman_prescriptions": [1, 1],
    "cut_vector": [0, 0, 0, 0, 0, 0, 0],
    "amplitude_terms": [
        {"indices": [1, 1, 1, 0, 2, 0, 0], "coeff_wl": "4*mb^2*(d-2)/(d-1)"},
        {"indices": [1, 0, 1, 1, 0, 0, 0], "coeff_wl": "1"},
    ],
}


def test_subtropica_universal_sign_theorem() -> None:
    # Diagram N11 master M = I(1,0,1,1,0,0,0): sum = 3 -> -1
    assert subtropica_universal_sign([1, 0, 1, 1, 0, 0, 0]) == -1
    # 1-loop tadpole I(1): sum = 1 -> -1
    assert subtropica_universal_sign([1]) == -1
    # 1-loop bubble I(1, 1): sum = 2 -> +1
    assert subtropica_universal_sign([1, 1]) == 1
    # Numerator case nu = {2, -1, -1}: sum = 0 -> +1
    assert subtropica_universal_sign([2, -1, -1]) == 1
    # HQET linear family {1,1,1,1,1,1,-1,0,0}: sum = 5 -> -1
    assert subtropica_universal_sign([1, 1, 1, 1, 1, 1, -1, 0, 0]) == -1


def test_centerdot_translation() -> None:
    loops = ["k1", "k2"]
    ext = ["p", "n"]
    assert to_centerdot_expr("k1^2", loops, ext) == "CenterDot[k1, k1]"
    assert to_centerdot_expr("(k1 + k2)^2", loops, ext) == "CenterDot[k1 + k2, k1 + k2]"
    assert to_centerdot_expr("(k2 - p)^2 - mb^2", loops, ext) == "CenterDot[k2 - p, k2 - p] - mb^2"
    assert to_centerdot_expr("k1*n", loops, ext) == "CenterDot[k1, n]"
    assert to_centerdot_expr("v[1]*k[1] - 1", ["k[1]", "k[2]"], ["v[1]", "v[2]"]) == "CenterDot[v[1], k[1]] - 1"

    kin_cd = kinematics_to_centerdot(["p^2 -> mb^2", "n^2 -> 0", "p*n -> pn"], loops, ext)
    assert "CenterDot[p, p] -> mb^2" in kin_cd
    assert "CenterDot[n, n] -> 0" in kin_cd
    assert "CenterDot[p, n] -> pn" in kin_cd
    assert "CenterDot[n, p] -> pn" in kin_cd


def test_kira_yaml_preserves_centerdot_kinematics(tmp_path: Path) -> None:
    family = dict(N11_FAMILY, kinematics_wl=[
        "CenterDot[p,p] -> mb^2", "CenterDot[ n, n ] -> 0", "CenterDot[p, n] -> pn",
    ])
    spec = tmp_path / "family.json"
    spec.write_text(json.dumps(family))
    generate_stage_scripts(stage="ibp_kira", workspace_dir=tmp_path, spec_path=spec)
    path = tmp_path / "04_ibp/config/kinematics.yaml"
    rules = yaml.safe_load(path.read_text())["kinematics"]["scalarproduct_rules"]
    assert rules == [[["p", "p"], "mb^2"], [["n", "n"], 0], [["p", "n"], "pn"]]


@pytest.mark.parametrize("lhs", ["CenterDot[p]", "CenterDot[p, ]", "CenterDot[p, n, p]"])
def test_kira_rejects_incomplete_scalar_products(lhs: str) -> None:
    family = dict(N11_FAMILY, kinematics_wl=[f"{lhs} -> pn"])
    with pytest.raises(ValueError, match="two momenta"):
        convert_conventions(family, "feyncalc", "kira", [[1, 1, 1, 0, 2, 0, 0]])


def test_linear_propagator_and_amflow_guards() -> None:
    lin = detect_linear_propagators(N11_FAMILY["propagators_wl"], N11_FAMILY["loops"])
    assert lin == [6, 7]

    # On-shell p^2 = mb^2 or linear propagators MUST force physical -> AMF
    assert detect_kinematic_region(["p^2 -> mb^2"], has_linear=False) == "physical"
    assert choose_amflow_recursion_mode("physical", has_linear=False) == "AMF"
    assert choose_amflow_recursion_mode("euclidean", has_linear=True) == "AMF"
    # Strictly Euclidean quadratic allows FT
    assert detect_kinematic_region(["p1^2 -> -1", "p2^2 -> -2"], has_linear=False) == "euclidean"
    assert choose_amflow_recursion_mode("euclidean", has_linear=False) == "FT"

    # AMFlow epsorder = K + 2*L + headroom(2)
    assert compute_amflow_epsorder(target_max_eps_order=0, n_loops=2, headroom=2) == 6
    assert compute_amflow_epsorder(target_max_eps_order=2, n_loops=1, headroom=2) == 6
    assert compute_amflow_epsorder(target_max_eps_order=0, n_loops=3, headroom=2) == 8


def test_qft_to_msbar_phase_factors() -> None:
    assert qft_to_msbar_factor(1).startswith("I * Exp[-EulerGamma*eps]")
    assert qft_to_msbar_factor(2) == "(-1) * Exp[-2*EulerGamma*eps] / (4*Pi)^(4 - 2*eps)"
    assert qft_to_msbar_factor(3).startswith("(-I) * Exp[-3*EulerGamma*eps]")
    assert qft_to_msbar_factor(4).startswith("1 * Exp[-4*EulerGamma*eps]")


def test_convert_conventions_all_backends() -> None:
    st = convert_conventions(N11_FAMILY, "feyncalc", "subtropica", [[1, 0, 1, 1, 0, 0, 0]])
    assert st["sign_factor"] == -1
    assert "CenterDot[k1, n]" in st["target_expressions"]["prop_centerdot_wl"]

    amf = convert_conventions(
        N11_FAMILY,
        "feyncalc",
        "amflow",
        [[1, 0, 1, 1, 0, 0, 0]],
        target_max_eps_order=0,
        numeric_point={"mb": 1, "pn": 1},
    )
    assert amf["amflow_epsorder"] == 6
    assert amf["recursion_mode"] == "AMF"
    assert amf["prefactor_ratio_wl"] == "Exp[2*EulerGamma*eps]"

    kira = convert_conventions(N11_FAMILY, "feyncalc", "kira", [[1, 1, 1, 0, 2, 0, 0]])
    assert kira["target_expressions"]["scalarproduct_rules"][0] == ["p", "p", "mb^2"]
    assert any("general" in w.lower() or "linear" in w.lower() for w in kira["warnings"])

    bad_fam = dict(N11_FAMILY, feynman_prescriptions=[1, 1, 1])
    with pytest.raises(ValueError, match="Length\\[Loop\\]"):
        convert_conventions(bad_fam, "feyncalc", "amflow", [[1, 0, 1, 1, 0, 0, 0]])


def test_diagram_n11_30_digit_gamma_and_msbar_convolution(tmp_path: Path) -> None:
    """Verify exact closed-form Gamma formula for N11 master M=I(1,0,1,1,0,0,0) to 30+ digits."""
    # Exact bare AMFlow value (WITHOUT exp(2*gamma_E*eps)) from Gamma closed form:
    # M_bare = -Gamma(e)*Gamma(1-e)^2*Gamma(2e-1)*Gamma(3-4e)/(Gamma(2-2e)*Gamma(3-3e))
    # Expand via Cauchy contour integral / exact Taylor coefficients in mpmath
    with mpmath.workdps(60):
        # Compute Laurent coefficients of M_bare * eps^2 around eps=0 via mpmath.taylor
        def g(e: mpmath.mpf) -> mpmath.mpf:
            if e == 0:
                return mpmath.mpf("0.5")
            return -(e**2) * (
                mpmath.gamma(e)
                * mpmath.gamma(1 - e) ** 2
                * mpmath.gamma(2 * e - 1)
                * mpmath.gamma(3 - 4 * e)
                / (mpmath.gamma(2 - 2 * e) * mpmath.gamma(3 - 3 * e))
            )

        # Complex step / small-radius Cauchy integral for exact derivatives to 45+ digits
        r = mpmath.mpf("1e-3")
        n_pts = 64
        bare_coeffs: dict[int, mpmath.mpc] = {}
        for k_shift in range(0, 4):  # eps^-2, eps^-1, eps^0, eps^1
            acc = mpmath.mpc(0)
            for j in range(n_pts):
                theta = 2 * mpmath.pi * j / n_pts
                z = r * mpmath.exp(1j * theta)
                acc += g(z) / (z**k_shift)
            bare_coeffs[k_shift - 2] = acc / n_pts

        # Multiply bare AMFlow series by exp(2 * euler * eps) -> MSbar convention
        msbar_from_bare = apply_exp_euler_series_factor(bare_coeffs, n_loops=2, max_order=0, dps=60)

        analytic_json = tmp_path / "analytic.json"
        numeric_json = tmp_path / "numeric.json"
        analytic_json.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "tool": "SubTropica",
                    "integrals": [
                        {
                            "id": "M1",
                            "indices": [1, 0, 1, 1, 0, 0, 0],
                            "eps_coefficients_mpmath_expr": {
                                "-2": "1/2",
                                "-1": "5/4",
                                "0": "11/8 + 5*pi**2/12",
                            },
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        numeric_json.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "tool": "AMFlow",
                    "integrals": [
                        {
                            "id": "M1",
                            "indices": [1, 0, 1, 1, 0, 0, 0],
                            "kin_point": {"mb": 1},
                            "precision_digits": 35,
                            "eps_coefficients": {
                                str(k): {
                                    "re": mpmath.nstr(bare_coeffs[k].real, 40),
                                    "im": mpmath.nstr(bare_coeffs[k].imag, 40),
                                }
                                for k in (-2, -1, 0)
                            },
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        # Verify compare_numeric_files with measure_ratio="Exp[2*EulerGamma*eps]" achieves >30 digits!
        rep = compare_numeric_files(
            analytic_json,
            numeric_json,
            kin_point={"mb": 1},
            target_digits=30,
            measure_ratio="Exp[2*EulerGamma*eps]",
            workspace_dir=tmp_path,
        )
        assert rep["passed"] is True
        assert rep["integrals"][0]["min_matching_digits"] >= 30.0
        # Also verify direct MS-bar values
        assert abs(msbar_from_bare[0].real - eval_mpmath_expr("11/8 + 5*pi**2/12", dps=60).real) < mpmath.mpf("1e-35")


def test_render_all_real_stage_templates_with_chinese_path(tmp_path: Path) -> None:
    """Render every stage template from plugins/feynall/templates/ with a CJK workspace path."""
    ws = tmp_path / "程序" / "N11_repro"
    ws.mkdir(parents=True)
    spec_path = ws / "amplitude_family.json"
    spec_path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "diagram_label": "T6 C2 N11",
                "model_name": "ShapeQCDLocal",
                "source_fr": "E:/SFQCDtoHQET/程序/ShapeQCDLocal/ShapeQCDLocal.fr",
                "feynarts_model_prefix": "E:/SFQCDtoHQET/程序/ShapeQCDLocal/ShapeQCDLocal",
                "families": [N11_FAMILY],
            }
        ),
        encoding="utf-8",
    )

    for stage in ("feynrules", "feynarts", "feyncalc", "ibp_kira", "ibp_fire", "ibp_blade", "subtropica", "amflow", "assemble"):
        res = generate_stage_scripts(stage=stage, workspace_dir=ws, spec_path=spec_path)
        entry = Path(res["entry_script_path"])
        assert entry.exists(), f"Missing generated entry for {stage}"
        content = entry.read_text(encoding="utf-8")
        if entry.suffix == ".wl":
            assert '$CharacterEncoding = "UTF-8";' in content
            assert "\\:7a0b\\:5e8f" in content  # 7-bit ASCII escape for 程序
            # Ensure no raw non-ASCII bytes leak into generated .wl files
            content.encode("ascii")
        if stage == "subtropica":
            assert "eps = SubTropica`eps;" in content
            assert "(-1)^Total[a]" in content
        if stage == "amflow":
            assert '"RecursionMode" -> "AMF"' in content
            assert "Max[6," in content
        if stage == "ibp_kira":
            # Verify generated YAML files parse cleanly with PyYAML
            for yname in ("jobs.yaml", "config/integralfamilies.yaml", "config/kinematics.yaml"):
                ypath = ws / "04_ibp" / yname
                assert ypath.exists()
                parsed = yaml.safe_load(ypath.read_text(encoding="utf-8"))
                assert isinstance(parsed, dict)
