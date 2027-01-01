"""Regression checks for the mathematical input to the native AMFlow driver."""

import pytest

from feynall_mcp.nowolfram import (
    build_amflow_cpp_request,
    clean_amflow_cpp_expr,
    convert_amflow_cpp_output,
)


BUBBLE = {
    "family_id": "bubble",
    "loops": ["k"],
    "external_momenta": ["p"],
    "kinematics_wl": ["CenterDot[p,p] -> s"],
    "propagators_wl": ["CenterDot[k,k] - m2", "CenterDot[k-p,k-p] - m2"],
}


@pytest.mark.parametrize("key", ["eps", "Global`eps", " eps "])
def test_fixed_eps_cannot_become_a_laurent_coefficient(key):
    point = {"s": "-1", "m2": "0", key: "1/10"}
    with pytest.raises(ValueError, match="eps.*Laurent"):
        build_amflow_cpp_request(BUBBLE, [[1, 1]], point)

    # At a fixed eps the native driver reports a single sample as order 0.
    sample = {
        "integral": {"family": "bubble", "indices": [1, 1]},
        "leading_order": 0,
        "coefficients": [{"order": 0, "value": {"re": "11.66448790193", "im": "0"}}],
    }
    with pytest.raises(ValueError, match="eps.*Laurent"):
        convert_amflow_cpp_output(
            {"mode": "solve_integrals", "result": [sample]},
            family_id="bubble", kin_point=point, loop_order=1, target_max_eps_order=0,
        )


def test_similarly_named_invariants_and_quadratic_propagators_stay_valid():
    point = {"s": "-1", "m2": "1", "epsilon": "2", "eps[1]": "3", "mu_eps": "4", "EPS": "5"}
    req = build_amflow_cpp_request(BUBBLE, [[1, 1]], point)
    assert req["amf_options"]["blackbox"]["numeric_values"] == {
        "s": "-1", "m2": "1", "epsilon": "2", "eps_1": "3", "mu_eps": "4", "EPS": "5",
    }
    assert req["family"]["propagators"] == ["k^2 - m2", "(k-p)^2 - m2"]
    assert req["family"]["replacement"] == {"p^2": "s"}


@pytest.mark.parametrize(("source", "translated"), [
    ("CenterDot[p,q]^2", "(p*q)^2"),
    ("CenterDot[p,p] ** 3", "(p^2) ^ 3"),
    ("a/CenterDot[p,q]", "a/(p*q)"),
    ("a / -CenterDot[p+q,r]", "a / -((p+q)*r)"),
    ("CenterDot[p,q]/CenterDot[q,r]^2", "p*q/(q*r)^2"),
    ("x^CenterDot[p,q]", "x^(p*q)"),
    ("x**CenterDot[p,q]", "x^(p*q)"),
    ("CenterDot[p,q] - 2*CenterDot[p,r]", "p*q - 2*p*r"),
])
def test_scalar_products_keep_operator_precedence(source, translated):
    assert clean_amflow_cpp_expr(source) == translated
