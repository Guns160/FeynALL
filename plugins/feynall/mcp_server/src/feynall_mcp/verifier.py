"""High-precision mpmath analytic-vs-numeric verification engine and LaTeX/Markdown report exporter."""

from __future__ import annotations

import ast
import json
import math
import operator
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import mpmath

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


def _build_safe_env(symbols: Mapping[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build whitelisted mpmath constants and functions for AST evaluation."""
    consts: dict[str, Any] = {
        "pi": mpmath.pi,
        "Pi": mpmath.pi,
        "euler": mpmath.euler,
        "EulerGamma": mpmath.euler,
        "catalan": mpmath.catalan,
        "Catalan": mpmath.catalan,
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
        "exp": mpmath.exp,
        "Exp": mpmath.exp,
        "sqrt": mpmath.sqrt,
        "Sqrt": mpmath.sqrt,
        "polylog": mpmath.polylog,
        "PolyLog": mpmath.polylog,
        "gamma": mpmath.gamma,
        "Gamma": mpmath.gamma,
        "sin": mpmath.sin,
        "cos": mpmath.cos,
        "tan": mpmath.tan,
        "atan": mpmath.atan,
        "asin": mpmath.asin,
        "acos": mpmath.acos,
        "abs": abs,
        "re": mpmath.re,
        "im": mpmath.im,
        "mpf": mpmath.mpf,
        "mpc": mpmath.mpc,
    }
    return consts, funcs


_WL_FUNC_MAP = {
    "Zeta": "zeta",
    "Log": "log",
    "Sqrt": "sqrt",
    "PolyLog": "polylog",
    "Exp": "exp",
    "Sin": "sin",
    "Cos": "cos",
    "Tan": "tan",
    "ArcSin": "asin",
    "ArcCos": "acos",
    "Abs": "abs",
    "Re": "re",
    "Im": "im",
    "Gamma": "gamma",
}


def normalize_wolfram_to_mpmath(expr: str) -> str:
    """Translate safe Mathematica InputForm math notation to Python/mpmath syntax before AST validation.

    Handles `^` -> `**`, `Pi` -> `pi`, `EulerGamma` -> `euler`, `Catalan` -> `catalan`,
    standalone `I` -> `j`, and standard WL math functions `Zeta[3]` -> `zeta(3)`,
    `PolyLog[2, 1/2]` -> `polylog(2, 1/2)`, `Log[x]` -> `log(x)`, `Sqrt[x]` -> `sqrt(x)`.
    """
    s = expr.strip()
    if not s:
        return s
    # Replace WL function calls Name[...] -> name(...) (handles nested brackets iteratively)
    func_pattern = re.compile(r"\b(" + "|".join(_WL_FUNC_MAP.keys()) + r")\[")
    while True:
        m = func_pattern.search(s)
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
        py_name = _WL_FUNC_MAP[m.group(1)]
        inner = s[open_idx + 1 : close_idx]
        s = s[:start] + f"{py_name}({inner})" + s[close_idx + 1 :]

    # Replace ^ with ** for exponentiation
    s = s.replace("^", "**")
    # Replace standard WL constants as standalone identifiers
    s = re.sub(r"\bPi\b", "pi", s)
    s = re.sub(r"\bEulerGamma\b", "euler", s)
    s = re.sub(r"\bCatalan\b", "catalan", s)
    s = re.sub(r"\bI\b", "j", s)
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
                if isinstance(node.value, float):
                    return mpmath.mpf(str(node.value))
                if isinstance(node.value, complex):
                    return mpmath.mpc(str(node.value.real), str(node.value.imag))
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
                return op_fn(_eval_node(node.operand))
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
    raw = entry.get("eps_coefficients") or {}
    out: dict[int, mpmath.mpc] = {}
    with mpmath.workdps(dps):
        for k_str, val in raw.items():
            k = int(k_str)
            if isinstance(val, dict):
                re_v = mpmath.mpf(str(val.get("re", "0")))
                im_v = mpmath.mpf(str(val.get("im", "0")))
                out[k] = mpmath.mpc(re_v, im_v)
            else:
                out[k] = eval_mpmath_expr(str(val), dps=dps, allow_wolfram_syntax=True)
    return out


def _extract_analytic_series(
    entry: dict[str, Any],
    kin_point: Mapping[str, Any],
    dps: int,
) -> dict[int, mpmath.mpc]:
    """Evaluate symbolic mpmath or Wolfram InputForm expressions per eps order at kin_point."""
    if entry.get("eps_coefficients_mpmath_expr"):
        expr_map = entry["eps_coefficients_mpmath_expr"]
        allow_wl = True  # safely handles caret if someone writes 1 + pi^2/12
    else:
        expr_map = entry.get("eps_coefficients_symbolic") or {}
        allow_wl = True
    out: dict[int, mpmath.mpc] = {}
    with mpmath.workdps(dps):
        for k_str, expr in expr_map.items():
            k = int(k_str)
            out[k] = eval_mpmath_expr(str(expr), dps=dps, symbols=kin_point, allow_wolfram_syntax=allow_wl)
    return out


def compare_series_order_by_order(
    analytic_series: Mapping[int, mpmath.mpc],
    numeric_series: Mapping[int, mpmath.mpc],
    *,
    target_digits: int = 15,
    dps: int = 50,
    zero_tol_exp: int = -12,
) -> dict[str, Any]:
    """Compare two complex Laurent series order-by-order in eps."""
    common_orders = sorted(set(analytic_series.keys()) & set(numeric_series.keys()))
    if not common_orders:
        return {
            "passed": False,
            "min_matching_digits": 0.0,
            "max_rel_err": "inf",
            "orders": [],
            "error": "No overlapping epsilon orders between analytic and numeric inputs.",
        }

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
            abs_err = abs(a_val - n_val)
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
    a_path = Path(analytic_path)
    n_path = Path(numeric_path)
    if workspace_dir is not None:
        a_path = validate_workspace_path(a_path, workspace_dir, write=False)
        n_path = validate_workspace_path(n_path, workspace_dir, write=False)

    analytic_data = json.loads(a_path.read_text(encoding="utf-8"))
    numeric_data = json.loads(n_path.read_text(encoding="utf-8"))

    dps = max(target_digits + 25, 50)
    kp = dict(kin_point or {})

    a_list = analytic_data.get("integrals") or analytic_data.get("results") or [analytic_data]
    n_list = numeric_data.get("integrals") or numeric_data.get("results") or [numeric_data]
    n_by_id = {item.get("id", f"I{idx}"): item for idx, item in enumerate(n_list, start=1)}

    parsed_ratio = _parse_measure_ratio(measure_ratio)
    integral_reports: list[dict[str, Any]] = []
    overall_pass = True

    for idx, a_item in enumerate(a_list, start=1):
        iid = a_item.get("id", f"I{idx}")
        n_item = n_by_id.get(iid) or (n_list[idx - 1] if idx - 1 < len(n_list) else None)
        if n_item is None:
            overall_pass = False
            integral_reports.append(
                {"integral_id": iid, "passed": False, "min_matching_digits": 0.0, "max_rel_err": "inf", "orders": []}
            )
            continue

        eff_kp = dict(n_item.get("kin_point", {}))
        eff_kp.update(kp)

        a_series = _extract_analytic_series(a_item, eff_kp, dps)
        n_series = _extract_numeric_series(n_item, dps)
        if parsed_ratio is not None:
            ratio_sign, ratio_loops = parsed_ratio
            max_k = max(a_series) if a_series else None
            n_series = apply_exp_euler_series_factor(
                n_series, ratio_loops, sign=ratio_sign, max_order=max_k, dps=dps
            )

        comp = compare_series_order_by_order(a_series, n_series, target_digits=target_digits, dps=dps)
        comp["integral_id"] = iid
        integral_reports.append(comp)
        if not comp["passed"]:
            overall_pass = False

    report: dict[str, Any] = {
        "schema_version": "1.0",
        "passed": overall_pass,
        "target_digits": target_digits,
        "kin_point": kp,
        "measure_ratio_applied": measure_ratio,
        "integrals": integral_reports,
        "checks": {
            "analytic_vs_numeric_match": overall_pass,
            "evaluated_dps": dps,
        },
        "provenance": {
            "analytic_source": normalize_posix_path(a_path),
            "numeric_source": normalize_posix_path(n_path),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        },
    }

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

    proj: dict[str, Any] = {}
    proj_file = ws / "project.json"
    if proj_file.exists():
        proj = json.loads(proj_file.read_text(encoding="utf-8"))

    verif: dict[str, Any] = {}
    verif_file = report_dir / "verification_report.json"
    if verif_file.exists():
        verif = json.loads(verif_file.read_text(encoding="utf-8"))

    analytic: dict[str, Any] = {}
    for cand in (ws / "05_analytic" / "master_integrals_analytic.json", ws / "05_analytic" / "summary.json"):
        if cand.exists():
            analytic = json.loads(cand.read_text(encoding="utf-8"))
            break

    ibp: dict[str, Any] = {}
    ibp_file = ws / "04_ibp" / "ibp_reduction.json"
    if ibp_file.exists():
        ibp = json.loads(ibp_file.read_text(encoding="utf-8"))

    project_name = proj.get("project_name", ws.name)
    conventions = proj.get("conventions", {})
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
            f"% FeynALL Verified Loop Calculation Report: {project_name}",
            f"% Generated: {datetime.now(timezone.utc).isoformat()}",
            f"% Conventions: metric={conventions.get('metric', '+---')}, d={conventions.get('dimension', '4 - 2*eps')}, measure={conventions.get('loop_measure_target', 'MSbar')}",
            "\\begin{align}",
        ]
        for entry in analytic.get("integrals", []):
            iid = entry.get("id", "M")
            coeffs = entry.get("eps_coefficients_symbolic") or {}
            if coeffs:
                terms = []
                for pwr in sorted((int(k) for k in coeffs)):
                    expr = coeffs[str(pwr)]
                    if pwr == 0:
                        terms.append(f"{expr}")
                    elif pwr == -1:
                        terms.append(f"\\frac{{{expr}}}{{\\epsilon}}")
                    elif pwr < -1:
                        terms.append(f"\\frac{{{expr}}}{{\\epsilon^{{{abs(pwr)}}}}}")
                    else:
                        terms.append(f"({expr})\\,\\epsilon^{{{pwr}}}")
                lines.append(f"  {iid} &= " + " + ".join(terms) + " + \\mathcal{O}(\\epsilon) \\\\")
        if len(lines) == 4:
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
            f"- **Verification Status**: `{'PASS' if verif.get('passed') else 'PENDING/CHECK'}`",
            "",
        ]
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
        "output_files": output_files,
        "latex_snippet": latex_snippet,
        "reproduce_script_path": reproduce_script_path,
    }
