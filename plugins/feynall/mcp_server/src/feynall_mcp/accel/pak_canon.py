"""Exact Symanzik (U, F) polynomial builder, Lee scaleless-zero detector,
Alexey Pak canonicalizer (arXiv:1111.0868), persistent MI SQLite cache, and
read-only local SubTropica library index (strictly honoring LICENSE-DATA).
"""

from __future__ import annotations

import ast
import hashlib
import itertools
import json
import os
import re
import sqlite3
import time
from collections import defaultdict
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timezone
from fractions import Fraction
from functools import lru_cache
from graphlib import TopologicalSorter
from math import gcd
from operator import add, itemgetter
from pathlib import Path
from typing import Any, Iterator, Sequence

from feynall_mcp.accel.cnickel import (
    CNickelError,
    DEFAULT_TEX_CHARS,
    MAX_FILE_BYTES,
    MAX_QUERY,
    MAX_V1_FILE_BYTES,
    OversizedFileError,
    UNTRUSTED_DATA_NOTICE,
    UnsafePathError,
    canonical_nickel_index,
    canonicalize_graph,
    compute_graph_label_maps,
    iter_v2_library_entries,
    parse_v1_library_json,
    read_json_safe,
    sanitize_results_payload,
    sanitize_text,
)
from feynall_mcp.encoding import normalize_posix_path, resolve_data_dir

SUBTROPICA_DATA_ATTRIBUTION = (
    'S. Mizera, M. Giroux, G. Salvatori, "SubTropica" (2025-2026), '
    "https://subtropi.ca (library-bundled data: CC BY-NC-SA 4.0, No ML)"
)

# Sparse scalar linear combination over kinematic invariant symbols:
# {inv_monomial_tuple -> Fraction}, where inv_monomial_tuple is sorted tuple of (sym, power)
ScalarExpr = dict[tuple[tuple[str, int], ...], Fraction]
# Sparse polynomial in Feynman parameters x_0..x_{m-1}: {exp_tuple -> ScalarExpr}
FeynPoly = dict[tuple[int, ...], ScalarExpr]
QuadraticForm = tuple[list[list[Fraction]], list[list[Fraction]], ScalarExpr]

_UNIT_MON: tuple[tuple[str, int], ...] = ()


# ---------------------------------------------------------------------------
# Exact Rational Scalar Expressions (pure Python stdlib Fractions)
# ---------------------------------------------------------------------------


def _scalar_zero() -> ScalarExpr:
    return {}


def _scalar_const(val: int | Fraction) -> ScalarExpr:
    f = Fraction(val)
    return {_UNIT_MON: f} if f != 0 else {}


def _scalar_sym(sym: str, power: int = 1) -> ScalarExpr:
    if power == 0:
        return _scalar_const(1)
    return {((sym, power),): Fraction(1)}


def _mul_mon(m1: tuple[tuple[str, int], ...], m2: tuple[tuple[str, int], ...]) -> tuple[tuple[str, int], ...]:
    if not m1:
        return m2
    if not m2:
        return m1
    counts: dict[str, int] = dict(m1)
    for k, v in m2:
        counts[k] = counts.get(k, 0) + v
    return tuple(sorted((k, v) for k, v in counts.items() if v != 0))


def _scalar_add(a: ScalarExpr, b: ScalarExpr, scale: Fraction = Fraction(1)) -> ScalarExpr:
    if not b or scale == 0:
        return dict(a)
    out = dict(a)
    for m, c in b.items():
        nv = c if scale == 1 else c * scale
        if m in out:
            nv += out[m]
        if nv == 0:
            out.pop(m, None)
        else:
            out[m] = nv
    return out


def _scalar_mul(a: ScalarExpr, b: ScalarExpr) -> ScalarExpr:
    if not a or not b:
        return {}
    if len(a) == 1 and _UNIT_MON in a:
        return _scalar_scale(b, a[_UNIT_MON])
    if len(b) == 1 and _UNIT_MON in b:
        return _scalar_scale(a, b[_UNIT_MON])
    out: ScalarExpr = {}
    for m1, c1 in a.items():
        for m2, c2 in b.items():
            m = _mul_mon(m1, m2)
            nv = c1 * c2
            if m in out:
                nv += out[m]
            if nv == 0:
                out.pop(m, None)
            else:
                out[m] = nv
    return out


def _scalar_scale(a: ScalarExpr, f: Fraction) -> ScalarExpr:
    if f == 0 or not a:
        return {}
    if f == 1:
        return dict(a)
    return {m: c * f for m, c in a.items()}


def _scalar_canonical_key(a: ScalarExpr) -> tuple[tuple[tuple[tuple[str, int], ...], int, int], ...]:
    return tuple(sorted((m, c.numerator, c.denominator) for m, c in a.items()))


def _scalar_to_str(a: ScalarExpr) -> str:
    if not a:
        return "0"
    parts: list[str] = []
    for m, c in sorted(a.items()):
        m_str = "*".join(f"{k}^{p}" if p != 1 else k for k, p in m)
        if not m_str:
            parts.append(str(c))
        elif c == 1:
            parts.append(m_str)
        elif c == -1:
            parts.append(f"-{m_str}")
        else:
            parts.append(f"({c})*{m_str}")
    return " + ".join(parts).replace("+ -", "- ")


# ---------------------------------------------------------------------------
# Lightweight Tokenizer & Recursive-Descent Parser for WL Scalar Expressions
# ---------------------------------------------------------------------------

_TOKEN_RE = re.compile(
    r"\s*(?:(\d+)|([A-Za-z][A-Za-z0-9_]*(?:\[[A-Za-z0-9_]+\])?)|(\^|\+|\-|\*|/|\(|\)|,))"
)


def _tokenize_expr(expr: str) -> list[str]:
    tokens: list[str] = []
    pos = 0
    s = expr.strip()
    while pos < len(s):
        m = _TOKEN_RE.match(s, pos)
        if not m:
            # Skip whitespace or unknown unicode dot
            if s[pos] in "·":
                tokens.append("*")
                pos += 1
                continue
            raise ValueError(f"Unexpected character {s[pos]!r} at pos {pos} in expression: {expr!r}")
        tok = m.group(1) or m.group(2) or m.group(3)
        tokens.append(tok)
        pos = m.end()
    return tokens


def parse_scalar_expr(expr: str) -> ScalarExpr:
    """Parse a rational polynomial expression in kinematic invariants (e.g. '(MM1 + MM2 - MM3)/2')."""
    tokens = _tokenize_expr(expr)
    idx = 0

    def peek() -> str | None:
        return tokens[idx] if idx < len(tokens) else None

    def consume(expected: str | None = None) -> str:
        nonlocal idx
        tok = tokens[idx]
        if expected is not None and tok != expected:
            raise ValueError(f"Expected {expected!r}, got {tok!r} in {expr!r}")
        idx += 1
        return tok

    def parse_add() -> ScalarExpr:
        val = parse_mul()
        while peek() in ("+", "-"):
            op = consume()
            rhs = parse_mul()
            val = _scalar_add(val, rhs, Fraction(1) if op == "+" else Fraction(-1))
        return val

    def parse_mul() -> ScalarExpr:
        val = parse_unary()
        while peek() in ("*", "/"):
            op = consume()
            rhs = parse_unary()
            if op == "*":
                val = _scalar_mul(val, rhs)
            else:
                if len(rhs) == 1 and _UNIT_MON in rhs:
                    val = _scalar_scale(val, Fraction(1) / rhs[_UNIT_MON])
                else:
                    raise ValueError(f"Non-numeric denominator in scalar expression: {expr!r}")
        return val

    def parse_unary() -> ScalarExpr:
        if peek() == "+":
            consume()
            return parse_unary()
        if peek() == "-":
            consume()
            return _scalar_scale(parse_unary(), Fraction(-1))
        return parse_pow()

    def parse_pow() -> ScalarExpr:
        base = parse_atom()
        if peek() == "^":
            consume()
            exp_val = parse_unary()
            if len(exp_val) != 1 or _UNIT_MON not in exp_val or exp_val[_UNIT_MON].denominator != 1:
                raise ValueError(f"Non-integer exponent in scalar expression: {expr!r}")
            p = int(exp_val[_UNIT_MON])
            if p < 0:
                raise ValueError(f"Negative exponent in scalar expression: {expr!r}")
            res = _scalar_const(1)
            for _ in range(p):
                res = _scalar_mul(res, base)
            return res
        return base

    def parse_atom() -> ScalarExpr:
        tok = peek()
        if tok is None:
            raise ValueError(f"Unexpected end of expression: {expr!r}")
        if tok == "(":
            consume("(")
            v = parse_add()
            consume(")")
            return v
        consume()
        if tok[0].isdigit():
            return _scalar_const(Fraction(tok))
        return _scalar_sym(tok, 1)

    res = parse_add()
    if idx != len(tokens):
        raise ValueError(f"Trailing tokens {tokens[idx:]} in scalar expression: {expr!r}")
    return res


# ---------------------------------------------------------------------------
# Vector & Propagator Parser + External Gram Matrix Solver
# ---------------------------------------------------------------------------


MomentumVectors = dict[str, dict[str, Fraction]]


def _parse_linear_momentum(expr: str, momentum_names: set[str] | MomentumVectors) -> dict[str, Fraction]:
    """Parse a linear combination of momenta like 'k1 + k2 - p1 - p2'."""
    tokens = _tokenize_expr(expr)
    idx = 0

    def peek() -> str | None:
        return tokens[idx] if idx < len(tokens) else None

    def consume() -> str:
        nonlocal idx
        if idx >= len(tokens):
            raise ValueError(f"Unexpected end of momentum expression: {expr!r}")
        t = tokens[idx]
        idx += 1
        return t

    def add_vec(a: dict[str, Fraction], b: dict[str, Fraction], scale: Fraction = Fraction(1)) -> dict[str, Fraction]:
        out = dict(a)
        for k, v in b.items():
            nv = out.get(k, Fraction(0)) + v * scale
            if nv == 0:
                out.pop(k, None)
            else:
                out[k] = nv
        return out

    def parse_add() -> dict[str, Fraction]:
        v = parse_term()
        while peek() in ("+", "-"):
            op = consume()
            rhs = parse_term()
            v = add_vec(v, rhs, Fraction(1) if op == "+" else Fraction(-1))
        return v

    def parse_term() -> dict[str, Fraction]:
        sign = Fraction(1)
        while peek() in ("+", "-"):
            if consume() == "-":
                sign = -sign
        scale = sign
        vec: dict[str, Fraction] | None = None
        while True:
            tok = peek()
            if tok is None:
                raise ValueError(f"Missing factor in momentum expression: {expr!r}")
            if vec is not None and (tok == "(" or tok in momentum_names):
                raise ValueError(f"Nonlinear momentum product in {expr!r}")
            if tok == "(":
                consume()
                vec = parse_add()
                if consume() != ")":
                    raise ValueError(f"Unbalanced momentum expression: {expr!r}")
            elif tok[0].isdigit():
                scale *= Fraction(consume())
            elif tok in momentum_names:
                name = consume()
                vec = momentum_names[name] if isinstance(momentum_names, dict) else {name: Fraction(1)}
            else:
                raise ValueError(f"Unknown momentum token {tok!r} in {expr!r} (known: {sorted(momentum_names)})")
            while peek() == "/":
                consume()
                denom = Fraction(consume())
                if not denom:
                    raise ValueError(f"Zero denominator in momentum expression: {expr!r}")
                scale /= denom
            if peek() != "*":
                break
            consume()
        if vec is None:
            if scale != 0:
                raise ValueError(f"Expected a momentum or zero in {expr!r}")
            return {}
        return {k: v * scale for k, v in vec.items() if v * scale != 0}

    out = parse_add()
    if idx != len(tokens):
        raise ValueError(f"Unexpected trailing tokens {tokens[idx:]} in momentum expr {expr!r}")
    return out


def _solve_rational_linear_system(
    rows: list[list[Fraction]],
    rhs_list: list[ScalarExpr],
    n_vars: int,
) -> list[ScalarExpr | None]:
    """Exact Gaussian elimination over Q solving A * x = rhs (where rhs entries are ScalarExpr)."""
    m = len(rows)
    mat = [list(r) for r in rows]
    rhs = [dict(b) for b in rhs_list]
    piv_cols: list[int] = []
    r_idx = 0
    for col in range(n_vars):
        pivot = None
        for r in range(r_idx, m):
            if mat[r][col] != 0:
                pivot = r
                break
        if pivot is None:
            continue
        mat[r_idx], mat[pivot] = mat[pivot], mat[r_idx]
        rhs[r_idx], rhs[pivot] = rhs[pivot], rhs[r_idx]
        inv_p = Fraction(1) / mat[r_idx][col]
        mat[r_idx] = [v * inv_p for v in mat[r_idx]]
        rhs[r_idx] = _scalar_scale(rhs[r_idx], inv_p)
        for r in range(m):
            if r != r_idx and mat[r][col] != 0:
                fac = mat[r][col]
                mat[r] = [mat[r][c] - fac * mat[r_idx][c] for c in range(n_vars)]
                rhs[r] = _scalar_add(rhs[r], rhs[r_idx], -fac)
        piv_cols.append(col)
        r_idx += 1

    sol: list[ScalarExpr | None] = [None] * n_vars
    for r, pcol in enumerate(piv_cols):
        # Determined iff no other nonzero columns remain in row r
        if all(mat[r][c] == 0 for c in range(n_vars) if c != pcol):
            sol[pcol] = rhs[r]
    return sol


def _external_vectors(external_momenta: Sequence[str], conservation: Sequence[str]) -> MomentumVectors:
    """Resolve unlisted names like pH -> p1 + p2 in the declared external basis.

    A listed LHS is still a constraint on the Gram matrix. An unlisted symbol
    is an alias, so its definition must not remove a basis momentum.
    """
    vectors = {p: {p: Fraction(1)} for p in external_momenta}
    aliases: dict[str, str] = {}
    for rule in conservation:
        lhs, arrow, rhs = rule.partition("->")
        lhs = lhs.strip()
        symbol = _TOKEN_RE.fullmatch(lhs)
        if arrow and lhs not in vectors and symbol and symbol.group(2):
            if lhs in aliases or not rhs.strip():
                raise ValueError(f"Invalid or duplicate external momentum alias: {rule!r}")
            aliases[lhs] = rhs
    if aliases:
        # Resolve chains in either order and reject circular definitions.
        deps = {name: set(_tokenize_expr(rhs)) & aliases.keys() for name, rhs in aliases.items()}
        for name in TopologicalSorter(deps).static_order():
            vectors[name] = _parse_linear_momentum(aliases[name], vectors)
    return vectors


def build_external_gram_matrix(
    external_momenta: Sequence[str],
    kinematics_wl: Sequence[str],
    conservation: Sequence[str] = (),
) -> dict[tuple[int, int], ScalarExpr]:
    """Solve all external scalar products p_i · p_j as exact ScalarExpr in kinematic invariants."""
    vectors = _external_vectors(external_momenta, conservation)
    return _build_external_gram_matrix(external_momenta, kinematics_wl, conservation, vectors)


def _build_external_gram_matrix(
    external_momenta: Sequence[str],
    kinematics_wl: Sequence[str],
    conservation: Sequence[str],
    vectors: MomentumVectors,
) -> dict[tuple[int, int], ScalarExpr]:
    ext = list(external_momenta)
    n_ext = len(ext)
    if n_ext == 0:
        return {}

    pair_list = [(i, j) for i in range(n_ext) for j in range(i, n_ext)]
    pair_idx = {pair: k for k, pair in enumerate(pair_list)}
    n_vars = len(pair_list)

    # Apply momentum conservation substitutions (e.g. p4 -> -p1 - p2 - p3) as equations p_k · (lhs - rhs) = 0
    rows: list[list[Fraction]] = []
    rhs_list: list[ScalarExpr] = []

    def add_dot_equation(v1: dict[str, Fraction], v2: dict[str, Fraction], rhs_expr: ScalarExpr) -> None:
        row = [Fraction(0)] * n_vars
        for m1, c1 in v1.items():
            for m2, c2 in v2.items():
                i, j = ext.index(m1), ext.index(m2)
                if i > j:
                    i, j = j, i
                row[pair_idx[(i, j)]] += c1 * c2
        if any(v != 0 for v in row):
            rows.append(row)
            rhs_list.append(rhs_expr)

    # Conservation rules: e.g. "p4 -> -p1 - p2 - p3" or "p1 + p2 + p3 + p4 == 0"
    for rule in conservation:
        r_str = rule.strip()
        if "->" in r_str:
            lhs_s, rhs_s = [p.strip() for p in r_str.split("->", 1)]
            if lhs_s in vectors and lhs_s not in ext:
                continue  # already resolved as an alias
            diff_vec = _parse_linear_momentum(f"({lhs_s}) - ({rhs_s})", vectors)
        elif "==" in r_str:
            lhs_s, rhs_s = [p.strip() for p in r_str.split("==", 1)]
            diff_vec = _parse_linear_momentum(f"({lhs_s}) - ({rhs_s})" if rhs_s != "0" else lhs_s, vectors)
        else:
            continue
        for p_name in ext:
            add_dot_equation({p_name: Fraction(1)}, diff_vec, _scalar_zero())

    # Heuristic: if 4 external momenta p1..p4 and kinematics has 6 standard 2->2 rules with no explicit conservation,
    # check if momentum conservation p1+p2+p3+p4=0 is implicitly assumed when kinematics leaves dots underdetermined.
    def _ingest_kin_rule(rule: str) -> None:
        if "->" not in rule:
            return
        lhs_s, rhs_s = [p.strip() for p in rule.split("->", 1)]
        rhs_val = parse_scalar_expr(rhs_s)
        # Case 1: CenterDot[a, b]
        cd = re.fullmatch(r"CenterDot\s*\[(.+),(.+)\]", lhs_s)
        if cd:
            v1 = _parse_linear_momentum(cd.group(1), vectors)
            v2 = _parse_linear_momentum(cd.group(2), vectors)
            add_dot_equation(v1, v2, rhs_val)
            return
        # Case 2: (expr)^2 or p^2
        sq = re.fullmatch(r"(?:\((.+)\)|([A-Za-z][A-Za-z0-9_\[\]]*))\s*\^\s*2", lhs_s)
        if sq:
            base = (sq.group(1) or sq.group(2) or "").strip()
            v = _parse_linear_momentum(base, vectors)
            add_dot_equation(v, v, rhs_val)
            return
        # Case 3: a * b (two external momentum factors)
        if "*" in lhs_s:
            p1_s, p2_s = [p.strip() for p in lhs_s.split("*", 1)]
            v1 = _parse_linear_momentum(p1_s, vectors)
            v2 = _parse_linear_momentum(p2_s, vectors)
            add_dot_equation(v1, v2, rhs_val)

    for rule in kinematics_wl:
        _ingest_kin_rule(rule)

    sol = _solve_rational_linear_system(rows, rhs_list, n_vars)
    # If underdetermined and conservation was omitted on a standard 2->2 (4 legs), try p1+p2+p3+p4=0
    if any(s is None for s in sol) and not conservation and n_ext == 4:
        sum_vec = {p: Fraction(1) for p in ext}
        rows_cons = list(rows)
        rhs_cons = list(rhs_list)
        for p_name in ext:
            row = [Fraction(0)] * n_vars
            for m2, c2 in sum_vec.items():
                i, j = ext.index(p_name), ext.index(m2)
                if i > j:
                    i, j = j, i
                row[pair_idx[(i, j)]] += c2
            rows_cons.append(row)
            rhs_cons.append(_scalar_zero())
        sol_cons = _solve_rational_linear_system(rows_cons, rhs_cons, n_vars)
        if sum(x is not None for x in sol_cons) > sum(x is not None for x in sol):
            sol = sol_cons

    gram: dict[tuple[int, int], ScalarExpr] = {}
    for k, (i, j) in enumerate(pair_list):
        if sol[k] is not None:
            val = sol[k]
        else:
            sym_name = f"dot_{ext[i]}_{ext[j]}"
            val = _scalar_sym(sym_name, 1)
        gram[(i, j)] = val  # type: ignore[assignment]
        gram[(j, i)] = val  # type: ignore[assignment]
    return gram


def _split_top_level_sum(expr: str) -> list[tuple[Fraction, str]]:
    """Split expression at top-level + and - outside parentheses/brackets."""
    s = expr.strip()
    out: list[tuple[Fraction, str]] = []
    depth = 0
    buf: list[str] = []
    sign = Fraction(1)
    for ch in s:
        if ch in "([{":
            depth += 1
            buf.append(ch)
        elif ch in ")]}":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif depth == 0 and ch in "+-":
            tok = "".join(buf).strip()
            if tok:
                out.append((sign, tok))
                buf = []
                sign = Fraction(1) if ch == "+" else Fraction(-1)
            else:
                if ch == "-":
                    sign = -sign
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        out.append((sign, tail))
    return out


def parse_propagator_quadratic_form(
    prop_wl: str,
    loops: Sequence[str],
    external_momenta: Sequence[str],
    gram: dict[tuple[int, int], ScalarExpr],
    *,
    external_vectors: MomentumVectors | None = None,
) -> QuadraticForm:
    """Parse a quadratic or linear Minkowski propagator D_e into (A, B, C):
        D_e = sum_{i,j} A_{ij} (k_i·k_j) + 2 sum_{i,a} B_{i,a} (k_i·p_a) + C
    where A is L x L symmetric Fraction matrix, B is L x E Fraction matrix, C is ScalarExpr.
    """
    n_l = len(loops)
    n_e = len(external_momenta)
    loop_idx = {k: i for i, k in enumerate(loops)}
    ext_idx = {p: a for a, p in enumerate(external_momenta)}
    all_moms = dict(external_vectors) if external_vectors is not None else _external_vectors(external_momenta, ())
    all_moms.update({k: {k: Fraction(1)} for k in loops})

    A = [[Fraction(0)] * n_l for _ in range(n_l)]
    B = [[Fraction(0)] * n_e for _ in range(n_l)]
    C: ScalarExpr = _scalar_zero()

    def add_dot_pair(v1: dict[str, Fraction], v2: dict[str, Fraction], coeff: Fraction) -> None:
        nonlocal C
        for m1, c1 in v1.items():
            for m2, c2 in v2.items():
                w = coeff * c1 * c2
                if w == 0:
                    continue
                if m1 in loop_idx and m2 in loop_idx:
                    i, j = loop_idx[m1], loop_idx[m2]
                    if i == j:
                        A[i][i] += w
                    else:
                        A[i][j] += w / 2
                        A[j][i] += w / 2
                elif m1 in loop_idx and m2 in ext_idx:
                    B[loop_idx[m1]][ext_idx[m2]] += w / 2
                elif m2 in loop_idx and m1 in ext_idx:
                    B[loop_idx[m2]][ext_idx[m1]] += w / 2
                elif m1 in ext_idx and m2 in ext_idx:
                    C = _scalar_add(C, gram[(ext_idx[m1], ext_idx[m2])], w)

    for sign, term in _split_top_level_sum(prop_wl):
        t = term.strip()
        # Check CenterDot[a, b]
        cd = re.fullmatch(r"CenterDot\s*\[(.+),(.+)\]", t)
        if cd:
            v1 = _parse_linear_momentum(cd.group(1), all_moms)
            v2 = _parse_linear_momentum(cd.group(2), all_moms)
            add_dot_pair(v1, v2, sign)
            continue

        # Check (expr)^2 or mom^2
        sq = re.fullmatch(r"(?:\((.+)\)|([A-Za-z][A-Za-z0-9_\[\]]*))\s*\^\s*2", t)
        if sq:
            base = (sq.group(1) or sq.group(2) or "").strip()
            toks = _tokenize_expr(base)
            if any(tk in all_moms for tk in toks):
                v = _parse_linear_momentum(base, all_moms)
                add_dot_pair(v, v, sign)
                continue

        # Check product involving momentum vectors (e.g. k1*momlc, 2*k1*p, (k1+k2)*n)
        toks = _tokenize_expr(t)
        if any(tk in all_moms for tk in toks):
            # Split top-level '*' factors
            factors: list[str] = []
            depth = 0
            buf: list[str] = []
            for ch in t:
                if ch in "([{":
                    depth += 1
                    buf.append(ch)
                elif ch in ")]}":
                    depth = max(0, depth - 1)
                    buf.append(ch)
                elif depth == 0 and ch in "*·":
                    factors.append("".join(buf).strip())
                    buf = []
                else:
                    buf.append(ch)
            if buf:
                factors.append("".join(buf).strip())

            num_coeff = sign
            vec_factors: list[dict[str, Fraction]] = []
            for f in factors:
                ft = _tokenize_expr(f)
                if any(tk in all_moms for tk in ft):
                    vec_factors.append(_parse_linear_momentum(f, all_moms))
                else:
                    sv = parse_scalar_expr(f)
                    if len(sv) == 1 and _UNIT_MON in sv:
                        num_coeff *= sv[_UNIT_MON]
                    else:
                        raise ValueError(f"Symbolic multiplier on momentum term unsupported: {t!r}")
            if len(vec_factors) != 2:
                raise ValueError(f"Expected bilinear momentum dot product in {t!r}, got {len(vec_factors)} vectors")
            add_dot_pair(vec_factors[0], vec_factors[1], num_coeff)
            continue

        # Pure scalar term (mass squared or constant shift like -mb^2, +1, -msq)
        C = _scalar_add(C, parse_scalar_expr(t), sign)

    return A, B, C


# ---------------------------------------------------------------------------
# Sparse Multivariate Feynman-Parameter Polynomials (U and F)
# ---------------------------------------------------------------------------


def _poly_add(a: FeynPoly, b: FeynPoly, scale: Fraction = Fraction(1)) -> FeynPoly:
    if not b or scale == 0:
        return {e: dict(c) for e, c in a.items()}
    out = {e: dict(c) for e, c in a.items()}
    for e, c in b.items():
        nv = _scalar_add(out.get(e, {}), c, scale)
        if nv:
            out[e] = nv
        else:
            out.pop(e, None)
    return out


def _poly_mul(a: FeynPoly, b: FeynPoly) -> FeynPoly:
    if not a or not b:
        return {}
    out: FeynPoly = {}
    for e1, c1 in a.items():
        for e2, c2 in b.items():
            e = tuple(x + y for x, y in zip(e1, e2))
            prod = _scalar_mul(c1, c2)
            if not prod:
                continue
            nv = _scalar_add(out[e], prod) if e in out else prod
            if nv:
                out[e] = nv
            else:
                out.pop(e, None)
    return out


def _poly_det(mat: list[list[FeynPoly]], n_vars: int) -> FeynPoly:
    """Exact determinant of an L x L matrix of FeynPoly (L <= 5)."""
    n = len(mat)
    if n == 0:
        return {(0,) * n_vars: _scalar_const(1)}
    if n == 1:
        return {e: dict(c) for e, c in mat[0][0].items()}
    if n == 2:
        t1 = _poly_mul(mat[0][0], mat[1][1])
        t2 = _poly_mul(mat[0][1], mat[1][0])
        return _poly_add(t1, t2, Fraction(-1))
    res: FeynPoly = {}
    for col in range(n):
        entry = mat[0][col]
        if not entry:
            continue
        minor = [[mat[r][c] for c in range(n) if c != col] for r in range(1, n)]
        cof = _poly_mul(entry, _poly_det(minor, n_vars))
        res = _poly_add(res, cof, Fraction(1 if col % 2 == 0 else -1))
    return res


def _poly_adjugate(mat: list[list[FeynPoly]], n_vars: int) -> list[list[FeynPoly]]:
    n = len(mat)
    if n == 1:
        return [[{(0,) * n_vars: _scalar_const(1)}]]
    adj: list[list[FeynPoly]] = [[{} for _ in range(n)] for _ in range(n)]
    for r in range(n):
        for c in range(n):
            minor = [[mat[i][j] for j in range(n) if j != c] for i in range(n) if i != r]
            det_m = _poly_det(minor, n_vars)
            sign = Fraction(1 if (r + c) % 2 == 0 else -1)
            adj[c][r] = _poly_add({}, det_m, sign)
    return adj


class _SymanzikFamily:
    """Reuse the Gram matrix and only parse propagators active in this batch."""

    def __init__(
        self, loops: Sequence[str], external: Sequence[str], propagators: Sequence[str],
        kinematics: Sequence[str], conservation: Sequence[str],
    ) -> None:
        self.loops = loops
        self.external = external
        self.propagators = propagators
        self.vectors = _external_vectors(external, conservation)
        if set(loops).intersection(self.vectors):
            raise ValueError("Loop and external momentum names (including aliases) must be distinct")
        self.gram = _build_external_gram_matrix(external, kinematics, conservation, self.vectors)
        self._forms: dict[int, QuadraticForm] = {}

    def form(self, index: int) -> QuadraticForm:
        if index not in self._forms:
            self._forms[index] = parse_propagator_quadratic_form(
                self.propagators[index], self.loops, self.external, self.gram, external_vectors=self.vectors
            )
        return self._forms[index]


def _sector_polynomials(family: _SymanzikFamily, active_pos: Sequence[int]) -> tuple[FeynPoly, FeynPoly]:
    """Positive powers select propagators. Their magnitudes do not enter U or F."""
    n_active = len(active_pos)
    if not n_active:
        return {}, {}
    n_l = len(family.loops)
    n_e = len(family.external)
    # Build L x L matrix M(x), L x E matrix Q(x), and scalar J(x) as FeynPoly over x_0..x_{n_active-1}
    M: list[list[FeynPoly]] = [[{} for _ in range(n_l)] for _ in range(n_l)]
    Q: list[list[FeynPoly]] = [[{} for _ in range(n_e)] for _ in range(n_l)]
    J: FeynPoly = {}

    for var_i, prop_idx in enumerate(active_pos):
        A, B, C = family.form(prop_idx)
        unit_e = tuple(1 if k == var_i else 0 for k in range(n_active))
        for i in range(n_l):
            for j in range(n_l):
                if A[i][j] != 0:
                    M[i][j][unit_e] = _scalar_const(A[i][j])
            for a in range(n_e):
                if B[i][a] != 0:
                    Q[i][a][unit_e] = _scalar_const(B[i][a])
        if C:
            J[unit_e] = C

    U = _poly_det(M, n_active)
    # adj(M) and the Gram matrix are symmetric. Accumulate each off-diagonal
    # pair once and double it using exact rational arithmetic.
    qt_adj_q: FeynPoly = {}
    nonzero = [(i, a) for i in range(n_l) for a in range(n_e) if Q[i][a]]
    if nonzero:
        adjM = _poly_adjugate(M, n_active)
        for (i, a), (j, b) in itertools.combinations_with_replacement(nonzero, 2):
            g_ab = family.gram[a, b]
            if not g_ab or not adjM[i][j]:
                continue
            term = _poly_mul(_poly_mul(Q[i][a], Q[j][b]), adjM[i][j])
            scaled = {exp: _scalar_mul(sc, g_ab) for exp, sc in term.items()}
            qt_adj_q = _poly_add(qt_adj_q, scaled, Fraction(1 if (i, a) == (j, b) else 2))

    return U, _poly_add(qt_adj_q, _poly_mul(U, J), Fraction(-1))


def compute_symanzik_uf(
    loops: Sequence[str],
    external_momenta: Sequence[str],
    propagators_wl: Sequence[str],
    kinematics_wl: Sequence[str],
    indices: Sequence[int],
    conservation: Sequence[str] = (),
) -> dict[str, Any]:
    """Compute exact first and second Symanzik polynomials U(x) and F(x) for active propagators (nu_e > 0).

    Follows Minkowski convention D_e = q_e^2 - m_e^2:
      sum_e x_e D_e = k^T M(x) k + 2 k^T Q(x) + J(x)
      U(x) = det M(x)
      F(x) = Q(x)^T adj(M(x)) Q(x) - U(x) J(x)  (positive in Euclidean region; sign does not affect Pak or Lee).
    """
    if len(indices) != len(propagators_wl):
        raise ValueError(f"indices length ({len(indices)}) != propagators_wl length ({len(propagators_wl)})")

    active_pos = [idx for idx, nu in enumerate(indices) if nu > 0]
    active_nu = [int(indices[idx]) for idx in active_pos]
    numerator_pos = [(idx, int(indices[idx])) for idx, nu in enumerate(indices) if nu < 0]
    family = _SymanzikFamily(loops, external_momenta, propagators_wl, kinematics_wl, conservation)
    U, F = _sector_polynomials(family, active_pos)
    return {
        "active_indices": active_pos,
        "active_exponents": active_nu,
        "numerator_exponents": numerator_pos,
        "U": U,
        "F": F,
        "U_terms": len(U),
        "F_terms": len(F),
    }


# ---------------------------------------------------------------------------
# Lee's Exact Scaleless Criterion (arXiv:1310.1145)
# ---------------------------------------------------------------------------


def detect_scaleless_lee(U: FeynPoly, F: FeynPoly, n_active: int) -> tuple[bool, str, list[str] | None]:
    """Exact Lee criterion: integral is scaleless iff U == 0, F == 0, or exists c in Q^n s.t. V*c = 1
    where V are the exponent vectors of G(x) = U(x) + F(x).
    """
    if n_active == 0:
        return True, "no_active_propagators", []
    if not U:
        return True, "U_identically_zero", None
    if not F:
        return True, "F_identically_zero", None

    # U and F normally have distinct homogeneous degrees. If they share
    # monomials, combine coefficients first to respect exact cancellation.
    exps = sorted((*U, *F)) if U.keys().isdisjoint(F) else sorted(_poly_add(U, F))
    if not exps:
        return True, "G_identically_zero", None

    # The exponent matrix is integral. Fraction-free elimination only needs
    # one row per pivot, and a single inconsistent row disproves scalelessness.
    pivots: dict[int, list[int]] = {}
    for exp in exps:
        row = [*exp, 1]
        for col in range(n_active):
            factor = row[col]
            if not factor:
                continue
            if col not in pivots:
                pivots[col] = row
                break
            pivot = pivots[col]
            common = gcd(factor, pivot[col])
            left, right = pivot[col] // common, factor // common
            for j in range(col, n_active + 1):
                row[j] = left * row[j] - right * pivot[j]
        else:
            if row[-1]:
                return False, "non_scaleless", None

    # Back-substitute over Q with the same zero choice for free variables.
    witness = [Fraction(0)] * n_active
    for col in sorted(pivots, reverse=True):
        row = pivots[col]
        rhs = row[-1] - sum(row[j] * witness[j] for j in range(col + 1, n_active) if row[j])
        witness[col] = Fraction(rhs, row[col])
    return True, "lee_criterion_Vc_eq_1", [str(w) for w in witness]


# ---------------------------------------------------------------------------
# Alexey Pak Canonicalizer (arXiv:1111.0868)
# ---------------------------------------------------------------------------


class _PakRows:
    """Prepare exact, order-preserving row codes once for all weights of a polynomial."""

    def __init__(self, poly: FeynPoly) -> None:
        self.raw = [(exp, _scalar_canonical_key(sc)) for exp, sc in poly.items()]
        ranks = {key: i for i, key in enumerate(sorted({key for _, key in self.raw}))}
        self.coeffs = [ranks[key] for _, key in self.raw]
        # After shifting exponents to start at zero, the code for (e1, e2, coeff)
        # is (e1 * radix + e2) * n_coeffs + rank(coeff). Equal-length codes
        # preserve lexicographic order and ties, even for negative exponents.
        minimum = min(map(min, poly), default=0)
        self.radix = max(map(max, poly), default=0) - minimum + 1
        self.columns = [[(e - minimum) * len(ranks) for e in col] for col in zip(*poly)]

    def project(self, perm: list[int]) -> list[tuple[tuple[int, ...], tuple[Any, ...]]]:
        """Materialize the original exponents and coefficients only for the winner."""
        if len(perm) == 1:
            return sorted(self.raw)
        reorder = itemgetter(*perm)
        return sorted((reorder(exp), coeff) for exp, coeff in self.raw)


def _pak_canonicalize_poly(
    poly: FeynPoly | _PakRows,
    n_vars: int,
    *,
    edge_weights: Sequence[tuple[int, int]] | None = None,
) -> tuple[list[int], list[tuple[tuple[int, ...], tuple[Any, ...]]]]:
    """Run Alexey Pak's iterative column-by-column canonicalization on a FeynPoly.

    Returns (winning_permutation, canonical_rows) where winning_permutation[new_col] = old_col.
    When edge_weights is provided (e.g. propagator powers nu_e), permutations must also preserve
    or lexicographically maximize edge_weights[old_col] per column.
    """
    if n_vars == 0 or not poly:
        return list(range(n_vars)), []

    rows = poly if isinstance(poly, _PakRows) else _PakRows(poly)
    if not rows.raw:
        return list(range(n_vars)), []
    columns, coeffs, radix = rows.columns, rows.coeffs, rows.radix

    # Weights are the first component of the comparison key. Every survivor
    # has the same weight prefix, so only the largest remaining weight can win.
    weights = [(0, 0)] * n_vars if edge_weights is None else edge_weights
    weight_order = sorted(weights, reverse=True)
    candidates: list[tuple[int, ...]] = [()]

    for step in range(n_vars):
        best_sig = None
        next_candidates: list[tuple[int, ...]] = []
        eligible = [i for i, w in enumerate(weights) if w == weight_order[step]]

        for partial in candidates:
            # Only store one prefix's row codes at a time, even on a highly
            # symmetric graph with hundreds of tied column permutations.
            base = coeffs
            if partial:
                prefix = columns[partial[0]]
                for c in partial[1:]:
                    prefix = [p * radix + e for p, e in zip(prefix, columns[c])]
                base = [p * radix + rank for p, rank in zip(prefix, coeffs)]
            for old_col in eligible:
                if old_col in partial:
                    continue
                new_partial = partial + (old_col,)
                sig = sorted(map(add, base, columns[old_col]))
                if best_sig is None or sig > best_sig:
                    best_sig = sig
                    next_candidates = [new_partial]
                elif sig == best_sig and len(next_candidates) < 512:
                    next_candidates.append(new_partial)

        # Both loops enumerate lexicographically, so the first 512 ties
        # implement the same deterministic symmetry cap at bounded cost.
        candidates = next_candidates

    win_perm = list(candidates[0])
    return win_perm, rows.project(win_perm)


def _normalize_kinematic_symbols(poly: FeynPoly) -> tuple[FeynPoly, dict[str, str]]:
    """Canonicalize kinematic symbol names in order of structural appearance (for cross-naming invariance)."""
    # Collect per-symbol structural frequency signature so renaming mb -> m produces identical sector keys
    sym_stats: dict[str, list[tuple[int, int, int]]] = defaultdict(list)
    for exp_t, sc in poly.items():
        deg = sum(exp_t)
        for mon, coeff in sc.items():
            for sym, p in mon:
                sym_stats[sym].append((deg, p, coeff.numerator))
    if not sym_stats:
        return poly, {}
    ordered_syms = sorted(sym_stats.keys(), key=lambda s: (sorted(sym_stats[s]), s))
    rename = {s: f"K{i}" for i, s in enumerate(ordered_syms)}
    norm: FeynPoly = {}
    for exp_t, sc in poly.items():
        new_sc: ScalarExpr = {}
        for mon, coeff in sc.items():
            new_mon = tuple(sorted((rename[k], p) for k, p in mon))
            new_sc[new_mon] = new_sc.get(new_mon, Fraction(0)) + coeff
        norm[exp_t] = new_sc
    return norm, rename


class _PakSector:
    """One Lee test and one topology hash per set of active propagators."""

    def __init__(self, U: FeynPoly, F: FeynPoly, n_active: int) -> None:
        self.scaleless, self.reason, self.witness = detect_scaleless_lee(U, F, n_active)
        if self.scaleless:
            self.sector_hash = hashlib.sha256(f"SCALELESS|{self.reason}".encode("utf-8")).hexdigest()
            return

        exact = _poly_mul(U, F)
        normalized, self.renaming = _normalize_kinematic_symbols(exact)
        normalized_rows = _PakRows(normalized)
        self.permutation, rows = _pak_canonicalize_poly(normalized_rows, n_active)
        payload = json.dumps({"n_active": n_active, "sector_rows": rows}, sort_keys=True, default=str)
        self.sector_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()

        # Renaming preserves the exponent order. When it also preserves all
        # coefficient ranks, equal edge weights give the same winning permutation.
        exact_rows = _PakRows(exact) if self.renaming else normalized_rows
        same_order = self.permutation if exact_rows.coeffs == normalized_rows.coeffs else None

        # The sorted JSON cache key starts with four fields shared by numerator
        # variants. Retain the hash state up to the comma before momentum_basis,
        # so large polynomial rows are serialized only once per set of weights.
        @lru_cache(maxsize=4)
        def weighted_prefix(weights: tuple[tuple[int, int], ...], conventions: str):
            if same_order is not None and len(set(weights)) == 1:
                perm, int_rows = same_order, exact_rows.project(same_order)
            else:
                perm, int_rows = _pak_canonicalize_poly(exact_rows, n_active, edge_weights=weights)
            powers = [int(weights[c][0]) for c in perm]
            prefix = json.dumps(
                {"canon_exponents": powers, "conventions": conventions,
                 "cuts": [weights[c][1] for c in perm], "int_rows": int_rows},
                sort_keys=True, default=str,
            )
            return perm, powers, hashlib.sha256((prefix[:-1] + ", ").encode("utf-8"))

        self.weighted_prefix = weighted_prefix

    def integral(
        self, active_exponents: Sequence[int], active_cuts: Sequence[int] | None,
        momentum_basis: dict[str, Any] | None, conventions_key: str,
    ) -> dict[str, Any]:
        n_active = len(active_exponents)
        if self.scaleless:
            return {
                "scaleless_zero": True,
                "scaleless_reason": self.reason,
                "scaleless_witness": self.witness.copy() if self.witness is not None else None,
                "pak_sector_hash": self.sector_hash,
                "pak_integral_hash": self.sector_hash,
                "canonical_permutation": list(range(n_active)),
                "kinematic_renaming": {},
            }

        cuts = [0] * n_active if active_cuts is None else list(active_cuts)
        int_perm, canon_nu, prefix = self.weighted_prefix(
            tuple(zip(active_exponents, cuts, strict=True)), conventions_key,
        )
        suffix = json.dumps(
            {"momentum_basis": momentum_basis, "n_active": n_active}, sort_keys=True, default=str,
        )
        digest = prefix.copy()
        digest.update(suffix[1:].encode("utf-8"))

        return {
            "scaleless_zero": False,
            "scaleless_reason": "non_scaleless",
            "scaleless_witness": None,
            "pak_sector_hash": self.sector_hash,
            "pak_integral_hash": digest.hexdigest(),
            "canonical_permutation": int_perm.copy(),
            "sector_permutation": self.permutation.copy(),
            "canonical_exponents": canon_nu.copy(),
            "kinematic_renaming": self.renaming.copy(),
        }


def pak_canonicalize_uf(
    U: FeynPoly,
    F: FeynPoly,
    active_exponents: Sequence[int],
    *,
    numerator_exponents: Sequence[tuple[int, int]] = (),
    active_cuts: Sequence[int] | None = None,
    momentum_basis: dict[str, Any] | None = None,
    conventions_key: str = "metric=+---|d=4-2*eps|measure=msbar",
) -> dict[str, Any]:
    """Compute Pak sector hash (topology/sector isomorphism) and Pak integral hash (exact cache key)."""
    sector = _PakSector(U, F, len(active_exponents))
    if not sector.scaleless and numerator_exponents and not momentum_basis:
        raise ValueError("Numerator identity requires the original momentum basis")
    return sector.integral(active_exponents, active_cuts, momentum_basis, conventions_key)


def canonicalize_family_integrals(
    family: dict[str, Any],
    integrals: Sequence[Sequence[int]],
    *,
    conventions_key: str = "metric=+---|d=4-2*eps|measure=msbar",
) -> dict[str, Any]:
    """Canonicalize a batch of integrals in a family, pruning scaleless zeros and deduplicating symmetries."""
    t0 = time.perf_counter()
    loops = family["loops"]
    ext = family.get("external_momenta", [])
    props = family["propagators_wl"]
    kin = family.get("kinematics_wl", [])
    cons = family.get("conservation", [])
    cuts = family.get("cut_vector")
    cuts = [0] * len(props) if cuts is None else list(cuts)
    prescriptions = family.get("feynman_prescriptions", family.get("prescriptions"))
    prescriptions = [1] * len(loops) if prescriptions is None else list(prescriptions)
    if len(cuts) != len(props) or len(prescriptions) != len(loops):
        raise ValueError("Cut and Prescription must match propagator and loop counts")

    canonical_integrals: list[dict[str, Any]] = []
    unique_by_hash: dict[str, dict[str, Any]] = {}
    scaleless_zeros: list[dict[str, Any]] = []
    symmetry_map: dict[str, list[int]] = defaultdict(list)

    # Group only within this family. Fill the result slots in place so that
    # representatives, symmetry maps and zeros keep their original input order.
    sectors: dict[tuple[int, ...], list[dict[str, Any]]] = defaultdict(list)
    for idx_pos, nu_vec in enumerate(integrals):
        nu_list = [int(x) for x in nu_vec]
        if len(nu_list) != len(props):
            raise ValueError(f"indices length ({len(nu_list)}) != propagators_wl length ({len(props)})")
        active = tuple(i for i, nu in enumerate(nu_list) if nu > 0)
        entry = {"input_index": idx_pos, "indices": nu_list, "active_propagator_indices": list(active)}
        canonical_integrals.append(entry)
        sectors[active].append(entry)

    prepared = None
    for active, entries in sectors.items():
        if prepared is None:
            prepared = _SymanzikFamily(loops, ext, props, kin, cons)
        U, F = _sector_polynomials(prepared, active)
        sector = _PakSector(U, F, len(active))
        active_cuts = [cuts[i] for i in active]
        preserve_basis = any(p != 1 for p in prescriptions) or any(c and i not in active for i, c in enumerate(cuts))
        seen: dict[tuple[int, ...], dict[str, Any]] = {}
        for entry in entries:
            nu_list = entry["indices"]
            key = tuple(nu_list)
            entry.update(U_terms=len(U), F_terms=len(F))
            if key in seen:
                entry.update(deepcopy(seen[key]))
                continue
            # A column permutation alone cannot establish numerator or prescription identity.
            basis = None
            if preserve_basis or any(nu < 0 for nu in nu_list):
                basis = {
                    "loops": loops, "external": ext, "kinematics": kin, "conservation": cons,
                    "prescriptions": prescriptions, "terms": sorted(zip(props, nu_list, cuts)),
                }
            pak = sector.integral([nu_list[i] for i in active], active_cuts, basis, conventions_key)
            seen[key] = pak
            entry.update(pak)

    for idx_pos, entry in enumerate(canonical_integrals):
        if entry["scaleless_zero"]:
            scaleless_zeros.append(
                {
                    "input_index": idx_pos,
                    "indices": entry["indices"],
                    "reason": entry["scaleless_reason"],
                    "witness": entry["scaleless_witness"],
                }
            )
        else:
            ihash = entry["pak_integral_hash"]
            symmetry_map[ihash].append(idx_pos)
            if ihash not in unique_by_hash:
                unique_by_hash[ihash] = entry

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "family_id": family.get("family_id", "fam"),
        "total_input": len(integrals),
        "unique_count": len(unique_by_hash),
        "scaleless_count": len(scaleless_zeros),
        "dedup_saved": len(integrals) - len(unique_by_hash) - len(scaleless_zeros),
        "canonical_integrals": canonical_integrals,
        "unique_representatives": list(unique_by_hash.values()),
        "scaleless_zeros": scaleless_zeros,
        "symmetry_map": dict(symmetry_map),
        "elapsed_ms": round(elapsed_ms, 3),
    }


# ---------------------------------------------------------------------------
# Tier-1 Persistent SQLite Master-Integral Cache (~/.feynall/mi_cache.sqlite)
# ---------------------------------------------------------------------------


def _wl_laurent_order(text: str) -> int | None:
    """仅识别显式 Laurent 多项式；未知表达式不凭标签认定已算到高阶。"""
    from feynall_mcp.verifier import normalize_wolfram_to_mpmath

    allowed_funcs = {
        "log", "zeta", "polylog", "gamma", "loggamma", "beta", "sqrt", "exp",
        "sin", "cos", "tan", "cot", "sec", "csc", "asin", "acos", "atan", "atan2",
        "sinh", "cosh", "tanh", "asinh", "acosh", "atanh",
        "abs", "arg", "conj", "re", "im",
        "psi", "digamma", "polygamma", "harmonic", "harmonicnumber",
        "factorial", "binomial", "rf",
        "hlog", "g", "mzv",
    }

    def degree(node: ast.AST) -> tuple[int, int]:
        if isinstance(node, ast.Name) and node.id == "eps":
            return 1, 1
        if isinstance(node, ast.Name):
            if node.id in {"Indeterminate", "Infinity", "Null", "ComplexInfinity"}:
                raise ValueError
            return 0, 0
        if isinstance(node, ast.Constant) and type(node.value) in (int, float, complex):
            return 0, 0
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            if all(degree(el) == (0, 0) for el in node.elts):
                return 0, 0
            raise ValueError
        if isinstance(node, ast.Dict) and not node.keys:
            return 0, 0
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id.lower() not in allowed_funcs:
                raise ValueError
            if all(degree(arg) == (0, 0) for arg in node.args):
                return 0, 0
            raise ValueError
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
            if node.value.id.lower() not in allowed_funcs:
                raise ValueError
            if degree(node.slice) == (0, 0):
                return 0, 0
            raise ValueError
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            return degree(node.operand)
        if not isinstance(node, ast.BinOp):
            raise ValueError
        a, b = degree(node.left)
        if isinstance(node.op, ast.Pow):
            power = ast.literal_eval(node.right)
            if type(power) is not int or (power < 0 and a != b):
                raise ValueError
            return a * power, b * power
        c, d = degree(node.right)
        if isinstance(node.op, (ast.Add, ast.Sub)):
            return min(a, c), max(b, d)
        if isinstance(node.op, ast.Mult):
            return a + c, b + d
        if isinstance(node.op, ast.Div) and c == d:
            return a - c, b - d
        raise ValueError

    try:
        cleaned = re.sub(r"\b(?:SubTropica|HyperIntica|Global)`", "", text)
        expr = re.sub(r"(?<=[\w)])\s+(?=eps\b)", "*", normalize_wolfram_to_mpmath(cleaned))
        return degree(ast.parse(expr, mode="eval").body)[1]
    except (ValueError, SyntaxError, RecursionError):
        return None


def _key_batches(keys: list[str]) -> Iterator[tuple[list[str], str]]:
    """Stay below SQLite's historical 999-variable limit."""
    for i in range(0, len(keys), 500):
        chunk = keys[i:i + 500]
        yield chunk, ("?," * len(chunk))[:-1]


class MICacheStore:
    """O(1) persistent SQLite cache of verified analytic & numeric master integrals keyed by pak_integral_hash."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else (resolve_data_dir() / "mi_cache.sqlite")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_schema(self) -> None:
        # 旧表会混合不同阶次的表达式、标签和验证信息。保留它，但不再复用其结果。
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS master_integrals_v2 (
                    pak_integral_hash TEXT PRIMARY KEY,
                    pak_sector_hash TEXT NOT NULL,
                    family_id TEXT,
                    indices_json TEXT NOT NULL,
                    conventions_key TEXT NOT NULL,
                    eps_order INTEGER NOT NULL,
                    analytic_wl TEXT,
                    analytic_mpmath_json TEXT,
                    numeric_points_json TEXT,
                    verified_digits REAL,
                    timing_sec_original REAL,
                    source TEXT NOT NULL,
                    provenance_sha256 TEXT,
                    created_at TEXT NOT NULL,
                    hit_count INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_mi_sector_v2 ON master_integrals_v2(pak_sector_hash)")
            conn.commit()

    def store(self, entry: dict[str, Any]) -> dict[str, Any]:
        if not any(entry.get(key) for key in ("analytic_wl", "analytic_mpmath", "numeric_points")):
            raise ValueError("Missing master integral payload")
        order = entry.get("eps_order", 0)
        if type(order) is not int:
            raise ValueError("eps_order must be an integer")
        wl_actual: int | None = None
        if entry.get("analytic_wl"):
            expression = entry["analytic_wl"]
            if not isinstance(expression, str) or not expression.strip():
                raise ValueError("Empty analytic_wl")
            wl_actual = _wl_laurent_order(expression)
            if wl_actual is None:
                raise ValueError("Cannot establish explicit Laurent order for analytic_wl")
        coefficients = entry.get("analytic_mpmath")
        if coefficients:
            if not isinstance(coefficients, dict) or any(v is None or not str(v).strip() for v in coefficients.values()):
                raise ValueError("Expected a nonempty Laurent coefficient mapping")
            order = min(order, max(map(int, coefficients)))
        elif wl_actual is not None:
            order = min(order, wl_actual)
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO master_integrals_v2 (
                    pak_integral_hash, pak_sector_hash, family_id, indices_json, conventions_key,
                    eps_order, analytic_wl, analytic_mpmath_json, numeric_points_json,
                    verified_digits, timing_sec_original, source, provenance_sha256, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(pak_integral_hash) DO UPDATE SET
                    pak_sector_hash = excluded.pak_sector_hash,
                    family_id = excluded.family_id,
                    indices_json = excluded.indices_json,
                    conventions_key = excluded.conventions_key,
                    eps_order = excluded.eps_order,
                    analytic_wl = excluded.analytic_wl,
                    analytic_mpmath_json = excluded.analytic_mpmath_json,
                    numeric_points_json = excluded.numeric_points_json,
                    verified_digits = excluded.verified_digits,
                    timing_sec_original = excluded.timing_sec_original,
                    source = excluded.source,
                    provenance_sha256 = excluded.provenance_sha256,
                    created_at = excluded.created_at
                WHERE excluded.eps_order >= master_integrals_v2.eps_order
                AND excluded.conventions_key = master_integrals_v2.conventions_key
                """,
                (
                    entry["pak_integral_hash"],
                    entry.get("pak_sector_hash", entry["pak_integral_hash"]),
                    entry.get("family_id", ""),
                    json.dumps(entry.get("indices", [])),
                    entry.get("conventions_key", "metric=+---|d=4-2*eps|measure=msbar"),
                    order,
                    entry.get("analytic_wl"),
                    json.dumps(entry["analytic_mpmath"]) if entry.get("analytic_mpmath") is not None else None,
                    json.dumps(entry["numeric_points"]) if entry.get("numeric_points") is not None else None,
                    entry.get("verified_digits"),
                    entry.get("timing_sec_original"),
                    entry.get("source", "feynall"),
                    entry.get("provenance_sha256"),
                    now,
                ),
            )
            conn.commit()
        return {"stored": cursor.rowcount == 1, "pak_integral_hash": entry["pak_integral_hash"], "db_path": normalize_posix_path(self.db_path)}

    def lookup(self, pak_hashes: Sequence[str], *, min_eps_order: int | None = None) -> dict[str, dict[str, Any]]:
        if not pak_hashes:
            return {}
        hits: dict[str, dict[str, Any]] = {}
        with self._connect() as conn:
            for chunk, placeholders in _key_batches(list(dict.fromkeys(pak_hashes))):
                rows = conn.execute(
                    f"SELECT * FROM master_integrals_v2 WHERE pak_integral_hash IN ({placeholders})", chunk,
                )
                for r in rows:
                    if min_eps_order is not None and r["eps_order"] < min_eps_order:
                        continue
                    rec = dict(r)
                    rec["indices"] = json.loads(rec.pop("indices_json"))
                    for key in ("analytic_mpmath", "numeric_points"):
                        raw = rec.pop(key + "_json")
                        rec[key] = json.loads(raw) if raw else None
                    hits[rec["pak_integral_hash"]] = rec
            # Count each qualifying hash once, even when repeated across batches.
            for chunk, placeholders in _key_batches(list(hits)):
                conn.execute(
                    f"UPDATE master_integrals_v2 SET hit_count = hit_count + 1 WHERE pak_integral_hash IN ({placeholders})",
                    chunk,
                )
        return hits

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS entries, COALESCE(SUM(hit_count), 0) AS total_hits FROM master_integrals_v2"
            ).fetchone()
        return {
            "db_path": normalize_posix_path(self.db_path),
            "entries": int(row["entries"]),
            "total_hits": int(row["total_hits"]),
        }


# ---------------------------------------------------------------------------
# Tier-2 Read-Only Local SubTropica Library Index (Honoring LICENSE-DATA!)
# ---------------------------------------------------------------------------

_LIB_INDEX_SCHEMA_VERSION = "2"
_LIB_REQUIRED_COLUMNS = {
    "cni",
    "nickel_index",
    "canonical_name",
    "loops",
    "legs",
    "num_propagators",
    "mass_scales",
    "function_class",
    "genus",
    "epsilon_order",
    "edge_mass_pattern",
    "ext_leg_signature",
    "has_results",
    "max_eps_order",
    "entry_rel_path",
    "results_rel_path",
    "alphabet_json",
    "result_tex_preview",
    "results_meta_json",
    "names_json",
    "description",
    "references_json",
    "records_json",
    "edges_text",
    "nodes_text",
    "search_text",
    "layout",
}


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _fingerprint_v2_dir(lib_dir: Path) -> str:
    """Fast deterministic fingerprint when manifest.json is absent."""
    h = hashlib.sha256()
    lib_real = os.path.realpath(os.fspath(lib_dir))
    items: list[str] = []
    try:
        for topo_ent in sorted(os.scandir(lib_real), key=lambda e: e.name):
            if topo_ent.is_symlink() or not topo_ent.is_dir(follow_symlinks=False):
                continue
            try:
                for cfg_ent in sorted(os.scandir(topo_ent.path), key=lambda e: e.name):
                    if cfg_ent.is_symlink() or not cfg_ent.is_dir(follow_symlinks=False):
                        continue
                    ep = os.path.join(cfg_ent.path, "entry.json")
                    try:
                        st = os.lstat(ep)
                        items.append(f"{topo_ent.name}/{cfg_ent.name}:{st.st_mtime_ns}:{st.st_size}")
                    except OSError:
                        continue
            except OSError:
                continue
    except OSError:
        return "empty"
    h.update("\n".join(items).encode("utf-8"))
    return f"scan_{h.hexdigest()[:16]}"


def _has_v2_entries(directory: Path) -> bool:
    """Return True if ``directory`` contains at least one ``<topo>/<cfg>/entry.json``."""
    try:
        for topo_ent in os.scandir(directory):
            if topo_ent.is_symlink() or not topo_ent.is_dir(follow_symlinks=False):
                continue
            try:
                for cfg_ent in os.scandir(topo_ent.path):
                    if cfg_ent.is_symlink() or not cfg_ent.is_dir(follow_symlinks=False):
                        continue
                    if os.path.lexists(os.path.join(cfg_ent.path, "entry.json")):
                        return True
            except OSError:
                continue
    except OSError:
        return False
    return False


def _row_to_library_dict(row: sqlite3.Row, *, include_graph_text: bool = False) -> dict[str, Any]:
    rec = dict(row)
    rec["alphabet"] = json.loads(rec.pop("alphabet_json") or "[]")
    rec["results_meta"] = json.loads(rec.pop("results_meta_json") or "[]")
    rec["names"] = json.loads(rec.pop("names_json") or "[]")
    rec["references"] = json.loads(rec.pop("references_json") or "[]")
    rec["records"] = json.loads(rec.pop("records_json") or "[]")
    rec.pop("search_text", None)
    if not include_graph_text:
        rec.pop("edges_text", None)
        rec.pop("nodes_text", None)
    rec["has_results"] = bool(rec["has_results"])
    is_elliptic = (rec.get("function_class", "").lower() == "elliptic") or (int(rec.get("genus") or 0) >= 1)
    rec["early_route_to_amflow"] = is_elliptic
    rec["routing_hint"] = (
        "amflow_only_elliptic" if is_elliptic else ("library_hit" if rec["has_results"] else "subtropica_compute")
    )
    rec["attribution"] = SUBTROPICA_DATA_ATTRIBUTION
    rec["untrusted_data_notice"] = UNTRUSTED_DATA_NOTICE
    return rec


def _compact_library_row(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "cni": rec["cni"],
        "nickel_index": rec["nickel_index"],
        "canonical_name": rec["canonical_name"],
        "names": rec.get("names", [])[:5],
        "loops": rec.get("loops"),
        "legs": rec.get("legs"),
        "num_propagators": rec.get("num_propagators"),
        "mass_scales": rec.get("mass_scales"),
        "function_class": rec.get("function_class", ""),
        "genus": rec.get("genus", 0),
        "epsilon_order": rec.get("epsilon_order", ""),
        "has_results": bool(rec.get("has_results")),
        "max_eps_order": rec.get("max_eps_order"),
        "references": rec.get("references", [])[:2],
        "description": rec.get("description", ""),
        "early_route_to_amflow": bool(rec.get("early_route_to_amflow")),
        "routing_hint": rec.get("routing_hint", "subtropica_compute"),
        "layout": rec.get("layout", ""),
    }


class SubTropicaLibraryIndex:
    """Read-only lazy O(1) SQLite index over a user's locally installed SubTropica library.

    Supports both SubTropica v2 (``library-bundled/<topology>/<configuration>/{entry.json,results.json}``)
    and v1 (``ui/library.json``) layouts, plus lookup by ``CNickelIndex``, zero-kernel graph
    canonicalization (``edges`` + ``nodes``), or keyword ``query``.

    STRICT LICENSE COMPLIANCE:
    - FeynALL NEVER copies or redistributes SubTropica library-bundled data.
    - This index reads solely from the user's local SubTropica installation directory at runtime
      for deterministic physics lookup (zero ML training/evaluation) and surfaces LICENSE-DATA attribution.
    """

    def __init__(self, index_db_path: str | Path | None = None) -> None:
        self.db_path = Path(index_db_path) if index_db_path else (resolve_data_dir() / "subtropica_lib_index.sqlite")
        if index_db_path:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._schema_ready = False

    def _connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        if read_only:
            # Keep SQLite's normal locking and WAL visibility across plugin hosts.
            # as_uri escapes characters such as '?' and '#' in the plugin data path.
            conn = sqlite3.connect(self.db_path.absolute().as_uri() + "?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            return conn
        conn = sqlite3.connect(self.db_path)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            # Initialize only when an operation needs the writable index.
            if not self._schema_ready:
                self._init_schema(conn)
                self._schema_ready = True
            return conn
        except BaseException:
            conn.close()
            raise

    def _init_schema(self, conn: sqlite3.Connection) -> None:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            existing = {
                r["name"] for r in conn.execute("PRAGMA table_info(library_entries)").fetchall()
            }
            if existing and not _LIB_REQUIRED_COLUMNS.issubset(existing):
                conn.execute("DROP TABLE library_entries")
                conn.execute("DELETE FROM meta")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS library_entries (
                    cni TEXT PRIMARY KEY,
                    nickel_index TEXT,
                    canonical_name TEXT,
                    loops INTEGER,
                    legs INTEGER,
                    num_propagators INTEGER,
                    mass_scales INTEGER,
                    function_class TEXT,
                    genus INTEGER,
                    epsilon_order TEXT,
                    edge_mass_pattern TEXT,
                    ext_leg_signature TEXT,
                    has_results INTEGER NOT NULL,
                    max_eps_order INTEGER,
                    entry_rel_path TEXT NOT NULL,
                    results_rel_path TEXT,
                    alphabet_json TEXT,
                    result_tex_preview TEXT,
                    results_meta_json TEXT,
                    names_json TEXT,
                    description TEXT,
                    references_json TEXT,
                    records_json TEXT,
                    edges_text TEXT,
                    nodes_text TEXT,
                    search_text TEXT,
                    layout TEXT
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_lib_nickel ON library_entries(nickel_index)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_lib_shape ON library_entries(loops, num_propagators, mass_scales)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_lib_fclass ON library_entries(function_class)")
            conn.commit()

    def _resolve_layout(self, subtropica_dir: str | Path) -> tuple[str, Path, Path | None]:
        """Resolve (layout, lib_dir, v1_json_path) from a SubTropica root or library path."""
        base = Path(subtropica_dir).expanduser().resolve()
        if base.is_file() and base.name.endswith(".json"):
            return "v1_ui_library_json", base.parent, base
        if not base.is_dir():
            raise FileNotFoundError(f"SubTropica library-bundled or ui/library.json not found at: {base}")

        v2_sub = base / "library-bundled"
        v1_sub = base / "ui" / "library.json"
        v1_direct = base / "library.json"

        if v2_sub.is_dir():
            if (v2_sub / "manifest.json").is_file() or _has_v2_entries(v2_sub) or not v1_sub.is_file():
                return "v2_library_bundled", v2_sub, v1_sub if v1_sub.is_file() else None
        if base.name == "library-bundled":
            return "v2_library_bundled", base, None
        if v1_sub.is_file():
            return "v1_ui_library_json", base, v1_sub
        if v1_direct.is_file():
            return "v1_ui_library_json", base, v1_direct
        if _has_v2_entries(base):
            return "v2_library_bundled", base, None
        raise FileNotFoundError(f"SubTropica library-bundled or ui/library.json not found at: {base}")

    def build_index(
        self,
        subtropica_dir: str | Path,
        *,
        force: bool = False,
        max_file_bytes: int = MAX_FILE_BYTES,
    ) -> dict[str, Any]:
        """Lazily index a local SubTropica installation (v2 ``library-bundled/`` or v1 ``ui/library.json``)."""
        t0 = time.perf_counter()
        layout, lib_dir, fallback_v1 = self._resolve_layout(subtropica_dir)
        skip_stats = {"skipped_oversized": 0, "skipped_symlink": 0, "skipped_invalid": 0}

        if layout == "v2_library_bundled":
            manifest_path = lib_dir / "manifest.json"
            commit_sha = "unknown"
            if manifest_path.is_file() and not manifest_path.is_symlink():
                m_obj = read_json_safe(manifest_path, max_bytes=max_file_bytes, raise_on_error=False)
                if isinstance(m_obj, dict):
                    commit_sha = sanitize_text(m_obj.get("commitSHA"), 80, single_line=True) or "unknown"
            if commit_sha == "unknown":
                commit_sha = _fingerprint_v2_dir(lib_dir)
            effective_lib_dir = lib_dir
        else:
            assert fallback_v1 is not None
            try:
                st = os.lstat(fallback_v1)
                commit_sha = f"v1_{st.st_mtime_ns}_{st.st_size}"
            except OSError:
                commit_sha = "v1_unknown"
            effective_lib_dir = fallback_v1

        norm_lib_dir = normalize_posix_path(effective_lib_dir)
        with self._connect() as conn:
            if not force:
                cur_meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM meta").fetchall()}
                if (
                    cur_meta.get("schema_version") == _LIB_INDEX_SCHEMA_VERSION
                    and cur_meta.get("layout") == layout
                    and cur_meta.get("commit_sha") == commit_sha
                    and cur_meta.get("lib_dir") == norm_lib_dir
                ):
                    cnt = conn.execute("SELECT COUNT(*) AS n, SUM(has_results) AS r FROM library_entries").fetchone()
                    return {
                        "rebuilt": False,
                        "layout": layout,
                        "commit_sha": commit_sha,
                        "lib_dir": norm_lib_dir,
                        "entries_indexed": int(cnt["n"] or 0),
                        "entries_with_results": int(cnt["r"] or 0),
                        "skipped_oversized": int(cur_meta.get("skipped_oversized", 0)),
                        "skipped_symlink": int(cur_meta.get("skipped_symlink", 0)),
                        "skipped_invalid": int(cur_meta.get("skipped_invalid", 0)),
                        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                        "attribution": SUBTROPICA_DATA_ATTRIBUTION,
                        "untrusted_data_notice": UNTRUSTED_DATA_NOTICE,
                    }

            if layout == "v2_library_bundled":
                records, skip_stats = iter_v2_library_entries(lib_dir, max_file_bytes=max_file_bytes)
                if not records and fallback_v1 is not None and fallback_v1.is_file():
                    layout = "v1_ui_library_json"
                    records, v1_sha = parse_v1_library_json(fallback_v1, max_file_bytes=max(MAX_V1_FILE_BYTES, max_file_bytes))
                    commit_sha = v1_sha
                    norm_lib_dir = normalize_posix_path(fallback_v1)
            else:
                assert fallback_v1 is not None
                records, v1_sha = parse_v1_library_json(fallback_v1, max_file_bytes=max(MAX_V1_FILE_BYTES, max_file_bytes))
                if commit_sha == "v1_unknown":
                    commit_sha = v1_sha

            rows_to_insert: list[tuple[Any, ...]] = []
            for r in records:
                rows_to_insert.append(
                    (
                        r["cni"],
                        r["nickel_index"],
                        r["canonical_name"],
                        r["loops"],
                        r["legs"],
                        r["num_propagators"],
                        r["mass_scales"],
                        r["function_class"],
                        r["genus"],
                        r["epsilon_order"],
                        r["edge_mass_pattern"],
                        r["ext_leg_signature"],
                        1 if r["has_results"] else 0,
                        r["max_eps_order"],
                        r["entry_rel_path"],
                        r["results_rel_path"],
                        json.dumps(r["alphabet"]),
                        r["result_tex_preview"],
                        json.dumps(r["results_meta"]),
                        json.dumps(r["names"]),
                        r["description"],
                        json.dumps(r["references"]),
                        json.dumps(r["records"]),
                        r["edges_text"],
                        r["nodes_text"],
                        r["search_text"],
                        r["layout"],
                    )
                )

            conn.execute("DELETE FROM library_entries")
            conn.executemany(
                """
                INSERT OR REPLACE INTO library_entries VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                rows_to_insert,
            )
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (_LIB_INDEX_SCHEMA_VERSION,))
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('layout', ?)", (layout,))
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('commit_sha', ?)", (commit_sha,))
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('lib_dir', ?)", (norm_lib_dir,))
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('indexed_at', ?)", (datetime.now(timezone.utc).isoformat(),))
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('skipped_oversized', ?)", (str(skip_stats["skipped_oversized"]),))
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('skipped_symlink', ?)", (str(skip_stats["skipped_symlink"]),))
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('skipped_invalid', ?)", (str(skip_stats["skipped_invalid"]),))
            conn.commit()

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        with_results = sum(1 for r in rows_to_insert if r[12] == 1)
        return {
            "rebuilt": True,
            "layout": layout,
            "commit_sha": commit_sha,
            "lib_dir": norm_lib_dir,
            "entries_indexed": len(rows_to_insert),
            "entries_with_results": with_results,
            "skipped_oversized": skip_stats["skipped_oversized"],
            "skipped_symlink": skip_stats["skipped_symlink"],
            "skipped_invalid": skip_stats["skipped_invalid"],
            "elapsed_ms": round(elapsed_ms, 2),
            "attribution": SUBTROPICA_DATA_ATTRIBUTION,
            "untrusted_data_notice": UNTRUSTED_DATA_NOTICE,
        }

    def lookup_cni(
        self,
        cni: str,
        *,
        load_compressed_results: bool = True,
        max_tex_chars: int = DEFAULT_TEX_CHARS,
    ) -> dict[str, Any] | None:
        """O(1) lookup by CNickelIndex; flags elliptic / Genus >= 1 for instant AMFlow routing."""
        if not isinstance(cni, str) or not cni:
            return None
        return self.lookup_cnis(
            [cni], load_compressed_results=load_compressed_results, max_tex_chars=max_tex_chars,
        ).get(cni)

    def lookup_cnis(
        self,
        cnis: Sequence[str],
        *,
        load_compressed_results: bool = True,
        max_tex_chars: int = DEFAULT_TEX_CHARS,
    ) -> dict[str, dict[str, Any]]:
        """Read distinct keys and index metadata in one consistent SQLite snapshot."""
        keys = list(dict.fromkeys(k for k in cnis if isinstance(k, str) and k))
        # Do not create an empty database for a miss. Recheck every time so an
        # index created by another host is visible on the next call.
        if not keys or not self.db_path.exists():
            return {}
        t0 = time.perf_counter()
        rows: dict[str, sqlite3.Row] = {}
        try:
            reader = self._connect(read_only=True)
        except sqlite3.OperationalError:
            if self.db_path.exists():
                raise
            return {}  # Another process removed the index before SQLite opened it.
        with closing(reader) as conn:
            conn.execute("BEGIN")
            try:
                for chunk, placeholders in _key_batches(keys):
                    records = conn.execute(f"SELECT * FROM library_entries WHERE cni IN ({placeholders})", chunk)
                    rows.update((r["cni"], r) for r in records)
                # SELECT * already supplies the schema. Avoid extra metadata
                # queries on the common path, including misses.
                if not rows or not _LIB_REQUIRED_COLUMNS.issubset(next(iter(rows.values())).keys()):
                    return {}
                meta = dict(conn.execute("SELECT key, value FROM meta WHERE key IN ('lib_dir', 'layout')"))
            except sqlite3.OperationalError:
                # An obsolete or incomplete index is a miss. Propagate real
                # errors such as lock contention on a current database.
                columns = {r["name"] for r in conn.execute("PRAGMA table_info(library_entries)")}
                metadata = {r["name"] for r in conn.execute("PRAGMA table_info(meta)")}
                if _LIB_REQUIRED_COLUMNS <= columns and {"key", "value"} <= metadata:
                    raise
                return {}

        lib_real = None
        if load_compressed_results and meta.get("layout") == "v2_library_bundled" and meta.get("lib_dir"):
            lib_real = os.path.realpath(meta["lib_dir"])
        hits = {}
        for key in keys:
            if key not in rows:
                continue
            rec = _row_to_library_dict(rows[key], include_graph_text=False)
            if lib_real and rec["has_results"] and rec["results_rel_path"]:
                rel = rec["results_rel_path"]
                rpath = os.path.join(lib_real, rel)
                if ".." not in Path(rel).parts and os.path.realpath(rpath) == rpath:
                    try:
                        raw_payload = read_json_safe(rpath, max_bytes=MAX_FILE_BYTES, raise_on_error=True)
                        clean_payload = sanitize_results_payload(raw_payload, max_tex_chars=max_tex_chars)
                        if clean_payload is not None:
                            rec["results_payload"] = clean_payload
                    except (OversizedFileError, UnsafePathError, CNickelError, OSError, ValueError) as exc:
                        rec["results_skipped_reason"] = sanitize_text(str(exc), 200, single_line=True)

            rec["lookup_ms"] = round((time.perf_counter() - t0) * 1000.0, 4)
            hits[key] = rec
        return hits

    def lookup_graph(
        self,
        edges: Sequence[Any],
        nodes: Sequence[Any] = (),
        *,
        load_compressed_results: bool = True,
        limit: int = 20,
        max_tex_chars: int = DEFAULT_TEX_CHARS,
    ) -> dict[str, Any]:
        """Zero-kernel graph lookup via ``CNickelIndex`` with exact vertex/mass verification."""
        t0 = time.perf_counter()
        safe_limit = max(1, min(int(limit), 100))
        canon = canonicalize_graph(edges, nodes)
        cni = canon["cni"]
        topology = canon["topology"]
        notes: list[str] = []
        if canon["dropped_legs"]:
            notes.append("all external legs sit on one vertex, so it was searched as a vacuum graph")

        with self._connect() as conn:
            exact_row = conn.execute("SELECT * FROM library_entries WHERE cni = ?", (cni,)).fetchone()
            topo_rows = conn.execute(
                "SELECT * FROM library_entries WHERE nickel_index = ? ORDER BY cni LIMIT ?",
                (topology, safe_limit),
            ).fetchall()
            topo_total = conn.execute(
                "SELECT COUNT(*) AS n FROM library_entries WHERE nickel_index = ?",
                (topology,),
            ).fetchone()["n"]

        result: dict[str, Any] = {
            "match": "none",
            "cni": cni,
            "topology": topology,
            "count": 0,
            "rows": [],
            "early_route_to_amflow": False,
            "routing_hint": "subtropica_compute",
            "attribution": SUBTROPICA_DATA_ATTRIBUTION,
            "untrusted_data_notice": UNTRUSTED_DATA_NOTICE,
        }

        maps = None
        if exact_row is not None:
            maps = compute_graph_label_maps(
                edges,
                nodes,
                exact_row["edges_text"],
                exact_row["nodes_text"],
                found=canon,
            )
            if maps is not None:
                entry = self.lookup_cni(
                    cni,
                    load_compressed_results=load_compressed_results,
                    max_tex_chars=max_tex_chars,
                )
                if entry is not None:
                    notes.extend(maps.pop("notes", []))
                    result.update(
                        match="exact",
                        count=1,
                        entry=entry,
                        rows=[_compact_library_row(entry)],
                        early_route_to_amflow=bool(entry["early_route_to_amflow"]),
                        routing_hint=entry["routing_hint"],
                        **maps,
                    )
            else:
                notes.append(
                    "an entry shares this CNickelIndex with different masses (multi-digit label collision)"
                )

        if result["match"] == "none" and topo_rows:
            configs = [_compact_library_row(_row_to_library_dict(r)) for r in topo_rows]
            result.update(
                match="topology",
                configurations_count=int(topo_total),
                configurations=configs,
                rows=configs,
            )

        if notes:
            result["notes"] = notes
        result["lookup_ms"] = round((time.perf_counter() - t0) * 1000.0, 4)
        return result

    def search(
        self,
        *,
        query: str | None = None,
        cni: str | None = None,
        nickel: str | None = None,
        edges: Sequence[Any] | None = None,
        nodes: Sequence[Any] | None = None,
        loops: int | None = None,
        legs: int | None = None,
        mass_scales: int | None = None,
        function_class: str | None = None,
        has_results: bool | None = None,
        limit: int = 20,
        load_compressed_results: bool = False,
        max_tex_chars: int = DEFAULT_TEX_CHARS,
    ) -> dict[str, Any]:
        """Search the indexed library by graph, CNI, Nickel topology, keyword query, or filters."""
        if edges is not None or nodes is not None:
            if edges is None or nodes is None:
                raise CNickelError("Graph search requires both edges and nodes (use nodes=[] for vacuum)")
            return self.lookup_graph(
                edges,
                nodes,
                load_compressed_results=load_compressed_results,
                limit=limit,
                max_tex_chars=max_tex_chars,
            )

        safe_limit = max(1, min(int(limit), 100))

        if cni is not None and query is None and nickel is None and all(
            v is None for v in (loops, legs, mass_scales, function_class, has_results)
        ):
            clean_cni = sanitize_text(cni, 200, single_line=True)
            entry = self.lookup_cni(
                clean_cni,
                load_compressed_results=load_compressed_results,
                max_tex_chars=max_tex_chars,
            )
            if entry is None:
                return {
                    "match": "none",
                    "cni": clean_cni,
                    "count": 0,
                    "total_matches": 0,
                    "rows": [],
                    "attribution": SUBTROPICA_DATA_ATTRIBUTION,
                    "untrusted_data_notice": UNTRUSTED_DATA_NOTICE,
                }
            return {
                "match": "exact",
                "cni": clean_cni,
                "count": 1,
                "total_matches": 1,
                "entry": entry,
                "rows": [_compact_library_row(entry)],
                "attribution": SUBTROPICA_DATA_ATTRIBUTION,
                "untrusted_data_notice": UNTRUSTED_DATA_NOTICE,
            }

        clauses: list[str] = []
        params: list[Any] = []

        if cni is not None:
            clauses.append("cni = ?")
            params.append(sanitize_text(cni, 200, single_line=True))
        if nickel is not None:
            n_val = sanitize_text(nickel, 200, single_line=True).split(":", 1)[0]
            clauses.append("nickel_index = ?")
            params.append(n_val)
        if query is not None:
            if len(query) > MAX_QUERY:
                raise CNickelError(f"query exceeds MAX_QUERY={MAX_QUERY} characters")
            q_clean = sanitize_text(query, MAX_QUERY, single_line=True).lower()
            for token in q_clean.split():
                clauses.append("search_text LIKE ? ESCAPE '\\'")
                params.append(f"%{_escape_like(token)}%")
        if loops is not None:
            clauses.append("loops = ?")
            params.append(int(loops))
        if legs is not None:
            clauses.append("legs = ?")
            params.append(int(legs))
        if mass_scales is not None:
            clauses.append("mass_scales = ?")
            params.append(int(mass_scales))
        if function_class is not None:
            fc = sanitize_text(function_class, 120, single_line=True).lower()
            clauses.append("LOWER(function_class) LIKE ? ESCAPE '\\'")
            params.append(f"%{_escape_like(fc)}%")
        if has_results is not None:
            clauses.append("has_results = ?")
            params.append(1 if has_results else 0)

        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            total = conn.execute(f"SELECT COUNT(*) AS n FROM library_entries{where}", tuple(params)).fetchone()["n"]
            rows = conn.execute(
                f"SELECT * FROM library_entries{where} ORDER BY has_results DESC, cni ASC LIMIT ?",
                tuple(params) + (safe_limit,),
            ).fetchall()

        compact = [_compact_library_row(_row_to_library_dict(r)) for r in rows]
        return {
            "match": "query" if compact else "none",
            "count": len(compact),
            "total_matches": int(total),
            "rows": compact,
            "attribution": SUBTROPICA_DATA_ATTRIBUTION,
            "untrusted_data_notice": UNTRUSTED_DATA_NOTICE,
        }

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM meta").fetchall()}
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS entries,
                    COALESCE(SUM(has_results), 0) AS with_results,
                    COALESCE(SUM(CASE WHEN LOWER(function_class)='elliptic' OR genus >= 1 THEN 1 ELSE 0 END), 0) AS elliptic_count
                FROM library_entries
                """
            ).fetchone()
        return {
            "db_path": normalize_posix_path(self.db_path),
            "layout": meta.get("layout"),
            "lib_dir": meta.get("lib_dir"),
            "commit_sha": meta.get("commit_sha"),
            "indexed_at": meta.get("indexed_at"),
            "entries": int(row["entries"]),
            "with_results": int(row["with_results"]),
            "elliptic_count": int(row["elliptic_count"]),
            "skipped_oversized": int(meta.get("skipped_oversized", 0)),
            "skipped_symlink": int(meta.get("skipped_symlink", 0)),
            "skipped_invalid": int(meta.get("skipped_invalid", 0)),
            "attribution": SUBTROPICA_DATA_ATTRIBUTION,
            "untrusted_data_notice": UNTRUSTED_DATA_NOTICE,
        }
