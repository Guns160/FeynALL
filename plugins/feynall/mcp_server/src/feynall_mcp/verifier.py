"""High-precision mpmath analytic-vs-numeric verification engine and LaTeX/Markdown report exporter."""

from __future__ import annotations

import ast
import hashlib
import json
import math
import operator
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import mpmath

from feynall_mcp.conventions import dimension_base
from feynall_mcp.encoding import encode_wl_path, normalize_posix_path, validate_workspace_path


class ExpressionSecurityError(ValueError):
    """Raised when an analytic expression contains disallowed AST nodes or identifiers."""


_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}

_UNARY_OPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _as_exact_int(val: Any) -> int | None:
    """Return exact Python int if val represents a finite integer (int/mpf/mpc), else None."""
    if isinstance(val, bool):
        raise ExpressionSecurityError("Boolean literals are not permitted")
    if isinstance(val, int):
        return val
    if isinstance(val, mpmath.mpc):
        if val.imag != 0:
            return None
        val = val.real
    if isinstance(val, mpmath.mpf):
        if not mpmath.isfinite(val):
            return None
        i = int(val)
        if val == i:
            return i
    return None


def _wl_psi(n: Any, z: Any) -> Any:
    """Evaluate mpmath.psi(n, z) requiring an exact non-negative integer order n."""
    n_int = _as_exact_int(n)
    if n_int is None or n_int < 0:
        raise ValueError(f"PolyGamma/psi order n must be a non-negative integer, got {n!r}")
    return mpmath.psi(n_int, z)


def _wl_polygamma(*args: Any) -> Any:
    """Evaluate Wolfram PolyGamma[z] = psi(0, z) or PolyGamma[n, z] = psi(n, z)."""
    if len(args) == 1:
        return mpmath.psi(0, args[0])
    if len(args) == 2:
        return _wl_psi(args[0], args[1])
    raise TypeError(f"PolyGamma expects 1 or 2 arguments, got {len(args)}")


def _wl_harmonic(*args: Any) -> Any:
    """Evaluate Wolfram HarmonicNumber[n] or generalized HarmonicNumber[n, r] in arbitrary precision."""
    if len(args) == 1:
        return mpmath.harmonic(args[0])
    if len(args) == 2:
        n, r = args
        if r == 1:
            return mpmath.harmonic(n)
        n_int = _as_exact_int(n)
        if n_int is not None and 0 <= n_int <= 1024:
            if n_int == 0:
                return mpmath.mpf(0)
            with mpmath.extradps(15):
                return mpmath.fsum(mpmath.power(k, -r) for k in range(1, n_int + 1))
        with mpmath.extradps(15):
            return mpmath.zeta(r) - mpmath.zeta(r, n + 1)
    raise TypeError(f"HarmonicNumber expects 1 or 2 arguments, got {len(args)}")


def _wl_gamma(*args: Any) -> Any:
    """Evaluate Wolfram Gamma[z], upper incomplete Gamma[a, z], or generalized Gamma[a, z0, z1]."""
    if len(args) == 1:
        return mpmath.gamma(args[0])
    if len(args) == 2:
        return mpmath.gammainc(args[0], args[1])
    if len(args) == 3:
        return mpmath.gammainc(args[0], args[1], args[2])
    raise TypeError(f"Gamma expects 1 to 3 arguments, got {len(args)}")


def _wl_beta(*args: Any) -> Any:
    """Evaluate Wolfram Beta[a, b], incomplete Beta[z, a, b], or generalized Beta[z0, z1, a, b]."""
    if len(args) == 2:
        return mpmath.beta(args[0], args[1])
    if len(args) == 3:
        z, a, b = args
        return mpmath.betainc(a, b, 0, z)
    if len(args) == 4:
        z0, z1, a, b = args
        return mpmath.betainc(a, b, z0, z1)
    raise TypeError(f"Beta expects 2 to 4 arguments, got {len(args)}")


def _wl_atan2(y: Any, x: Any) -> Any:
    """Evaluate mpmath.atan2(y, x), unwrapping zero-imaginary mpc values from symbol evaluation."""
    if isinstance(y, mpmath.mpc) and y.imag == 0:
        y = y.real
    if isinstance(x, mpmath.mpc) and x.imag == 0:
        x = x.real
    return mpmath.atan2(y, x)


def _split_top_level_args(arg_str: str) -> list[str]:
    """Split a comma-separated argument string at nesting depth 0 (respecting [], (), {})."""
    args: list[str] = []
    depth = 0
    start = 0
    for idx, ch in enumerate(arg_str):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            args.append(arg_str[start:idx].strip())
            start = idx + 1
    tail = arg_str[start:].strip()
    if tail or args:
        args.append(tail)
    return args


def _build_safe_env(symbols: Mapping[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build whitelisted mpmath constants and functions for AST evaluation."""
    consts: dict[str, Any] = {
        "pi": mpmath.pi,
        "Pi": mpmath.pi,
        "euler": mpmath.euler,
        "EulerGamma": mpmath.euler,
        "catalan": mpmath.catalan,
        "Catalan": mpmath.catalan,
        "glaisher": mpmath.glaisher,
        "Glaisher": mpmath.glaisher,
        "e": mpmath.e,
        "j": mpmath.mpc(0, 1),
        "I": mpmath.mpc(0, 1),
    }
    if symbols:
        for k, v in symbols.items():
            if isinstance(v, (int, float)):
                consts[k] = mpmath.mpf(str(v))
            elif isinstance(v, complex):
                consts[k] = mpmath.mpc(str(v.real), str(v.imag))
            elif isinstance(v, str):
                # Allow simple rational strings like "1/3" or "-2"
                consts[k] = eval_mpmath_expr(v, dps=mpmath.mp.dps)
            else:
                consts[k] = mpmath.mpf(str(v))

    funcs: dict[str, Any] = {
        "zeta": mpmath.zeta,
        "Zeta": mpmath.zeta,
        "log": mpmath.log,
        "ln": mpmath.log,
        "Log": mpmath.log,
        "loggamma": mpmath.loggamma,
        "LogGamma": mpmath.loggamma,
        "exp": mpmath.exp,
        "Exp": mpmath.exp,
        "sqrt": mpmath.sqrt,
        "Sqrt": mpmath.sqrt,
        "polylog": mpmath.polylog,
        "PolyLog": mpmath.polylog,
        "psi": _wl_psi,
        "digamma": mpmath.digamma,
        "polygamma": _wl_polygamma,
        "PolyGamma": _wl_polygamma,
        "harmonic": _wl_harmonic,
        "HarmonicNumber": _wl_harmonic,
        "gamma": _wl_gamma,
        "Gamma": _wl_gamma,
        "beta": _wl_beta,
        "Beta": _wl_beta,
        "sin": mpmath.sin,
        "cos": mpmath.cos,
        "tan": mpmath.tan,
        "cot": mpmath.cot,
        "sec": mpmath.sec,
        "csc": mpmath.csc,
        "atan": mpmath.atan,
        "atan2": _wl_atan2,
        "asin": mpmath.asin,
        "acos": mpmath.acos,
        "sinh": mpmath.sinh,
        "cosh": mpmath.cosh,
        "tanh": mpmath.tanh,
        "asinh": mpmath.asinh,
        "acosh": mpmath.acosh,
        "atanh": mpmath.atanh,
        "abs": abs,
        "arg": mpmath.arg,
        "conj": mpmath.conj,
        "re": mpmath.re,
        "im": mpmath.im,
        "factorial": mpmath.factorial,
        "binomial": mpmath.binomial,
        "rf": mpmath.rf,
        "mpf": mpmath.mpf,
        "mpc": mpmath.mpc,
    }
    return consts, funcs


_WL_FUNC_MAP = {
    "Zeta": "zeta",
    "Log": "log",
    "LogGamma": "loggamma",
    "Sqrt": "sqrt",
    "PolyLog": "polylog",
    "PolyGamma": "psi",
    "HarmonicNumber": "harmonic",
    "Exp": "exp",
    "Sin": "sin",
    "Cos": "cos",
    "Tan": "tan",
    "Cot": "cot",
    "Sec": "sec",
    "Csc": "csc",
    "ArcSin": "asin",
    "ArcCos": "acos",
    "ArcTan": "atan",
    "Sinh": "sinh",
    "Cosh": "cosh",
    "Tanh": "tanh",
    "ArcSinh": "asinh",
    "ArcCosh": "acosh",
    "ArcTanh": "atanh",
    "Abs": "abs",
    "Arg": "arg",
    "Conjugate": "conj",
    "Re": "re",
    "Im": "im",
    "Gamma": "gamma",
    "Beta": "beta",
    "Factorial": "factorial",
    "Binomial": "binomial",
    "Pochhammer": "rf",
}

_WL_FUNC_PATTERN = re.compile(
    r"(?<![.\w])(" + "|".join(sorted(_WL_FUNC_MAP.keys(), key=len, reverse=True)) + r")\["
)


def normalize_wolfram_to_mpmath(expr: str) -> str:
    """Translate safe Mathematica InputForm math notation to Python/mpmath syntax before AST validation.

    Handles `^` -> `**`, `Pi` -> `pi`, `EulerGamma` -> `euler`, `Catalan` -> `catalan`,
    `Glaisher` -> `glaisher`, standalone `I` -> `j`, and whitelisted WL math functions such as
    `Zeta[3]` -> `zeta(3)`, `Zeta[s, a]` -> `zeta(s, a)`, `PolyLog[2, 1/2]` -> `polylog(2, 1/2)`,
    `PolyGamma[z]` -> `psi(0, z)`, `PolyGamma[n, z]` -> `psi(n, z)`,
    `HarmonicNumber[n]` -> `harmonic(n)`, `HarmonicNumber[n, r]` -> `harmonic(n, r)`,
    `Gamma[z]` -> `gamma(z)`, `LogGamma[z]` -> `loggamma(z)`, `Beta[a, b]` -> `beta(a, b)`,
    `Log[x]` -> `log(x)`, and `Sqrt[x]` -> `sqrt(x)`.
    """
    s = expr.strip()
    if not s:
        return s
    # Replace whitelisted WL function calls Name[...] -> name(...) (handles nested brackets iteratively)
    while True:
        m = _WL_FUNC_PATTERN.search(s)
        if not m:
            break
        start = m.start()
        open_idx = m.end() - 1
        depth = 0
        close_idx = -1
        for i in range(open_idx, len(s)):
            if s[i] == "[":
                depth += 1
            elif s[i] == "]":
                depth -= 1
                if depth == 0:
                    close_idx = i
                    break
        if close_idx == -1:
            break
        wl_name = m.group(1)
        inner = s[open_idx + 1 : close_idx]
        if wl_name == "PolyGamma":
            args = _split_top_level_args(inner)
            if len(args) == 1 and args[0]:
                replacement = f"psi(0, {args[0]})"
            elif len(args) == 2 and all(args):
                replacement = f"psi({args[0]}, {args[1]})"
            else:
                replacement = f"psi({inner})"
        elif wl_name == "ArcTan":
            args = _split_top_level_args(inner)
            if len(args) == 2 and all(args):
                replacement = f"atan2({args[1]}, {args[0]})"
            else:
                replacement = f"atan({inner})"
        elif wl_name == "Log":
            args = _split_top_level_args(inner)
            if len(args) == 2 and all(args):
                replacement = f"log({args[1]}, {args[0]})"
            else:
                replacement = f"log({inner})"
        else:
            py_name = _WL_FUNC_MAP[wl_name]
            replacement = f"{py_name}({inner})"
        s = s[:start] + replacement + s[close_idx + 1 :]

    # Replace ^ with ** for exponentiation
    s = s.replace("^", "**")
    # Replace standard WL constants as standalone identifiers (never attribute accesses like obj.Pi)
    s = re.sub(r"(?<![.\w])Pi\b", "pi", s)
    s = re.sub(r"(?<![.\w])EulerGamma\b", "euler", s)
    s = re.sub(r"(?<![.\w])Catalan\b", "catalan", s)
    s = re.sub(r"(?<![.\w])Glaisher\b", "glaisher", s)
    s = re.sub(r"(?<![.\w])I\b", "j", s)
    return s


def eval_mpmath_expr(
    expr: str,
    *,
    dps: int = 50,
    symbols: Mapping[str, Any] | None = None,
    allow_wolfram_syntax: bool = False,
) -> mpmath.mpc:
    """Safely evaluate a mathematical expression to arbitrary precision using an AST whitelist.

    NEVER calls Python eval(); rejects attribute access, comprehensions, lambdas, imports,
    and any identifier not in the mathematical whitelist or `symbols`.
    """
    if not isinstance(expr, str) or not expr.strip():
        raise ExpressionSecurityError("Expression must be a non-empty string")
    if len(expr) > 4096:
        raise ExpressionSecurityError("Expression exceeds maximum allowed length (4096 chars)")

    text = normalize_wolfram_to_mpmath(expr) if allow_wolfram_syntax else expr.strip()

    with mpmath.workdps(dps):
        try:
            tree = ast.parse(text, mode="eval")
        except SyntaxError as exc:
            raise ExpressionSecurityError(f"Invalid mathematical syntax in {expr!r}: {exc}") from exc

        consts, funcs = _build_safe_env(symbols)

        def _eval_node(node: ast.AST) -> Any:
            if isinstance(node, ast.Expression):
                return _eval_node(node.body)
            if isinstance(node, ast.Constant):
                if isinstance(node.value, bool):
                    raise ExpressionSecurityError("Boolean literals are not permitted")
                if isinstance(node.value, int):
                    return mpmath.mpf(node.value)
                if isinstance(node.value, (float, complex)):
                    # AST 的 value 已按双精度舍入；直接使用源文本中的有效数字。
                    literal = ast.get_source_segment(text, node).replace("_", "")
                    if isinstance(node.value, complex):
                        return mpmath.mpc(0, mpmath.mpf(literal[:-1]))
                    return mpmath.mpf(literal)
                if isinstance(node.value, str):
                    # Allow string literal inside mpf("...") only
                    return node.value
                raise ExpressionSecurityError(f"Unsupported constant type: {type(node.value).__name__}")
            if isinstance(node, ast.Name):
                if node.id in consts:
                    return consts[node.id]
                raise ExpressionSecurityError(f"Unknown or disallowed symbol: {node.id!r}")
            if isinstance(node, ast.UnaryOp):
                op_fn = _UNARY_OPS.get(type(node.op))
                if op_fn is None:
                    raise ExpressionSecurityError(f"Disallowed unary operator: {type(node.op).__name__}")
                operand = _eval_node(node.operand)
                if isinstance(operand, str):
                    raise ExpressionSecurityError("String operands are not allowed in unary operations")
                return op_fn(operand)
            if isinstance(node, ast.BinOp):
                op_fn = _BIN_OPS.get(type(node.op))
                if op_fn is None:
                    raise ExpressionSecurityError(f"Disallowed binary operator: {type(node.op).__name__}")
                left = _eval_node(node.left)
                right = _eval_node(node.right)
                if isinstance(left, str) or isinstance(right, str):
                    raise ExpressionSecurityError("String operands are not allowed in arithmetic")
                return op_fn(left, right)
            if isinstance(node, ast.Call):
                if not isinstance(node.func, ast.Name) or node.func.id not in funcs:
                    raise ExpressionSecurityError(
                        f"Disallowed function call: {ast.dump(node.func)}"
                    )
                if node.keywords:
                    raise ExpressionSecurityError("Keyword arguments are not permitted in math expressions")
                args = [_eval_node(a) for a in node.args]
                if node.func.id not in {"mpf", "mpc"} and any(isinstance(a, str) for a in args):
                    raise ExpressionSecurityError(
                        f"String arguments are only permitted in mpf()/mpc(), not {node.func.id}()"
                    )
                return funcs[node.func.id](*args)
            raise ExpressionSecurityError(f"Disallowed AST node: {type(node).__name__}")

        result = _eval_node(tree)
        if isinstance(result, str):
            raise ExpressionSecurityError("Top-level expression cannot evaluate to a string")
        return mpmath.mpc(result)


def apply_exp_euler_series_factor(
    coeffs: Mapping[int, mpmath.mpc],
    n_loops: int,
    *,
    sign: int = 1,
    max_order: int | None = None,
    dps: int = 50,
) -> dict[int, mpmath.mpc]:
    """Multiply a Laurent series in eps by sign * exp(n_loops * EulerGamma * eps) up to max_order."""
    if not coeffs:
        return {}
    min_k = min(coeffs)
    max_k = max(coeffs) if max_order is None else max_order

    with mpmath.workdps(dps):
        if n_loops == 0:
            return {k: mpmath.mpc(sign) * coeffs[k] for k in range(min_k, max_k + 1) if k in coeffs}
        c = mpmath.mpf(n_loops) * mpmath.euler
        exp_terms: dict[int, mpmath.mpf] = {}
        span = max(0, max_k - min_k)
        fact = mpmath.mpf(1)
        c_pow = mpmath.mpf(1)
        for m in range(span + 1):
            if m > 0:
                fact *= m
                c_pow *= c
            exp_terms[m] = c_pow / fact

        out: dict[int, mpmath.mpc] = {}
        sgn = mpmath.mpf(sign)
        for k in range(min_k, max_k + 1):
            acc = mpmath.mpc(0)
            for m, em in exp_terms.items():
                src = coeffs.get(k - m)
                if src is not None:
                    acc += src * em
            out[k] = sgn * acc
        return out


def _parse_measure_ratio(measure_ratio: str | None) -> tuple[int, int] | None:
    """Parse optional sign * exp(L*EulerGamma*eps) measure ratio multiplier.

    Returns (sign, n_loops) or None if identity/empty. Raises ValueError on unsupported expressions
    so callers never get a silently skipped transform.
    """
    if measure_ratio is None:
        return None
    s = measure_ratio.replace(" ", "")
    if s in ("", "1", "+1"):
        return None
    if s == "-1":
        return (-1, 0)
    m = re.match(
        r"^([+-]?)(?:1\*)?[Ee]xp[\[\(]([+-]?\d*)\*?(?:EulerGamma|euler)\*?eps[\]\)]$",
        s,
    )
    if m:
        sign = -1 if m.group(1) == "-" else 1
        coeff = m.group(2)
        if coeff in ("", "+"):
            n_loops = 1
        elif coeff == "-":
            n_loops = -1
        else:
            n_loops = int(coeff)
        return (sign, n_loops)
    raise ValueError(
        f"Unsupported measure_ratio {measure_ratio!r}. Expected '1', '-1', or "
        "'[+-]exp([+-]L*EulerGamma*eps)' (e.g. 'exp(2*EulerGamma*eps)' or '-exp(EulerGamma*eps)')."
    )


def _extract_numeric_series(entry: dict[str, Any], dps: int) -> dict[int, mpmath.mpc]:
    """Extract {eps_power: mpc} from either MasterIntegralsNumericSpec or PaperBenchmarkSpec entry."""
    raw = _normalize_int_keyed_map(entry.get("eps_coefficients") or {})
    return {k: _coerce_mpc(val, dps) for k, val in raw.items()}


def _absolute_uncertainty(
    n_item: Mapping[str, Any], series: Mapping[int, Any], dps: int,
) -> dict[int, mpmath.mpf] | None:
    """An interval estimate, if supplied, must cover exactly the numeric series."""
    if "eps_absolute_uncertainty" not in n_item:
        return None
    raw_bounds = _normalize_int_keyed_map(n_item["eps_absolute_uncertainty"])
    if raw_bounds.keys() != series.keys():
        raise ValueError("Incomplete uncertainty coverage")
    with mpmath.workdps(dps):
        bounds = {k: mpmath.mpf(str(v)) for k, v in raw_bounds.items()}
        if any(not mpmath.isfinite(r) or r < 0 for r in bounds.values()):
            raise ValueError("Non-finite or negative uncertainty")
    return bounds


def _analytic_expressions(entry: Mapping[str, Any]) -> dict[int, Any]:
    """Display exactly the expression map used for numerical evaluation."""
    raw = entry.get("eps_coefficients_symbolic") or entry.get("eps_coefficients_mpmath_expr") or {}
    return _normalize_int_keyed_map(raw)


def _extract_analytic_series(
    entry: dict[str, Any],
    kin_point: Mapping[str, Any],
    dps: int,
    target_digits: int,
) -> dict[int, mpmath.mpc]:
    """Check the same symbolic series used by the Wolfram assembly step."""
    def evaluate(expressions):
        return {
            k: eval_mpmath_expr(str(expr), dps=dps, symbols=kin_point, allow_wolfram_syntax=True)
            for k, expr in expressions.items()
        }

    with mpmath.workdps(dps):
        expressions = _analytic_expressions(entry)
        out = evaluate(expressions)
        if entry.get("eps_coefficients_symbolic") and entry.get("eps_coefficients_mpmath_expr"):
            alternate = _normalize_int_keyed_map(entry["eps_coefficients_mpmath_expr"])
            if alternate != expressions and not compare_series_order_by_order(
                out, evaluate(alternate), target_digits=target_digits, dps=dps,
            )["passed"]:
                raise ValueError("Conflicting symbolic and mpmath epsilon coefficients")
    return out


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject repeated literal keys before json.loads can discard evidence."""
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key: {key!r}")
        obj[key] = value
    return obj


class _DecimalToken(str):
    """Keep a JSON decimal's original digits distinct from a string identifier."""


def _read_evidence(raw: bytes) -> dict[str, Any]:
    """Keep decimal literals at input precision until mpmath evaluates them."""
    data = json.loads(raw, object_pairs_hook=_unique_json_object, parse_float=_DecimalToken)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def _binding(report: dict[str, Any], project: dict[str, Any]) -> str:
    params = {k: report.get(k) for k in ("kin_point", "measure_ratio_applied", "target_digits")}
    # A pre-upgrade PASS did not check point conflicts or project order coverage.
    params["comparison_policy"] = 2
    # A summary boolean alone cannot prove agreement. Bind the decision and
    # every order diagnostic as well as the inputs and calculation parameters.
    for key in ("passed", "checks", "integrals"):
        params[key] = report.get(key)
    params["conventions"] = project.get("conventions", {})
    params["project_kin_point"] = project.get("kin_point")
    params["project_target_order"] = project.get("target_max_eps_order")
    provenance = report.get("provenance", {})
    for key in ("analytic_sha256", "numeric_sha256"):
        params[key] = provenance.get(key)
    return hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()


def _consistent_metadata(key: str, *sources: Mapping[str, Any]) -> Any:
    """Collect explicit physical metadata, rejecting malformed or conflicting declarations."""
    result = None
    for source in sources:
        value = source.get(key)
        if value is None:
            continue
        if key == "family_id" and (type(value) is not str or not value.strip()):
            raise ValueError("Invalid family_id")
        if key == "msbar_factor_applied" and type(value) is not bool:
            raise ValueError("Invalid msbar_factor_applied flag")
        if key in ("loop_order", "D0"):
            if isinstance(value, str) and re.fullmatch(r"[+-]?[0-9]+", value):
                value = int(value)
            if type(value) is not int or (key == "loop_order" and value < 0):
                raise ValueError(f"Invalid {key}")
        if result is not None and result != value:
            raise ValueError(f"Conflicting {key}")
        result = value
    return result


def _evidence_dimension(*sources: Mapping[str, Any]) -> int | None:
    """Reconcile the engine base dimension with the convention printed on export."""
    declarations = []
    for source in sources:
        conventions = source.get("conventions", {})
        if not isinstance(conventions, Mapping):
            raise ValueError("Expected a conventions mapping")
        declarations.append({"D0": source.get("d0")})
        if "dimension" in conventions:
            declarations.append({"D0": dimension_base(conventions["dimension"])})
    value = _consistent_metadata("D0", *sources, *declarations)
    if value is not None and value <= 0:
        raise ValueError("Invalid D0")
    return value


def _check_conventions(
    analytic_data: Mapping[str, Any], a_item: Mapping[str, Any],
    numeric_data: Mapping[str, Any], n_item: Mapping[str, Any],
    ratio: tuple[int, int] | None,
) -> None:
    sources = analytic_data, a_item, numeric_data, n_item
    loops = _consistent_metadata("loop_order", *sources)
    a_msbar = _consistent_metadata("msbar_factor_applied", analytic_data, a_item)
    n_msbar = _consistent_metadata("msbar_factor_applied", numeric_data, n_item)
    if a_msbar is None or n_msbar is None:
        return
    # The multiplier acts on the numeric series. Its sign is independent
    # of the MS-bar exponent, which is +L for bare -> MS-bar and -L in reverse.
    exponent = ratio[1] if ratio else 0
    if loops is None:
        # Without a declared loop count only the direction can be checked.
        loops = abs(exponent) or 1
    expected = (int(a_msbar) - int(n_msbar)) * loops
    if exponent != expected:
        raise ValueError("Conflicting msbar_factor_applied flags or incompatible measure_ratio")


def _integral_index(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    entries = data.get("integrals", data.get("results"))
    if entries is None:  # 旧版的独立单积分对象，没有按位置匹配的歧义。
        entries = [{"id": "I1", **data}]
    if not isinstance(entries, list) or not entries:
        raise ValueError("Missing or empty integral list")
    indexed = {}
    for item in entries:
        if not isinstance(item, dict):
            raise ValueError("Invalid integral entry")
        iid = item.get("id")
        if type(iid) is not str or not iid.strip() or iid in indexed:
            raise ValueError(f"Missing or duplicate integral ID: {iid!r}")
        indices = item.get("indices")
        if "indices" in item and (
            not isinstance(indices, list) or not indices or any(type(x) is not int for x in indices)
        ):
            raise ValueError(f"Invalid integral indices for {iid}")
        family = _consistent_metadata("family_id", data, item)
        indexed[iid] = {**item, "family_id": family}
    return indexed


def _failed_comparison(reason: str) -> dict[str, Any]:
    return {"passed": False, "min_matching_digits": 0.0, "max_rel_err": "inf", "orders": [], "error": reason}


def _check_order_limits(series, *metadata: Mapping[str, Any], zero_tol=0) -> None:
    """Validate each source before adding any zeros to match the other series."""
    if not series:
        return
    for info in metadata:
        lead, cap = info.get("leading_order"), info.get("max_eps_order")
        if lead is not None:
            first = _exact_eps_order(lead)
            if first > max(series):
                raise ValueError("Declared leading_order exceeds available epsilon orders")
            if any(k < first and abs(v) > zero_tol for k, v in series.items()):
                raise ValueError("Nonzero coefficient below the declared leading_order")
        # A requested truncation can be lower than the data supplied. An explicit
        # maximum describing the actual result must bound all the returned orders.
        if cap is not None and max(series) > _exact_eps_order(cap):
            raise ValueError("Coefficient above the declared max_eps_order")


def _coverage_error(analytic, numeric, *metadata: Mapping[str, Any]) -> str | None:
    if not analytic or not numeric:
        return "Missing epsilon coefficients"
    if analytic.keys() != numeric.keys():
        return f"Unmatched epsilon orders: {sorted(analytic.keys() ^ numeric.keys())}"
    lo, hi = min(analytic), max(analytic)
    for info in metadata:
        lead = info.get("leading_order")
        if lead is not None:
            lo = min(lo, _exact_eps_order(lead))
        for key in ("order", "max_eps_order", "requested_max_eps_order", "target_max_eps_order"):
            val = info.get(key)
            if val is not None:
                hi = max(hi, _exact_eps_order(val))
    if len(analytic) != hi - lo + 1:
        return f"Incomplete epsilon series in [{lo}, {hi}]; provide explicit zeros"
    return None


def compare_series_order_by_order(
    analytic_series: Mapping[int, mpmath.mpc],
    numeric_series: Mapping[int, mpmath.mpc],
    *,
    target_digits: int = 15,
    dps: int = 50,
    zero_tol_exp: int = -12,
    absolute_uncertainty: Mapping[int, mpmath.mpf] | None = None,
) -> dict[str, Any]:
    """Compare two complex Laurent series order-by-order in eps."""
    if type(target_digits) is not int or target_digits < 1 or type(dps) is not int or dps < target_digits:
        raise ValueError("Precision must satisfy 1 <= target_digits <= dps")
    if any(type(k) is not int for series in (analytic_series, numeric_series, absolute_uncertainty or {}) for k in series):
        return _failed_comparison("Expected integer epsilon orders")
    error = _coverage_error(analytic_series, numeric_series)
    if error:
        return _failed_comparison(error)
    if absolute_uncertainty is not None and absolute_uncertainty.keys() != numeric_series.keys():
        return _failed_comparison("Incomplete uncertainty coverage")
    common_orders = sorted(analytic_series)

    orders_out: list[dict[str, Any]] = []
    min_digits = float(dps)
    max_rel = mpmath.mpf(0)
    all_passed = True

    with mpmath.workdps(dps):
        tol = mpmath.mpf(10) ** (-target_digits)
        zero_thresh = mpmath.mpf(10) ** zero_tol_exp

        for k in common_orders:
            a_val = mpmath.mpc(analytic_series[k])
            n_val = mpmath.mpc(numeric_series[k])
            bound = absolute_uncertainty[k] if absolute_uncertainty is not None else 0
            if not (mpmath.isfinite(a_val) and mpmath.isfinite(n_val) and mpmath.isfinite(bound)) or bound < 0:
                return _failed_comparison(f"Invalid value or uncertainty at eps^{k}")
            abs_err = abs(a_val - n_val) + bound
            scale = max(abs(a_val), abs(n_val))

            if scale < zero_thresh:
                rel_err = abs_err
                passed = abs_err <= tol
                digits = float(dps) if abs_err == 0 else max(0.0, float(-mpmath.log10(abs_err)))
            else:
                rel_err = abs_err / scale
                passed = rel_err <= tol
                digits = float(dps) if rel_err == 0 else max(0.0, float(-mpmath.log10(rel_err)))

            min_digits = min(min_digits, digits)
            if rel_err > max_rel:
                max_rel = rel_err
            if not passed:
                all_passed = False

            orders_out.append(
                {
                    "eps_power": k,
                    "analytic_re": mpmath.nstr(a_val.real, min(dps - 5, 35)),
                    "analytic_im": mpmath.nstr(a_val.imag, min(dps - 5, 35)),
                    "numeric_re": mpmath.nstr(n_val.real, min(dps - 5, 35)),
                    "numeric_im": mpmath.nstr(n_val.imag, min(dps - 5, 35)),
                    **({"numeric_uncertainty": mpmath.nstr(bound, 6)} if bound else {}),
                    "abs_err": mpmath.nstr(abs_err, 6),
                    "rel_err": mpmath.nstr(rel_err, 6),
                    "matching_digits": round(min(digits, float(dps)), 2),
                    "passed": bool(passed),
                }
            )

    return {
        "passed": all_passed,
        "min_matching_digits": round(min_digits, 2),
        "max_rel_err": mpmath.nstr(max_rel, 6),
        "orders": orders_out,
    }


def _validate_deepening_params(
    low_dps: int,
    high_dps: int,
    min_gain_digits: float,
    zero_tol_exp: int,
) -> None:
    if isinstance(low_dps, bool) or not isinstance(low_dps, int) or low_dps <= 0:
        raise ValueError(f"low_dps must be a positive integer, got {low_dps!r}")
    if isinstance(high_dps, bool) or not isinstance(high_dps, int) or high_dps <= low_dps:
        raise ValueError(f"high_dps ({high_dps!r}) must be an integer strictly greater than low_dps ({low_dps!r})")
    if (
        isinstance(min_gain_digits, bool)
        or not isinstance(min_gain_digits, (int, float))
        or not math.isfinite(min_gain_digits)
        or min_gain_digits <= 0
    ):
        raise ValueError(f"min_gain_digits must be a positive finite number, got {min_gain_digits!r}")
    if isinstance(zero_tol_exp, bool) or not isinstance(zero_tol_exp, int):
        raise ValueError(f"zero_tol_exp must be an integer, got {zero_tol_exp!r}")


def _coerce_mpc(val: Any, dps: int) -> mpmath.mpc:
    """Convert a numeric scalar, JSON {re, im} dict, or safe math expression into mpmath.mpc at `dps`."""
    if isinstance(val, bool):
        raise ValueError("Boolean values are not valid series coefficients")
    with mpmath.workdps(dps):
        if isinstance(val, mpmath.mpc):
            return val
        if isinstance(val, mpmath.mpf):
            return mpmath.mpc(val, 0)
        if isinstance(val, int):
            return mpmath.mpc(mpmath.mpf(val), 0)
        if isinstance(val, float):
            return mpmath.mpc(mpmath.mpf(repr(val)), 0)
        if isinstance(val, complex):
            return mpmath.mpc(mpmath.mpf(repr(val.real)), mpmath.mpf(repr(val.imag)))
        if isinstance(val, Mapping):
            if "re" not in val:
                raise ValueError("Missing numeric real component")
            re_raw = val["re"]
            im_raw = val.get("im", "0")
            if isinstance(re_raw, bool) or isinstance(im_raw, bool):
                raise ValueError("Boolean values are not valid complex components")
            return mpmath.mpc(mpmath.mpf(str(re_raw)), mpmath.mpf(str(im_raw)))
        if isinstance(val, str):
            s = val.strip()
            if not s:
                raise ValueError("Empty string coefficient")
            try:
                return mpmath.mpc(mpmath.mpf(s), 0)
            except ValueError:
                return eval_mpmath_expr(s, dps=dps, allow_wolfram_syntax=True)
        raise ValueError(f"Unsupported series coefficient type: {type(val).__name__}")


def _exact_eps_order(raw: Any) -> int:
    if type(raw) is int or (isinstance(raw, str) and re.fullmatch(r"[+-]?[0-9]+", raw)):
        return int(raw)
    raise ValueError(f"Invalid epsilon order key: {raw!r}")


def _normalize_int_keyed_map(mapping: Mapping[Any, Any]) -> dict[int, Any]:
    if not isinstance(mapping, Mapping):
        raise ValueError("Expected a mapping keyed by epsilon order")
    out: dict[int, Any] = {}
    for raw_k, v in mapping.items():
        k = _exact_eps_order(raw_k)
        if k in out:
            raise ValueError(f"Duplicate epsilon order key: {k}")
        out[k] = v
    return out


def _matching_digits_pair(
    a_val: mpmath.mpc,
    n_val: mpmath.mpc,
    *,
    cap_dps: int,
    zero_tol_exp: int,
) -> float | None:
    if not all(mpmath.isfinite(x) for x in (a_val.real, a_val.imag, n_val.real, n_val.imag)):
        return None
    abs_err = abs(a_val - n_val)
    scale = max(abs(a_val), abs(n_val))
    zero_thresh = mpmath.mpf(10) ** zero_tol_exp
    err = abs_err if scale < zero_thresh else abs_err / scale
    if err == 0:
        return float(cap_dps)
    return min(float(cap_dps), max(0.0, float(-mpmath.log10(err))))


def _is_pair_entry(val: Any) -> bool:
    if isinstance(val, (tuple, list)) and len(val) == 2:
        return True
    return isinstance(val, Mapping) and "analytic" in val and "numeric" in val


def _unpack_deepening_input(series: Any, eval_dps: int) -> tuple[str, Any, str | None]:
    """Classify deepening input as 'comparison', 'paired', or 'plain' and normalize values."""
    if isinstance(series, Mapping) and "orders" in series:
        if series.get("error"):
            return "comparison", {}, str(series["error"])
        raw_orders = series.get("orders")
        if not isinstance(raw_orders, Sequence) or not raw_orders:
            return "comparison", {}, "Missing per-order comparison entries"
        digits_map: dict[int, float] = {}
        for row in raw_orders:
            if not isinstance(row, Mapping) or "eps_power" not in row or "matching_digits" not in row:
                return "comparison", {}, "Malformed order entry in comparison report"
            k = _exact_eps_order(row["eps_power"])
            if isinstance(row["matching_digits"], bool):
                return "comparison", {}, f"Invalid matching digits at eps^{k}"
            d = float(row["matching_digits"])
            if k in digits_map or not math.isfinite(d) or d < 0:
                return "comparison", {}, f"Invalid or duplicate order diagnostics at eps^{k}"
            digits_map[k] = d
        return "comparison", digits_map, None

    if isinstance(series, tuple) and len(series) == 2 and isinstance(series[0], Mapping) and isinstance(series[1], Mapping):
        a_norm = _normalize_int_keyed_map(series[0])
        n_norm = _normalize_int_keyed_map(series[1])
        a_vals = {k: _coerce_mpc(v, eval_dps) for k, v in a_norm.items()}
        n_vals = {k: _coerce_mpc(v, eval_dps) for k, v in n_norm.items()}
        return "paired", (a_vals, n_vals), None

    if isinstance(series, Mapping):
        norm = _normalize_int_keyed_map(series)
        if not norm:
            return "plain", {}, "Missing epsilon coefficients"
        pair_flags = [_is_pair_entry(v) for v in norm.values()]
        if all(pair_flags):
            a_vals: dict[int, mpmath.mpc] = {}
            n_vals: dict[int, mpmath.mpc] = {}
            for k, v in norm.items():
                if isinstance(v, Mapping):
                    a_raw, n_raw = v["analytic"], v["numeric"]
                else:
                    a_raw, n_raw = v[0], v[1]
                a_vals[k] = _coerce_mpc(a_raw, eval_dps)
                n_vals[k] = _coerce_mpc(n_raw, eval_dps)
            return "paired", (a_vals, n_vals), None
        if any(pair_flags):
            raise ValueError("Mixed paired and scalar entries in precision deepening series")
        vals = {k: _coerce_mpc(v, eval_dps) for k, v in norm.items()}
        return "plain", vals, None

    raise ValueError(f"Unsupported series input for check_precision_deepening: {type(series).__name__}")


def check_precision_deepening(
    low_series: Any,
    high_series: Any,
    *,
    low_dps: int,
    high_dps: int,
    min_gain_digits: float = 5.0,
    zero_tol_exp: int = -12,
) -> dict[str, Any]:
    """Verify whether agreement deepens across two well-separated working precisions.

    Accepts paired inputs at ``low_dps`` and ``high_dps`` in any of three shapes:
    1. ``(analytic_series, numeric_series)`` 2-tuples of ``{eps_power: value}`` maps,
    2. ``{eps_power: (analytic_val, numeric_val)}`` (or ``{"analytic": ..., "numeric": ...}``) maps, or
    3. ``compare_series_order_by_order(...)`` report dicts containing ``orders``.

    For single-backend AMFlow-only checks without a candidate expression, two plain
    ``{eps_power: value}`` series are also accepted in ``two_run_consistency`` mode, which
    checks that ``low_series`` agrees with ``high_series`` to ``low_dps`` without claiming
    an unverified ``high_digits`` or ``digit_gain``.
    """
    _validate_deepening_params(low_dps, high_dps, min_gain_digits, zero_tol_exp)
    eval_dps = max(high_dps + 20, 60)

    low_kind, low_data, low_err = _unpack_deepening_input(low_series, eval_dps)
    high_kind, high_data, high_err = _unpack_deepening_input(high_series, eval_dps)
    if low_kind != high_kind:
        raise ValueError(f"Mismatched low_series ({low_kind}) and high_series ({high_kind}) input shapes")

    def _fail(reason: str, mode: str) -> dict[str, Any]:
        return {
            "passed": False,
            "stalled": True,
            "mode": mode,
            "low_dps": low_dps,
            "high_dps": high_dps,
            "min_gain_digits": float(min_gain_digits),
            "min_low_digits": 0.0,
            "min_high_digits": 0.0 if mode == "paired_deepening" else None,
            "min_digit_gain": 0.0 if mode == "paired_deepening" else None,
            "orders": [],
            "error": reason,
        }

    mode = "two_run_consistency" if low_kind == "plain" else "paired_deepening"
    if low_err:
        return _fail(low_err, mode)
    if high_err:
        return _fail(high_err, mode)

    if low_kind == "plain":
        err = _coverage_error(low_data, high_data)
        if err:
            return _fail(err, mode)
        orders_out: list[dict[str, Any]] = []
        min_agree = max(0.5, float(low_dps) - 1.0)
        with mpmath.workdps(eval_dps):
            for k in sorted(low_data):
                agree_d = _matching_digits_pair(
                    low_data[k],
                    high_data[k],
                    cap_dps=high_dps,
                    zero_tol_exp=zero_tol_exp,
                )
                if agree_d is None:
                    orders_out.append(
                        {
                            "eps_power": k,
                            "low_digits": 0.0,
                            "high_digits": None,
                            "digit_gain": None,
                            "agreement_digits": 0.0,
                            "stalled": True,
                            "passed": False,
                            "error": "Non-finite coefficient",
                        }
                    )
                    continue
                stalled = agree_d < min_agree
                orders_out.append(
                    {
                        "eps_power": k,
                        "low_digits": round(agree_d, 2),
                        "high_digits": None,
                        "digit_gain": None,
                        "agreement_digits": round(agree_d, 2),
                        "stalled": bool(stalled),
                        "passed": bool(not stalled),
                    }
                )
        all_passed = bool(orders_out) and all(o["passed"] for o in orders_out)
        any_stalled = any(o["stalled"] for o in orders_out)
        return {
            "passed": all_passed,
            "stalled": any_stalled,
            "mode": mode,
            "low_dps": low_dps,
            "high_dps": high_dps,
            "min_gain_digits": float(min_gain_digits),
            "min_low_digits": min(o["low_digits"] for o in orders_out),
            "min_high_digits": None,
            "min_digit_gain": None,
            "orders": orders_out,
            "note": "Two-run consistency verifies low_series against high_series only; supply paired analytic/numeric inputs to measure digit_gain.",
        }

    # Paired deepening mode ('paired' or 'comparison')
    if low_kind == "paired":
        a_low, n_low = low_data
        a_high, n_high = high_data
        for pair_err in (
            _coverage_error(a_low, n_low),
            _coverage_error(a_high, n_high),
            _coverage_error(a_low, a_high),
        ):
            if pair_err:
                return _fail(pair_err, mode)
        common_orders = sorted(a_low)
        with mpmath.workdps(eval_dps):
            low_digits_map: dict[int, float | None] = {
                k: _matching_digits_pair(a_low[k], n_low[k], cap_dps=high_dps, zero_tol_exp=zero_tol_exp)
                for k in common_orders
            }
            high_digits_map: dict[int, float | None] = {
                k: _matching_digits_pair(a_high[k], n_high[k], cap_dps=high_dps, zero_tol_exp=zero_tol_exp)
                for k in common_orders
            }
    else:
        cov_err = _coverage_error(low_data, high_data)
        if cov_err:
            return _fail(cov_err, mode)
        common_orders = sorted(low_data)
        low_digits_map = {k: min(float(high_dps), max(0.0, low_data[k])) for k in common_orders}
        high_digits_map = {k: min(float(high_dps), max(0.0, high_data[k])) for k in common_orders}

    orders_out = []
    non_exact_gains: list[float] = []
    for k in common_orders:
        low_d = low_digits_map[k]
        high_d = high_digits_map[k]
        if low_d is None or high_d is None:
            orders_out.append(
                {
                    "eps_power": k,
                    "low_digits": 0.0,
                    "high_digits": 0.0,
                    "digit_gain": 0.0,
                    "full_high_precision": False,
                    "stalled": True,
                    "passed": False,
                    "error": "Non-finite coefficient",
                }
            )
            non_exact_gains.append(0.0)
            continue
        gain = high_d - low_d
        both_full_high = (low_d >= high_dps - 0.5) and (high_d >= high_dps - 0.5)
        reached_targets = (low_d >= low_dps - 0.5) and (high_d >= high_dps - 0.5)
        deepened = gain >= min_gain_digits
        stalled = not (deepened or both_full_high or reached_targets)
        passed = not stalled
        gain_rounded = round(gain, 2)
        if not both_full_high:
            non_exact_gains.append(gain_rounded)
        orders_out.append(
            {
                "eps_power": k,
                "low_digits": round(low_d, 2),
                "high_digits": round(high_d, 2),
                "digit_gain": gain_rounded,
                "full_high_precision": bool(both_full_high),
                "stalled": bool(stalled),
                "passed": bool(passed),
            }
        )

    all_passed = bool(orders_out) and all(o["passed"] for o in orders_out)
    any_stalled = any(o["stalled"] for o in orders_out)
    min_gain = min(non_exact_gains) if non_exact_gains else min(o["digit_gain"] for o in orders_out)
    return {
        "passed": all_passed,
        "stalled": any_stalled,
        "mode": mode,
        "low_dps": low_dps,
        "high_dps": high_dps,
        "min_gain_digits": float(min_gain_digits),
        "min_low_digits": min(o["low_digits"] for o in orders_out),
        "min_high_digits": min(o["high_digits"] for o in orders_out),
        "min_digit_gain": min_gain,
        "orders": orders_out,
    }


def check_candidate_precision_deepening(
    analytic_expr_map: Mapping[int | str, str],
    low_numeric_series: Mapping[int | str, Any],
    high_numeric_series: Mapping[int | str, Any],
    *,
    kin_point: Mapping[str, Any] | None = None,
    low_dps: int = 20,
    high_dps: int = 40,
    min_gain_digits: float = 5.0,
    zero_tol_exp: int = -12,
) -> dict[str, Any]:
    """Evaluate a symbolic candidate series against low- and high-precision numeric series.

    True identities deepen in matching digits from ``low_dps`` to ``high_dps`` (or match
    exactly to full ``high_dps``); truncated or overfitted PSLQ candidates stall at a fixed
    digit floor and fail with ``stalled=True`` and ``passed=False``.
    """
    _validate_deepening_params(low_dps, high_dps, min_gain_digits, zero_tol_exp)
    eval_dps = max(high_dps + 20, 60)
    expr_norm = _normalize_int_keyed_map(analytic_expr_map)
    analytic_vals: dict[int, mpmath.mpc] = {}
    with mpmath.workdps(eval_dps):
        for k, expr in expr_norm.items():
            analytic_vals[k] = eval_mpmath_expr(
                str(expr),
                dps=eval_dps,
                symbols=kin_point,
                allow_wolfram_syntax=True,
            )
    return check_precision_deepening(
        (analytic_vals, low_numeric_series),
        (analytic_vals, high_numeric_series),
        low_dps=low_dps,
        high_dps=high_dps,
        min_gain_digits=min_gain_digits,
        zero_tol_exp=zero_tol_exp,
    )


def _merge_kin_points(*points: Mapping[str, Any] | None, dps: int = 50) -> dict[str, Any]:
    """Fill missing parameters without allowing one source to relabel another's point."""
    merged: dict[str, Any] = {}
    values: dict[str, mpmath.mpc] = {}
    with mpmath.workdps(dps):
        for point in points:
            if point is None:
                continue
            if not isinstance(point, Mapping):
                raise ValueError("kin_point must be a parameter mapping")
            for name, raw in point.items():
                value = _coerce_mpc(raw, dps)
                if not mpmath.isfinite(value):
                    raise ValueError(f"Non-finite kin_point parameter {name!r}")
                if name in values and value != values[name]:
                    raise ValueError(f"Conflicting kin_point parameter {name!r}")
                values[name] = value
                merged.setdefault(name, raw)
    return merged


def compare_numeric_files(
    analytic_path: str | Path,
    numeric_path: str | Path,
    *,
    kin_point: Mapping[str, Any] | None = None,
    target_digits: int = 15,
    measure_ratio: str | None = None,
    workspace_dir: str | Path | None = None,
    output_report_path: str | Path | None = None,
) -> dict[str, Any]:
    """Compare analytic and numeric JSON files and emit verification_report.json."""
    if type(target_digits) is not int or target_digits < 1:
        raise ValueError("target_digits must be a positive integer")
    a_path = Path(analytic_path)
    n_path = Path(numeric_path)
    if workspace_dir is not None:
        a_path = validate_workspace_path(a_path, workspace_dir, write=False)
        n_path = validate_workspace_path(n_path, workspace_dir, write=False)

    # 摘要必须与实际参与比较的字节一致，避免文件在计算中被替换。
    a_bytes, n_bytes = a_path.read_bytes(), n_path.read_bytes()
    if workspace_dir:
        proj_path = Path(workspace_dir).expanduser() / "project.json"
    elif a_path.resolve().parent.name == "05_analytic":
        proj_path = a_path.resolve().parent.parent / "project.json"
    elif output_report_path is not None and Path(output_report_path).expanduser().resolve().parent.name == "06_report":
        proj_path = Path(output_report_path).expanduser().resolve().parent.parent / "project.json"
    else:
        proj_path = None
    proj: dict[str, Any] = {}
    dps = max(target_digits + 25, 50)
    kp = dict(kin_point or {})
    parsed_ratio = _parse_measure_ratio(measure_ratio)
    integral_reports: list[dict[str, Any]] = []
    checked_d0 = None
    try:
        if proj_path and proj_path.is_file():
            proj = _read_evidence(proj_path.read_bytes())
        analytic_data = _read_evidence(a_bytes)
        numeric_data = _read_evidence(n_bytes)
        if analytic_data == numeric_data:
            raise ValueError("Analytic and numeric evidence must be distinct")
        analytic = _integral_index(analytic_data)
        numeric = _integral_index(numeric_data)
        checked_d0 = _evidence_dimension(
            {"conventions": proj.get("conventions", {})}, analytic_data, numeric_data,
            *analytic.values(), *numeric.values(),
        )
        kp = _merge_kin_points(
            numeric_data.get("kin_point"), analytic_data.get("kin_point"), kp, proj.get("kin_point"), dps=dps,
        )
    except (TypeError, ValueError, ArithmeticError) as exc:
        integral_reports.append({"integral_id": "batch", **_failed_comparison(str(exc))})
        analytic = numeric = {}

    for iid in dict.fromkeys([*analytic, *numeric]):
        a_item, n_item = analytic.get(iid), numeric.get(iid)
        if not a_item or not n_item or any(a_item.get(k) != n_item.get(k) for k in ("family_id", "indices")):
            integral_reports.append({"integral_id": iid, **_failed_comparison("Missing or conflicting integral identity")})
            continue
        try:
            _check_conventions(analytic_data, a_item, numeric_data, n_item, parsed_ratio)
            eff_kp = _merge_kin_points(n_item.get("kin_point"), a_item.get("kin_point"), kp, dps=dps)
            a_series = _extract_analytic_series(a_item, eff_kp, dps, target_digits)
            n_series = _extract_numeric_series(n_item, dps)
            bounds = _absolute_uncertainty(n_item, n_series, dps)
            with mpmath.workdps(dps):
                zero_tol = mpmath.mpf(10) ** (-target_digits)
                _check_order_limits(a_series, analytic_data, a_item)
                _check_order_limits(n_series, numeric_data, n_item, zero_tol=zero_tol)
        except (TypeError, ValueError, ArithmeticError) as exc:
            integral_reports.append({"integral_id": iid, **_failed_comparison(str(exc))})
            continue
        # AMFlow routinely emits spurious leading poles down to -2*L with ~0 (~1e-35) noise,
        # while SubTropica starts at the exact leading pole. Pad analytic with exact 0 strictly
        # below min(a_series) ONLY when every extra leading numeric order is zero within tol.
        if a_series and n_series and not (a_series.keys() - n_series.keys()):
            extra_num = n_series.keys() - a_series.keys()
            min_a = min(a_series)
            if extra_num and all(k < min_a for k in extra_num):
                with mpmath.workdps(dps):
                    if all(abs(mpmath.mpc(n_series[k])) <= zero_tol for k in extra_num):
                        a_series = {**{k: mpmath.mpc(0) for k in extra_num}, **a_series}
        try:
            error = _coverage_error(
                a_series, n_series, analytic_data, numeric_data, a_item, n_item,
                {"target_max_eps_order": proj.get("target_max_eps_order")},
            )
        except ValueError as exc:
            error = str(exc)
        if error:
            integral_reports.append({"integral_id": iid, **_failed_comparison(error)})
            continue
        if parsed_ratio is not None:
            ratio_sign, ratio_loops = parsed_ratio
            if bounds is not None:
                propagated = apply_exp_euler_series_factor(bounds, abs(ratio_loops), dps=dps)
                bounds = {k: v.real for k, v in propagated.items()}
            n_series = apply_exp_euler_series_factor(n_series, ratio_loops, sign=ratio_sign, dps=dps)
        comp = compare_series_order_by_order(
            a_series, n_series, target_digits=target_digits, dps=dps, absolute_uncertainty=bounds,
        )
        integral_reports.append({"integral_id": iid, **comp})
    overall_pass = bool(integral_reports) and all(r["passed"] for r in integral_reports)

    report: dict[str, Any] = {
        "schema_version": "1.0",
        "passed": overall_pass,
        "target_digits": target_digits,
        "kin_point": kp,
        "measure_ratio_applied": measure_ratio,
        "integrals": integral_reports,
        "checks": {
            "analytic_vs_numeric_match": overall_pass,
            **({"D0": checked_d0} if checked_d0 is not None else {}),
            "evaluated_dps": dps,
        },
        "provenance": {
            "analytic_source": normalize_posix_path(a_path),
            "numeric_source": normalize_posix_path(n_path),
            "analytic_sha256": hashlib.sha256(a_bytes).hexdigest(),
            "numeric_sha256": hashlib.sha256(n_bytes).hexdigest(),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        },
    }
    report["provenance"]["binding"] = _binding(report, proj)

    if output_report_path is not None:
        out_p = Path(output_report_path)
        if workspace_dir is not None:
            out_p = validate_workspace_path(out_p, workspace_dir, write=True)
    elif workspace_dir is not None:
        out_p = validate_workspace_path(Path(workspace_dir) / "06_report" / "verification_report.json", workspace_dir, write=True)
    else:
        out_p = a_path.parent / "verification_report.json"

    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report["report_path"] = normalize_posix_path(out_p)
    return report


def export_calculation_report(
    workspace_dir: str | Path,
    *,
    formats: Sequence[str] = ("latex", "markdown", "mathematica_bundle"),
    include_diagrams: bool = True,
) -> dict[str, Any]:
    """Compile workspace artifacts into LaTeX, Markdown, and a reproducible Mathematica master script."""
    ws = Path(workspace_dir).expanduser().resolve()
    report_dir = validate_workspace_path(ws / "06_report", ws, write=True)
    report_dir.mkdir(parents=True, exist_ok=True)

    invalidation_reasons: list[str] = []
    proj: dict[str, Any] = {}
    proj_file = ws / "project.json"
    if proj_file.exists():
        try:
            proj = _read_evidence(proj_file.read_bytes())
        except ValueError as exc:
            invalidation_reasons.append(f"Invalid project.json: {exc}")

    verif: dict[str, Any] = {}
    verif_file = report_dir / "verification_report.json"
    if verif_file.exists():
        try:
            candidate = json.loads(verif_file.read_bytes(), object_pairs_hook=_unique_json_object)
            if (not isinstance(candidate, dict) or type(candidate.get("passed")) is not bool
                    or not isinstance(candidate.get("provenance"), dict)
                    or not isinstance(candidate.get("integrals"), list) or not candidate["integrals"]):
                raise ValueError("Missing or invalid comparison diagnostics")
            verif = candidate
        except (ValueError, OSError) as exc:
            invalidation_reasons.append(f"verification_report.json is incomplete: {exc}")

    analytic_terms: dict[str, dict[int, Any]] = {}
    digests = {}
    input_digests = {}
    for kind in ("analytic", "numeric"):
        folder = ws / f"05_{kind}"
        for cand in (folder / f"master_integrals_{kind}.json", folder / "summary.json"):
            if cand.is_file():
                raw = cand.read_bytes()
                digests[kind + "_sha256"] = hashlib.sha256(raw).hexdigest()
                input_digests[cand.relative_to(ws).as_posix()] = digests[kind + "_sha256"]
                if kind == "analytic":
                    try:
                        entries = _integral_index(_read_evidence(raw))
                        analytic_terms = {iid: _analytic_expressions(item) for iid, item in entries.items()}
                    except ValueError as exc:
                        invalidation_reasons.append(f"Invalid {cand.name}: {exc}")
                break
    provenance = verif.get("provenance", {})
    if verif:
        if len(digests) != 2 or any(provenance.get(k) != v for k, v in digests.items()):
            invalidation_reasons.append("verification_report.json does not match current analytic/numeric input digests")
            verif = {}
        elif provenance.get("binding") != _binding(verif, proj):
            invalidation_reasons.append("verification_report.json provenance binding does not match current project.json/report parameters")
            verif = {}
    comparison_disagrees = any(
        item.get("passed") is False and not item.get("error") for item in verif.get("integrals", [])
    )
    if verif and any(item.get("error") for item in verif["integrals"]):
        invalidation_reasons.append("verification_report.json has incomplete or invalid comparison inputs")
    status = "PASS" if verif.get("passed") is True and not invalidation_reasons else "PENDING/CHECK"

    ibp: dict[str, Any] = {}
    ibp_file = ws / "04_ibp" / "ibp_reduction.json"
    if ibp_file.exists():
        raw = ibp_file.read_bytes()
        ibp = json.loads(raw)
        digests["ibp_sha256"] = hashlib.sha256(raw).hexdigest()
        input_digests[ibp_file.relative_to(ws).as_posix()] = digests["ibp_sha256"]
    assembly = {}
    assembly_file = report_dir / "assembled_summary.json"
    if assembly_file.is_file():
        data = json.loads(assembly_file.read_bytes())
        amp_tex = data.get("assembled_amplitude_tex")
        if len(digests) == 3 and data.get("input_sha256") == digests and isinstance(amp_tex, str) and amp_tex.strip():
            assembly = data
        else:
            invalidation_reasons.append("assembled_summary.json is stale or missing assembled_amplitude_tex")
            status = "PENDING/CHECK"
            verif = {}

    # Optional pySecDec cross-check of AMFlow-only masters: auxiliary, never upgrades the status.
    from feynall_mcp.pysecdec_aux import load_current_aux_report

    aux_report, aux_invalid = load_current_aux_report(ws, digests.get("numeric_sha256"))
    if aux_invalid:
        invalidation_reasons.append(aux_invalid)
    auxiliary_status = aux_report.get("verdict", "stale" if aux_invalid else "not_run")
    if auxiliary_status == "inconsistent":
        invalidation_reasons.append("pySecDec auxiliary check disagrees with AMFlow for an AMFlow-only master; status cannot be PASS")
        status = "PENDING/CHECK"
    elif aux_invalid or auxiliary_status == "stale" or aux_report.get("blocks_pass"):
        # A report that exists but no longer matches the current inputs cannot be ignored: re-run
        # compare_pysecdec_aux (or remove the auxiliary report deliberately) before PASS is possible.
        if not aux_invalid:
            invalidation_reasons.append(
                aux_report.get("error") or "pySecDec auxiliary run was planned against a different AMFlow numeric file"
            )
        invalidation_reasons.append("pySecDec auxiliary report is stale; re-run compare_pysecdec_aux before PASS")
        status = "PENDING/CHECK"

    # Optional physical invariant checks (Ward identity / GaugeXi cancellation): blocks PASS if failed or stale.
    try:
        from feynall_mcp.physics_checks import load_current_invariants_report
    except ImportError as exc:
        inv_report, inv_invalid = {}, None
        if (report_dir / "physics_invariants.json").exists():
            inv_invalid = f"Cannot validate physics_invariants.json: {exc}"
    else:
        inv_report, inv_invalid = load_current_invariants_report(ws, expected_digests=input_digests)

    invariants_status = "stale" if inv_invalid else str(inv_report.get("verdict", "not_run"))
    if inv_invalid:
        invalidation_reasons.append(inv_invalid)
        status = "PENDING/CHECK"
    elif invariants_status == "failed" or inv_report.get("blocks_pass"):
        invalidation_reasons.append(
            inv_report.get("error")
            or "physics_invariants.json reported a failed physical invariant check; status cannot be PASS"
        )
        status = "PENDING/CHECK"

    if status == "PASS":
        verification_tier = "DUAL_BACKEND_VERIFIED"
    elif (
        comparison_disagrees
        or auxiliary_status == "inconsistent"
        or invariants_status == "failed"
    ):
        verification_tier = "BLOCKED_DISAGREEMENT"
    elif invalidation_reasons:
        verification_tier = "STALE_OR_INCOMPLETE"
    elif "numeric_sha256" in digests and auxiliary_status == "consistent":
        verification_tier = "AMFLOW_AUX_CONSISTENT"
    else:
        verification_tier = "SINGLE_BACKEND_UNVERIFIED"

    project_name = proj.get("project_name", ws.name)
    raw_conventions = proj.get("conventions")
    conventions = dict(raw_conventions) if isinstance(raw_conventions, dict) else {}
    if (d0 := verif.get("checks", {}).get("D0")) is not None:
        conventions.setdefault("dimension", f"{d0} - 2*eps")
    output_files: list[str] = []
    latex_snippet = ""
    reproduce_script_path = ""

    # Discover stage .wl scripts for reproducibility bundle
    stage_scripts = sorted(
        normalize_posix_path(p)
        for p in ws.glob("*/*.wl")
        if p.name != "reproduce_in_mathematica.wl"
    )
    diagrams = sorted(normalize_posix_path(p) for p in (ws / "02_diagrams").glob("*.png")) if (include_diagrams and (ws / "02_diagrams").exists()) else []

    if "latex" in formats:
        lines = [
            f"% FeynALL Loop Calculation Report: {project_name} (master integrals: {status})",
            f"% Verification tier: {verification_tier}",
            f"% Generated: {datetime.now(timezone.utc).isoformat()}",
            f"% Conventions: metric={conventions.get('metric', '+---')}, d={conventions.get('dimension', '4 - 2*eps')}, measure={conventions.get('loop_measure_target', 'MSbar')}",
            "\\begin{align}",
        ]
        header_len = len(lines)
        if assembly:
            lines.append(r"  \mathcal{A} &= " + assembly["assembled_amplitude_tex"] + r" \\")
        for iid, coeffs in analytic_terms.items():
            if coeffs:
                terms = []
                for pwr, expr in sorted(coeffs.items()):
                    if pwr == 0:
                        terms.append(f"{expr}")
                    elif pwr == -1:
                        terms.append(f"\\frac{{{expr}}}{{\\epsilon}}")
                    elif pwr < -1:
                        terms.append(f"\\frac{{{expr}}}{{\\epsilon^{{{abs(pwr)}}}}}")
                    else:
                        terms.append(f"({expr})\\,\\epsilon^{{{pwr}}}")
                lines.append(f"  {iid} &= " + " + ".join(terms) + " + \\mathcal{O}(\\epsilon) \\\\")
        if len(lines) == header_len:
            lines.append("  % No master integral entries found yet in 05_analytic/master_integrals_analytic.json")
        lines.append("\\end{align}")
        latex_snippet = "\n".join(lines) + "\n"
        tex_path = report_dir / f"{project_name}_result.tex"
        tex_path.write_text(latex_snippet, encoding="utf-8")
        output_files.append(normalize_posix_path(tex_path))

    if "markdown" in formats:
        md_lines = [
            f"# FeynALL Calculation Report: `{project_name}`",
            "",
            f"- **Workspace**: `{normalize_posix_path(ws)}`",
            f"- **Conventions**: metric `{conventions.get('metric', '+---')}`, dimension `{conventions.get('dimension', '4 - 2*eps')}`, measure `{conventions.get('loop_measure_target', 'MSbar')}`",
            f"- **Verification Status**: `{status}`",
            f"- **Verification Tier**: `{verification_tier}`",
            "",
        ]
        if invalidation_reasons:
            md_lines += [f"- **Invalidation Note**: {'; '.join(invalidation_reasons)}", ""]
        if assembly:
            md_lines += ["## Assembled amplitude", "", f"$\\mathcal{{A}} = {assembly['assembled_amplitude_tex']}$", ""]
        if ibp:
            md_lines += [
                "## IBP Reduction",
                f"- Backend: `{ibp.get('backend', {})}`",
                f"- Masters: `{len(ibp.get('master_integrals', []))}`",
                "",
            ]
        if verif.get("integrals"):
            md_lines += [
                "## Analytic vs Numeric Cross-Check",
                "",
                "| Integral | Order | Analytic (Re) | Numeric (Re) | Rel Err | Matching Digits | Pass |",
                "|---|---:|---:|---:|---:|---:|:---:|",
            ]
            for ir in verif["integrals"]:
                for o in ir.get("orders", []):
                    md_lines.append(
                        f"| `{ir['integral_id']}` | `eps^{o['eps_power']}` | `{o['analytic_re']}` | `{o['numeric_re']}` | `{o['rel_err']}` | `{o['matching_digits']}` | `{'PASS' if o['passed'] else 'FAIL'}` |"
                    )
            md_lines.append("")
        if aux_report.get("integrals"):
            md_lines += [
                "## AMFlow-only masters: pySecDec auxiliary check",
                "",
                f"Overall: `{auxiliary_status}` (auxiliary, low precision; never certifies digits). "
                f"Tolerance: {aux_report.get('sigma_tolerance')} sigma of the pySecDec error estimate.",
                "",
                "| Integral | Reason | Order | AMFlow (Re, Im) | pySecDec (Re, Im) | sigma | Pull | Verdict |",
                "|---|---|---:|---:|---:|---:|---:|:---:|",
            ]
            for ir in aux_report["integrals"]:
                if not ir.get("orders"):
                    md_lines.append(f"| `{ir.get('integral_id')}` | `{ir.get('reason')}` | - | - | - | - | - | `{ir.get('verdict')}` |")
                for o in ir.get("orders", []):
                    md_lines.append(
                        f"| `{ir.get('integral_id')}` | `{ir.get('reason')}` | `eps^{o['eps_power']}` | "
                        f"`{o['amflow_re']}, {o['amflow_im']}` | `{o['pysecdec_re']}, {o['pysecdec_im']}` | "
                        f"`{o['pysecdec_sigma']}` | `{o['pull_sigma']}` | `{o['verdict']}` |"
                    )
            md_lines.append("")
        inv_checks = inv_report.get("checks")
        if inv_checks:
            gamma5_count = inv_report.get("gamma5_4d_trace_count")
            summary_parts = [f"Overall: `{invariants_status}`."]
            if gamma5_count is not None:
                summary_parts.append(f"4D `gamma5` trace count: `{gamma5_count}`.")
            md_lines += [
                "## Physical Invariant Checks",
                "",
                " ".join(summary_parts),
                "",
                "| Check | Status | Details |",
                "|---|:---:|---|",
            ]
            if isinstance(inv_checks, Mapping):
                inv_items = [(str(k), v) for k, v in inv_checks.items()]
            elif isinstance(inv_checks, Sequence) and not isinstance(inv_checks, (str, bytes)):
                inv_items = [
                    (
                        str(item.get("name", f"check_{idx}") if isinstance(item, Mapping) else f"check_{idx}"),
                        item,
                    )
                    for idx, item in enumerate(inv_checks)
                ]
            else:
                inv_items = []
            for check_name, check_val in inv_items:
                if isinstance(check_val, Mapping):
                    c_status = str(check_val.get("status", check_val.get("verdict", "unknown")))
                    detail = (
                        check_val.get("reason")
                        or check_val.get("detail")
                        or check_val.get("summary")
                        or check_val.get("error")
                        or ""
                    )
                    if not detail:
                        extras = [
                            f"{ek}={ev}"
                            for ek, ev in check_val.items()
                            if ek not in ("status", "verdict", "name")
                            and isinstance(ev, (str, int, float, bool))
                        ]
                        detail = ", ".join(extras[:4]) if extras else "-"
                else:
                    c_status = str(check_val)
                    detail = "-"
                safe_detail = str(detail).replace("\n", " ").replace("|", "\\|")
                md_lines.append(f"| `{check_name}` | `{c_status}` | {safe_detail} |")
            md_lines.append("")
        if diagrams:
            md_lines += ["## Diagrams", ""] + [f"- `{d}`" for d in diagrams] + [""]
        if stage_scripts:
            md_lines += ["## Reproducible Mathematica Scripts", ""] + [f"- `{s}`" for s in stage_scripts] + [""]

        md_path = report_dir / f"{project_name}_report.md"
        md_path.write_text("\n".join(md_lines), encoding="utf-8")
        output_files.append(normalize_posix_path(md_path))

    if "mathematica_bundle" in formats:
        wl_lines = [
            '$CharacterEncoding = "UTF-8";',
            f"(* FeynALL Master Reproducibility Script: {project_name} *)",
            f"(* Generated UTC: {datetime.now(timezone.utc).isoformat()} *)",
            "(* Open and evaluate in Wolfram Mathematica GUI or via wolframscript -file *)",
            "",
            "stageScripts = {",
        ]
        for idx, s in enumerate(stage_scripts):
            comma = "," if idx < len(stage_scripts) - 1 else ""
            wl_lines.append(f"  {encode_wl_path(s, quote=True)}{comma}")
        wl_lines += [
            "};",
            "",
            'Do[Print["=== Running: ", f, " ==="]; Get[f], {f, stageScripts}];',
            'Print["=== FeynALL reproduction complete ==="];',
        ]
        master_wl = ws / "reproduce_in_mathematica.wl"
        master_wl.write_text("\n".join(wl_lines) + "\n", encoding="utf-8")
        reproduce_script_path = normalize_posix_path(master_wl)
        output_files.append(reproduce_script_path)

    return {
        "project_name": project_name,
        "verification_status": status,
        "verification_tier": verification_tier,
        "auxiliary_status": auxiliary_status,
        "invariants_status": invariants_status,
        "invalidation_reasons": invalidation_reasons,
        "output_files": output_files,
        "latex_snippet": latex_snippet,
        "reproduce_script_path": reproduce_script_path,
    }
