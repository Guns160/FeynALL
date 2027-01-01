"""Gated pySecDec auxiliary cross-check for AMFlow-only master integrals.

pySecDec (numerical sector decomposition + QMC) is used in FeynALL for one job only:
an independent, low-precision sanity check of masters for which AMFlow is the *only*
available evaluation (no trustworthy SubTropica analytic result at the requested point).
Every other master is excluded by construction: ``select_amflow_only_masters`` refuses
masters that have an analytic result unless the analytic result is explicitly declared
invalid at the evaluation point (``physicalpoint``).

pySecDec's loop-integral convention matches the FeynALL canonical one (verified against
closed forms): propagators ``q^2 - m^2 + i0``, measure ``d^d k / (i pi^(d/2))`` per loop.
The MS-bar factor ``exp(L*EulerGamma*eps)`` is applied through pySecDec's
``additional_prefactor`` exactly when the AMFlow file being checked applied it.

The verdict is auxiliary: it never turns a calculation into PASS. Inconsistent
or stale comparisons block PASS in ``export_report``.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any, Mapping, Sequence

from feynall_mcp.conventions import detect_kinematic_region, detect_linear_propagators
from feynall_mcp.encoding import normalize_posix_path, validate_workspace_path

AMFLOW_ONLY_REASONS: dict[str, str] = {
    "nolr": "SubTropica reported NOLR (not linearly reducible)",
    "elliptic": "Elliptic / genus >= 1 master without a polylogarithmic analytic result",
    "physicalpoint": "Analytic result exists but is not valid at this physical kinematic point (STIntegrate::physicalpoint)",
    "subtropica_failed": "SubTropica analytic evaluation failed for this master",
    "early_route_to_amflow": "mi_cache_lookup routed the master directly to AMFlow (early_route_to_amflow)",
}

PYSECDEC_OUTPUT_NAME = "master_integrals_pysecdec.json"
PYSECDEC_SUBDIR = "pysecdec_aux"
PYSECDEC_REPORT_NAME = "pysecdec_aux_report.json"

# Bump when verdict semantics change. File digests alone cannot invalidate old decisions.
_COMPARISON_VERSION = "3"
SIGMA_TOLERANCE_MIN = 1.0
SIGMA_TOLERANCE_MAX = 10.0

# Symbols pySecDec reserves for its own use (Feynman parameters x0.., the regulator, U/F, constants).
_RESERVED_NAMES = {"eps", "U", "F", "I", "E", "pi", "EulerGamma", "sqrt", "exp", "log", "Symbol"}
_IDENT_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_EXPR_IDENT_RE = re.compile(r"(?<![0-9A-Za-z_])[A-Za-z][A-Za-z0-9_]*")


class PySecDecNotApplicable(ValueError):
    """Raised when the gate refuses to run pySecDec (no AMFlow-only master selected)."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _norm_reason(reason: Any) -> str:
    return re.sub(r"[^a-z_]", "", str(reason).strip().lower().replace("-", "_").replace(" ", "_"))


def _entries(data: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    if not data:
        return []
    items = data.get("integrals", data.get("results")) or []
    return [dict(item) for item in items if isinstance(item, Mapping)]


def _same_identity(a: Mapping[str, Any], b: Mapping[str, Any], fam_a: Any, fam_b: Any) -> bool:
    if list(a.get("indices") or []) != list(b.get("indices") or []):
        return False
    fa = a.get("family_id") or fam_a
    fb = b.get("family_id") or fam_b
    return not (fa and fb and fa != fb)


def select_amflow_only_masters(
    numeric_data: Mapping[str, Any],
    analytic_data: Mapping[str, Any] | None,
    amflow_only: Mapping[str, str] | None,
) -> dict[str, Any]:
    """Apply the AMFlow-only gate.

    A master is selected only if (1) it is declared in ``amflow_only`` with an allowed
    reason, (2) AMFlow produced eps coefficients for it, and (3) no analytic result for the
    same indices exists -- unless the declared reason is ``physicalpoint``.
    """
    declared = {str(k): _norm_reason(v) for k, v in (amflow_only or {}).items()}
    numeric = {str(e.get("id")): e for e in _entries(numeric_data) if e.get("id")}
    analytic = _entries(analytic_data)
    fam_n = numeric_data.get("family_id")
    fam_a = (analytic_data or {}).get("family_id")

    selected: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for iid, reason in declared.items():
        if reason not in AMFLOW_ONLY_REASONS:
            rejected.append({"id": iid, "reason": f"unsupported reason {reason!r}; allowed: {sorted(AMFLOW_ONLY_REASONS)}"})
            continue
        entry = numeric.get(iid)
        if entry is None or not entry.get("eps_coefficients"):
            rejected.append({"id": iid, "reason": "no AMFlow eps_coefficients for this id (pySecDec only cross-checks AMFlow results)"})
            continue
        indices = entry.get("indices")
        if not isinstance(indices, list) or not indices or any(type(a) is not int for a in indices):
            rejected.append({"id": iid, "reason": "AMFlow entry has no integer 'indices' vector"})
            continue
        if not any(a > 0 for a in indices):
            rejected.append({"id": iid, "reason": f"indices {indices} have no positive propagator power (scaleless / identically zero)"})
            continue
        covering = [
            a for a in analytic
            if _same_identity(a, entry, fam_a, fam_n) and (a.get("eps_coefficients_symbolic") or a.get("eps_coefficients_mpmath_expr"))
        ]
        if covering and reason != "physicalpoint":
            rejected.append({
                "id": iid,
                "reason": "an analytic result exists for these indices; use compare_numeric (pySecDec runs only when AMFlow is the sole source)",
            })
            continue
        selected.append({
            "id": iid,
            "indices": list(indices),
            "reason": reason,
            "reason_text": AMFLOW_ONLY_REASONS[reason],
            "family_id": entry.get("family_id") or fam_n,
        })

    not_declared = sorted(set(numeric) - set(declared))
    return {
        "applicable": bool(selected),
        "selected": selected,
        "rejected": rejected,
        "not_declared": not_declared,
        "policy": "pySecDec is disabled for every master except AMFlow-only ones (allowed reasons: "
        + ", ".join(sorted(AMFLOW_ONLY_REASONS)) + ").",
    }


# ---------------------------------------------------------------------------
# Wolfram -> pySecDec/sympy syntax
# ---------------------------------------------------------------------------

_I0_RE = re.compile(r"[+-]?\s*(?<![A-Za-z0-9_])I\s*\*?\s*0(?![0-9.])")
_INDEXED_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9]*)\[(\d+)\]")
_GLOBAL_CTX_RE = re.compile(r"\bGlobal`")

_SAFE_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)
_SAFE_UNARYOPS = (ast.UAdd, ast.USub)
_SAFE_CALLS = frozenset({"sqrt"})


def assert_safe_sympy_expr(text: str) -> None:
    """Reject anything but a plain arithmetic expression before it reaches sympy's ``parse_expr``.

    ``parse_expr`` is ``eval``-based, so an empty ``__builtins__`` is not a sandbox: attribute
    chains such as ``().__class__.__base__`` would still execute. Only identifiers (no leading
    underscore), int/float literals, ``+ - * / **``, unary ``+/-`` and ``sqrt(x)`` are allowed.
    """
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid expression for pySecDec: {text!r}") from exc

    def _check(node: ast.AST) -> None:
        if isinstance(node, ast.Expression):
            _check(node.body)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, _SAFE_BINOPS):
            _check(node.left)
            _check(node.right)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, _SAFE_UNARYOPS):
            _check(node.operand)
        elif isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and not node.id.startswith("_"):
            return
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _SAFE_CALLS
            and len(node.args) == 1
            and not node.keywords
        ):
            _check(node.args[0])
        else:
            raise ValueError(f"Disallowed construct {type(node).__name__} in pySecDec expression {text!r}")

    _check(tree)


def sanitize_vector_name(name: str) -> str:
    """Map ``k[1]`` -> ``k_1``; plain identifiers are kept."""
    cleaned = _GLOBAL_CTX_RE.sub("", name.strip())
    out = _INDEXED_RE.sub(lambda m: f"{m.group(1)}_{m.group(2)}", cleaned)
    if not _IDENT_RE.fullmatch(out):
        raise ValueError(f"Unsupported momentum/parameter name for pySecDec: {name!r}")
    if out in _RESERVED_NAMES or re.fullmatch(r"x\d+", out):
        raise ValueError(f"Name {out!r} collides with a pySecDec reserved symbol; rename it")
    return out


def _replace_centerdot(expr: str) -> str:
    key = "CenterDot["
    while key in expr:
        start = expr.index(key)
        depth, i, args, cur = 0, start + len(key), [], []
        while i < len(expr):
            ch = expr[i]
            if ch == "[" or ch == "(":
                depth += 1
            elif ch == "]" or ch == ")":
                if depth == 0 and ch == "]":
                    break
                depth -= 1
            if ch == "," and depth == 0:
                args.append("".join(cur))
                cur = []
            else:
                cur.append(ch)
            i += 1
        else:
            raise ValueError(f"Unbalanced CenterDot in {expr!r}")
        args.append("".join(cur))
        if len(args) != 2:
            raise ValueError(f"CenterDot needs two arguments: {expr!r}")
        expr = expr[:start] + f"(({args[0].strip()})*({args[1].strip()}))" + expr[i + 1:]
    return expr


def _replace_sqrt(expr: str) -> str:
    pattern = re.compile(r"\bSqrt\[")
    while True:
        match = pattern.search(expr)
        if not match:
            return expr
        start = match.start()
        depth, i, cur = 0, match.end(), []
        while i < len(expr):
            ch = expr[i]
            if ch in "[(":
                depth += 1
            elif ch in "])":
                if depth == 0 and ch == "]":
                    break
                depth -= 1
            cur.append(ch)
            i += 1
        else:
            raise ValueError(f"Unbalanced Sqrt in {expr!r}")
        inner = "".join(cur).strip()
        if not inner:
            raise ValueError(f"Empty Sqrt argument in {expr!r}")
        expr = expr[:start] + f"sqrt({inner})" + expr[i + 1:]


def wl_to_sympy(expr: str) -> str:
    """Translate a FeynALL Wolfram-style propagator / kinematic expression to sympy syntax."""
    s = _GLOBAL_CTX_RE.sub("", str(expr).strip())
    s = _I0_RE.sub("", s).strip()
    s = _replace_centerdot(s)
    s = _replace_sqrt(s)
    s = _INDEXED_RE.sub(lambda m: f"{m.group(1)}_{m.group(2)}", s)
    if "[" in s or "]" in s:
        raise ValueError(f"Unsupported Wolfram function or bracket in {expr!r} for pySecDec")
    s = s.replace("^", "**")
    s = re.sub(r"(?<=[A-Za-z0-9_)])\s*\.\s*(?=[A-Za-z(])", "*", s)
    s = re.sub(r"(?<=[A-Za-z0-9_)])(?<!\bsqrt)\s+(?=[A-Za-z0-9_(])", "*", s)
    s = re.sub(r"\bPi\b", "pi", s)
    if re.search(r"(?<![A-Za-z0-9_])I(?![A-Za-z0-9_])", s):
        raise ValueError(f"Complex expression {expr!r} is not supported by the pySecDec cross-check")
    if not s or not re.fullmatch(r"[A-Za-z0-9_+\-*/(). ]+", s):
        raise ValueError(f"Cannot translate {expr!r} to pySecDec syntax")
    assert_safe_sympy_expr(s)
    return s


def _numeric_value(v: Any) -> str:
    if isinstance(v, bool):
        raise ValueError("Boolean kinematic values are invalid")
    try:
        # str() of a float is its shortest exact-round-trip decimal, so Fraction(str(v)) keeps
        # small values such as 1e-15 (limit_denominator(10**12) used to round them to 0).
        frac = Fraction(str(v).strip())
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"pySecDec numeric_point values must be rational/real numbers, got {v!r}") from exc
    return str(frac)


def _split_rule(rule: str) -> tuple[str, str]:
    if "->" not in rule:
        raise ValueError(f"Kinematic/conservation rule must be 'lhs -> rhs': {rule!r}")
    lhs, rhs = (p.strip() for p in rule.split("->", 1))
    return lhs, rhs


def build_pysecdec_spec(
    family: Mapping[str, Any],
    selection: Mapping[str, Any],
    *,
    numeric_data: Mapping[str, Any],
    numeric_point: Mapping[str, Any],
    d0: int,
    options: Mapping[str, Any],
) -> dict[str, Any]:
    """Build the JSON spec consumed by the generated pySecDec driver script."""
    loops = [sanitize_vector_name(n) for n in family["loops"]]
    ext = [sanitize_vector_name(n) for n in family.get("external_momenta", [])]
    props_wl = list(family["propagators_wl"])
    if not props_wl:
        raise ValueError("Family has no propagators")

    prescriptions = family.get("feynman_prescriptions") or [1] * len(loops)
    if any(int(p) != 1 for p in prescriptions):
        raise ValueError("pySecDec cross-check supports only the +i0 Feynman prescription on every loop")
    cuts = family.get("cut_vector") or [0] * len(props_wl)
    if any(int(c) != 0 for c in cuts):
        raise ValueError("pySecDec cross-check does not support cut propagators")

    conservation = []
    for rule in family.get("conservation", []) or []:
        lhs, rhs = _split_rule(rule)
        conservation.append([sanitize_vector_name(lhs), wl_to_sympy(rhs)])
    kinematics = []
    for rule in family.get("kinematics_wl", []) or []:
        lhs, rhs = _split_rule(rule)
        kinematics.append([wl_to_sympy(lhs), wl_to_sympy(rhs)])
    props_sympy = [wl_to_sympy(p) for p in props_wl]

    point = {sanitize_vector_name(k): _numeric_value(v) for k, v in (numeric_point or {}).items()}
    clash = set(point) & set(loops + ext)
    if clash:
        raise ValueError(f"numeric_point keys clash with momentum names: {sorted(clash)}")
    known_syms = set(loops) | set(ext) | _RESERVED_NAMES
    expr_pool = list(props_sympy) + [rhs for _, rhs in kinematics] + [rhs for _, rhs in conservation]
    required_params = sorted({tok for expr in expr_pool for tok in _EXPR_IDENT_RE.findall(expr) if tok not in known_syms})
    missing_params = [p for p in required_params if p not in point]
    if missing_params:
        raise ValueError(
            f"numeric_point is missing kinematic parameters {missing_params} (pass the same point AMFlow used)"
        )

    n_props = len(props_wl)
    for item in selection["selected"]:
        if len(item["indices"]) != n_props:
            raise ValueError(f"Master {item['id']} has {len(item['indices'])} indices but the family has {n_props} propagators")
        if not any(a > 0 for a in item["indices"]):
            raise ValueError(
                f"Master {item['id']} has no positive propagator power ({item['indices']}); scaleless integral is identically zero"
            )

    clean_props_wl = [_GLOBAL_CTX_RE.sub("", p) for p in props_wl]
    clean_loops_wl = [_GLOBAL_CTX_RE.sub("", l) for l in family["loops"]]
    linear = detect_linear_propagators(clean_props_wl, clean_loops_wl)
    region = detect_kinematic_region(family.get("kinematics_wl", []), numeric_point=dict(numeric_point or {}), has_linear=bool(linear))
    cd_opt = options.get("contour_deformation", "auto")
    if cd_opt in (None, "auto", "Automatic"):
        # Euclidean quadratic families need no deformation; linear propagators or physical/unknown
        # regions enable it (pySecDec checks the sign of F at run time either way).
        contour_deformation = region != "euclidean"
    else:
        contour_deformation = bool(cd_opt)

    n_entries = _entries(numeric_data)
    msbar_flags = {bool(e.get("msbar_factor_applied", numeric_data.get("msbar_factor_applied", True))) for e in n_entries}
    if len(msbar_flags) > 1:
        raise ValueError("AMFlow numeric file mixes msbar_factor_applied flags; split it before cross-checking")
    apply_msbar = msbar_flags.pop() if msbar_flags else True
    target_order = options.get("target_max_eps_order", numeric_data.get("target_max_eps_order"))
    if target_order is None:
        target_order = max((int(e.get("max_eps_order", 0)) for e in n_entries), default=0)

    return {
        "schema_version": "1.0",
        "family_id": str(family.get("family_id", "fam1")),
        "loops": loops,
        "external_momenta": ext,
        "conservation": conservation,
        "propagators": props_sympy,
        "propagators_wl": props_wl,
        "linear_propagators": linear,
        "kinematics": kinematics,
        "numeric_point": point,
        "kinematic_region": region,
        "contour_deformation": contour_deformation,
        "d0": int(d0),
        "loop_order": len(loops),
        "target_max_eps_order": int(target_order),
        "msbar_factor_applied": apply_msbar,
        "integrals": [{k: item[k] for k in ("id", "indices", "reason")} for item in selection["selected"]],
        "epsrel": float(options.get("epsrel", 1e-4)),
        "epsabs": float(options.get("epsabs", 1e-10)),
        "timeout_sec": float(options.get("timeout_sec", 1800)),
        "threads": int(options.get("threads", 4)),
        "decomposition_method": str(options.get("decomposition_method", "geometric")),
    }


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------


def _read_aux_json(raw: bytes) -> dict[str, Any]:
    from feynall_mcp.verifier import _unique_json_object

    data = json.loads(raw, object_pairs_hook=_unique_json_object)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def _aux_binding(report: Mapping[str, Any]) -> str:
    """Bind the decision, diagnostics and settings to the same inputs as the cached report."""
    fields = {k: v for k, v in report.items() if k not in ("binding", "report_path")}
    return hashlib.sha256(json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _validate_sigma_tolerance(value: Any) -> None:
    # The bounded comparison also rejects NaN and infinities without converting large ints to floats.
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not SIGMA_TOLERANCE_MIN <= value <= SIGMA_TOLERANCE_MAX
    ):
        raise ValueError(f"sigma_tolerance must be a finite number in [{SIGMA_TOLERANCE_MIN}, {SIGMA_TOLERANCE_MAX}]")


def compare_amflow_pysecdec(
    numeric_data: Mapping[str, Any],
    pysecdec_data: Mapping[str, Any],
    *,
    sigma_tolerance: float = 5.0,
    inconclusive_rel_error: float = 0.1,
) -> dict[str, Any]:
    """Order-by-order AMFlow vs pySecDec comparison using pySecDec's own error estimate.

    Each component of the AMFlow interval must fit inside the corresponding pySecDec
    tolerance band. Disjoint components imply disagreement. Partial overlap or excessive
    pySecDec uncertainty is inconclusive. Compare each order independently so a large
    higher coefficient cannot hide a discrepancy in a lower order.
    AMFlow orders strictly above pySecDec's truncation order are skipped.
    """
    # The server imports this module for schema bounds even for unrelated CLI
    # commands. Load arbitrary-precision arithmetic only for a comparison.
    import mpmath

    from feynall_mcp.verifier import (
        _absolute_uncertainty, _check_order_limits, _consistent_metadata,
        _evidence_dimension, _integral_index, _merge_kin_points, _normalize_int_keyed_map,
    )

    def _mpc(val: Mapping[str, Any]) -> mpmath.mpc:
        if not isinstance(val, Mapping) or "re" not in val:
            raise ValueError("Missing real component of epsilon coefficient")
        return mpmath.mpc(mpmath.mpf(str(val["re"])), mpmath.mpf(str(val.get("im", 0))))

    def _error(val: Mapping[str, Any], part: str) -> mpmath.mpf:
        key = part + "_err"
        if part in val and key not in val:
            raise ValueError(f"Missing pySecDec {key}")
        err = mpmath.mpf(str(val.get(key, 0)))
        if err < 0:
            raise ValueError(f"Negative pySecDec {key}")
        return err

    _validate_sigma_tolerance(sigma_tolerance)
    dps = 40
    numeric = _integral_index(dict(numeric_data))
    auxiliary = _integral_index(dict(pysecdec_data))
    reports: list[dict[str, Any]] = []
    for iid, item in auxiliary.items():
        base = {"integral_id": iid, "indices": item.get("indices"), "reason": item.get("reason")}
        n_item = numeric.get(iid)
        if n_item is None or not item.get("indices") or n_item.get("indices") != item["indices"]:
            reports.append({**base, "verdict": "failed", "error": "No AMFlow entry with matching id and indices", "orders": []})
            continue
        if item.get("status") != "ok":
            reports.append({**base, "verdict": "failed", "error": item.get("error") or "pySecDec evaluation failed", "orders": []})
            continue
        sources = (n_item, numeric_data, item, pysecdec_data)
        _merge_kin_points(*(source.get("kin_point") for source in sources))
        for field in ("family_id", "loop_order", "msbar_factor_applied"):
            _consistent_metadata(field, *sources)
        _evidence_dimension(*sources)
        p_coeffs = _normalize_int_keyed_map(item.get("eps_coefficients", {}))
        a_coeffs = _normalize_int_keyed_map(n_item.get("eps_coefficients", {}))
        bounds = _absolute_uncertainty(n_item, a_coeffs, dps)
        if not p_coeffs or not a_coeffs:
            reports.append({**base, "verdict": "failed", "error": "Missing eps coefficients", "orders": []})
            continue
        # Compare only orders pySecDec actually returned: a missing top order must not be read as 0 +/- 0.
        p_cap = max(p_coeffs)
        a_top = max(a_coeffs)
        orders: list[dict[str, Any]] = []
        skipped_higher: list[int] = []
        with mpmath.workdps(dps):
            amflow_noise = mpmath.mpf("1e-12")
            a_values = {k: _mpc(c) for k, c in a_coeffs.items()}
            p_values = {k: _mpc(c) for k, c in p_coeffs.items()}
            _check_order_limits(a_values, numeric_data, n_item, zero_tol=amflow_noise)
            _check_order_limits(p_values, pysecdec_data, item)
            for k in sorted(set(a_coeffs) | set(p_coeffs)):
                if k > a_top:
                    continue  # beyond AMFlow's truncation order: nothing to compare
                if k > p_cap:
                    skipped_higher.append(k)
                    continue  # beyond pySecDec's computed truncation order: do not treat as 0 +/- 0
                # AMFlow writes orders from its leading non-zero order on, so an order below a_top that
                # is absent from the AMFlow file is an AMFlow zero (e.g. a pole pySecDec finds but AMFlow lacks).
                a_val = a_values[k] if k in a_values else mpmath.mpc(0)
                if k in p_coeffs:
                    pv = p_coeffs[k]
                    p_val = p_values[k]
                    re_err, im_err = _error(pv, "re"), _error(pv, "im")
                else:
                    # Below pySecDec's leading pole (or omitted exact-zero order <= p_cap).
                    p_val = mpmath.mpc(0)
                    re_err, im_err = mpmath.mpf(0), mpmath.mpf(0)
                if not all(mpmath.isfinite(x) for x in (a_val.real, a_val.imag, p_val.real, p_val.imag, re_err, im_err)):
                    orders.append({
                        "eps_power": k,
                        "amflow_re": mpmath.nstr(a_val.real, 20),
                        "amflow_im": mpmath.nstr(a_val.imag, 20),
                        "pysecdec_re": mpmath.nstr(p_val.real, 12),
                        "pysecdec_im": mpmath.nstr(p_val.imag, 12),
                        "pysecdec_re_err": mpmath.nstr(re_err, 4),
                        "pysecdec_im_err": mpmath.nstr(im_err, 4),
                        "pysecdec_sigma": "nan",
                        "abs_diff": "nan",
                        "pull_sigma": "nan",
                        "verdict": "failed",
                    })
                    continue
                sigma = mpmath.hypot(re_err, im_err)
                re_diff = abs(a_val.real - p_val.real)
                im_diff = abs(a_val.imag - p_val.imag)
                diff = abs(a_val - p_val)
                re_floor = amflow_noise + mpmath.mpf(10) ** -10 * abs(a_val.real)
                im_floor = amflow_noise + mpmath.mpf(10) ** -10 * abs(a_val.imag)
                radius = bounds.get(k, 0) if bounds is not None else 0
                re_limit = sigma_tolerance * re_err + re_floor
                im_limit = sigma_tolerance * im_err + im_floor
                mag = max(abs(a_val), abs(p_val))
                ref_mag = mag if mag > amflow_noise else mpmath.mpf(1)
                if re_diff > re_limit + radius or im_diff > im_limit + radius:
                    verdict = "inconsistent"
                elif (re_diff + radius > re_limit or im_diff + radius > im_limit
                      or sigma > inconclusive_rel_error * ref_mag):
                    verdict = "inconclusive"
                else:
                    verdict = "consistent"
                pull_re = mpmath.mpf(0) if re_diff <= re_floor else (re_diff / re_err if re_err > 0 else mpmath.inf)
                pull_im = mpmath.mpf(0) if im_diff <= im_floor else (im_diff / im_err if im_err > 0 else mpmath.inf)
                pull = max(pull_re, pull_im)
                orders.append({
                    "eps_power": k,
                    "amflow_re": mpmath.nstr(a_val.real, 20),
                    "amflow_im": mpmath.nstr(a_val.imag, 20),
                    **({"amflow_abs_uncertainty": mpmath.nstr(radius, 6)} if bounds is not None else {}),
                    "pysecdec_re": mpmath.nstr(p_val.real, 12),
                    "pysecdec_im": mpmath.nstr(p_val.imag, 12),
                    "pysecdec_re_err": mpmath.nstr(re_err, 4),
                    "pysecdec_im_err": mpmath.nstr(im_err, 4),
                    "pysecdec_sigma": mpmath.nstr(sigma, 4),
                    "abs_diff": mpmath.nstr(diff, 4),
                    "pull_sigma": "inf" if pull == mpmath.inf else mpmath.nstr(pull, 4),
                    "verdict": verdict,
                })
        verdicts = {o["verdict"] for o in orders}
        if not orders:
            verdict = "failed"
        elif "inconsistent" in verdicts:
            verdict = "inconsistent"
        elif "failed" in verdicts:
            verdict = "failed"
        elif "inconclusive" in verdicts:
            verdict = "inconclusive"
        else:
            verdict = "consistent"
        entry_rep: dict[str, Any] = {**base, "verdict": verdict, "orders": orders}
        if skipped_higher:
            entry_rep["skipped_higher_orders"] = skipped_higher
        reports.append(entry_rep)

    all_v = [r["verdict"] for r in reports]
    if not all_v:
        overall = "failed"
    elif "inconsistent" in all_v:
        overall = "inconsistent"
    elif all(v == "consistent" for v in all_v):
        overall = "consistent"
    elif any(v in ("consistent", "inconclusive") for v in all_v):
        overall = "inconclusive"
    else:
        overall = "failed"
    return {"verdict": overall, "integrals": reports}


def compare_pysecdec_aux_files(
    *,
    workspace_dir: str | Path,
    numeric_path: str | Path | None = None,
    pysecdec_path: str | Path | None = None,
    sigma_tolerance: float = 5.0,
    output_report_path: str | Path | None = None,
) -> dict[str, Any]:
    """Compare AMFlow vs pySecDec files and write 06_report/pysecdec_aux_report.json."""
    ws = Path(workspace_dir).expanduser().resolve()
    n_path = validate_workspace_path(numeric_path or ws / "05_numeric" / "master_integrals_numeric.json", ws, write=False)
    p_path = validate_workspace_path(pysecdec_path or ws / "05_numeric" / PYSECDEC_SUBDIR / PYSECDEC_OUTPUT_NAME, ws, write=False)
    # Stale inputs skip the in-memory comparison but still produce a report.
    _validate_sigma_tolerance(sigma_tolerance)
    n_bytes, p_bytes = n_path.read_bytes(), p_path.read_bytes()
    from feynall_mcp.verifier import _read_evidence

    numeric_data, psd_data = _read_evidence(n_bytes), _read_evidence(p_bytes)
    if psd_data.get("stage") != "pysecdec_aux":
        raise ValueError(f"{p_path} is not a pySecDec auxiliary result (stage != 'pysecdec_aux')")

    n_sha = hashlib.sha256(n_bytes).hexdigest()
    recorded_sha = psd_data.get("amflow_numeric_sha256")
    if not recorded_sha:
        result = {"verdict": "stale", "integrals": [], "error": "pySecDec result has no amflow_numeric_sha256 provenance; regenerate it"}
    elif recorded_sha != n_sha:
        result = {"verdict": "stale", "integrals": [], "error": "pySecDec run was planned against a different AMFlow numeric file"}
    else:
        result = compare_amflow_pysecdec(numeric_data, psd_data, sigma_tolerance=sigma_tolerance)

    report = {
        "schema_version": "1.0",
        "role": "auxiliary_crosscheck",
        "scope": "AMFlow-only master integrals (no trustworthy analytic result)",
        "verdict": result["verdict"],
        # A stale/unbound report cannot vouch for the current AMFlow file, so it also blocks PASS.
        "blocks_pass": result["verdict"] in ("inconsistent", "stale"),
        "sigma_tolerance": sigma_tolerance,
        "integrals": result["integrals"],
        "note": "Auxiliary low-precision check; it can expose AMFlow setup/convention errors but never certifies digits.",
        "pysecdec_settings": {k: psd_data.get(k) for k in ("pysecdec_version", "contour_deformation", "epsrel", "kin_point", "msbar_factor_applied")},
        "provenance": {
            "comparison_version": _COMPARISON_VERSION,
            "numeric_source": normalize_posix_path(n_path),
            "pysecdec_source": normalize_posix_path(p_path),
            "numeric_sha256": n_sha,
            "pysecdec_sha256": hashlib.sha256(p_bytes).hexdigest(),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        },
    }
    if "error" in result:
        report["error"] = result["error"]
    report["binding"] = _aux_binding(report)
    out_p = validate_workspace_path(output_report_path or ws / "06_report" / PYSECDEC_REPORT_NAME, ws, write=True)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report["report_path"] = normalize_posix_path(out_p)
    return report


def load_current_aux_report(ws: Path, numeric_sha256: str | None) -> tuple[dict[str, Any], str | None]:
    """Return (report, invalidation_reason) for 06_report/pysecdec_aux_report.json if present."""
    path = ws / "06_report" / PYSECDEC_REPORT_NAME
    if not path.exists() and not path.is_symlink():
        return {}, None
    if not path.is_file() or not path.resolve().is_relative_to(ws.resolve()):
        return {}, "pysecdec_aux_report.json is not a file inside the workspace"
    try:
        report = _read_aux_json(path.read_bytes())
    except (OSError, ValueError) as exc:
        return {}, f"Cannot read pysecdec_aux_report.json: {exc}"
    prov = report.get("provenance")
    if not isinstance(prov, dict) or prov.get("comparison_version") != _COMPARISON_VERSION:
        return {}, "pysecdec_aux_report.json has a missing or incompatible comparison version"
    try:
        _validate_sigma_tolerance(report.get("sigma_tolerance"))
    except ValueError as exc:
        return {}, f"pysecdec_aux_report.json: {exc}"
    if report.get("binding") != _aux_binding(report):
        return {}, "pysecdec_aux_report.json binding does not match the decision, diagnostics or inputs"
    if numeric_sha256 is None or prov.get("numeric_sha256") != numeric_sha256:
        return {}, "pysecdec_aux_report.json does not match the current AMFlow numeric file"
    raw_src = prov.get("pysecdec_source")
    if raw_src:
        try:
            psd_src = validate_workspace_path(raw_src, ws, write=False)
        except Exception:
            return {}, "pysecdec_aux_report.json references a pySecDec source outside the workspace"
    else:
        psd_src = ws / "05_numeric" / PYSECDEC_SUBDIR / PYSECDEC_OUTPUT_NAME
    if not psd_src.is_file():
        return {}, "pysecdec_aux_report.json references a missing pySecDec result file"
    if prov.get("pysecdec_sha256") != _sha256(psd_src):
        return {}, "pysecdec_aux_report.json does not match the current pySecDec result file"
    return report, None


def find_gnu_make(search_path: str | None = None) -> tuple[str | None, str | None]:
    """Return (path, version_str) for GNU Make >= 4, preferring Homebrew gmake on macOS.

    If only an older make (such as macOS /usr/bin/make 3.81) is found, returns (None, version_str).
    """
    candidates: list[str] = []
    seen: set[str] = set()

    def _add(cand: str | None) -> None:
        if cand and cand not in seen and Path(cand).is_file():
            seen.add(cand)
            candidates.append(cand)

    _add(shutil.which("gmake", path=search_path))
    for fixed in (
        "/opt/homebrew/opt/make/libexec/gnubin/make",
        "/usr/local/opt/make/libexec/gnubin/make",
        "/opt/homebrew/bin/gmake",
        "/usr/local/bin/gmake",
    ):
        _add(fixed)
    _add(shutil.which("make", path=search_path))

    fallback_ver: str | None = None
    for cand in candidates:
        try:
            proc = subprocess.run([cand, "--version"], capture_output=True, text=True, timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired):
            continue
        lines = (proc.stdout or "").splitlines()
        first_line = lines[0] if lines else ""
        match = re.search(r"GNU Make\s+(\d+)(?:\.(\d+))?", first_line, flags=re.IGNORECASE)
        if not match:
            continue
        major = int(match.group(1))
        ver = f"{major}.{match.group(2)}" if match.group(2) else str(major)
        if major >= 4:
            return cand, ver
        if fallback_ver is None:
            fallback_ver = ver
    return None, fallback_ver


def resolve_pysecdec_python(profile_tools: Mapping[str, Any] | None = None) -> str | None:
    """Locate the interpreter that has pySecDec installed (profile > env > ~/.feynall venv)."""
    import os
    import platform

    from feynall_mcp.encoding import resolve_data_dir

    cand = (profile_tools or {}).get("pysecdec_python") or os.environ.get("FEYNALL_PYSECDEC_PYTHON", "").strip()
    if cand:
        return str(Path(cand).expanduser())
    venv = resolve_data_dir() / "venvs" / "pysecdec"
    exe = venv / ("Scripts/python.exe" if platform.system().lower() == "windows" else "bin/python")
    return str(exe) if exe.is_file() else None


def selection_summary(selection: Mapping[str, Any]) -> list[str]:
    return [f"{s['id']} ({s['reason']})" for s in selection.get("selected", [])]


__all__: Sequence[str] = (
    "AMFLOW_ONLY_REASONS",
    "PySecDecNotApplicable",
    "build_pysecdec_spec",
    "compare_amflow_pysecdec",
    "compare_pysecdec_aux_files",
    "find_gnu_make",
    "load_current_aux_report",
    "resolve_pysecdec_python",
    "sanitize_vector_name",
    "select_amflow_only_masters",
    "wl_to_sympy",
)
