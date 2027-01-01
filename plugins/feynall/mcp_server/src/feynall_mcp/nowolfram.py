"""Optional Wolfram-free Stage 5 backend via MIT ``amflow-cpp`` (``amflow_cli``) and optional Blade CLI.

Clean-room integration layer for external MIT engines (never vendored inside FeynALL):
- ``chang18/amflow-cpp`` (v1.1+ ``amflow_cli`` JSON driver, ``mode: "solve_integrals"``)
- Optional ``BootLoops-ai/blade`` CLI (``fflowcli``) for Wolfram-free IBP reduction

Supported scope:
- Quadratic propagators only (linear / HQET / eikonal propagators are rejected up front).
- Uncut integrals only (non-zero ``cut_vector`` entries are rejected up front).
- Standard ``+i0`` Feynman prescription (FeynALL's per-loop ``feynman_prescriptions`` of
  length ``L`` is validated to be all ``+1`` and expanded to per-propagator ``[1] * n_props``
  as required by ``amflow_cli``).
- Real rational or decimal numeric kinematics only (complex values are rejected up front).

Emitted numeric output conforms to FeynALL's canonical ``05_numeric/master_integrals_numeric.json``
contract (with arbitrary-precision ``mpmath`` multiplication by ``exp(L * EulerGamma * eps)``
when ``apply_msbar_factor=True``), so ``compare_numeric``, ``compare_pysecdec_aux``, and
``export_report`` work out of the box with zero Mathematica.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any, Mapping, Sequence

import mpmath

from feynall_mcp.conventions import detect_linear_propagators
from feynall_mcp.encoding import normalize_posix_path, resolve_data_dir

AMFLOW_CPP_OUTPUT_NAME = "master_integrals_numeric.json"
AMFLOW_CPP_REQUEST_NAME = "amflow_cpp_request.json"
AMFLOW_CPP_TEMPLATE_NAME = "amflow_cpp_run.py.j2"

# Exact StrictUndefined Jinja2 context keys consumed by plugins/feynall/templates/amflow_cpp_run.py.j2.
AMFLOW_CPP_TEMPLATE_CONTEXT_KEYS: tuple[str, ...] = (
    "header_comment",
    "spec_json_literal",
    "output_json_literal",
    "request_json_literal",
    "amflow_cli_literal",
    "kira_executable_literal",
    "fermat_executable_literal",
)

_GLOBAL_CTX_RE = re.compile(r"\bGlobal`")
_I0_RE = re.compile(r"[+-]?\s*(?<![A-Za-z0-9_])[Ii]\s*\*?\s*0(?![0-9.])")
_INDEXED_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9]*)\[(\d+)\]")
_SIMPLE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_STANDALONE_I_RE = re.compile(r"(?<![A-Za-z0-9_])I(?![A-Za-z0-9_])")
_COMPLEX_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_])[Ii](?![A-Za-z0-9_])|[0-9.]\s*[ijIJ](?![A-Za-z0-9_])|(?<![A-Za-z0-9_])[ijIJ]\s*\*"
)
_ALLOWED_EXPR_CHARS_RE = re.compile(r"^[A-Za-z0-9_+\-*/^().\s]+$")


class NoWolframUnsupportedError(ValueError):
    """Raised when a family or kinematic point exceeds the ``amflow-cpp`` supported subset."""


def _is_exact_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _expand_path_str(raw: Any) -> str | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    return str(Path(text).expanduser())


def _engines_root() -> Path:
    env_engines = os.environ.get("FEYNALL_ENGINES_DIR", "").strip()
    if env_engines:
        return Path(env_engines).expanduser()
    return resolve_data_dir() / "engines"


def resolve_amflow_cpp_cli(profile_tools: Mapping[str, Any] | None = None) -> str | None:
    """Locate the ``amflow_cli`` executable (``chang18/amflow-cpp`` v1.1+).

    Resolution order:
    1. ``profile_tools["amflow_cli"]``
    2. ``FEYNALL_AMFLOW_CLI`` environment variable
    3. ``~/.feynall/engines/amflow-cpp/bin/amflow_cli`` (or ``$FEYNALL_ENGINES_DIR`` / ``$FEYNALL_DATA_DIR``)
    4. ``~/.feynall/bin/amflow_cli``
    5. ``~/.local/bin/amflow_cli``
    6. ``shutil.which("amflow_cli")``
    """
    explicit = _expand_path_str((profile_tools or {}).get("amflow_cli"))
    if explicit:
        return explicit

    env_cli = _expand_path_str(os.environ.get("FEYNALL_AMFLOW_CLI"))
    if env_cli:
        return env_cli

    data_dir = resolve_data_dir()
    candidates = [
        _engines_root() / "amflow-cpp" / "bin" / "amflow_cli",
        data_dir / "engines" / "amflow-cpp" / "bin" / "amflow_cli",
        data_dir / "bin" / "amflow_cli",
        Path.home() / ".local" / "bin" / "amflow_cli",
    ]
    seen: set[str] = set()
    for cand in candidates:
        key = str(cand)
        if key in seen:
            continue
        seen.add(key)
        if cand.is_file():
            return key

    return shutil.which("amflow_cli")


def resolve_blade_cli(profile_tools: Mapping[str, Any] | None = None) -> str | None:
    """Locate the optional no-Wolfram Blade CLI executable (``fflowcli``).

    Resolution order:
    1. ``profile_tools["blade_cli"]`` or ``profile_tools["fflowcli"]``
    2. ``FEYNALL_BLADE_CLI`` environment variable
    3. ``~/.feynall/engines/blade-cli/bin/fflowcli`` (or ``$FEYNALL_ENGINES_DIR`` / ``$FEYNALL_DATA_DIR``)
    4. ``~/.feynall/bin/fflowcli``
    5. ``~/.local/bin/fflowcli``
    6. ``shutil.which("fflowcli")``
    """
    tools = profile_tools or {}
    explicit = _expand_path_str(tools.get("blade_cli")) or _expand_path_str(tools.get("fflowcli"))
    if explicit:
        return explicit

    env_cli = _expand_path_str(os.environ.get("FEYNALL_BLADE_CLI"))
    if env_cli:
        return env_cli

    data_dir = resolve_data_dir()
    candidates = [
        _engines_root() / "blade-cli" / "bin" / "fflowcli",
        data_dir / "engines" / "blade-cli" / "bin" / "fflowcli",
        data_dir / "bin" / "fflowcli",
        Path.home() / ".local" / "bin" / "fflowcli",
    ]
    seen: set[str] = set()
    for cand in candidates:
        key = str(cand)
        if key in seen:
            continue
        seen.add(key)
        if cand.is_file():
            return key

    return shutil.which("fflowcli")


# ---------------------------------------------------------------------------
# Expression & kinematic normalization for amflow_cli
# ---------------------------------------------------------------------------


def _sanitize_symbol(name: str, field_name: str = "symbol") -> str:
    cleaned = _GLOBAL_CTX_RE.sub("", str(name).strip())
    cleaned = _INDEXED_RE.sub(lambda m: f"{m.group(1)}_{m.group(2)}", cleaned)
    if not _SIMPLE_IDENT_RE.fullmatch(cleaned):
        raise ValueError(f"Unsupported {field_name} for amflow-cpp: {name!r}")
    return cleaned


def _replace_centerdot_for_amflow_cpp(expr: str) -> str:
    """Translate ``CenterDot[a, b]`` to ``a^2`` / ``(a)^2`` (when a == b) or ``a*b``."""
    key = "CenterDot["
    while key in expr:
        start = expr.index(key)
        depth, i, args, cur = 0, start + len(key), [], []
        while i < len(expr):
            ch = expr[i]
            if ch in "[(":
                depth += 1
            elif ch in "])":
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
            raise ValueError(f"Unbalanced CenterDot in expression: {expr!r}")
        args.append("".join(cur))
        if len(args) != 2:
            raise ValueError(f"CenterDot expects exactly 2 arguments: {expr!r}")

        a = args[0].strip()
        b = args[1].strip()
        if not a or not b:
            raise ValueError(f"Empty argument in CenterDot: {expr!r}")
        if a == b:
            rep = f"{a}^2" if _SIMPLE_IDENT_RE.fullmatch(a) else f"({a})^2"
        else:
            fa = a if _SIMPLE_IDENT_RE.fullmatch(a) else f"({a})"
            fb = b if _SIMPLE_IDENT_RE.fullmatch(b) else f"({b})"
            rep = f"{fa}*{fb}"
        expr = expr[:start] + rep + expr[i + 1 :]
    return expr


def _check_balanced_parens(expr: str) -> None:
    depth = 0
    for ch in expr:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                raise ValueError(f"Unbalanced parentheses in expression: {expr!r}")
    if depth != 0:
        raise ValueError(f"Unbalanced parentheses in expression: {expr!r}")


def clean_amflow_cpp_expr(expr: str) -> str:
    """Normalize a FeynALL Wolfram-style expression to ``amflow_cli`` algebraic syntax.

    Strips ``Global` `` prefixes and ``+ I*0`` / ``- I*0`` prescription suffixes, translates
    ``CenterDot[a, b]`` and indexed symbols ``k[1] -> k_1``, converts ``**`` to ``^``, and
    rejects complex ``I`` expressions or unsupported Wolfram function calls.
    """
    raw = str(expr).strip()
    if not raw:
        raise ValueError("Empty expression is not valid for amflow-cpp")

    s = _GLOBAL_CTX_RE.sub("", raw)
    s = _I0_RE.sub("", s).strip()
    s = _replace_centerdot_for_amflow_cpp(s)
    s = _INDEXED_RE.sub(lambda m: f"{m.group(1)}_{m.group(2)}", s)
    if "[" in s or "]" in s:
        raise ValueError(f"Unsupported Wolfram function or bracket in amflow-cpp expression: {expr!r}")
    s = s.replace("**", "^")
    s = re.sub(r"(?<=[A-Za-z0-9_)])\s*\.\s*(?=[A-Za-z(])", "*", s)
    if _STANDALONE_I_RE.search(s):
        raise NoWolframUnsupportedError(
            f"Complex expression {expr!r} is not supported by amflow-cpp (real kinematics and propagators only)."
        )
    s = re.sub(r"\s+", " ", s).strip()
    if not s or not _ALLOWED_EXPR_CHARS_RE.fullmatch(s):
        raise ValueError(f"Cannot translate expression {expr!r} to amflow-cpp syntax")
    _check_balanced_parens(s)
    return s


def _parse_rule_mapping(
    raw_rules: Sequence[str] | Mapping[str, Any] | None,
    *,
    field_name: str,
    sanitize_lhs_as_symbol: bool = False,
) -> dict[str, str]:
    """Convert FeynALL ``["lhs -> rhs", ...]`` list (or dict) to ``{lhs: rhs}`` for ``amflow_cli``."""
    out: dict[str, str] = {}
    if not raw_rules:
        return out

    pairs: list[tuple[str, str]] = []
    if isinstance(raw_rules, Mapping):
        for k, v in raw_rules.items():
            pairs.append((str(k), str(v)))
    else:
        for item in raw_rules:
            text = str(item).strip()
            if "->" not in text:
                raise ValueError(f"{field_name} rule must have 'lhs -> rhs' format, got {item!r}")
            lhs, rhs = (part.strip() for part in text.split("->", 1))
            pairs.append((lhs, rhs))

    for raw_lhs, raw_rhs in pairs:
        lhs = _sanitize_symbol(raw_lhs, field_name) if sanitize_lhs_as_symbol else clean_amflow_cpp_expr(raw_lhs)
        rhs = clean_amflow_cpp_expr(raw_rhs)
        if lhs in out and out[lhs] != rhs:
            raise ValueError(f"Conflicting {field_name} rules for {lhs!r}: {out[lhs]!r} vs {rhs!r}")
        out[lhs] = rhs
    return out


def _normalize_real_numeric_value(key: str, value: Any) -> str:
    """Validate and format a real rational/decimal scalar kinematic value for ``amflow_cli``."""
    if isinstance(value, bool):
        raise ValueError(f"Boolean value {value!r} is not valid in numeric_point[{key!r}]")
    if isinstance(value, complex) or isinstance(value, Mapping):
        raise NoWolframUnsupportedError(
            f"Complex numeric kinematic {key}={value!r} is not supported by amflow-cpp "
            "(amflow-cpp requires real rational or decimal scalars; use Wolfram AMFlow for complex kinematics)."
        )
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Fraction):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"Non-finite numeric value for {key!r}: {value!r}")
        if value.is_integer():
            return str(int(value))
        text = str(value)
        return str(Fraction(text)) if "e" in text.lower() else text
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            raise ValueError(f"Empty numeric value for {key!r}")
        if _COMPLEX_NUM_RE.search(raw):
            raise NoWolframUnsupportedError(
                f"Complex numeric kinematic {key}={value!r} is not supported by amflow-cpp "
                "(amflow-cpp requires real rational or decimal scalars; use Wolfram AMFlow for complex kinematics)."
            )
        compact = re.sub(r"\s+", "", raw)
        if compact.lower() in {"nan", "inf", "-inf", "+inf"}:
            raise ValueError(f"Non-finite numeric value for {key!r}: {value!r}")
        try:
            frac = Fraction(compact)
        except (ValueError, ZeroDivisionError) as exc:
            raise ValueError(
                f"numeric_point[{key!r}]={value!r} must be a real rational or decimal scalar for amflow-cpp"
            ) from exc
        if "e" in compact.lower():
            return str(frac)
        return compact

    raise ValueError(f"Unsupported numeric value type for {key!r}: {type(value).__name__}")


def _extract_target_list(
    targets: Sequence[Sequence[int] | Mapping[str, Any]],
    *,
    n_props: int,
    integral_ids: Sequence[str] | None = None,
) -> tuple[list[list[int]], list[str]]:
    if not targets:
        raise ValueError("targets must be a non-empty sequence of integral index vectors")

    index_vectors: list[list[int]] = []
    inferred_ids: list[str] = []
    for idx, item in enumerate(targets, start=1):
        if isinstance(item, Mapping):
            raw_vec = item.get("indices")
            raw_id = item.get("id")
            inferred_ids.append(str(raw_id).strip() if raw_id else f"M{idx}")
        else:
            raw_vec = item
            inferred_ids.append(f"M{idx}")

        if not isinstance(raw_vec, Sequence) or isinstance(raw_vec, (str, bytes)):
            raise ValueError(f"Target #{idx} indices must be a sequence of integers, got {raw_vec!r}")
        vec = list(raw_vec)
        if len(vec) != n_props:
            raise ValueError(
                f"Target #{idx} has {len(vec)} indices, expected {n_props} (number of propagators)"
            )
        if any(not _is_exact_int(a) for a in vec):
            raise ValueError(f"Target #{idx} indices must be exact integers, got {vec!r}")
        index_vectors.append(vec)

    if integral_ids is not None:
        ids = [str(i).strip() for i in integral_ids]
        if len(ids) != len(index_vectors):
            raise ValueError(
                f"integral_ids length ({len(ids)}) must match targets length ({len(index_vectors)})"
            )
    else:
        ids = inferred_ids

    if any(not i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError(f"Integral IDs must be non-empty and unique, got {ids!r}")

    return index_vectors, ids


def _validate_and_build_core(
    family: Mapping[str, Any],
    targets: Sequence[Sequence[int] | Mapping[str, Any]],
    numeric_point: Mapping[str, Any] | None,
    *,
    d0: int = 4,
    goal_digits: int = 30,
    target_max_eps_order: int = 0,
    work_dir: str | Path = "./amflow_cpp_work",
    threads: int = 4,
    kira_executable: str | None = None,
    fermat_executable: str | None = None,
    working_pre: int | None = None,
    chop_pre: int | None = None,
    silent_mode: bool = True,
    integral_ids: Sequence[str] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    if not _is_exact_int(d0) or d0 < 1:
        raise ValueError(f"d0 must be a positive integer, got {d0!r}")
    if not _is_exact_int(goal_digits) or goal_digits < 1:
        raise ValueError(f"goal_digits must be a positive integer, got {goal_digits!r}")
    if not _is_exact_int(target_max_eps_order):
        raise ValueError(f"target_max_eps_order must be an integer, got {target_max_eps_order!r}")
    if not _is_exact_int(threads) or threads < 1:
        raise ValueError(f"threads must be a positive integer, got {threads!r}")

    family_id = str(family.get("family_id") or family.get("name") or "").strip()
    if not family_id:
        raise ValueError("family must specify a non-empty 'family_id' (or 'name')")

    raw_loops = list(family.get("loops") or [])
    if not raw_loops:
        raise ValueError("family must declare at least one loop momentum in 'loops'")
    loops = [_sanitize_symbol(l, "loop momentum") for l in raw_loops]
    n_loops = len(loops)

    raw_legs = list(family.get("external_momenta", family.get("legs", [])) or [])
    legs = [_sanitize_symbol(p, "external momentum") for p in raw_legs]

    raw_props = list(family.get("propagators_wl") or family.get("propagators") or [])
    if not raw_props:
        raise ValueError("family must declare at least one propagator in 'propagators_wl'")
    n_props = len(raw_props)

    # 1. Clean propagators and reject linear/HQET/eikonal propagators up front.
    propagators = [clean_amflow_cpp_expr(p) for p in raw_props]
    prop_types = family.get("propagator_types")
    if prop_types is not None:
        if len(prop_types) != n_props:
            raise ValueError(
                f"propagator_types length ({len(prop_types)}) must equal number of propagators ({n_props})"
            )
        declared_linear = [idx for idx, kind in enumerate(prop_types, start=1) if str(kind).lower() == "linear"]
        if declared_linear:
            raise NoWolframUnsupportedError(
                f"Linear/eikonal/HQET propagators declared at 1-based positions {declared_linear}: "
                "amflow-cpp supports quadratic propagators only (use Wolfram AMFlow or SubTropica for linear propagators)."
            )

    linear_indices = detect_linear_propagators(propagators, loops)
    if linear_indices:
        raise NoWolframUnsupportedError(
            f"Linear/eikonal/HQET propagators detected at 1-based positions {linear_indices}: "
            "amflow-cpp supports quadratic propagators only (use Wolfram AMFlow or SubTropica for linear propagators)."
        )

    # 2. Reject cut propagators up front.
    raw_cuts = family.get("cut_vector") if family.get("cut_vector") is not None else family.get("cut")
    if raw_cuts is not None:
        cut_list = list(raw_cuts)
        if len(cut_list) != n_props:
            raise ValueError(f"cut_vector length ({len(cut_list)}) must equal number of propagators ({n_props})")
        if any(not _is_exact_int(c) for c in cut_list):
            raise ValueError(f"cut_vector entries must be integers in {{0, 1}}, got {cut_list!r}")
        if any(c != 0 for c in cut_list):
            raise NoWolframUnsupportedError(
                f"Cut propagators ({cut_list}) are not supported by amflow-cpp "
                "(only uncut Feynman integrals with cut=[0, ..., 0] are supported)."
            )
    cuts = [0] * n_props

    # 3. Validate Feynman prescriptions: FeynALL uses per-loop length L, whereas amflow_cli
    #    requires per-propagator length len(propagators). Reject any non-+1 prescription and
    #    expand cleanly to [1] * len(propagators).
    raw_presc = family.get("feynman_prescriptions")
    if raw_presc is None:
        raw_presc = family.get("prescriptions")
    if raw_presc is None:
        raw_presc = family.get("prescription")
    if raw_presc is not None:
        presc_list = list(raw_presc)
        if len(presc_list) not in (n_loops, n_props):
            raise ValueError(
                f"feynman_prescriptions length ({len(presc_list)}) must equal len(loops) ({n_loops}) "
                f"or len(propagators) ({n_props})"
            )
        if any(not _is_exact_int(p) or p != 1 for p in presc_list):
            raise NoWolframUnsupportedError(
                f"Non-+1 Feynman prescriptions ({presc_list}) are not supported by amflow-cpp "
                "(all propagators must use the standard +i0 prescription +1)."
            )
    prescriptions = [1] * n_props

    # 4. Convert conservation & kinematic replacement rules.
    conservation = _parse_rule_mapping(
        family.get("conservation"),
        field_name="conservation",
        sanitize_lhs_as_symbol=True,
    )
    raw_kin = family.get("kinematics_wl")
    if raw_kin is None:
        raw_kin = family.get("replacement")
    replacement = _parse_rule_mapping(raw_kin, field_name="replacement")

    # 5. Validate targets and real numeric_point.
    target_vectors, resolved_ids = _extract_target_list(targets, n_props=n_props, integral_ids=integral_ids)
    numeric_values = {
        _sanitize_symbol(k, "numeric kinematic parameter"): _normalize_real_numeric_value(str(k), v)
        for k, v in (numeric_point or {}).items()
    }

    # 6. Compute eps_order = target_max_eps_order + 2 * L and precision parameters.
    eps_order = target_max_eps_order + 2 * n_loops
    if eps_order < 0:
        raise ValueError(
            f"target_max_eps_order ({target_max_eps_order}) is below the deepest {n_loops}-loop pole (-{2 * n_loops})"
        )

    eff_working_pre = int(working_pre) if working_pre is not None else max(3 * goal_digits + 25, 100)
    eff_chop_pre = int(chop_pre) if chop_pre is not None else 20
    if not _is_exact_int(eff_working_pre) or eff_working_pre <= goal_digits:
        raise ValueError(f"working_pre ({eff_working_pre}) must be an integer strictly greater than goal_digits ({goal_digits})")
    if not _is_exact_int(eff_chop_pre) or eff_chop_pre < 1 or eff_chop_pre >= eff_working_pre:
        raise ValueError(f"chop_pre ({eff_chop_pre}) must satisfy 1 <= chop_pre < working_pre ({eff_working_pre})")

    blackbox: dict[str, Any] = {
        "numeric_values": numeric_values,
        "n_thread": threads,
    }
    if kira_executable:
        blackbox["kira_executable"] = str(kira_executable)
    if fermat_executable:
        blackbox["fermat_executable"] = str(fermat_executable)

    request: dict[str, Any] = {
        "mode": "solve_integrals",
        "options": {
            "d0": d0,
            "working_pre": eff_working_pre,
            "chop_pre": eff_chop_pre,
            "silent_mode": bool(silent_mode),
        },
        "family": {
            "name": family_id,
            "loops": loops,
            "legs": legs,
            "conservation": conservation,
            "replacement": replacement,
            "propagators": propagators,
            "cut": cuts,
            "prescription": prescriptions,
        },
        "integrals": [{"indices": vec} for vec in target_vectors],
        "goal_digits": goal_digits,
        "eps_order": eps_order,
        "work_dir": normalize_posix_path(work_dir) if str(work_dir).strip() else "./amflow_cpp_work",
        "amf_options": {
            "blackbox": blackbox,
        },
    }
    return request, resolved_ids


def build_amflow_cpp_request(
    family: Mapping[str, Any],
    targets: Sequence[Sequence[int] | Mapping[str, Any]],
    numeric_point: Mapping[str, Any] | None,
    *,
    d0: int = 4,
    goal_digits: int = 30,
    target_max_eps_order: int = 0,
    work_dir: str | Path = "./amflow_cpp_work",
    threads: int = 4,
    kira_executable: str | None = None,
    fermat_executable: str | None = None,
    working_pre: int | None = None,
    chop_pre: int | None = None,
    silent_mode: bool = True,
) -> dict[str, Any]:
    """Build the exact ``amflow_cli`` (``chang18/amflow-cpp`` v1.1+) ``solve_integrals`` JSON request."""
    request, _ = _validate_and_build_core(
        family,
        targets,
        numeric_point,
        d0=d0,
        goal_digits=goal_digits,
        target_max_eps_order=target_max_eps_order,
        work_dir=work_dir,
        threads=threads,
        kira_executable=kira_executable,
        fermat_executable=fermat_executable,
        working_pre=working_pre,
        chop_pre=chop_pre,
        silent_mode=silent_mode,
    )
    return request


def build_amflow_cpp_spec(
    family: Mapping[str, Any],
    targets: Sequence[Sequence[int] | Mapping[str, Any]],
    numeric_point: Mapping[str, Any] | None,
    *,
    d0: int = 4,
    goal_digits: int = 30,
    target_max_eps_order: int = 0,
    work_dir: str | Path = "./amflow_cpp_work",
    threads: int = 4,
    kira_executable: str | None = None,
    fermat_executable: str | None = None,
    working_pre: int | None = None,
    chop_pre: int | None = None,
    apply_msbar_factor: bool = True,
    silent_mode: bool = True,
    integral_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Build the full FeynALL driver spec pairing the ``amflow_cli`` request with metadata & IDs."""
    request, resolved_ids = _validate_and_build_core(
        family,
        targets,
        numeric_point,
        d0=d0,
        goal_digits=goal_digits,
        target_max_eps_order=target_max_eps_order,
        work_dir=work_dir,
        threads=threads,
        kira_executable=kira_executable,
        fermat_executable=fermat_executable,
        working_pre=working_pre,
        chop_pre=chop_pre,
        silent_mode=silent_mode,
        integral_ids=integral_ids,
    )
    return {
        "schema_version": "1.0",
        "backend": "amflow_cpp",
        "wolfram_free": True,
        "family_id": request["family"]["name"],
        "loop_order": len(request["family"]["loops"]),
        "d0": d0,
        "goal_digits": goal_digits,
        "target_max_eps_order": target_max_eps_order,
        "eps_order": request["eps_order"],
        "msbar_factor_applied": bool(apply_msbar_factor),
        "kin_point": dict(request["amf_options"]["blackbox"]["numeric_values"]),
        "integral_ids": resolved_ids,
        "request": request,
    }


def build_amflow_cpp_template_context(
    spec: Mapping[str, Any],
    *,
    output_json_path: str | Path,
    request_json_path: str | Path = AMFLOW_CPP_REQUEST_NAME,
    amflow_cli: str | None = None,
    kira_executable: str | None = None,
    fermat_executable: str | None = None,
    header_comment: str | None = None,
) -> dict[str, Any]:
    """Construct the exact StrictUndefined-safe Jinja2 context for ``amflow_cpp_run.py.j2``."""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    raw_header = header_comment or f"Generated by FeynALL (Wolfram-free amflow-cpp) at {timestamp}"
    clean_header = re.sub(r"[\x00-\x1f\x7f\x85\u2028\u2029]", " ", raw_header)

    out_path = normalize_posix_path(output_json_path)
    req_path = normalize_posix_path(request_json_path)
    return {
        "header_comment": clean_header,
        "spec_json_literal": repr(json.dumps(dict(spec), sort_keys=True)),
        "output_json_literal": repr(out_path),
        "request_json_literal": repr(req_path),
        "amflow_cli_literal": repr(str(amflow_cli or "")),
        "kira_executable_literal": repr(str(kira_executable or "")),
        "fermat_executable_literal": repr(str(fermat_executable or "")),
    }


# ---------------------------------------------------------------------------
# Arbitrary-precision MS-bar conversion & canonical output adapter
# ---------------------------------------------------------------------------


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
    measure_str = f"exp({loop_order}*EulerGamma*eps)" if apply_msbar_factor else "1"

    converted_integrals: list[dict[str, Any]] = []
    for idx, (iid, entry) in enumerate(zip(ids, raw_results)):
        if not isinstance(entry, Mapping):
            raise ValueError(f"amflow_cli result[{idx}] must be an object, got {type(entry).__name__}")
        integ_meta = entry.get("integral")
        if not isinstance(integ_meta, Mapping):
            raise ValueError(f"amflow_cli result[{idx}] is missing 'integral' metadata")
        out_fam = integ_meta.get("family")
        if out_fam and str(out_fam) != family_id:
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
                re_v = mpmath.mpf(str(val_obj["re"]))
                im_v = mpmath.mpf(str(val_obj.get("im", "0")))
                if not (mpmath.isfinite(re_v) and mpmath.isfinite(im_v)):
                    raise ValueError(f"Non-finite value at eps^{order_raw} in amflow_cli result[{idx}] ({iid})")
                raw_series[order_raw] = (re_v, im_v)

        max_avail = max(raw_series)
        if max_avail < target_max_eps_order:
            raise ValueError(
                f"Insufficient amflow_cli eps coverage for {iid}: got up to eps^{max_avail}, "
                f"required target_max_eps_order={target_max_eps_order}"
            )

        min_avail = min(raw_series)
        raw_lo = entry.get("leading_order")
        if raw_lo is not None:
            if not _is_exact_int(raw_lo):
                raise ValueError(f"Non-integer leading_order in amflow_cli result[{idx}]: {raw_lo!r}")
            min_order = min(min_avail, raw_lo)
        else:
            min_order = min_avail

        if min_order > target_max_eps_order:
            raise ValueError(
                f"amflow_cli result[{idx}] ({iid}) leading_order={min_order} exceeds target_max_eps_order={target_max_eps_order}"
            )

        # Ensure contiguous integer orders in [min_order, max_avail] before series multiplication.
        with mpmath.workdps(work_dps):
            contiguous_raw: dict[int, tuple[mpmath.mpf, mpmath.mpf]] = {
                k: raw_series.get(k, (mpmath.mpf(0), mpmath.mpf(0))) for k in range(min_order, max_avail + 1)
            }

        if apply_msbar_factor:
            final_series = apply_msbar_factor_to_series(
                contiguous_raw,
                loop_order=loop_order,
                max_order=target_max_eps_order,
                dps=work_dps,
            )
        else:
            final_series = {k: contiguous_raw[k] for k in range(min_order, target_max_eps_order + 1)}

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
                "precision_digits": goal_digits,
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
        "precision_digits": goal_digits,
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
