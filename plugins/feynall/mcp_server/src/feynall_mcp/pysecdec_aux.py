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

The verdict is auxiliary: it never turns a calculation into PASS. A statistically
significant disagreement (``inconsistent``) blocks PASS in ``export_report``.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any, Mapping, Sequence

import mpmath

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

# Symbols pySecDec reserves for its own use (Feynman parameters x0.., the regulator, U/F, constants).
_RESERVED_NAMES = {"eps", "U", "F", "I", "E", "pi", "EulerGamma", "sqrt", "exp", "log", "Symbol"}
_IDENT_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*")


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

_I0_RE = re.compile(r"[+-]?\s*I\s*\*?\s*0(?![0-9.])")
_INDEXED_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9]*)\[(\d+)\]")


def sanitize_vector_name(name: str) -> str:
    """Map ``k[1]`` -> ``k_1``; plain identifiers are kept."""
    out = _INDEXED_RE.sub(lambda m: f"{m.group(1)}_{m.group(2)}", name.strip())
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


def wl_to_sympy(expr: str) -> str:
    """Translate a FeynALL Wolfram-style propagator / kinematic expression to sympy syntax."""
    s = str(expr).strip()
    s = _I0_RE.sub("", s).strip()
    s = _replace_centerdot(s)
    s = re.sub(r"\bSqrt\[", "sqrt(", s)
    s = _INDEXED_RE.sub(lambda m: f"{m.group(1)}_{m.group(2)}", s)
    if "[" in s or "]" in s:
        # Only Sqrt[...] is translated; close its bracket, reject any other function call.
        if re.search(r"[A-Za-z]\w*\[", s):
            raise ValueError(f"Unsupported Wolfram function in {expr!r} for pySecDec")
        s = s.replace("]", ")")
    s = s.replace("^", "**")
    s = re.sub(r"(?<=[A-Za-z0-9_)])\s*\.\s*(?=[A-Za-z(])", "*", s)
    s = re.sub(r"\bPi\b", "pi", s)
    if re.search(r"(?<![A-Za-z0-9_])I(?![A-Za-z0-9_])", s):
        raise ValueError(f"Complex expression {expr!r} is not supported by the pySecDec cross-check")
    if not s or not re.fullmatch(r"[A-Za-z0-9_+\-*/(). ]+", s):
        raise ValueError(f"Cannot translate {expr!r} to pySecDec syntax")
    return s


def _numeric_value(v: Any) -> str:
    if isinstance(v, bool):
        raise ValueError("Boolean kinematic values are invalid")
    try:
        frac = Fraction(str(v).strip()) if not isinstance(v, float) else Fraction(v).limit_denominator(10**12)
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

    point = {sanitize_vector_name(k): _numeric_value(v) for k, v in numeric_point.items()}
    if not point:
        raise ValueError("numeric_point is required (the same kinematic point AMFlow used)")
    clash = set(point) & set(loops + ext)
    if clash:
        raise ValueError(f"numeric_point keys clash with momentum names: {sorted(clash)}")

    n_props = len(props_wl)
    for item in selection["selected"]:
        if len(item["indices"]) != n_props:
            raise ValueError(f"Master {item['id']} has {len(item['indices'])} indices but the family has {n_props} propagators")

    linear = detect_linear_propagators(props_wl, family["loops"])
    region = detect_kinematic_region(family.get("kinematics_wl", []), numeric_point=dict(numeric_point), has_linear=bool(linear))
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
        "propagators": [wl_to_sympy(p) for p in props_wl],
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


def _mpc(val: Mapping[str, Any], re_key: str = "re", im_key: str = "im") -> mpmath.mpc:
    return mpmath.mpc(mpmath.mpf(str(val.get(re_key, "0"))), mpmath.mpf(str(val.get(im_key, "0"))))


def _as_entry_map(data: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for item in _entries(data):
        iid = item.get("id")
        if not iid or iid in out:
            raise ValueError(f"Missing or duplicate integral ID: {iid!r}")
        out[str(iid)] = item
    return out


def compare_amflow_pysecdec(
    numeric_data: Mapping[str, Any],
    pysecdec_data: Mapping[str, Any],
    *,
    sigma_tolerance: float = 5.0,
    inconclusive_rel_error: float = 0.1,
) -> dict[str, Any]:
    """Order-by-order AMFlow vs pySecDec comparison using pySecDec's own error estimate.

    Per order: ``consistent`` if ``|AMFlow - pySecDec| <= sigma_tolerance * sigma + floor``;
    ``inconsistent`` otherwise; ``inconclusive`` when the pySecDec error exceeds
    ``inconclusive_rel_error`` of the value (the check cannot confirm anything).
    """
    dps = 40
    numeric = _as_entry_map(numeric_data)
    reports: list[dict[str, Any]] = []
    for item in _entries(pysecdec_data):
        iid = str(item.get("id"))
        base = {"integral_id": iid, "indices": item.get("indices"), "reason": item.get("reason")}
        n_item = numeric.get(iid)
        if n_item is None or list(n_item.get("indices") or []) != list(item.get("indices") or []):
            reports.append({**base, "verdict": "failed", "error": "No AMFlow entry with matching id and indices", "orders": []})
            continue
        if item.get("status") != "ok":
            reports.append({**base, "verdict": "failed", "error": item.get("error") or "pySecDec evaluation failed", "orders": []})
            continue
        p_coeffs = {int(k): v for k, v in (item.get("eps_coefficients") or {}).items()}
        a_coeffs = {int(k): v for k, v in (n_item.get("eps_coefficients") or {}).items()}
        if not p_coeffs or not a_coeffs:
            reports.append({**base, "verdict": "failed", "error": "Missing eps coefficients", "orders": []})
            continue
        orders: list[dict[str, Any]] = []
        with mpmath.workdps(dps):
            scale = max((abs(_mpc(v)) for v in a_coeffs.values()), default=mpmath.mpf(1))
            amflow_noise = mpmath.mpf(10) ** -12 * max(scale, 1)
            for k in sorted(set(a_coeffs) | set(p_coeffs)):
                if k not in a_coeffs:
                    continue  # beyond AMFlow's truncation order: nothing to compare
                a_val = _mpc(a_coeffs[k])
                if k in p_coeffs:
                    pv = p_coeffs[k]
                    p_val = _mpc(pv)
                    sigma = abs(mpmath.mpc(mpmath.mpf(str(pv.get("re_err", "0"))), mpmath.mpf(str(pv.get("im_err", "0")))))
                else:
                    # Below pySecDec's leading pole the coefficient is exactly zero.
                    p_val, sigma = mpmath.mpc(0), mpmath.mpf(0)
                diff = abs(a_val - p_val)
                floor = amflow_noise + mpmath.mpf(10) ** -10 * abs(a_val)
                tol = sigma_tolerance * sigma + floor
                mag = max(abs(a_val), abs(p_val))
                if diff <= tol:
                    verdict = "consistent"
                    if mag > amflow_noise and sigma > inconclusive_rel_error * mag:
                        verdict = "inconclusive"
                else:
                    verdict = "inconsistent"
                pull = (diff / sigma) if sigma > 0 else (mpmath.mpf(0) if diff <= floor else mpmath.inf)
                orders.append({
                    "eps_power": k,
                    "amflow_re": mpmath.nstr(a_val.real, 20),
                    "amflow_im": mpmath.nstr(a_val.imag, 20),
                    "pysecdec_re": mpmath.nstr(p_val.real, 12),
                    "pysecdec_im": mpmath.nstr(p_val.imag, 12),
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
        elif "inconclusive" in verdicts:
            verdict = "inconclusive"
        else:
            verdict = "consistent"
        reports.append({**base, "verdict": verdict, "orders": orders})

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
    if sigma_tolerance <= 0:
        raise ValueError("sigma_tolerance must be positive")
    n_bytes, p_bytes = n_path.read_bytes(), p_path.read_bytes()
    numeric_data, psd_data = json.loads(n_bytes), json.loads(p_bytes)
    if psd_data.get("stage") != "pysecdec_aux":
        raise ValueError(f"{p_path} is not a pySecDec auxiliary result (stage != 'pysecdec_aux')")

    n_sha = hashlib.sha256(n_bytes).hexdigest()
    stale = bool(psd_data.get("amflow_numeric_sha256")) and psd_data["amflow_numeric_sha256"] != n_sha
    if stale:
        result = {"verdict": "stale", "integrals": [], "error": "pySecDec run was planned against a different AMFlow numeric file"}
    else:
        result = compare_amflow_pysecdec(numeric_data, psd_data, sigma_tolerance=sigma_tolerance)

    report = {
        "schema_version": "1.0",
        "role": "auxiliary_crosscheck",
        "scope": "AMFlow-only master integrals (no trustworthy analytic result)",
        "verdict": result["verdict"],
        "blocks_pass": result["verdict"] == "inconsistent",
        "sigma_tolerance": sigma_tolerance,
        "integrals": result["integrals"],
        "note": "Auxiliary low-precision check; it can expose AMFlow setup/convention errors but never certifies digits.",
        "pysecdec_settings": {k: psd_data.get(k) for k in ("pysecdec_version", "contour_deformation", "epsrel", "kin_point", "msbar_factor_applied")},
        "provenance": {
            "numeric_source": normalize_posix_path(n_path),
            "pysecdec_source": normalize_posix_path(p_path),
            "numeric_sha256": n_sha,
            "pysecdec_sha256": hashlib.sha256(p_bytes).hexdigest(),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        },
    }
    if "error" in result:
        report["error"] = result["error"]
    out_p = validate_workspace_path(output_report_path or ws / "06_report" / PYSECDEC_REPORT_NAME, ws, write=True)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report["report_path"] = normalize_posix_path(out_p)
    return report


def load_current_aux_report(ws: Path, numeric_sha256: str | None) -> tuple[dict[str, Any], str | None]:
    """Return (report, invalidation_reason) for 06_report/pysecdec_aux_report.json if present."""
    path = ws / "06_report" / PYSECDEC_REPORT_NAME
    if not path.is_file():
        return {}, None
    report = json.loads(path.read_text(encoding="utf-8"))
    prov = report.get("provenance", {})
    psd_src = ws / "05_numeric" / PYSECDEC_SUBDIR / PYSECDEC_OUTPUT_NAME
    if numeric_sha256 is None or prov.get("numeric_sha256") != numeric_sha256:
        return {}, "pysecdec_aux_report.json does not match the current AMFlow numeric file"
    if psd_src.is_file() and prov.get("pysecdec_sha256") != _sha256(psd_src):
        return {}, "pysecdec_aux_report.json does not match the current pySecDec result file"
    return report, None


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
    "load_current_aux_report",
    "resolve_pysecdec_python",
    "sanitize_vector_name",
    "select_amflow_only_masters",
    "wl_to_sympy",
)
