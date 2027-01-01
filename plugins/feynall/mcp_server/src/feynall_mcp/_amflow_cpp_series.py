"""Shared amflow_cli conversion code, also embedded in standalone Python drivers."""

import re
from typing import Any, Mapping, Sequence

import mpmath


def _is_exact_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _require_laurent_kinematics(point: Mapping[str, Any]) -> None:
    # amflow_cli treats an assigned eps as a request for a single evaluation.
    # It labels that value order zero even when the integral has poles.
    if any(str(key).strip().removeprefix("Global`") == "eps" for key in point):
        raise ValueError("Leave eps unset in numeric_point to request a Laurent expansion from amflow_cli")


def _to_mpf_pair(val: Any) -> tuple[mpmath.mpf, mpmath.mpf]:
    if isinstance(val, mpmath.mpc):
        return mpmath.mpf(val.real), mpmath.mpf(val.imag)
    if isinstance(val, tuple) and len(val) == 2:
        return mpmath.mpf(val[0]), mpmath.mpf(val[1])
    if isinstance(val, list) and len(val) == 2:
        return mpmath.mpf(val[0]), mpmath.mpf(val[1])
    if isinstance(val, Mapping):
        return mpmath.mpf(str(val.get("re", "0"))), mpmath.mpf(str(val.get("im", "0")))
    raise TypeError(f"Expected (re, im) tuple, mpc, or {{re, im}} mapping, got {type(val).__name__}")


def _format_mpf(val: mpmath.mpf, sig_digits: int) -> str:
    if not mpmath.isfinite(val):
        raise ValueError(f"Non-finite coefficient value encountered: {val!r}")
    if val == 0:
        return "0"
    return mpmath.nstr(val, sig_digits)


def apply_msbar_factor_to_series(
    coeffs: Mapping[int, tuple[mpmath.mpf, mpmath.mpf] | mpmath.mpc],
    *,
    loop_order: int,
    max_order: int,
    dps: int = 60,
) -> dict[int, tuple[mpmath.mpf, mpmath.mpf]]:
    """Multiply a Laurent series in ``eps`` by ``exp(L * EulerGamma * eps)`` and truncate at ``max_order``.

    Computes ``exp(L * EulerGamma * eps) = sum_{n>=0} (L * EulerGamma)^n / n! * eps^n``
    using arbitrary-precision ``mpmath`` arithmetic with extra guard digits.
    """
    if not _is_exact_int(loop_order) or loop_order < 0:
        raise ValueError(f"loop_order must be a non-negative integer, got {loop_order!r}")
    if not _is_exact_int(max_order):
        raise ValueError(f"max_order must be an integer, got {max_order!r}")
    if not _is_exact_int(dps) or dps < 10:
        raise ValueError(f"dps must be an integer >= 10, got {dps!r}")
    if not coeffs:
        return {}

    raw_orders = [int(k) for k in coeffs]
    min_k = min(raw_orders)
    max_available = max(raw_orders)
    if max_order < min_k:
        return {}
    if max_order > max_available:
        raise ValueError(
            f"Cannot compute MS-bar series up to eps^{max_order}: input series only covers up to eps^{max_available}"
        )

    work_dps = dps + 20
    with mpmath.workdps(work_dps):
        parsed: dict[int, tuple[mpmath.mpf, mpmath.mpf]] = {}
        for k_raw, v in coeffs.items():
            k = int(k_raw)
            re_v, im_v = _to_mpf_pair(v)
            if not (mpmath.isfinite(re_v) and mpmath.isfinite(im_v)):
                raise ValueError(f"Non-finite coefficient at eps^{k}: ({re_v!r}, {im_v!r})")
            parsed[k] = (re_v, im_v)

        span = max_order - min_k
        if loop_order == 0:
            exp_terms = [mpmath.mpf(1)] + [mpmath.mpf(0)] * span
        else:
            c = mpmath.mpf(loop_order) * mpmath.euler
            exp_terms = []
            term = mpmath.mpf(1)
            for n in range(span + 1):
                if n > 0:
                    term = term * c / n
                exp_terms.append(term)

        out: dict[int, tuple[mpmath.mpf, mpmath.mpf]] = {}
        for k in range(min_k, max_order + 1):
            acc_re = mpmath.mpf(0)
            acc_im = mpmath.mpf(0)
            for n in range(0, k - min_k + 1):
                src = parsed.get(k - n)
                if src is not None:
                    en = exp_terms[n]
                    acc_re += src[0] * en
                    acc_im += src[1] * en
            with mpmath.workdps(dps):
                out[k] = (+acc_re, +acc_im)
        return out


_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_ARB_BALL = re.compile(rf"\[\s*(?:({_NUMBER})\s*)?\+/-\s*({_NUMBER})\s*\]")


def _read_arb(value: Any) -> tuple[mpmath.mpf, mpmath.mpf]:
    """Read FLINT arb_get_str output, including zero-centred [+/- r] balls."""
    text = str(value).strip()
    match = _ARB_BALL.fullmatch(text)
    if match:
        centre, radius = mpmath.mpf(match[1] or "0"), mpmath.mpf(match[2])
    elif re.fullmatch(_NUMBER, text):
        centre, radius = mpmath.mpf(text), mpmath.mpf(0)
    else:
        raise ValueError(f"Malformed or non-finite amflow_cli number: {value!r}")
    if radius < 0 or not mpmath.isfinite(centre) or not mpmath.isfinite(radius):
        raise ValueError(f"Invalid amflow_cli interval: {value!r}")
    return centre, radius


def convert_amflow_cpp_output(
    raw_output: Mapping[str, Any],
    *,
    family_id: str,
    integral_ids: Sequence[str] | None = None,
    kin_point: Mapping[str, Any],
    loop_order: int,
    target_max_eps_order: int,
    apply_msbar_factor: bool = True,
    goal_digits: int = 30,
    expected_indices: Sequence[Sequence[int]] | None = None,
    d0: int = 4,
    eps_order_used: int | None = None,
    timing_sec: float | None = None,
) -> dict[str, Any]:
    """Validate ``amflow_cli`` JSON output and convert it to FeynALL's canonical numeric schema.

    The returned dict matches ``05_numeric/master_integrals_numeric.json`` (including
    ``MasterIntegralsNumericSpec``) and works directly with ``compare_numeric_files``,
    ``compare_pysecdec_aux_files``, and ``export_calculation_report`` with zero Mathematica.
    """
    if not isinstance(raw_output, Mapping):
        raise ValueError(f"raw_output must be a JSON object, got {type(raw_output).__name__}")
    mode = raw_output.get("mode")
    if mode != "solve_integrals":
        raise ValueError(f"Unexpected amflow_cli output mode: expected 'solve_integrals', got {mode!r}")

    options = raw_output.get("options", {})
    if not isinstance(options, Mapping) or str(options.get("d0", d0)) != str(d0):
        raise ValueError("amflow_cli returned the wrong space-time dimension")
    raw_results = raw_output.get("result")
    if not isinstance(raw_results, list) or not raw_results:
        raise ValueError("amflow_cli output must contain a non-empty 'result' list")

    if integral_ids is not None:
        ids = [str(i).strip() for i in integral_ids]
        if len(ids) != len(raw_results):
            raise ValueError(
                f"integral_ids length ({len(ids)}) does not match amflow_cli result count ({len(raw_results)})"
            )
    else:
        ids = [f"M{i}" for i in range(1, len(raw_results) + 1)]
    if any(not i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError(f"integral_ids must be non-empty and unique, got {ids!r}")

    if expected_indices is not None and len(expected_indices) != len(raw_results):
        raise ValueError(
            f"expected_indices length ({len(expected_indices)}) does not match amflow_cli result count ({len(raw_results)})"
        )

    if not _is_exact_int(loop_order) or loop_order < 1:
        raise ValueError(f"loop_order must be a positive integer, got {loop_order!r}")
    if not _is_exact_int(target_max_eps_order):
        raise ValueError(f"target_max_eps_order must be an integer, got {target_max_eps_order!r}")
    if not _is_exact_int(goal_digits) or goal_digits < 1:
        raise ValueError(f"goal_digits must be a positive integer, got {goal_digits!r}")

    work_dps = max(goal_digits + 25, 60)
    out_sig_digits = max(goal_digits + 5, 35)
    clean_kin_point = {str(k): str(v) for k, v in (kin_point or {}).items()}
    _require_laurent_kinematics(clean_kin_point)
    measure_str = f"exp({loop_order}*EulerGamma*eps)" if apply_msbar_factor else "1"

    converted_integrals: list[dict[str, Any]] = []
    for idx, (iid, entry) in enumerate(zip(ids, raw_results)):
        if not isinstance(entry, Mapping):
            raise ValueError(f"amflow_cli result[{idx}] must be an object, got {type(entry).__name__}")
        integ_meta = entry.get("integral")
        if not isinstance(integ_meta, Mapping):
            raise ValueError(f"amflow_cli result[{idx}] is missing 'integral' metadata")
        out_fam = integ_meta.get("family")
        if out_fam != family_id:
            raise ValueError(
                f"amflow_cli result[{idx}] family mismatch: expected {family_id!r}, got {out_fam!r}"
            )
        raw_indices = integ_meta.get("indices")
        if not isinstance(raw_indices, list) or not raw_indices or any(not _is_exact_int(a) for a in raw_indices):
            raise ValueError(f"amflow_cli result[{idx}] has invalid integer 'indices': {raw_indices!r}")
        if expected_indices is not None and raw_indices != list(expected_indices[idx]):
            raise ValueError(
                f"amflow_cli result[{idx}] indices mismatch: expected {list(expected_indices[idx])}, got {raw_indices}"
            )

        raw_coeffs_list = entry.get("coefficients")
        if not isinstance(raw_coeffs_list, list) or not raw_coeffs_list:
            raise ValueError(f"amflow_cli result[{idx}] ({iid}) has missing or empty 'coefficients'")

        raw_series: dict[int, tuple[mpmath.mpf, mpmath.mpf]] = {}
        radii: dict[int, tuple[mpmath.mpf, mpmath.mpf]] = {}
        with mpmath.workdps(work_dps):
            for c_idx, c_obj in enumerate(raw_coeffs_list):
                if not isinstance(c_obj, Mapping):
                    raise ValueError(f"amflow_cli result[{idx}].coefficients[{c_idx}] must be an object")
                order_raw = c_obj.get("order")
                if not _is_exact_int(order_raw):
                    raise ValueError(
                        f"amflow_cli result[{idx}].coefficients[{c_idx}] has non-integer order: {order_raw!r}"
                    )
                if order_raw in raw_series:
                    raise ValueError(f"Duplicate eps order {order_raw} in amflow_cli result[{idx}] ({iid})")
                val_obj = c_obj.get("value")
                if not isinstance(val_obj, Mapping) or "re" not in val_obj:
                    raise ValueError(
                        f"amflow_cli result[{idx}].coefficients[{c_idx}] must have value={{re, im}}, got {val_obj!r}"
                    )
                re_v, re_radius = _read_arb(val_obj["re"])
                im_v, im_radius = _read_arb(val_obj.get("im", "0"))
                radii[order_raw] = (re_radius, im_radius)
                raw_series[order_raw] = (re_v, im_v)

        max_avail = max(raw_series)
        if max_avail < target_max_eps_order:
            raise ValueError(
                f"Insufficient amflow_cli eps coverage for {iid}: got up to eps^{max_avail}, "
                f"required target_max_eps_order={target_max_eps_order}"
            )

        min_avail = min(raw_series)
        raw_lo = entry.get("leading_order", min_avail)
        if not _is_exact_int(raw_lo) or raw_lo != min_avail or min_avail < -2 * loop_order:
            raise ValueError(f"Inconsistent leading_order for {iid}: {raw_lo!r}")
        if max_avail - min_avail + 1 != len(raw_series):
            raise ValueError(f"Missing intermediate eps coefficients for {iid}")
        min_order = min_avail
        if min_order > target_max_eps_order:
            raise ValueError(f"Leading order for {iid} exceeds target_max_eps_order")

        def converted(series):
            if apply_msbar_factor:
                return apply_msbar_factor_to_series(
                    series, loop_order=loop_order, max_order=target_max_eps_order, dps=work_dps,
                )
            return {k: series[k] for k in range(min_order, target_max_eps_order + 1)}

        final_series = converted(raw_series)
        # exp(L gamma eps) has non-negative coefficients. The same convolution
        # of the input radii propagates their contribution to the uncertainty.
        bounds = converted(radii) if any(r or i for r, i in radii.values()) else {}
        precision = goal_digits
        uncertainties = {}
        with mpmath.workdps(work_dps):
            for k, (re_r, im_r) in bounds.items():
                re_v, im_v = final_series[k]
                norm = max(1, mpmath.hypot(re_v, im_v))
                # Include rounding of the published midpoint and radius.
                radius = (mpmath.hypot(re_r, im_r) + norm * mpmath.power(10, 1 - out_sig_digits)) * (
                    1 + mpmath.mpf("1e-16")
                )
                precision = min(precision, int(mpmath.floor(-mpmath.log10(radius / norm))))
                uncertainties[str(k)] = mpmath.nstr(radius, 20)
            if precision < 1:
                raise ValueError(f"Insufficient precision in amflow_cli intervals for {iid}")

        with mpmath.workdps(work_dps):
            eps_coeff_map = {
                str(k): {
                    "re": _format_mpf(final_series[k][0], out_sig_digits),
                    "im": _format_mpf(final_series[k][1], out_sig_digits),
                }
                for k in range(min_order, target_max_eps_order + 1)
            }

        converted_integrals.append(
            {
                "id": iid,
                "family_id": family_id,
                "indices": list(raw_indices),
                "kin_point": clean_kin_point,
                "precision_digits": precision,
                **({"eps_absolute_uncertainty": uncertainties} if uncertainties else {}),
                "leading_order": min_order,
                "max_eps_order": target_max_eps_order,
                "requested_max_eps_order": target_max_eps_order,
                "amflow_epsorder_used": eps_order_used if eps_order_used is not None else target_max_eps_order + 2 * loop_order,
                "msbar_factor_applied": bool(apply_msbar_factor),
                "measure_conversion_applied": measure_str,
                "eps_coefficients": eps_coeff_map,
            }
        )

    out_doc: dict[str, Any] = {
        "schema_version": "1.0",
        "stage": "amflow_numeric",
        "backend": "amflow_cpp",
        "tool": "amflow-cpp",
        "wolfram_free": True,
        "family_id": family_id,
        "loop_order": loop_order,
        "D0": d0,
        "precision_digits": min(item["precision_digits"] for item in converted_integrals),
        "requested_precision_digits": goal_digits,
        "target_max_eps_order": target_max_eps_order,
        "amflow_epsorder_used": eps_order_used if eps_order_used is not None else target_max_eps_order + 2 * loop_order,
        "msbar_factor_applied": bool(apply_msbar_factor),
        "kin_point": clean_kin_point,
        "conventions": {
            "dimension": f"{d0} - 2*eps",
            "eps_symbol": "eps",
            "propagator_sign": "q^2 - m^2 + I*0",
            "loop_measure_target": "exp(L*EulerGamma*eps)/(I*Pi^(d/2))^L"
            if apply_msbar_factor
            else "1/(I*Pi^(d/2))^L",
        },
        "integrals": converted_integrals,
    }
    if timing_sec is not None:
        out_doc["timing_sec"] = round(float(timing_sec), 3)
    return out_doc


__all__: Sequence[str] = (
    "AMFLOW_CPP_OUTPUT_NAME",
    "AMFLOW_CPP_REQUEST_NAME",
    "AMFLOW_CPP_TEMPLATE_CONTEXT_KEYS",
    "AMFLOW_CPP_TEMPLATE_NAME",
    "NoWolframUnsupportedError",
    "apply_msbar_factor_to_series",
    "build_amflow_cpp_request",
    "build_amflow_cpp_spec",
    "build_amflow_cpp_template_context",
    "clean_amflow_cpp_expr",
    "convert_amflow_cpp_output",
    "resolve_amflow_cpp_cli",
    "resolve_blade_cli",
)
