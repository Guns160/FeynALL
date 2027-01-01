"""Positive and negative control suite proving every verification gate fails loudly on corrupted inputs."""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import mpmath
import pytest

from feynall_mcp.pysecdec_aux import compare_amflow_pysecdec, compare_pysecdec_aux_files
from feynall_mcp.verifier import (
    ExpressionSecurityError,
    check_candidate_precision_deepening,
    check_precision_deepening,
    compare_numeric_files,
    compare_series_order_by_order,
    export_calculation_report,
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_dual_workspace(
    ws: Path,
    *,
    analytic_coeffs: dict[str, str] | None = None,
    numeric_coeffs: dict[str, dict[str, str]] | None = None,
    run_compare: bool = True,
    target_digits: int = 20,
) -> tuple[Path, Path, Path]:
    """Create a minimal workspace with analytic + numeric JSON files and optional verification report."""
    with mpmath.workdps(50):
        pi2_over_6 = mpmath.nstr(mpmath.pi**2 / 6, 40)
    a_coeffs = analytic_coeffs or {"-1": "1", "0": "Pi^2/6"}
    n_coeffs = numeric_coeffs or {
        "-1": {"re": "1", "im": "0"},
        "0": {"re": pi2_over_6, "im": "0"},
    }
    a_path = ws / "05_analytic" / "master_integrals_analytic.json"
    n_path = ws / "05_numeric" / "master_integrals_numeric.json"
    a_path.parent.mkdir(parents=True, exist_ok=True)
    n_path.parent.mkdir(parents=True, exist_ok=True)
    a_path.write_text(
        json.dumps(
            {
                "family_id": "fam1",
                "integrals": [{"id": "M1", "indices": [1, 1], "eps_coefficients_symbolic": a_coeffs}],
            }
        ),
        encoding="utf-8",
    )
    n_path.write_text(
        json.dumps(
            {
                "family_id": "fam1",
                "kin_point": {"s": -1},
                "integrals": [{"id": "M1", "indices": [1, 1], "eps_coefficients": n_coeffs}],
            }
        ),
        encoding="utf-8",
    )
    (ws / "project.json").write_text(
        json.dumps({"project_name": "honesty_demo", "kin_point": {"s": -1}, "target_max_eps_order": 0}),
        encoding="utf-8",
    )
    verif_path = ws / "06_report" / "verification_report.json"
    if run_compare:
        compare_numeric_files(a_path, n_path, target_digits=target_digits, workspace_dir=ws, output_report_path=verif_path)
    return a_path, n_path, verif_path


def _write_psd_file(
    ws: Path,
    numeric_path: Path,
    coeffs: dict[str, dict[str, str]],
    *,
    sha: str | None = "auto",
) -> Path:
    psd_path = ws / "05_numeric" / "pysecdec_aux" / "master_integrals_pysecdec.json"
    psd_path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "stage": "pysecdec_aux",
        "integrals": [
            {
                "id": "M1",
                "indices": [1, 1],
                "reason": "nolr",
                "status": "ok",
                "eps_coefficients": coeffs,
            }
        ],
    }
    if sha == "auto":
        payload["amflow_numeric_sha256"] = _sha256(numeric_path)
    elif sha is not None:
        payload["amflow_numeric_sha256"] = sha
    psd_path.write_text(json.dumps(payload), encoding="utf-8")
    return psd_path


def _write_invariants_report(
    ws: Path,
    *,
    verdict: str,
    input_file: Path,
    checks: dict[str, Any] | None = None,
    gamma5_count: int = 0,
    recorded_sha: str | None = None,
) -> Path:
    rel = input_file.resolve().relative_to(ws.resolve()).as_posix()
    report_path = ws / "06_report" / "physics_invariants.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "1.0",
        "stage": "physics_invariants",
        "verdict": verdict,
        "blocks_pass": verdict == "failed",
        "gamma5_4d_trace_count": gamma5_count,
        "checks": checks
        or {
            "ward": {
                "status": verdict,
                "reason": "Transverse contraction residual vanished" if verdict == "ok" else "Non-zero longitudinal residual",
            }
        },
        "provenance": {
            "input_sha256": {
                rel: recorded_sha or _sha256(input_file),
            }
        },
    }
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return report_path


# ---------------------------------------------------------------------------
# 1. compare_series_order_by_order & compare_numeric_files controls
# ---------------------------------------------------------------------------


def test_compare_series_positive_and_negative_controls(tmp_path: Path) -> None:
    """Exact match passes; single-term sign flip and 10^(-target_digits) perturbation MUST fail."""
    target_digits = 20
    dps = 50
    with mpmath.workdps(dps):
        exact_a = {
            -1: mpmath.mpc(1, 0),
            0: mpmath.mpc(mpmath.pi**2 / 6, 0),
            1: mpmath.mpc(-mpmath.zeta(3), mpmath.pi / 4),
        }
        exact_n = {k: mpmath.mpc(v) for k, v in exact_a.items()}

        # Positive control: exact match passes cleanly.
        ok = compare_series_order_by_order(exact_a, exact_n, target_digits=target_digits, dps=dps)
        assert ok["passed"] is True
        assert ok["min_matching_digits"] >= 45.0
        assert all(o["passed"] for o in ok["orders"])

        # Negative control 1: sign flip on a single term (eps^0) must fail loudly.
        sign_flipped = {**exact_n, 0: -exact_n[0]}
        bad_sign = compare_series_order_by_order(exact_a, sign_flipped, target_digits=target_digits, dps=dps)
        assert bad_sign["passed"] is False
        by_order = {o["eps_power"]: o for o in bad_sign["orders"]}
        assert by_order[-1]["passed"] is True
        assert by_order[0]["passed"] is False
        assert by_order[0]["matching_digits"] < 1.0
        assert by_order[1]["passed"] is True

        # Negative control 2: last-digit perturbation exceeding 10^(-target_digits) relative tolerance must fail.
        delta = mpmath.mpf(10) ** (-target_digits)
        perturbed = {**exact_n, 0: exact_n[0] * (1 + mpmath.mpf("2") * delta)}
        bad_last_digit = compare_series_order_by_order(exact_a, perturbed, target_digits=target_digits, dps=dps)
        assert bad_last_digit["passed"] is False
        bad_by_order = {o["eps_power"]: o for o in bad_last_digit["orders"]}
        assert bad_by_order[0]["passed"] is False
        assert bad_by_order[0]["matching_digits"] < target_digits

        # Negative control 3: perturbation on imaginary part at > 10^(-target_digits) must also fail.
        perturbed_im = {**exact_n, 1: exact_n[1] + mpmath.mpc(0, abs(exact_n[1]) * mpmath.mpf("3") * delta)}
        bad_im = compare_series_order_by_order(exact_a, perturbed_im, target_digits=target_digits, dps=dps)
        assert bad_im["passed"] is False

        # End-to-end file comparison: sign flip and last-digit corruption fail compare_numeric_files.
        a_path, n_path, verif_path = _write_dual_workspace(tmp_path, target_digits=target_digits)
        assert json.loads(verif_path.read_text(encoding="utf-8"))["passed"] is True

        n_corrupt = json.loads(n_path.read_text(encoding="utf-8"))
        val = mpmath.pi**2 / 6
        n_corrupt["integrals"][0]["eps_coefficients"]["0"]["re"] = mpmath.nstr(val * (1 + mpmath.mpf("2") * delta), 40)
        n_path.write_text(json.dumps(n_corrupt), encoding="utf-8")
        rep_pert = compare_numeric_files(a_path, n_path, target_digits=target_digits, workspace_dir=tmp_path)
        assert rep_pert["passed"] is False

        n_corrupt["integrals"][0]["eps_coefficients"]["0"]["re"] = mpmath.nstr(-val, 40)
        n_path.write_text(json.dumps(n_corrupt), encoding="utf-8")
        rep_sign = compare_numeric_files(a_path, n_path, target_digits=target_digits, workspace_dir=tmp_path)
        assert rep_sign["passed"] is False


# ---------------------------------------------------------------------------
# 2. compare_pysecdec_aux positive + negative controls
# ---------------------------------------------------------------------------


def test_pysecdec_aux_negative_controls_block_pass(tmp_path: Path) -> None:
    """6-sigma shift, spurious Euclidean imaginary part, and stale hash must fail/block PASS."""
    amflow_base = {
        "integrals": [
            {
                "id": "M1",
                "indices": [1, 1],
                "eps_coefficients": {
                    "-1": {"re": "1.0", "im": "0.0"},
                    "0": {"re": "2.0", "im": "0.0"},
                },
            }
        ]
    }
    psd_ok = {
        "stage": "pysecdec_aux",
        "integrals": [
            {
                "id": "M1",
                "indices": [1, 1],
                "reason": "nolr",
                "status": "ok",
                "eps_coefficients": {
                    "-1": {"re": "1.0", "im": "0.0", "re_err": "1e-6", "im_err": "0.0"},
                    "0": {"re": "2.000001", "im": "0.0", "re_err": "1e-6", "im_err": "0.0"},
                },
            }
        ],
    }
    assert compare_amflow_pysecdec(amflow_base, psd_ok, sigma_tolerance=5.0)["verdict"] == "consistent"

    # Negative control 1: 6-sigma shift must be inconsistent.
    psd_6sigma = json.loads(json.dumps(psd_ok))
    psd_6sigma["integrals"][0]["eps_coefficients"]["0"]["re"] = "2.000006"
    rep_6sigma = compare_amflow_pysecdec(amflow_base, psd_6sigma, sigma_tolerance=5.0)
    assert rep_6sigma["verdict"] == "inconsistent"

    # Negative control 2: spurious Euclidean imaginary part must be inconsistent even when re_err is larger.
    amflow_im = json.loads(json.dumps(amflow_base))
    amflow_im["integrals"][0]["eps_coefficients"]["0"]["im"] = "0.002"
    psd_eucl = json.loads(json.dumps(psd_ok))
    psd_eucl["integrals"][0]["eps_coefficients"]["0"]["re_err"] = "0.01"
    psd_eucl["integrals"][0]["eps_coefficients"]["0"]["im_err"] = "0.0"
    rep_im = compare_amflow_pysecdec(amflow_im, psd_eucl, sigma_tolerance=5.0)
    assert rep_im["verdict"] == "inconsistent"

    # Negative control 3: file-level 6-sigma shift and stale hash both block PASS in export_calculation_report.
    _, n_path, _ = _write_dual_workspace(
        tmp_path,
        analytic_coeffs={"-1": "1", "0": "2"},
        numeric_coeffs={"-1": {"re": "1.0", "im": "0.0"}, "0": {"re": "2.0", "im": "0.0"}},
    )
    _write_psd_file(
        tmp_path,
        n_path,
        {
            "-1": {"re": "1.0", "im": "0.0", "re_err": "1e-6", "im_err": "0.0"},
            "0": {"re": "2.000006", "im": "0.0", "re_err": "1e-6", "im_err": "0.0"},
        },
    )
    aux_rep = compare_pysecdec_aux_files(workspace_dir=tmp_path, sigma_tolerance=5.0)
    assert aux_rep["verdict"] == "inconsistent" and aux_rep["blocks_pass"] is True
    exported = export_calculation_report(tmp_path, formats=["markdown"])
    assert exported["verification_status"] == "PENDING/CHECK"
    assert exported["verification_tier"] == "BLOCKED_DISAGREEMENT"

    # Stale AMFlow hash inside pySecDec JSON -> verdict == "stale", blocks PASS.
    _write_psd_file(
        tmp_path,
        n_path,
        {
            "-1": {"re": "1.0", "im": "0.0", "re_err": "1e-6", "im_err": "0.0"},
            "0": {"re": "2.0", "im": "0.0", "re_err": "1e-6", "im_err": "0.0"},
        },
        sha="0" * 64,
    )
    stale_rep = compare_pysecdec_aux_files(workspace_dir=tmp_path, sigma_tolerance=5.0)
    assert stale_rep["verdict"] == "stale" and stale_rep["blocks_pass"] is True
    exported_stale = export_calculation_report(tmp_path, formats=["markdown"])
    assert exported_stale["verification_status"] == "PENDING/CHECK"
    assert exported_stale["auxiliary_status"] == "stale"
    assert exported_stale["verification_tier"] == "STALE_OR_INCOMPLETE"


# ---------------------------------------------------------------------------
# 3. check_precision_deepening & check_candidate_precision_deepening
# ---------------------------------------------------------------------------


def test_candidate_precision_deepening_true_vs_spurious() -> None:
    """True pi^2/6 deepens by >=15 digits at 20 vs 40 dps; 16-digit truncated fit stalls and fails."""
    with mpmath.workdps(20):
        low_num = {0: mpmath.pi**2 / 6}
    with mpmath.workdps(40):
        high_num = {0: mpmath.pi**2 / 6}

    # Positive control: true symbolic identity deepens across 20 -> 40 digits.
    ok = check_candidate_precision_deepening(
        {"0": "Pi^2/6"},
        low_num,
        high_num,
        low_dps=20,
        high_dps=40,
        min_gain_digits=5.0,
    )
    assert ok["passed"] is True
    assert ok["stalled"] is False
    assert ok["min_digit_gain"] >= 15.0
    assert ok["orders"][0]["digit_gain"] >= 15.0
    assert ok["orders"][0]["high_digits"] >= 39.0
    assert ok["orders"][0]["stalled"] is False
    assert ok["orders"][0]["passed"] is True

    # Negative control 1: spurious approximation truncated at 16 digits stalls and MUST FAIL.
    spurious = check_candidate_precision_deepening(
        {"0": "1.6449340668482264"},
        low_num,
        high_num,
        low_dps=20,
        high_dps=40,
        min_gain_digits=5.0,
    )
    assert spurious["passed"] is False
    assert spurious["stalled"] is True
    assert spurious["orders"][0]["stalled"] is True
    assert spurious["orders"][0]["passed"] is False
    assert spurious["orders"][0]["low_digits"] < 18.0
    assert spurious["orders"][0]["high_digits"] < 18.0
    assert abs(spurious["orders"][0]["digit_gain"]) < 1.0

    # Negative control 2: overfitted 20-digit PSLQ candidate matching low_num exactly fails at 40 digits.
    with mpmath.workdps(25):
        fit_20 = mpmath.nstr(mpmath.pi**2 / 6, 20)
    overfit = check_candidate_precision_deepening(
        {"0": fit_20},
        {"0": {"re": fit_20, "im": "0"}},
        high_num,
        low_dps=20,
        high_dps=40,
        min_gain_digits=5.0,
    )
    assert overfit["passed"] is False
    assert overfit["stalled"] is True
    assert overfit["orders"][0]["stalled"] is True


def test_precision_deepening_modes_zeros_and_validation() -> None:
    """Test all check_precision_deepening input shapes, zero handling, kin_point, and parameter guards."""
    with mpmath.workdps(60):
        exact_pi2 = mpmath.pi**2 / 6
        spurious_val = mpmath.mpf("1.6449340668482264")
    with mpmath.workdps(20):
        low_pi2 = mpmath.pi**2 / 6
    with mpmath.workdps(40):
        high_pi2 = mpmath.pi**2 / 6

    # (a) 2-tuple paired series form.
    res_tuple_ok = check_precision_deepening(
        ({0: exact_pi2}, {0: low_pi2}),
        ({0: exact_pi2}, {0: high_pi2}),
        low_dps=20,
        high_dps=40,
    )
    assert res_tuple_ok["passed"] is True and res_tuple_ok["stalled"] is False
    assert res_tuple_ok["orders"][0]["digit_gain"] >= 15.0

    res_tuple_bad = check_precision_deepening(
        ({0: spurious_val}, {0: low_pi2}),
        ({0: spurious_val}, {0: high_pi2}),
        low_dps=20,
        high_dps=40,
    )
    assert res_tuple_bad["passed"] is False and res_tuple_bad["stalled"] is True

    # (b) Per-order pair dict form.
    res_pair_ok = check_precision_deepening(
        {0: (exact_pi2, low_pi2)},
        {0: (exact_pi2, high_pi2)},
        low_dps=20,
        high_dps=40,
    )
    assert res_pair_ok["passed"] is True and res_pair_ok["orders"][0]["digit_gain"] >= 15.0

    # (c) compare_series_order_by_order comparison report dict form.
    low_cmp = compare_series_order_by_order({0: exact_pi2}, {0: low_pi2}, target_digits=15, dps=20)
    high_cmp = compare_series_order_by_order({0: exact_pi2}, {0: high_pi2}, target_digits=30, dps=40)
    res_cmp_ok = check_precision_deepening(low_cmp, high_cmp, low_dps=20, high_dps=40)
    assert res_cmp_ok["passed"] is True and res_cmp_ok["orders"][0]["digit_gain"] >= 15.0

    low_cmp_bad = compare_series_order_by_order({0: spurious_val}, {0: low_pi2}, target_digits=15, dps=20)
    high_cmp_bad = compare_series_order_by_order({0: spurious_val}, {0: high_pi2}, target_digits=30, dps=40)
    res_cmp_bad = check_precision_deepening(low_cmp_bad, high_cmp_bad, low_dps=20, high_dps=40)
    assert res_cmp_bad["passed"] is False and res_cmp_bad["stalled"] is True

    # (d) Plain two-run AMFlow self-consistency mode (honest: does not fabricate high_digits/digit_gain).
    res_plain_ok = check_precision_deepening({0: low_pi2}, {0: high_pi2}, low_dps=20, high_dps=40)
    assert res_plain_ok["mode"] == "two_run_consistency"
    assert res_plain_ok["passed"] is True and res_plain_ok["stalled"] is False
    assert res_plain_ok["min_high_digits"] is None and res_plain_ok["min_digit_gain"] is None

    res_plain_bad = check_precision_deepening({0: spurious_val}, {0: high_pi2}, low_dps=20, high_dps=40)
    assert res_plain_bad["passed"] is False and res_plain_bad["stalled"] is True

    # (e) Zero coefficients: exact zeros and decaying zero noise pass; stalled non-zero floor fails.
    with mpmath.workdps(20):
        low_log2 = mpmath.log(2)
    with mpmath.workdps(40):
        high_log2 = mpmath.log(2)

    mixed_ok = check_candidate_precision_deepening(
        {"-2": "0", "-1": "1", "0": "Log[x]"},
        {"-2": "1e-22", "-1": "1", "0": low_log2},
        {"-2": "1e-42", "-1": "1", "0": high_log2},
        kin_point={"x": "2"},
        low_dps=20,
        high_dps=40,
    )
    assert mixed_ok["passed"] is True and mixed_ok["stalled"] is False
    assert mixed_ok["min_digit_gain"] >= 15.0

    stalled_zero = check_candidate_precision_deepening(
        {"0": "0"},
        {"0": "1e-16"},
        {"0": "1e-16"},
        low_dps=20,
        high_dps=40,
    )
    assert stalled_zero["passed"] is False and stalled_zero["stalled"] is True

    # (f) Parameter validation & security sandbox.
    for kwargs in (
        {"low_dps": 0, "high_dps": 40},
        {"low_dps": -5, "high_dps": 40},
        {"low_dps": 20, "high_dps": 20},
        {"low_dps": 30, "high_dps": 20},
        {"low_dps": True, "high_dps": 40},
        {"low_dps": 20, "high_dps": 40, "min_gain_digits": 0},
        {"low_dps": 20, "high_dps": 40, "min_gain_digits": -1.0},
        {"low_dps": 20, "high_dps": 40, "min_gain_digits": math.nan},
        {"low_dps": 20, "high_dps": 40, "min_gain_digits": math.inf},
    ):
        with pytest.raises(ValueError):
            check_precision_deepening({0: low_pi2}, {0: high_pi2}, **kwargs)

    with pytest.raises(ExpressionSecurityError):
        check_candidate_precision_deepening({"0": "__import__('os').system('id')"}, {0: low_pi2}, {0: high_pi2})


# ---------------------------------------------------------------------------
# 4. export_calculation_report: complete 5-tier verification_tier matrix
# ---------------------------------------------------------------------------


def test_verification_tier_dual_backend_verified_and_invariants_table(tmp_path: Path) -> None:
    """Tier 1: DUAL_BACKEND_VERIFIED with passing verification_report + passing physics_invariants."""
    a_path, _, _ = _write_dual_workspace(tmp_path)
    _write_invariants_report(
        tmp_path,
        verdict="ok",
        input_file=a_path,
        checks={
            "gauge_xi": {"status": "not_applicable", "reason": "Fixed Feynman gauge (GaugeXi absent)"},
            "ward": {"status": "ok", "reason": "Longitudinal contraction vanished at all orders"},
        },
        gamma5_count=0,
    )
    out = export_calculation_report(tmp_path, formats=["latex", "markdown"])
    assert out["verification_status"] == "PASS"
    assert out["verification_tier"] == "DUAL_BACKEND_VERIFIED"
    assert out["invariants_status"] == "ok"
    assert out["invalidation_reasons"] == []
    assert "% Verification tier: DUAL_BACKEND_VERIFIED" in out["latex_snippet"]

    md_text = Path([f for f in out["output_files"] if f.endswith(".md")][0]).read_text(encoding="utf-8")
    assert "- **Verification Tier**: `DUAL_BACKEND_VERIFIED`" in md_text
    assert "## Physical Invariant Checks" in md_text
    assert "`ward`" in md_text and "`gauge_xi`" in md_text


def test_verification_tier_amflow_aux_consistent_never_upgrades_to_pass(tmp_path: Path) -> None:
    """Tier 2: AMFLOW_AUX_CONSISTENT must keep verification_status == 'PENDING/CHECK' (never PASS)."""
    n_path = tmp_path / "05_numeric" / "master_integrals_numeric.json"
    n_path.parent.mkdir(parents=True)
    n_path.write_text(
        json.dumps(
            {
                "family_id": "fam1",
                "kin_point": {"s": -1},
                "integrals": [
                    {
                        "id": "M1",
                        "indices": [1, 1],
                        "eps_coefficients": {"-1": {"re": "1.0", "im": "0.0"}, "0": {"re": "2.0", "im": "0.0"}},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "project.json").write_text(json.dumps({"project_name": "amflow_only"}), encoding="utf-8")
    _write_psd_file(
        tmp_path,
        n_path,
        {
            "-1": {"re": "1.0", "im": "0.0", "re_err": "1e-6", "im_err": "0.0"},
            "0": {"re": "2.0", "im": "0.0", "re_err": "1e-6", "im_err": "0.0"},
        },
    )
    aux_rep = compare_pysecdec_aux_files(workspace_dir=tmp_path)
    assert aux_rep["verdict"] == "consistent"

    out = export_calculation_report(tmp_path, formats=["latex", "markdown"])
    assert out["auxiliary_status"] == "consistent"
    assert out["verification_tier"] == "AMFLOW_AUX_CONSISTENT"
    assert out["verification_status"] == "PENDING/CHECK"
    assert out["verification_status"] != "PASS"
    assert "% Verification tier: AMFLOW_AUX_CONSISTENT" in out["latex_snippet"]

    md_text = Path([f for f in out["output_files"] if f.endswith(".md")][0]).read_text(encoding="utf-8")
    assert "- **Verification Tier**: `AMFLOW_AUX_CONSISTENT`" in md_text
    assert "`PASS`" not in md_text


def test_verification_tier_blocked_disagreement_all_three_triggers(tmp_path: Path) -> None:
    """Tier 3: BLOCKED_DISAGREEMENT triggers on failed numeric, failed physics_invariants, or inconsistent pySecDec."""
    # (3a) Failed analytic vs numeric comparison (fresh provenance).
    ws_num = tmp_path / "failed_numeric"
    _write_dual_workspace(
        ws_num,
        analytic_coeffs={"0": "1"},
        numeric_coeffs={"0": {"re": "2.0", "im": "0.0"}},
    )
    out_num = export_calculation_report(ws_num, formats=["latex", "markdown"])
    assert out_num["verification_status"] == "PENDING/CHECK"
    assert out_num["verification_tier"] == "BLOCKED_DISAGREEMENT"
    assert "% Verification tier: BLOCKED_DISAGREEMENT" in out_num["latex_snippet"]

    # (3b) Passing analytic vs numeric, but failed physics_invariants.json blocks PASS.
    ws_inv = tmp_path / "failed_invariants"
    a_inv, _, _ = _write_dual_workspace(ws_inv)
    _write_invariants_report(ws_inv, verdict="failed", input_file=a_inv)
    out_inv = export_calculation_report(ws_inv, formats=["latex", "markdown"])
    assert out_inv["verification_status"] == "PENDING/CHECK"
    assert out_inv["invariants_status"] == "failed"
    assert out_inv["verification_tier"] == "BLOCKED_DISAGREEMENT"
    assert out_inv["invalidation_reasons"]
    md_inv = Path([f for f in out_inv["output_files"] if f.endswith(".md")][0]).read_text(encoding="utf-8")
    assert "- **Verification Tier**: `BLOCKED_DISAGREEMENT`" in md_inv
    assert "## Physical Invariant Checks" in md_inv

    # (3c) Passing analytic vs numeric, but pySecDec auxiliary check is inconsistent.
    ws_psd = tmp_path / "inconsistent_psd"
    _, n_psd, _ = _write_dual_workspace(
        ws_psd,
        analytic_coeffs={"0": "2"},
        numeric_coeffs={"0": {"re": "2.0", "im": "0.0"}},
    )
    _write_psd_file(ws_psd, n_psd, {"0": {"re": "5.0", "im": "0.0", "re_err": "1e-5", "im_err": "0.0"}})
    assert compare_pysecdec_aux_files(workspace_dir=ws_psd)["verdict"] == "inconsistent"
    out_psd = export_calculation_report(ws_psd, formats=["markdown"])
    assert out_psd["verification_status"] == "PENDING/CHECK"
    assert out_psd["auxiliary_status"] == "inconsistent"
    assert out_psd["verification_tier"] == "BLOCKED_DISAGREEMENT"


def test_verification_tier_stale_or_incomplete(tmp_path: Path) -> None:
    """Tier 4: STALE_OR_INCOMPLETE on stale input hashes, stale physics_invariants, or incomplete assembly."""
    # (4a) Modified numeric input invalidates verification_report.json.
    ws_hash = tmp_path / "stale_hash"
    _, n_hash, _ = _write_dual_workspace(ws_hash)
    n_hash.write_text(n_hash.read_text(encoding="utf-8") + " ", encoding="utf-8")
    out_hash = export_calculation_report(ws_hash, formats=["markdown"])
    assert out_hash["verification_status"] == "PENDING/CHECK"
    assert out_hash["verification_tier"] == "STALE_OR_INCOMPLETE"
    assert out_hash["invalidation_reasons"]

    # (4b) Stale physics_invariants.json (input modified after invariants ran) blocks PASS as STALE_OR_INCOMPLETE.
    ws_inv = tmp_path / "stale_inv"
    a_inv, _, _ = _write_dual_workspace(ws_inv)
    extra_expr = ws_inv / "04_ibp" / "amplitude.m"
    extra_expr.parent.mkdir(parents=True, exist_ok=True)
    extra_expr.write_text("1 + GaugeXi - GaugeXi", encoding="utf-8")
    _write_invariants_report(ws_inv, verdict="ok", input_file=extra_expr)
    # Tamper with the expression file referenced by physics_invariants.json.
    extra_expr.write_text("1 + GaugeXi", encoding="utf-8")
    out_inv = export_calculation_report(ws_inv, formats=["markdown"])
    assert out_inv["verification_status"] == "PENDING/CHECK"
    assert out_inv["invariants_status"] == "stale"
    assert out_inv["verification_tier"] == "STALE_OR_INCOMPLETE"
    assert any("stale" in r.lower() or "mismatch" in r.lower() for r in out_inv["invalidation_reasons"])

    # (4c) Incomplete assembled_summary.json invalidates PASS as STALE_OR_INCOMPLETE.
    ws_asm = tmp_path / "incomplete_asm"
    _write_dual_workspace(ws_asm)
    (ws_asm / "06_report" / "assembled_summary.json").write_text(json.dumps({"input_sha256": {}}), encoding="utf-8")
    out_asm = export_calculation_report(ws_asm, formats=["markdown"])
    assert out_asm["verification_status"] == "PENDING/CHECK"
    assert out_asm["verification_tier"] == "STALE_OR_INCOMPLETE"


def test_verification_tier_single_backend_unverified_and_import_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tier 5: SINGLE_BACKEND_UNVERIFIED when uncompared, and graceful fallback if physics_checks is absent."""
    # (5a) Analytic-only workspace.
    ws_a = tmp_path / "analytic_only"
    (ws_a / "05_analytic").mkdir(parents=True)
    (ws_a / "05_analytic" / "master_integrals_analytic.json").write_text(
        json.dumps({"integrals": [{"id": "M1", "indices": [1], "eps_coefficients_symbolic": {"0": "1"}}]}),
        encoding="utf-8",
    )
    out_a = export_calculation_report(ws_a, formats=["latex", "markdown"])
    assert out_a["verification_status"] == "PENDING/CHECK"
    assert out_a["verification_tier"] == "SINGLE_BACKEND_UNVERIFIED"
    assert "% Verification tier: SINGLE_BACKEND_UNVERIFIED" in out_a["latex_snippet"]

    # (5b) Numeric-only workspace without pySecDec.
    ws_n = tmp_path / "numeric_only"
    (ws_n / "05_numeric").mkdir(parents=True)
    (ws_n / "05_numeric" / "master_integrals_numeric.json").write_text(
        json.dumps({"integrals": [{"id": "M1", "indices": [1], "eps_coefficients": {"0": {"re": "1"}}}]}),
        encoding="utf-8",
    )
    out_n = export_calculation_report(ws_n, formats=["markdown"])
    assert out_n["verification_status"] == "PENDING/CHECK"
    assert out_n["verification_tier"] == "SINGLE_BACKEND_UNVERIFIED"

    # (5c) Both files exist, not yet compared.
    ws_uncompared = tmp_path / "uncompared"
    _write_dual_workspace(ws_uncompared, run_compare=False)
    out_u = export_calculation_report(ws_uncompared, formats=["markdown"])
    assert out_u["verification_status"] == "PENDING/CHECK"
    assert out_u["verification_tier"] == "SINGLE_BACKEND_UNVERIFIED"

    # (5d) Graceful ImportError fallback when physics_checks module is unavailable.
    ws_pass = tmp_path / "fallback_pass"
    _write_dual_workspace(ws_pass)
    monkeypatch.setitem(sys.modules, "feynall_mcp.physics_checks", None)
    out_fb = export_calculation_report(ws_pass, formats=["markdown"])
    assert out_fb["verification_status"] == "PASS"
    assert out_fb["verification_tier"] == "DUAL_BACKEND_VERIFIED"
    assert out_fb["invariants_status"] == "not_run"


@pytest.mark.parametrize("edit", ["summary", "checks", "invalid", "wrong_type", "order"])
def test_report_invalidates_modified_decisions(tmp_path: Path, edit: str) -> None:
    _write_dual_workspace(tmp_path)
    path = tmp_path / "06_report/verification_report.json"
    data = json.loads(path.read_text())
    if edit == "summary":
        data["passed"] = False
    elif edit == "checks":
        data["integrals"][0]["passed"] = False
    elif edit == "wrong_type":
        data["passed"] = "false"
    elif edit == "order":
        data["integrals"][0]["orders"][0]["passed"] = False
    path.write_text("{" if edit == "invalid" else json.dumps(data))
    result = export_calculation_report(tmp_path, formats=["markdown"])
    assert result["verification_status"] != "PASS"
    assert result["verification_tier"] == "STALE_OR_INCOMPLETE"


def test_invariant_report_cannot_claim_pass_over_failed_checks(tmp_path: Path, monkeypatch) -> None:
    a_path, _, _ = _write_dual_workspace(tmp_path)
    path = _write_invariants_report(tmp_path, verdict="ok", input_file=a_path,
                                    checks={"ward": {"status": "failed"}})
    assert export_calculation_report(tmp_path, formats=["markdown"])["invariants_status"] == "stale"
    doc = json.loads(path.read_text())
    doc["checks"]["ward"] = {"status": "ok", "orders": [{"vanishes": False}]}
    path.write_text(json.dumps(doc))
    assert export_calculation_report(tmp_path, formats=["markdown"])["verification_tier"] == "STALE_OR_INCOMPLETE"
    monkeypatch.setitem(sys.modules, "feynall_mcp.physics_checks", None)
    assert export_calculation_report(tmp_path, formats=["markdown"])["verification_status"] != "PASS"


def test_invalid_precision_targets_and_fractional_orders_never_pass(tmp_path: Path) -> None:
    a, n, _ = _write_dual_workspace(tmp_path)
    for target in (True, 0, -1, 1.5):
        with pytest.raises(ValueError):
            compare_numeric_files(a, n, target_digits=target)
    with pytest.raises(ValueError, match="epsilon order"):
        check_precision_deepening({0.5: 1}, {0: 1}, low_dps=15, high_dps=30)
    with pytest.raises(ValueError, match="real component"):
        check_precision_deepening({0: {"im": "0"}}, {0: 0}, low_dps=15, high_dps=30)
    for key in (True, 0.5):
        assert not compare_series_order_by_order({key: 1}, {key: 1})["passed"]
    assert not compare_series_order_by_order({0: mpmath.inf}, {0: mpmath.inf})["passed"]


@pytest.mark.parametrize(("section", "patch", "reason"), [
    ("numeric_item", {"eps_coefficients": {"0": {}}}, "real component"),
    ("numeric_item", {"eps_coefficients": {"0": {"im": "0"}}}, "real component"),
    ("numeric_item", {"eps_coefficients": {"0": "99", "+0": "0"}}, "Duplicate epsilon"),
    ("analytic_item", {"eps_coefficients_symbolic": {"0": "99", "-0": "0"}}, "Duplicate epsilon"),
    ("analytic_item", {"eps_coefficients_mpmath_expr": {"00": "99", "0": "0"}}, "Duplicate epsilon"),
    ("numeric_item", {"eps_absolute_uncertainty": {"0": "1", "00": "0"}}, "Duplicate epsilon"),
    ("numeric_item", {"id": ["M1"]}, "integral ID"),
    ("numeric_item", {"id": 1}, "integral ID"),
    ("numeric_item", {"id": 1.0}, "integral ID"),
    ("numeric_item", {"indices": [True, 1]}, "indices"),
    ("numeric_item", {"indices": [1, 1.0]}, "indices"),
    ("analytic_item", {"family_id": "other"}, "family_id"),
    ("numeric_item", {"kin_point": {"s": 0}}, "kin_point"),
    ("analytic_item", {"kin_point": {"s": 0}}, "kin_point"),
    ("analytic", {"kin_point": {"s": 0}}, "kin_point"),
    ("project", {"kin_point": {"s": 0}}, "kin_point"),
    ("project", {"target_max_eps_order": 3}, "Incomplete epsilon"),
    ("project", {"target_max_eps_order": 0.5}, "epsilon order"),
    ("numeric_item", {"requested_max_eps_order": True}, "epsilon order"),
    ("numeric_item", {"max_eps_order": -1}, "max_eps_order"),
    ("analytic_item", {"leading_order": 1}, "leading_order"),
    ("numeric_item", {"leading_order": 2}, "leading_order"),
])
def test_incomplete_or_ambiguous_evidence_blocks_export(
    tmp_path: Path, section: str, patch: dict[str, Any], reason: str,
) -> None:
    a, n, report = _write_dual_workspace(
        tmp_path, analytic_coeffs={"0": "0"}, numeric_coeffs={"0": {"re": "0"}}, run_compare=False,
    )
    path = {"analytic": a, "numeric": n, "project": tmp_path / "project.json"}[section.removesuffix("_item")]
    doc = json.loads(path.read_text())
    (doc["integrals"][0] if section.endswith("_item") else doc).update(patch)
    path.write_text(json.dumps(doc))
    # Infer project.json from the input layout even without an explicit workspace.
    result = compare_numeric_files(a, n, output_report_path=report)
    assert not result["passed"]
    assert reason in result["integrals"][0]["error"]
    out = export_calculation_report(tmp_path, formats=["markdown", "latex"])
    assert out["verification_status"] == "PENDING/CHECK"
    assert out["verification_tier"] == "STALE_OR_INCOMPLETE"


def test_same_document_and_repeated_json_key_cannot_verify(tmp_path: Path) -> None:
    a, n, _ = _write_dual_workspace(tmp_path, run_compare=False)
    doc = json.loads(a.read_text())
    numeric = json.loads(n.read_text())
    doc["integrals"][0].update(numeric["integrals"][0])
    a.write_text(json.dumps(doc))
    n.write_text(json.dumps(doc, indent=2))
    for source in (a, n):
        result = compare_numeric_files(a, source, workspace_dir=tmp_path)
        assert not result["passed"] and "distinct" in result["integrals"][0]["error"]
    assert export_calculation_report(tmp_path, formats=["markdown"])["verification_status"] != "PASS"

    n.write_text(json.dumps(numeric).replace('"-1": {', '"-1": {"re": "99"}, "-1": {'))
    result = compare_numeric_files(a, n, workspace_dir=tmp_path)
    assert not result["passed"] and "Duplicate JSON key" in result["integrals"][0]["error"]


def test_points_can_be_completed_but_not_overridden(tmp_path: Path) -> None:
    a, n, _ = _write_dual_workspace(
        tmp_path, analytic_coeffs={"0": "s + x + y"}, numeric_coeffs={"+0": {"re": "1.5"}}, run_compare=False,
    )
    doc = json.loads(n.read_text())
    doc["integrals"][0].update(kin_point={"x": "1/2"}, eps_absolute_uncertainty={"0": "1e-32"})
    n.write_text(json.dumps(doc))
    point = {"x": 0.5, "s": "-1.0", "y": 2}
    assert compare_numeric_files(a, n, kin_point=point, target_digits=30, workspace_dir=tmp_path)["passed"]
    # A double-precision equality check would hide this change to the actual numerical input.
    doc["kin_point"]["s"] = "-1.00000000000000000001"
    n.write_text(json.dumps(doc))
    result = compare_numeric_files(a, n, kin_point=point, target_digits=30, workspace_dir=tmp_path)
    assert not result["passed"] and "kin_point" in result["integrals"][0]["error"]
    assert export_calculation_report(tmp_path, formats=["markdown"])["verification_status"] != "PASS"


def test_decimal_json_and_equivalent_order_spelling_survive_export(tmp_path: Path) -> None:
    a, n, _ = _write_dual_workspace(
        tmp_path, analytic_coeffs={"+0": "1"}, numeric_coeffs={"00": {"re": "1"}}, run_compare=False,
    )
    assert compare_numeric_files(a, n, workspace_dir=tmp_path)["passed"]
    out = export_calculation_report(tmp_path, formats=["latex"])
    assert out["verification_status"] == "PASS" and "M1 &= 1 " in out["latex_snippet"]

    # Preserve the token of an unquoted decimal, including digits beyond binary64.
    n.write_text(n.read_text().replace('"re": "1"', '"re": 1.00000000000000000001'))
    assert not compare_numeric_files(a, n, target_digits=25, workspace_dir=tmp_path)["passed"]
    assert export_calculation_report(tmp_path, formats=["latex"])["verification_tier"] == "BLOCKED_DISAGREEMENT"
    a.write_text('{"integrals": [')
    assert not compare_numeric_files(a, n, workspace_dir=tmp_path)["passed"]
    assert export_calculation_report(tmp_path, formats=["latex"])["verification_tier"] == "STALE_OR_INCOMPLETE"


def test_conventions_must_agree_after_explicit_conversion(tmp_path: Path) -> None:
    # A finite series truncated at eps^0 alone cannot reveal any missing exponential.
    a, n, _ = _write_dual_workspace(
        tmp_path, analytic_coeffs={"0": "2"}, numeric_coeffs={"0": {"re": "2"}}, run_compare=False,
    )
    analytic = dict(json.loads(a.read_text()), D0=4, loop_order=2, msbar_factor_applied=True)
    numeric = dict(json.loads(n.read_text()), D0="4", loop_order=2, msbar_factor_applied=False)
    a.write_text(json.dumps(analytic))
    n.write_text(json.dumps(numeric))
    for ratio in (None, "-1", "exp(EulerGamma*eps)", "exp(-2*EulerGamma*eps)"):
        assert not compare_numeric_files(a, n, measure_ratio=ratio)["passed"]
    ratio = "exp(2*EulerGamma*eps)"
    assert compare_numeric_files(a, n, measure_ratio=ratio)["passed"]
    item = numeric["integrals"][0]
    for key, value in (("D0", 6), ("loop_order", 1), ("msbar_factor_applied", True), ("msbar_factor_applied", 0)):
        item[key] = value
        n.write_text(json.dumps(numeric))
        result = compare_numeric_files(a, n, measure_ratio=ratio)
        assert not result["passed"] and key in result["integrals"][0]["error"]
        del item[key]


def test_reverse_msbar_conversion_propagates_positive_uncertainty(tmp_path: Path) -> None:
    with mpmath.workdps(60):
        twice_euler = mpmath.nstr(2 * mpmath.euler, 50)
    a, n, _ = _write_dual_workspace(
        tmp_path, analytic_coeffs={"-1": "1", "0": "0"},
        numeric_coeffs={"-1": {"re": "1"}, "0": {"re": twice_euler}}, run_compare=False,
    )
    a.write_text(json.dumps(dict(json.loads(a.read_text()), msbar_factor_applied=False)))
    numeric = dict(json.loads(n.read_text()), msbar_factor_applied=True, loop_order=2)
    # The pole is within tolerance in both cases. Its contribution to eps^0
    # is 2 * EulerGamma * radius and crosses the tolerance between the cases.
    for radius, passed in (("8e-21", True), ("9e-21", False)):
        numeric["integrals"][0]["eps_absolute_uncertainty"] = {"-1": radius, "0": "0"}
        n.write_text(json.dumps(numeric))
        result = compare_numeric_files(a, n, measure_ratio="exp(-2*EulerGamma*eps)", target_digits=20)
        assert result["passed"] is passed
        assert [o["passed"] for o in result["integrals"][0]["orders"]] == [True, passed]


def test_report_checks_project_dimension_against_results(tmp_path: Path) -> None:
    a, n, report = _write_dual_workspace(tmp_path, run_compare=False)
    project = tmp_path / "project.json"
    for path, base in ((a, {"D0": 6}), (n, {"d0": "6"})):
        path.write_text(json.dumps({**json.loads(path.read_text()), **base}))
    assert compare_numeric_files(a, n, output_report_path=report)["passed"]
    out = export_calculation_report(tmp_path, formats=["markdown"])
    assert out["verification_status"] == "PASS"
    assert "6 - 2*eps" in Path(out["output_files"][0]).read_text()
    project.write_text(json.dumps({**json.loads(project.read_text()), "conventions": {"dimension": "4 - 2*eps"}}))
    result = compare_numeric_files(a, n, output_report_path=report)
    assert not result["passed"] and "Conflicting D0" in result["integrals"][0]["error"]
    assert export_calculation_report(tmp_path, formats=["markdown"])["verification_status"] == "PENDING/CHECK"


@pytest.mark.parametrize("secondary", [{"0": "7"}, {"-1": "1", "0": "1"}, {"0": "1/2 + 1/2"}])
def test_checked_analytic_series_must_match_the_assembly_input(tmp_path: Path, secondary: dict) -> None:
    a, n, report = _write_dual_workspace(
        tmp_path, analytic_coeffs={"0": "1"}, numeric_coeffs={"0": {"re": "1"}}, run_compare=False,
    )
    doc = json.loads(a.read_text())
    doc["integrals"][0]["eps_coefficients_mpmath_expr"] = secondary
    a.write_text(json.dumps(doc))
    result = compare_numeric_files(a, n, output_report_path=report)
    expected = secondary == {"0": "1/2 + 1/2"}
    assert result["passed"] == expected
    if not expected:
        assert "Conflicting symbolic" in result["integrals"][0]["error"]
    assert export_calculation_report(tmp_path, formats=["markdown"])["verification_status"] == (
        "PASS" if expected else "PENDING/CHECK"
    )
