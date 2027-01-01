"""Deterministic HEP convention & notation translator across FeynCalc, Kira, FIRE, Blade, SubTropica, and AMFlow."""

from __future__ import annotations

import re
from fractions import Fraction
from typing import Any, Literal, Sequence

from feynall_mcp.accel.pak_canon import parse_scalar_expr
from feynall_mcp.encoding import wl_family_symbol

TargetTool = Literal["kira", "fire", "blade", "subtropica", "amflow"]


def dimension_base(dimension: Any) -> int:
    """Return D0 from the canonical D0 - 2*eps convention."""
    match = re.fullmatch(r"\s*([1-9][0-9]*)\s*-\s*2\s*\*?\s*eps\s*", str(dimension))
    if not match:
        raise ValueError("dimension must be D0 - 2*eps with positive integer D0")
    return int(match[1])


def qft_to_msbar_factor(n_loops: int, dim_symbol: str = "d", eps_symbol: str = "eps") -> str:
    """Return exact conversion factor from prod_l d^d k_l / (2 pi)^d to exp(L*gamma_E*eps)*prod_l d^d k_l / (i pi^(d/2))."""
    if n_loops < 1:
        raise ValueError(f"n_loops must be >= 1, got {n_loops}")
    i_pow_map = {0: "1", 1: "I", 2: "(-1)", 3: "(-I)"}
    i_pref = i_pow_map[n_loops % 4]
    exp_part = f"Exp[-{n_loops}*EulerGamma*{eps_symbol}]" if n_loops > 1 else f"Exp[-EulerGamma*{eps_symbol}]"
    if dim_symbol == "d":
        four_pi_exp = f"({2 * n_loops} - {n_loops}*{eps_symbol})" if n_loops > 1 else f"(2 - {eps_symbol})"
    else:
        four_pi_exp = f"({n_loops}*{dim_symbol}/2)"
    return f"{i_pref} * {exp_part} / (4*Pi)^{four_pi_exp}"


def subtropica_universal_sign(exponents: Sequence[int]) -> int:
    """Universal Form-2 SubTropica sign factor: I_Mink^MSbar(nu) = (-1)^Sum[nu] * STIntegrate_Form2."""
    return -1 if (sum(exponents) % 2) else 1


def compute_amflow_epsorder(target_max_eps_order: int, n_loops: int, headroom: int = 2) -> int:
    """Compute required AMFlow SolveIntegrals epsorder = K + 2*L + headroom.

    AMFlow expands starting from the algorithmic leading pole eps^(-2L) up to
    eps^(epsorder - 2L), and FitEps may degrade the highest fitted edge order.
    Adding headroom=2 prevents edge truncation artifacts before multiplying by
    Exp[L * EulerGamma * eps] and truncating to eps^K.
    """
    if n_loops < 1:
        raise ValueError(f"n_loops must be >= 1, got {n_loops}")
    if headroom < 0:
        raise ValueError(f"headroom must be >= 0, got {headroom}")
    order = target_max_eps_order + 2 * n_loops + headroom
    return max(order, 1)


def _split_top_level_terms(expr: str) -> list[tuple[str, str]]:
    """Split an algebraic expression into (sign, term) pairs at top-level + / -."""
    s = expr.strip()
    terms: list[tuple[str, str]] = []
    depth = 0
    buf: list[str] = []
    sign = "+"
    i = 0
    while i < len(s):
        ch = s[i]
        if ch in "([{":
            depth += 1
            buf.append(ch)
        elif ch in ")]}":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif depth == 0 and ch in "+-":
            token = "".join(buf).strip()
            if token:
                terms.append((sign, token))
                buf = []
                sign = ch
            else:
                sign = "-" if (sign == "+" and ch == "-") or (sign == "-" and ch == "+") else "+"
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        terms.append((sign, tail))
    return terms


def _contains_symbol(expr: str, symbols: Sequence[str]) -> bool:
    for sym in symbols:
        # Match bare symbols or indexed symbols like k[1], v[1]
        escaped = re.escape(sym)
        if "[" in sym:
            if re.search(rf"(?<![A-Za-z0-9_]){escaped}", expr):
                return True
        else:
            if re.search(rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])", expr):
                return True
    return False


def detect_linear_propagators(propagators_wl: Sequence[str], loops: Sequence[str]) -> list[int]:
    """Return 1-based indices of linear/eikonal propagators (degree 1 in loop momenta)."""
    linear_indices: list[int] = []
    for idx, raw_prop in enumerate(propagators_wl, start=1):
        prop = raw_prop.strip()
        if not _contains_symbol(prop, loops):
            continue
        # Quadratic patterns: (...)^2 containing a loop, k1^2, CenterDot[k1, k1], k1.k1
        is_quad = False
        for _, term in _split_top_level_terms(prop):
            t = term.strip()
            if not _contains_symbol(t, loops):
                continue
            # Check explicit square of loop expression
            sq_match = re.match(r"^(?:\((.+)\)|([A-Za-z0-9_\[\]]+))\s*\^\s*2$", t)
            if sq_match:
                base = sq_match.group(1) or sq_match.group(2) or ""
                if _contains_symbol(base, loops):
                    is_quad = True
                    break
            # Check CenterDot[a, b] where both a and b contain loops
            cd_match = re.match(r"^CenterDot\s*\[(.+),(.+)\]$", t)
            if cd_match:
                if _contains_symbol(cd_match.group(1), loops) and _contains_symbol(cd_match.group(2), loops):
                    is_quad = True
                    break
            # Check product of two loop-containing factors (e.g. k1*k2 or k1.k2)
            factors = [f.strip() for f in re.split(r"[\*·]", t) if f.strip()]
            loop_factor_count = sum(1 for f in factors if _contains_symbol(f, loops))
            if loop_factor_count >= 2:
                is_quad = True
                break
        if not is_quad:
            linear_indices.append(idx)
    return linear_indices


def detect_kinematic_region(
    kinematics_wl: Sequence[str],
    numeric_point: dict[str, float | str] | None = None,
    has_linear: bool = False,
) -> Literal["euclidean", "physical", "unknown"]:
    """Classify kinematics as euclidean, physical (timelike/on-shell), or unknown.

    AMFlow 2.0 'FT' mode is ONLY guaranteed in the strictly Euclidean region with no
    linear propagators; any timelike invariant (e.g. p^2 -> mb^2 or positive s > 0)
    or linear propagator forces 'physical' -> 'AMF'.
    """
    if has_linear:
        return "physical"

    num = numeric_point or {}
    invariants = [str(v) for k, v in num.items() if re.fullmatch(r"s\d*|t\d*|u\d*|p\d*sq|M\d*", k)]
    uncertain = False
    for rule in kinematics_wl:
        if "->" not in rule:
            uncertain = True
            continue
        lhs, rhs = (part.strip() for part in rule.split("->", 1))
        if re.search(r"\^\s*2$", lhs) or re.fullmatch(r"CenterDot\s*\[\s*([^,\]]+)\s*,\s*\1\s*\]", lhs):
            invariants.append(rhs)
        else:
            # 仅凭混合内积无法证明整个点属于欧氏区。
            uncertain = True

    negative = False
    for expr in invariants:
        try:
            try:
                value = Fraction(expr)
            except ValueError:
                value = Fraction(0)
                for monomial, coeff in parse_scalar_expr(expr).items():
                    for name, power in monomial:
                        coeff *= Fraction(str(num[name])) ** power
                    value += coeff
        except (KeyError, ValueError, ZeroDivisionError):
            if re.fullmatch(r"[A-Za-z]\w*\s*\^\s*2", expr):
                return "physical"
            uncertain = True
            continue
        if value > 0:
            return "physical"
        negative |= value < 0
    return "euclidean" if negative and not uncertain else "unknown"


def choose_amflow_recursion_mode(kinematic_region: str, has_linear: bool) -> Literal["AMF", "FT"]:
    """Enforce 'AMF' on physical, unknown, or linear-propagator problems; allow 'FT' only on strictly Euclidean."""
    if has_linear or kinematic_region != "euclidean":
        return "AMF"
    return "FT"


def to_centerdot_expr(
    prop_wl: str,
    loops: Sequence[str],
    external_momenta: Sequence[str],
) -> str:
    """Convert a standard Minkowski propagator/kinematic expression to SubTropica CenterDot syntax.

    Examples:
        k1^2                  -> CenterDot[k1, k1]
        (k1 + k2)^2           -> CenterDot[k1 + k2, k1 + k2]
        (k2 - p)^2 - mb^2     -> CenterDot[k2 - p, k2 - p] - mb^2
        k1*n                  -> CenterDot[k1, n]
        v[1]*k[1] - 1         -> CenterDot[v[1], k[1]] - 1
    """
    all_vectors = list(loops) + list(external_momenta)
    expr = prop_wl.strip()
    if "CenterDot[" in expr:
        return expr

    terms = _split_top_level_terms(expr)
    converted: list[str] = []

    for idx, (sign, term) in enumerate(terms):
        t = term.strip()
        # Case 1: (vec_sum)^2 or vec^2
        sq_match = re.match(r"^(?:\((.+)\)|([A-Za-z][A-Za-z0-9_\[\]]*))\s*\^\s*2$", t)
        if sq_match:
            base = (sq_match.group(1) or sq_match.group(2) or "").strip()
            if _contains_symbol(base, all_vectors):
                new_t = f"CenterDot[{base}, {base}]"
            else:
                new_t = t
        else:
            # Case 2: scalar product of two vectors: a*b or a·b (possibly with leading numeric factor)
            factors = [f.strip() for f in re.split(r"[\*·]", t) if f.strip()]
            vec_factors = [f for f in factors if _contains_symbol(f, all_vectors)]
            scalar_factors = [f for f in factors if not _contains_symbol(f, all_vectors)]
            if len(vec_factors) == 2:
                v1 = vec_factors[0].strip("()")
                v2 = vec_factors[1].strip("()")
                cd = f"CenterDot[{v1}, {v2}]"
                new_t = "*".join(scalar_factors + [cd]) if scalar_factors else cd
            else:
                new_t = t

        if idx == 0:
            converted.append(f"-{new_t}" if sign == "-" else new_t)
        else:
            converted.append(f" {sign} {new_t}")

    return "".join(converted).strip()


def kinematics_to_centerdot(
    kinematics_wl: Sequence[str],
    loops: Sequence[str],
    external_momenta: Sequence[str],
) -> list[str]:
    """Convert kinematic replacement rules to SubTropica CenterDot rules (including symmetric pairs)."""
    rules: list[str] = []
    seen: set[str] = set()

    def _add(rule_str: str) -> None:
        if rule_str not in seen:
            seen.add(rule_str)
            rules.append(rule_str)

    for raw in kinematics_wl:
        if "->" not in raw:
            continue
        lhs, rhs = [p.strip() for p in raw.split("->", 1)]
        lhs_cd = to_centerdot_expr(lhs, loops, external_momenta)
        _add(f"{lhs_cd} -> {rhs}")
        # Add symmetric CenterDot[b, a] -> rhs when a != b (mirrors Slide 20!)
        m = re.match(r"^CenterDot\[\s*([^,\]]+)\s*,\s*([^,\]]+)\s*\]$", lhs_cd)
        if m and m.group(1).strip() != m.group(2).strip():
            _add(f"CenterDot[{m.group(2).strip()}, {m.group(1).strip()}] -> {rhs}")
    return rules


def _parse_kira_propagator(prop_wl: str, loops: Sequence[str]) -> tuple[list[str], bool]:
    """Parse a propagator into Kira [momentum_or_expr, mass2] format; flag if general/linear."""
    terms = _split_top_level_terms(prop_wl.strip())
    if not terms:
        return [prop_wl.strip(), "0"], True

    sign0, term0 = terms[0]
    sq_match = re.match(r"^(?:\((.+)\)|([A-Za-z][A-Za-z0-9_\[\]]*))\s*\^\s*2$", term0.strip())
    if sign0 == "+" and sq_match and _contains_symbol(sq_match.group(1) or sq_match.group(2) or "", loops):
        mom = (sq_match.group(1) or sq_match.group(2) or "").strip()
        rest = terms[1:]
        if not rest:
            return [mom, "0"], False
        if len(rest) == 1 and rest[0][0] == "-" and not _contains_symbol(rest[0][1], loops):
            return [mom, rest[0][1].strip()], False
    # General / linear propagator
    return [prop_wl.strip(), "0"], True


def translate_family_to_kira(
    family: dict[str, Any],
    integrals: Sequence[Sequence[int]],
) -> dict[str, Any]:
    """Translate an integral family into Kira 2.x/3.x YAML data structures."""
    loops: list[str] = list(family["loops"])
    ext: list[str] = list(family.get("external_momenta", []))
    props: list[str] = list(family["propagators_wl"])
    kin_rules: list[str] = list(family.get("kinematics_wl", []))
    mass_dims: dict[str, int] = dict(family.get("mass_dimensions", {}))

    kira_props: list[list[str]] = []
    general_indices: list[int] = []
    for idx, p in enumerate(props, start=1):
        pair, is_general = _parse_kira_propagator(p, loops)
        kira_props.append(pair)
        if is_general:
            general_indices.append(idx)

    sp_rules: list[list[Any]] = []
    for rule in kin_rules:
        if "->" not in rule:
            continue
        lhs, rhs = [x.strip() for x in rule.split("->", 1)]
        sq_m = re.match(r"^(?:\((.+)\)|([A-Za-z][A-Za-z0-9_\[\]]*))\s*\^\s*2$", lhs)
        if sq_m:
            v = (sq_m.group(1) or sq_m.group(2) or "").strip()
            sp_rules.append([v, v, rhs])
        elif lhs.startswith("CenterDot") and (dot := re.fullmatch(r"CenterDot\s*\[(.*)\]", lhs)):
            momenta = [arg.strip() for arg in dot[1].split(",")]
            if len(momenta) != 2 or not all(momenta):
                raise ValueError(f"Expected two momenta in Kira scalar product: {lhs!r}")
            sp_rules.append([*momenta, rhs])
        elif "*" in lhs:
            parts = [p.strip() for p in lhs.split("*", 1)]
            sp_rules.append([parts[0], parts[1], rhs])

    warnings: list[str] = []
    if general_indices:
        warnings.append(
            f"Propagators {general_indices} are linear/general in Kira; note Kira may disable "
            "automatic sector symmetry detection on general propagators."
        )

    # Compute top-level sectors bitmask from target integrals
    sector_masks: set[int] = set()
    for vec in integrals:
        mask = sum((1 << i) for i, a in enumerate(vec) if a > 0)
        if mask > 0:
            sector_masks.add(mask)

    return {
        "target_tool": "kira",
        "target_expressions": {
            "family_id": family["family_id"],
            "loops": loops,
            "propagators_kira": kira_props,
            "top_level_sectors": sorted(sector_masks) or [(1 << len(props)) - 1],
            "incoming_momenta": ext,
            "outgoing_momenta": [],
            "momentum_conservation": family.get("conservation", []),
            "kinematic_invariants": [[k, v] for k, v in mass_dims.items()],
            "scalarproduct_rules": sp_rules,
            "target_integrals": [f"{family['family_id']}[{','.join(str(a) for a in vec)}]" for vec in integrals],
        },
        "prefactor_ratio_wl": "1",
        "sign_factor": 1,
        "measure_notes": ["IBP reduction ratios are invariant under overall loop-measure normalization."],
        "warnings": warnings,
    }


def translate_family_to_fire(
    family: dict[str, Any],
    integrals: Sequence[Sequence[int]],
) -> dict[str, Any]:
    """Translate an integral family into FIRE6/FIRE7 + LiteRed inputs."""
    family_id = family["family_id"]
    return {
        "target_tool": "fire",
        "target_expressions": {
            "family_id": family_id,
            "loops": list(family["loops"]),
            "external_momenta": list(family.get("external_momenta", [])),
            "kinematics_wl": list(family.get("kinematics_wl", [])),
            "propagators_wl": list(family["propagators_wl"]),
            "targets_wl": [f"G[1, {{{', '.join(str(a) for a in vec)}}}]" for vec in integrals],
        },
        "prefactor_ratio_wl": "1",
        "sign_factor": 1,
        "measure_notes": [
            "FIRE7 defaults to the open-source FLINT algebraic backend (no Fermat required).",
            "IBP ratios are measure-invariant; do not flip individual propagator signs without multiplying by (-1)^a_j.",
        ],
        "warnings": [],
    }


def translate_family_to_blade(
    family: dict[str, Any],
    integrals: Sequence[Sequence[int]],
) -> dict[str, Any]:
    """Translate an integral family into Blade (BLFamilyDefine / BLReduce) inputs."""
    family_id = family["family_id"]
    family_wl = wl_family_symbol(family_id)
    return {
        "target_tool": "blade",
        "target_expressions": {
            "family_id": family_id,
            "family_wl": family_wl,
            "loops": list(family["loops"]),
            "external_momenta": list(family.get("external_momenta", [])),
            "kinematics_wl": list(family.get("kinematics_wl", [])),
            "propagators_wl": list(family["propagators_wl"]),
            "targets_wl": [f"BL[{family_wl}, {{{', '.join(str(a) for a in vec)}}}]" for vec in integrals],
        },
        "prefactor_ratio_wl": "1",
        "sign_factor": 1,
        "measure_notes": [
            "Blade uses bare 1/(i pi^(d/2)) per loop (matching AMFlow natively); IBP reduction ratios are measure-invariant."
        ],
        "warnings": [],
    }


def translate_family_to_subtropica(
    family: dict[str, Any],
    integrals: Sequence[Sequence[int]],
    *,
    custom_normalization_wl: str | None = None,
    apply_universal_sign: bool = True,
) -> dict[str, Any]:
    """Translate an integral family into SubTropica v1.2.16 / v2.0.0 Form-2 STIntegrate inputs."""
    loops: list[str] = list(family["loops"])
    ext: list[str] = list(family.get("external_momenta", []))
    props_wl: list[str] = list(family["propagators_wl"])
    kin_wl: list[str] = list(family.get("kinematics_wl", []))

    prop_cd = [to_centerdot_expr(p, loops, ext) for p in props_wl]
    kin_cd = kinematics_to_centerdot(kin_wl, loops, ext)
    linear_idx = detect_linear_propagators(props_wl, loops)

    per_integral: list[dict[str, Any]] = []
    for vec in integrals:
        sign = subtropica_universal_sign(vec) if apply_universal_sign else 1
        per_integral.append(
            {
                "exponents": list(vec),
                "sum_exponents": sum(vec),
                "sign_factor": sign,
                "method_polys_and_pairs": "Standard",
            }
        )

    warnings: list[str] = [
        'Always pass "LoopMomenta" explicitly to STIntegrate Form 2 and bind eps = SubTropica`eps.'
    ]
    if linear_idx:
        warnings.append(
            f"Linear/eikonal propagators detected at positions {linear_idx}: "
            'enforcing "MethodPolysAndPairs" -> "Standard".'
        )

    norm_wl = custom_normalization_wl or "Automatic"
    primary_sign = per_integral[0]["sign_factor"] if per_integral else 1
    return {
        "target_tool": "subtropica",
        "target_expressions": {
            "family_id": family["family_id"],
            "loops_wl": "{" + ", ".join(loops) + "}",
            "prop_centerdot_wl": "{" + ", ".join(prop_cd) + "}",
            "kin_centerdot_wl": "{" + ", ".join(kin_cd) + "}",
            "normalization_wl": norm_wl,
            "integrals": per_integral,
            "post_rules_wl": "{mzv[2] -> Pi^2/6, mzv[n_Integer] :> Zeta[n]}",
        },
        "prefactor_ratio_wl": f"({primary_sign})" if apply_universal_sign else "1",
        "sign_factor": primary_sign,
        "measure_notes": [
            'SubTropica Form 2 "Normalization" -> Automatic already includes exp(L*EulerGamma*eps) per L loops.',
            "Universal Sign Theorem (SubTropica.wl): v1.2.x omits (-1)^Sum[nu] (apply externally); v2.0.0+ includes stPropagatorSignPhase built into STSymanzik (auto-detected at runtime so external_sign_multiplier = 1).",
        ],
        "warnings": warnings,
    }


def _format_wl_numeric_val(v: Any) -> str:
    """Format a kinematic point value for Mathematica without degrading exact integers to machine float 1.0."""
    if isinstance(v, bool):
        raise ValueError(f"Boolean value {v!r} is not valid in numeric_point")
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    text = str(v).strip()
    if text.lower() in {"nan", "inf", "-inf", "+inf"}:
        raise ValueError("Non-finite kinematic point")
    if re.fullmatch(r"[+-]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)[eE][+-]?[0-9]+", text):
        return str(Fraction(text))
    return text


def translate_family_to_amflow(
    family: dict[str, Any],
    integrals: Sequence[Sequence[int]],
    *,
    target_max_eps_order: int = 0,
    headroom: int = 2,
    numeric_point: dict[str, int | float | str] | None = None,
    precision_digits: int = 30,
    apply_msbar_factor: bool = True,
) -> dict[str, Any]:
    """Translate an integral family into AMFlow 1.x/2.0 inputs with safety guards."""
    loops: list[str] = list(family["loops"])
    n_loops = len(loops)
    props_wl: list[str] = list(family["propagators_wl"])
    kin_wl: list[str] = list(family.get("kinematics_wl", []))

    linear_idx = detect_linear_propagators(props_wl, loops)
    has_linear = bool(linear_idx)
    kin_region = detect_kinematic_region(kin_wl, numeric_point=numeric_point, has_linear=has_linear)
    recursion_mode = choose_amflow_recursion_mode(kin_region, has_linear)
    amflow_epsorder = compute_amflow_epsorder(target_max_eps_order, n_loops, headroom=headroom)

    prescriptions = family.get("feynman_prescriptions") or [1] * n_loops
    if len(prescriptions) != n_loops:
        raise ValueError(
            f"AMFlowInfo['Prescription'] length ({len(prescriptions)}) must equal "
            f"Length[Loop] ({n_loops})"
        )
    cut_vector = family.get("cut_vector") or [0] * len(props_wl)
    if len(cut_vector) != len(props_wl):
        raise ValueError(
            f"AMFlowInfo['Cut'] length ({len(cut_vector)}) must equal "
            f"Length[Propagator] ({len(props_wl)})"
        )

    family_id = family["family_id"]
    family_wl = wl_family_symbol(family_id)
    targets_wl = [f"j[{family_wl}, {', '.join(str(a) for a in vec)}]" for vec in integrals]
    msbar_factor = f"Exp[{n_loops}*EulerGamma*eps]" if apply_msbar_factor else "1"

    warnings: list[str] = []
    if recursion_mode == "AMF":
        warnings.append(
            f'Enforcing "RecursionMode" -> "AMF" (kinematic_region={kin_region}, has_linear={has_linear}); '
            'AMFlow 2.0 "FT" mode is restricted to strictly Euclidean quadratic integrals.'
        )
    warnings.append(
        f"Computed AMFlow epsorder = {amflow_epsorder} (target K={target_max_eps_order} + 2*L={2*n_loops} "
        f"+ headroom={headroom}) to prevent FitEps edge-order truncation error."
    )

    return {
        "target_tool": "amflow",
        "target_expressions": {
            "family_id": family_id,
            "family_wl": family_wl,
            "loops_wl": "{" + ", ".join(loops) + "}",
            "legs_wl": "{" + ", ".join(family.get("external_momenta", [])) + "}",
            "conservation_wl": "{" + ", ".join(family.get("conservation", [])) + "}",
            "replacement_wl": "{" + ", ".join(kin_wl) + "}",
            "propagators_wl": "{" + ", ".join(props_wl) + "}",
            "prescriptions_wl": "{" + ", ".join(str(p) for p in prescriptions) + "}",
            "cut_wl": "{" + ", ".join(str(c) for c in cut_vector) + "}",
            "numeric_wl": "{" + ", ".join(f"{k} -> {_format_wl_numeric_val(v)}" for k, v in (numeric_point or {}).items()) + "}",
            "targets_wl": "{" + ", ".join(targets_wl) + "}",
            "precision_digits": precision_digits,
            "target_max_eps_order": target_max_eps_order,
            "amflow_epsorder": amflow_epsorder,
            "recursion_mode": recursion_mode,
            "kinematic_region": kin_region,
            "has_linear_propagators": has_linear,
        },
        "prefactor_ratio_wl": msbar_factor,
        "sign_factor": 1,
        "amflow_epsorder": amflow_epsorder,
        "recursion_mode": recursion_mode,
        "measure_notes": [
            "AMFlow uses bare 1/(i pi^(d/2)) per loop (exact Minkowski sign, NO exp(L*EulerGamma*eps)).",
            f"Multiply padded AMFlow series by {msbar_factor} BEFORE truncating to eps^{target_max_eps_order}.",
        ],
        "warnings": warnings,
    }


def convert_conventions(
    family: dict[str, Any],
    source_tool: str,
    target_tool: TargetTool,
    integrals: Sequence[Sequence[int]],
    *,
    target_max_eps_order: int = 0,
    headroom: int = 2,
    numeric_point: dict[str, float | str] | None = None,
    precision_digits: int = 30,
    custom_normalization_wl: str | None = None,
    apply_universal_sign: bool = True,
    apply_msbar_factor: bool = True,
) -> dict[str, Any]:
    """Dispatch deterministic family/integral convention translation for the requested target tool."""
    if target_tool == "kira":
        res = translate_family_to_kira(family, integrals)
    elif target_tool == "fire":
        res = translate_family_to_fire(family, integrals)
    elif target_tool == "blade":
        res = translate_family_to_blade(family, integrals)
    elif target_tool == "subtropica":
        res = translate_family_to_subtropica(
            family,
            integrals,
            custom_normalization_wl=custom_normalization_wl,
            apply_universal_sign=apply_universal_sign,
        )
    elif target_tool == "amflow":
        res = translate_family_to_amflow(
            family,
            integrals,
            target_max_eps_order=target_max_eps_order,
            headroom=headroom,
            numeric_point=numeric_point,
            precision_digits=precision_digits,
            apply_msbar_factor=apply_msbar_factor,
        )
    else:
        raise ValueError(f"Unsupported target_tool: {target_tool!r}")

    res["source_tool"] = source_tool
    res["qft_to_msbar_wl"] = qft_to_msbar_factor(len(family["loops"]))
    return res
