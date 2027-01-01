"""Optional Wolfram-free Stage 5 backend via MIT ``amflow-cpp`` (``amflow_cli``) and optional Blade CLI.

Clean-room integration layer for external MIT engines (never vendored inside FeynALL):
- ``chang18/amflow-cpp`` (v1.1+ ``amflow_cli`` JSON driver, ``mode: "solve_integrals"``)
- Optional ``BootLoops-ai/blade`` CLI (``fflowcli``) for Wolfram-free IBP reduction

Supported scope:
- Quadratic propagators only (linear / HQET / eikonal propagators are rejected up front).
- Uncut integrals only (non-zero ``cut_vector`` entries are rejected up front).
- Standard ``+i0`` Feynman prescription (FeynALL's per-loop ``feynman_prescriptions`` of
  length L is validated and passed per loop).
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
import platform
import re
from functools import lru_cache
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any, Mapping, Sequence

from feynall_mcp._amflow_cpp_series import (
    _is_exact_int,
    _require_laurent_kinematics,
    apply_msbar_factor_to_series as apply_msbar_factor_to_series,
    convert_amflow_cpp_output as convert_amflow_cpp_output,
)

from feynall_mcp.conventions import detect_linear_propagators
from feynall_mcp.encoding import find_on_path, normalize_posix_path, resolve_data_dir

AMFLOW_CPP_OUTPUT_NAME = "master_integrals_numeric.json"
AMFLOW_CPP_REQUEST_NAME = "amflow_cpp_request.json"
AMFLOW_CPP_TEMPLATE_NAME = "amflow_cpp_run.py.j2"

# Exact StrictUndefined Jinja2 context keys consumed by plugins/feynall/templates/amflow_cpp_run.py.j2.
AMFLOW_CPP_TEMPLATE_CONTEXT_KEYS: tuple[str, ...] = (
    "header_comment",
    "spec_json_literal",
    "series_adapter_source",
    "trusted_paths_source",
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


def _expand_path_str(raw: Any) -> str | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    return str(Path(text).expanduser())


def _lookup_cli(
    binary: str, engine: str, env_var: str, override: Any,
    *, search_path: str | None, data_dir: Path | None,
) -> str | None:
    explicit = _expand_path_str(override) or _expand_path_str(os.environ.get(env_var))
    if explicit:
        return explicit
    candidates = _cli_candidates(
        binary, engine, str(data_dir or resolve_data_dir()), str(Path.home()),
        (os.environ.get("FEYNALL_ENGINES_DIR") or os.environ.get("FEYNALL_ENGINES_ROOT") or "").strip(),
        os.environ.get("FEYNALL_BLADE_DIR", "").strip(), platform.system(), platform.machine().lower(),
    )
    for candidate in candidates:
        if os.access(candidate, os.X_OK) and os.path.isfile(candidate):
            return candidate
    return find_on_path(binary, search_path)


@lru_cache(maxsize=16)
def _cli_candidates(
    binary: str, engine: str, data: str, home: str, engines: str,
    blade_env: str, system: str, arch: str,
) -> tuple[str, ...]:
    """Cache path construction alone. File existence is always checked live."""
    dotdir = Path(home) / ".feynall"
    roots = [Path(engines).expanduser()] if engines else []
    roots.extend((Path(data) / "engines", dotdir / "engines"))
    roots = list(dict.fromkeys(roots))
    bins = [base / engine / "bin" for base in roots]
    if engine == "blade-cli":
        if blade_env:
            bins.append(Path(blade_env).expanduser() / "bin")
        platform_dir = None
        if system == "Linux":
            platform_dir = "linux"
        elif system == "Darwin" and arch in {"arm64", "aarch64"}:
            platform_dir = "apple-silicon"
        for root in roots:
            blade = root / "blade"
            bins.append(blade / "bin")
            if platform_dir:
                bins.extend((blade / platform_dir / "blade" / "bin", blade / platform_dir / "bin"))
    bins.extend((Path(data) / "bin", dotdir / "bin", Path(home) / ".local" / "bin"))
    return tuple(str(folder / binary) for folder in dict.fromkeys(bins))


def resolve_amflow_cpp_cli(
    profile_tools: Mapping[str, Any] | None = None, *, search_path: str | None = None,
    data_dir: Path | None = None,
) -> str | None:
    """Find the configured or installed amflow_cli on this host."""
    return _lookup_cli(
        "amflow_cli", "amflow-cpp", "FEYNALL_AMFLOW_CLI", (profile_tools or {}).get("amflow_cli"),
        search_path=search_path, data_dir=data_dir,
    )


def resolve_blade_cli(
    profile_tools: Mapping[str, Any] | None = None, *, search_path: str | None = None,
    data_dir: Path | None = None,
) -> str | None:
    """Find an optional fflowcli installation. This is separate from Blade.wl."""
    tools = profile_tools or {}
    return _lookup_cli(
        "fflowcli", "blade-cli", "FEYNALL_BLADE_CLI", tools.get("blade_cli") or tools.get("fflowcli"),
        search_path=search_path, data_dir=data_dir,
    )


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
        # A scalar product is one operand. Keep it grouped in denominators
        # and powers, preserving the usual k^2 - m^2 form for propagators.
        before, after = expr[:start], expr[i + 1 :]
        if re.search(r"(?:[/^]|\*\*)[+\s-]*$", before) or after.lstrip().startswith(("^", "**")):
            rep = f"({rep})"
        expr = before + rep + after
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
    if any(match[0].lstrip().startswith("-") for match in _I0_RE.finditer(s)):
        raise NoWolframUnsupportedError("Non-+1 Feynman prescription: explicit -I*0 is not supported")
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
        return str(Fraction(text))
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
        return str(frac)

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
    if type(silent_mode) is not bool:
        raise ValueError("silent_mode must be a boolean")
    if not _is_exact_int(d0) or d0 < 1:
        raise ValueError(f"d0 must be a positive integer, got {d0!r}")
    if not _is_exact_int(goal_digits) or goal_digits < 1:
        raise ValueError(f"goal_digits must be a positive integer, got {goal_digits!r}")
    if not _is_exact_int(target_max_eps_order):
        raise ValueError(f"target_max_eps_order must be an integer, got {target_max_eps_order!r}")
    if not _is_exact_int(threads) or threads < 1:
        raise ValueError(f"threads must be a positive integer, got {threads!r}")

    family_id = str(family.get("family_id") or family.get("name") or "").strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", family_id):
        raise ValueError("family_id must be a non-empty, file-safe family name")

    for field in ("loops", "external_momenta", "legs", "propagators_wl", "propagators"):
        value = family.get(field)
        if value is not None and not isinstance(value, (list, tuple)):
            raise ValueError(f"{field} must be an array")
    raw_loops = list(family.get("loops") or [])
    if not raw_loops:
        raise ValueError("family must declare at least one loop momentum in 'loops'")
    loops = [_sanitize_symbol(l, "loop momentum") for l in raw_loops]
    n_loops = len(loops)

    raw_legs = list(family.get("external_momenta", family.get("legs", [])) or [])
    legs = [_sanitize_symbol(p, "external momentum") for p in raw_legs]

    if len(set(loops + legs)) != len(loops + legs):
        raise ValueError("Loop and external momenta must be distinct")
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
    # FamilyConfig::build checks the number of loops (the JSON guide for
    # 006a275 incorrectly describes this field as per propagator).
    prescriptions = [1] * n_loops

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
    _require_laurent_kinematics(numeric_values)

    # 6. Compute eps_order = target_max_eps_order + 2 * L and precision parameters.
    eps_order = target_max_eps_order + 2 * n_loops
    if eps_order < 0:
        raise ValueError(
            f"target_max_eps_order ({target_max_eps_order}) is below the deepest {n_loops}-loop pole (-{2 * n_loops})"
        )

    eff_working_pre = working_pre if working_pre is not None else max(3 * goal_digits + 25, 100)
    eff_chop_pre = chop_pre if chop_pre is not None else 20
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
    if type(apply_msbar_factor) is not bool:
        raise ValueError("apply_msbar_factor must be a boolean")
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
        # Ship exactly the same parser and normalization as the in-process API.
        "trusted_paths_source": Path(__file__).with_name("_trusted_paths.py").read_text(encoding="utf-8"),
        "series_adapter_source": Path(__file__).with_name("_amflow_cpp_series.py").read_text(encoding="utf-8"),
        "spec_json_literal": repr(json.dumps(dict(spec), sort_keys=True)),
        "output_json_literal": repr(out_path),
        "request_json_literal": repr(req_path),
        "amflow_cli_literal": repr(str(amflow_cli or "")),
        "kira_executable_literal": repr(str(kira_executable or "")),
        "fermat_executable_literal": repr(str(fermat_executable or "")),
    }
