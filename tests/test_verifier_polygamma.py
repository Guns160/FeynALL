"""High-precision math and security regression tests for Wolfram special functions in verifier.py and pak_canon.py."""

from __future__ import annotations

import json
from pathlib import Path

import mpmath
import pytest

from feynall_mcp.accel.pak_canon import _wl_laurent_order
from feynall_mcp.verifier import (
    ExpressionSecurityError,
    compare_numeric_files,
    eval_mpmath_expr,
    normalize_wolfram_to_mpmath,
)


def _assert_close(actual: mpmath.mpc, expected: mpmath.mpc | mpmath.mpf, *, tol: str = "1e-45", dps: int = 60) -> None:
    with mpmath.workdps(dps):
        diff = abs(mpmath.mpc(actual) - mpmath.mpc(expected))
        assert diff < mpmath.mpf(tol), f"Expected {expected}, got {actual} (|diff|={diff})"


def test_real_subtropica_tadpole_eps2_polygamma_normalization_and_verification(tmp_path: Path) -> None:
    """Real SubTropica 1-loop massive tadpole O(eps^2) output must evaluate and verify to >= 30 digits."""
    wl_expr = "(Pi^2 + 2*(6 + PolyGamma[2, 1]))/12"
    assert normalize_wolfram_to_mpmath(wl_expr) == "(pi**2 + 2*(6 + psi(2, 1)))/12"

    dps = 60
    val = eval_mpmath_expr(wl_expr, dps=dps, allow_wolfram_syntax=True)
    with mpmath.workdps(dps):
        expected = mpmath.mpf(1) + mpmath.pi**2 / 12 - mpmath.zeta(3) / 3
        _assert_close(val, expected, tol="1e-50", dps=dps)

        c1 = mpmath.mpf(1) + mpmath.pi**2 / 12
        c2 = expected

    a_file = tmp_path / "master_integrals_analytic.json"
    n_file = tmp_path / "master_integrals_numeric.json"
    a_file.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "family_id": "tad1",
                "integrals": [
                    {
                        "id": "M1",
                        "indices": [1],
                        "eps_coefficients_symbolic": {
                            "-1": "1",
                            "0": "1",
                            "1": "1 + Pi^2/12",
                            "2": wl_expr,
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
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
                            "1": {"re": mpmath.nstr(c1, 40), "im": "0"},
                            "2": {"re": mpmath.nstr(c2, 40), "im": "0"},
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    rep = compare_numeric_files(a_file, n_file, target_digits=30)
    assert rep["passed"] is True
    assert rep["integrals"][0]["min_matching_digits"] >= 30.0
    eps2_order = [o for o in rep["integrals"][0]["orders"] if o["eps_power"] == 2][0]
    assert eps2_order["passed"] is True
    assert eps2_order["matching_digits"] >= 35.0


def test_polygamma_one_and_two_arg_identities_and_nesting() -> None:
    """PolyGamma[z] -> psi(0, z) and PolyGamma[n, z] -> psi(n, z) match exact identities at high precision."""
    assert normalize_wolfram_to_mpmath("PolyGamma[1]") == "psi(0, 1)"
    assert normalize_wolfram_to_mpmath("PolyGamma[0, 1]") == "psi(0, 1)"
    assert normalize_wolfram_to_mpmath("PolyGamma[2, 1]") == "psi(2, 1)"
    assert normalize_wolfram_to_mpmath("PolyGamma[PolyLog[2, 1/2]]") == "psi(0, polylog(2, 1/2))"
    assert normalize_wolfram_to_mpmath("PolyGamma[2, PolyGamma[1]]") == "psi(2, psi(0, 1))"

    dps = 60
    with mpmath.workdps(dps):
        cases = [
            ("PolyGamma[1]", -mpmath.euler),
            ("PolyGamma[0, 1]", -mpmath.euler),
            ("PolyGamma[1/2]", -mpmath.euler - 2 * mpmath.log(2)),
            ("PolyGamma[2, 1]", -2 * mpmath.zeta(3)),
            ("PolyGamma[3, 1]", mpmath.pi**4 / 15),
            ("PolyGamma[1, 1/2]", mpmath.pi**2 / 2),
            ("PolyGamma[2, 1/2]", -14 * mpmath.zeta(3)),
            (
                "PolyGamma[1, 1 + PolyGamma[1] + EulerGamma] + Log[2]*Zeta[3] - Pi^2/6",
                mpmath.log(2) * mpmath.zeta(3),
            ),
            (
                "PolyGamma[PolyLog[2, 1/2]]",
                mpmath.psi(0, mpmath.polylog(2, mpmath.mpf(1) / 2)),
            ),
        ]
        for expr, expected in cases:
            got = eval_mpmath_expr(expr, dps=dps, allow_wolfram_syntax=True)
            _assert_close(got, expected, tol="1e-48", dps=dps)

        # Direct mpmath/Python syntax (without Wolfram normalization) and mpc symbol values
        _assert_close(eval_mpmath_expr("psi(2, 1)", dps=dps), -2 * mpmath.zeta(3), tol="1e-50", dps=dps)
        _assert_close(eval_mpmath_expr("digamma(1)", dps=dps), -mpmath.euler, tol="1e-50", dps=dps)
        _assert_close(eval_mpmath_expr("polygamma(1)", dps=dps), -mpmath.euler, tol="1e-50", dps=dps)
        _assert_close(eval_mpmath_expr("polygamma(3, 1)", dps=dps), mpmath.pi**4 / 15, tol="1e-50", dps=dps)
        _assert_close(
            eval_mpmath_expr("PolyGamma[n, z]", dps=dps, symbols={"n": "2", "z": "1/2"}, allow_wolfram_syntax=True),
            -14 * mpmath.zeta(3),
            tol="1e-48",
            dps=dps,
        )

    # Fractional or negative order n must raise ValueError rather than silently truncating to int(n)
    with pytest.raises(ValueError, match="non-negative integer"):
        eval_mpmath_expr("PolyGamma[1/2, 1]", dps=50, allow_wolfram_syntax=True)
    with pytest.raises(ValueError, match="non-negative integer"):
        eval_mpmath_expr("PolyGamma[-1, 1]", dps=50, allow_wolfram_syntax=True)


def test_harmonic_number_standard_and_generalized() -> None:
    """HarmonicNumber[n] and HarmonicNumber[n, r] match exact integer, rational, and large-n values."""
    assert normalize_wolfram_to_mpmath("HarmonicNumber[3]") == "harmonic(3)"
    assert normalize_wolfram_to_mpmath("HarmonicNumber[3, 2]") == "harmonic(3, 2)"

    dps = 60
    with mpmath.workdps(dps):
        s_2000 = mpmath.fsum(mpmath.mpf(1) / (k * k) for k in range(1, 2001))
        cases = [
            ("HarmonicNumber[0]", mpmath.mpf(0)),
            ("HarmonicNumber[1]", mpmath.mpf(1)),
            ("HarmonicNumber[3]", mpmath.mpf(11) / 6),
            ("HarmonicNumber[1/2]", 2 - 2 * mpmath.log(2)),
            ("HarmonicNumber[-1/2]", -2 * mpmath.log(2)),
            ("HarmonicNumber[0, 2]", mpmath.mpf(0)),
            ("HarmonicNumber[3, 1]", mpmath.mpf(11) / 6),
            ("HarmonicNumber[3, 2]", mpmath.mpf(49) / 36),
            ("HarmonicNumber[3, 3]", mpmath.mpf(251) / 216),
            ("HarmonicNumber[5, -2]", mpmath.mpf(55)),
            ("HarmonicNumber[1/2, 1]", 2 - 2 * mpmath.log(2)),
            ("HarmonicNumber[1/2, 2]", 4 - mpmath.pi**2 / 3),
            ("HarmonicNumber[1/2, 3]", 8 - 6 * mpmath.zeta(3)),
            ("HarmonicNumber[-1/2, 2]", -mpmath.pi**2 / 3),
            ("HarmonicNumber[1/2, -1]", mpmath.mpf(3) / 8),
            ("HarmonicNumber[2000, 2]", s_2000),
            ("HarmonicNumber[3, 1/2]", 1 + 1 / mpmath.sqrt(2) + 1 / mpmath.sqrt(3)),
        ]
        for expr, expected in cases:
            got = eval_mpmath_expr(expr, dps=dps, allow_wolfram_syntax=True)
            _assert_close(got, expected, tol="1e-48", dps=dps)

        # String symbol values (evaluated to mpc)
        _assert_close(
            eval_mpmath_expr("HarmonicNumber[n, r]", dps=dps, symbols={"n": "3", "r": "2"}, allow_wolfram_syntax=True),
            mpmath.mpf(49) / 36,
            tol="1e-50",
            dps=dps,
        )
        _assert_close(
            eval_mpmath_expr("HarmonicNumber[n, r]", dps=dps, symbols={"n": "1/2", "r": "2"}, allow_wolfram_syntax=True),
            4 - mpmath.pi**2 / 3,
            tol="1e-48",
            dps=dps,
        )


def test_constants_and_multiarg_wolfram_special_functions() -> None:
    """Catalan, Glaisher, Gamma, LogGamma, Zeta[s, a], PolyLog, Beta, ArcTan, and nested brackets evaluate accurately."""
    assert normalize_wolfram_to_mpmath("Catalan + Glaisher") == "catalan + glaisher"
    assert normalize_wolfram_to_mpmath("LogGamma[5] + Beta[2, 3]") == "loggamma(5) + beta(2, 3)"
    assert normalize_wolfram_to_mpmath("Zeta[3, 1/2] + PolyLog[2, 1/2]") == "zeta(3, 1/2) + polylog(2, 1/2)"
    assert normalize_wolfram_to_mpmath("ArcTan[1, Sqrt[3]]") == "atan2(sqrt(3), 1)"
    assert normalize_wolfram_to_mpmath("Log[2, 8]") == "log(8, 2)"

    dps = 60
    with mpmath.workdps(dps):
        cases = [
            ("Catalan", mpmath.catalan),
            ("Glaisher", mpmath.glaisher),
            ("Im[PolyLog[2, I]]", mpmath.catalan),
            ("Gamma[5]", mpmath.mpf(24)),
            ("Gamma[1/2]", mpmath.sqrt(mpmath.pi)),
            ("Gamma[2, 1]", 2 / mpmath.e),
            ("Gamma[2, 1, 2]", 2 / mpmath.e - 3 / mpmath.e**2),
            ("LogGamma[5]", mpmath.log(24)),
            ("LogGamma[-1/2]", mpmath.loggamma(mpmath.mpf(-1) / 2)),
            ("Zeta[3]", mpmath.zeta(3)),
            ("Zeta[3, 1/2]", 7 * mpmath.zeta(3)),
            ("Zeta[2, 1/2]", mpmath.pi**2 / 2),
            ("PolyLog[2, 1/2]", mpmath.pi**2 / 12 - mpmath.log(2) ** 2 / 2),
            ("PolyLog[3, -1]", -mpmath.mpf(3) / 4 * mpmath.zeta(3)),
            ("PolyLog[2, 2]", mpmath.pi**2 / 4 - 1j * mpmath.pi * mpmath.log(2)),
            ("Beta[2, 3]", mpmath.mpf(1) / 12),
            ("Beta[1/2, 1/2]", mpmath.pi),
            ("Beta[1/2, 2, 3]", mpmath.mpf(11) / 192),
            ("ArcTan[1]", mpmath.pi / 4),
            ("ArcTan[1, Sqrt[3]]", mpmath.pi / 3),
            ("Log[2, 8]", mpmath.mpf(3)),
            ("Log[PolyLog[2, 1/2]]", mpmath.log(mpmath.polylog(2, mpmath.mpf(1) / 2))),
            ("Beta[Gamma[1/2]^2/(2*Pi), 2, 3]", mpmath.mpf(11) / 192),
            (
                "Log[PolyGamma[1, 1/2] + Zeta[3, 1/2] + PolyLog[2, 1/2]]",
                mpmath.log(mpmath.pi**2 / 2 + 7 * mpmath.zeta(3) + mpmath.polylog(2, mpmath.mpf(1) / 2)),
            ),
        ]
        for expr, expected in cases:
            got = eval_mpmath_expr(expr, dps=dps, allow_wolfram_syntax=True)
            _assert_close(got, expected, tol="1e-48", dps=dps)

        # ArcTan[x, y] with string symbols (unwraps zero-imaginary mpc)
        _assert_close(
            eval_mpmath_expr("ArcTan[x, y]", dps=dps, symbols={"x": "1", "y": "1"}, allow_wolfram_syntax=True),
            mpmath.pi / 4,
            tol="1e-48",
            dps=dps,
        )


def test_pak_canon_laurent_order_with_polygamma_and_special_functions() -> None:
    """_wl_laurent_order must cleanly parse expressions containing PolyGamma, HarmonicNumber, LogGamma, Beta, etc."""
    tadpole_series = "1/eps + 1 + (1 + Pi^2/12)*eps + ((Pi^2 + 2*(6 + PolyGamma[2, 1]))/12)*eps^2"
    assert _wl_laurent_order(tadpole_series) == 2
    assert _wl_laurent_order("1/eps + PolyGamma[2, 1] eps^2") == 2
    assert _wl_laurent_order("1/eps + PolyGamma[1]*eps + HarmonicNumber[3, 2]*eps^2") == 2
    assert _wl_laurent_order("1/eps + HarmonicNumber[1/2]*eps + (LogGamma[3] + Beta[2, 3] + Zeta[3, 1/2])*eps^3") == 3
    assert _wl_laurent_order("1/eps + (Catalan + Glaisher + ArcTan[1, Sqrt[3]])*eps") == 1

    # Unexpanded eps inside special functions or unknown functions must still return None
    assert _wl_laurent_order("PolyGamma[2, 1 + eps]") is None
    assert _wl_laurent_order("HarmonicNumber[eps, 2]") is None
    assert _wl_laurent_order("UnknownFunc[2, 1]*eps^2") is None


@pytest.mark.parametrize(
    "bad_expr",
    [
        "Evil[2, 1]",
        "System[1]",
        "a[0]",
        "pi[0]",
        "PolyGamma[2, 1][0]",
        "HarmonicNumber[2][0]",
        "PolyGamma[Evil[0]]",
        "PolyGamma[2, 1].__class__",
        "Pi.__class__.__mro__",
        "Glaisher.__class__",
        "obj.PolyGamma[2, 1]",
        "obj.Pi",
        "__import__('os').system('id')",
        "PolyGamma[0, __import__('os').system('id')]",
        "PolyGamma[0, (lambda x: x)(1)]",
        "[x for x in range(5)]",
        "open('/etc/passwd')",
        "PolyGamma[0, '1']",
        "HarmonicNumber['2']",
        "-'1'",
        "PolyGamma[2, 1",
        "Log[1 + PolyGamma[2, 1]",
        "unknown_var + PolyGamma[2, 1]",
    ],
)
def test_security_sandbox_blocks_disallowed_nodes_and_subscripts_in_wolfram_mode(bad_expr: str) -> None:
    """Strict AST sandboxing must reject unknown brackets/subscripts, attributes, imports, lambdas, and strings."""
    with pytest.raises(ExpressionSecurityError):
        eval_mpmath_expr(bad_expr, allow_wolfram_syntax=True)


def test_wolfram_brackets_rejected_when_wolfram_syntax_disabled() -> None:
    """Without allow_wolfram_syntax=True, square brackets remain disallowed Subscript AST nodes."""
    with pytest.raises(ExpressionSecurityError, match="Subscript"):
        eval_mpmath_expr("PolyGamma[2, 1]", allow_wolfram_syntax=False)
    with pytest.raises(ExpressionSecurityError, match="Subscript"):
        eval_mpmath_expr("HarmonicNumber[3, 2]", allow_wolfram_syntax=False)
