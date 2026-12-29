"""Exact Symanzik (U, F) polynomial builder, Lee scaleless-zero detector,
Alexey Pak canonicalizer (arXiv:1111.0868), persistent MI SQLite cache, and
read-only local SubTropica library index (strictly honoring LICENSE-DATA).
"""

from __future__ import annotations

import ast
import hashlib
import itertools
import json
import re
import sqlite3
import time
from collections import defaultdict
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any, Sequence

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
        nv = out.get(m, Fraction(0)) + c * scale
        if nv == 0:
            out.pop(m, None)
        else:
            out[m] = nv
    return out


def _scalar_mul(a: ScalarExpr, b: ScalarExpr) -> ScalarExpr:
    if not a or not b:
        return {}
    out: ScalarExpr = {}
    for m1, c1 in a.items():
        for m2, c2 in b.items():
            m = _mul_mon(m1, m2)
            nv = out.get(m, Fraction(0)) + c1 * c2
            if nv == 0:
                out.pop(m, None)
            else:
                out[m] = nv
    return out


def _scalar_scale(a: ScalarExpr, f: Fraction) -> ScalarExpr:
    if f == 0 or not a:
        return {}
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


def _parse_linear_momentum(expr: str, momentum_names: set[str]) -> dict[str, Fraction]:
    """Parse a linear combination of momenta like 'k1 + k2 - p1 - p2'."""
    tokens = _tokenize_expr(expr)
    idx = 0

    def peek() -> str | None:
        return tokens[idx] if idx < len(tokens) else None

    def consume() -> str:
        nonlocal idx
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
            if tok is None or tok in ("+", "-", ")", ","):
                break
            if tok == "(":
                consume()
                sub = parse_add()
                assert consume() == ")"
                vec = sub if vec is None else add_vec(vec, sub)
            elif tok[0].isdigit():
                scale *= Fraction(consume())
                while peek() == "/":
                    consume()
                    scale /= Fraction(consume())
            elif tok in momentum_names:
                name = consume()
                vec = {name: Fraction(1)}
            else:
                raise ValueError(f"Unknown momentum token {tok!r} in {expr!r} (known: {sorted(momentum_names)})")
            if peek() == "*":
                consume()
            elif peek() == "/":
                consume()
                denom = Fraction(consume())
                scale /= denom
            else:
                break
        if vec is None:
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


def build_external_gram_matrix(
    external_momenta: Sequence[str],
    kinematics_wl: Sequence[str],
    conservation: Sequence[str] = (),
) -> dict[tuple[int, int], ScalarExpr]:
    """Solve all external scalar products p_i · p_j as exact ScalarExpr in kinematic invariants."""
    ext = list(external_momenta)
    ext_set = set(ext)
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
            diff_vec = _parse_linear_momentum(f"({lhs_s}) - ({rhs_s})", ext_set)
        elif "==" in r_str:
            lhs_s, rhs_s = [p.strip() for p in r_str.split("==", 1)]
            diff_vec = _parse_linear_momentum(f"({lhs_s}) - ({rhs_s})", ext_set) if rhs_s != "0" else _parse_linear_momentum(lhs_s, ext_set)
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
            v1 = _parse_linear_momentum(cd.group(1), ext_set)
            v2 = _parse_linear_momentum(cd.group(2), ext_set)
            add_dot_equation(v1, v2, rhs_val)
            return
        # Case 2: (expr)^2 or p^2
        sq = re.fullmatch(r"(?:\((.+)\)|([A-Za-z][A-Za-z0-9_\[\]]*))\s*\^\s*2", lhs_s)
        if sq:
            base = (sq.group(1) or sq.group(2) or "").strip()
            v = _parse_linear_momentum(base, ext_set)
            add_dot_equation(v, v, rhs_val)
            return
        # Case 3: a * b (two external momentum factors)
        if "*" in lhs_s:
            p1_s, p2_s = [p.strip() for p in lhs_s.split("*", 1)]
            v1 = _parse_linear_momentum(p1_s, ext_set)
            v2 = _parse_linear_momentum(p2_s, ext_set)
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
) -> tuple[list[list[Fraction]], list[list[Fraction]], ScalarExpr]:
    """Parse a quadratic or linear Minkowski propagator D_e into (A, B, C):
        D_e = sum_{i,j} A_{ij} (k_i·k_j) + 2 sum_{i,a} B_{i,a} (k_i·p_a) + C
    where A is L x L symmetric Fraction matrix, B is L x E Fraction matrix, C is ScalarExpr.
    """
    n_l = len(loops)
    n_e = len(external_momenta)
    loop_idx = {k: i for i, k in enumerate(loops)}
    ext_idx = {p: a for a, p in enumerate(external_momenta)}
    all_moms = set(loops) | set(external_momenta)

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
            nv = _scalar_add(out.get(e, {}), prod)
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
    n_active = len(active_pos)
    n_l = len(loops)
    n_e = len(external_momenta)

    gram = build_external_gram_matrix(external_momenta, kinematics_wl, conservation=conservation)

    if n_active == 0:
        return {
            "active_indices": [],
            "active_exponents": [],
            "numerator_exponents": numerator_pos,
            "U": {},
            "F": {},
            "U_terms": 0,
            "F_terms": 0,
        }

    # Build L x L matrix M(x), L x E matrix Q(x), and scalar J(x) as FeynPoly over x_0..x_{n_active-1}
    M: list[list[FeynPoly]] = [[{} for _ in range(n_l)] for _ in range(n_l)]
    Q: list[list[FeynPoly]] = [[{} for _ in range(n_e)] for _ in range(n_l)]
    J: FeynPoly = {}

    for var_i, prop_idx in enumerate(active_pos):
        A, B, C = parse_propagator_quadratic_form(propagators_wl[prop_idx], loops, external_momenta, gram)
        unit_e = tuple(1 if k == var_i else 0 for k in range(n_active))
        for i in range(n_l):
            for j in range(n_l):
                if A[i][j] != 0:
                    M[i][j] = _poly_add(M[i][j], {unit_e: _scalar_const(A[i][j])})
            for a in range(n_e):
                if B[i][a] != 0:
                    Q[i][a] = _poly_add(Q[i][a], {unit_e: _scalar_const(B[i][a])})
        if C:
            J = _poly_add(J, {unit_e: C})

    U = _poly_det(M, n_active)
    adjM = _poly_adjugate(M, n_active)

    # Compute Q^T adj(M) Q = sum_{i,j,a,b} Q[i][a] * adjM[i][j] * Q[j][b] * gram[(a,b)]
    qt_adj_q: FeynPoly = {}
    for i in range(n_l):
        for j in range(n_l):
            adj_ij = adjM[i][j]
            if not adj_ij:
                continue
            for a in range(n_e):
                q_ia = Q[i][a]
                if not q_ia:
                    continue
                for b in range(n_e):
                    q_jb = Q[j][b]
                    g_ab = gram.get((a, b), {})
                    if not q_jb or not g_ab:
                        continue
                    q_prod = _poly_mul(q_ia, q_jb)
                    term = _poly_mul(q_prod, adj_ij)
                    # Multiply term by scalar g_ab
                    scaled: FeynPoly = {}
                    for exp_t, sc in term.items():
                        sv = _scalar_mul(sc, g_ab)
                        if sv:
                            scaled[exp_t] = sv
                    qt_adj_q = _poly_add(qt_adj_q, scaled)

    uj = _poly_mul(U, J)
    # F = Q^T adj(M) Q - U*J (Euclidean-positive convention)
    F = _poly_add(qt_adj_q, uj, Fraction(-1))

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

    # Support exponent vectors of G = U + F (if a monomial cancels between U and F? U has deg L, F has deg L+1
    # for standard quadratic props, or distinct homogeneous degrees; combine via _poly_add for exactness)
    G = _poly_add(U, F)
    exps = sorted(G.keys())
    if not exps:
        return True, "G_identically_zero", None

    # Solve V * c = [1, 1, ..., 1]^T over exact Fractions
    m = len(exps)
    mat = [[Fraction(e[j]) for j in range(n_active)] + [Fraction(1)] for e in exps]

    piv_cols: list[int] = []
    r_idx = 0
    for col in range(n_active):
        pivot = None
        for r in range(r_idx, m):
            if mat[r][col] != 0:
                pivot = r
                break
        if pivot is None:
            continue
        mat[r_idx], mat[pivot] = mat[pivot], mat[r_idx]
        inv_p = Fraction(1) / mat[r_idx][col]
        mat[r_idx] = [v * inv_p for v in mat[r_idx]]
        for r in range(m):
            if r != r_idx and mat[r][col] != 0:
                fac = mat[r][col]
                mat[r] = [mat[r][c] - fac * mat[r_idx][c] for c in range(n_active + 1)]
        piv_cols.append(col)
        r_idx += 1

    # Check consistency of remaining rows (0 == rhs)
    for r in range(r_idx, m):
        if mat[r][n_active] != 0:
            return False, "non_scaleless", None

    # Extract particular witness vector c (free variables = 0)
    witness = [Fraction(0)] * n_active
    for r, pcol in enumerate(piv_cols):
        witness[pcol] = mat[r][n_active]
    return True, "lee_criterion_Vc_eq_1", [str(w) for w in witness]


# ---------------------------------------------------------------------------
# Alexey Pak Canonicalizer (arXiv:1111.0868)
# ---------------------------------------------------------------------------


def _pak_canonicalize_poly(
    poly: FeynPoly,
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

    # Encode polynomial rows as (exponent_tuple, canonical_coeff_key)
    raw_rows = [(exp_t, _scalar_canonical_key(sc)) for exp_t, sc in poly.items()]

    # Candidate partial permutations: each is a tuple of chosen old_col indices
    candidates: list[tuple[int, ...]] = [()]

    for step in range(n_vars):
        best_sig = None
        next_candidates: list[tuple[int, ...]] = []

        for partial in candidates:
            used = set(partial)
            for old_col in range(n_vars):
                if old_col in used:
                    continue
                new_partial = partial + (old_col,)
                # Project each row onto chosen columns + coefficient key, sort descending
                projected = sorted(
                    (
                        tuple(exp_t[c] for c in new_partial),
                        coeff_k,
                    )
                    for exp_t, coeff_k in raw_rows
                )
                w_sig = tuple(edge_weights[c] for c in new_partial) if edge_weights is not None else ()
                sig = (w_sig, tuple(projected))
                if best_sig is None or sig > best_sig:
                    best_sig = sig
                    next_candidates = [new_partial]
                elif sig == best_sig:
                    next_candidates.append(new_partial)

        # Cap pathological huge-symmetry explosion while staying deterministic
        if len(next_candidates) > 512:
            next_candidates = sorted(next_candidates)[:512]
        candidates = next_candidates

    win_perm = list(sorted(candidates)[0])
    canon_rows = sorted(
        (tuple(exp_t[c] for c in win_perm), coeff_k)
        for exp_t, coeff_k in raw_rows
    )
    return win_perm, canon_rows


def _normalize_kinematic_symbols(poly: FeynPoly) -> tuple[FeynPoly, dict[str, str]]:
    """Canonicalize kinematic symbol names in order of structural appearance (for cross-naming invariance)."""
    # Collect per-symbol structural frequency signature so renaming mb -> m produces identical sector keys
    sym_stats: dict[str, list[tuple[int, int, int]]] = defaultdict(list)
    for exp_t, sc in poly.items():
        deg = sum(exp_t)
        for mon, coeff in sc.items():
            for sym, p in mon:
                sym_stats[sym].append((deg, p, coeff.numerator))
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
    n_active = len(active_exponents)
    scaleless, scale_reason, witness = detect_scaleless_lee(U, F, n_active)
    if scaleless:
        zero_hash = hashlib.sha256(f"SCALELESS|{scale_reason}".encode("utf-8")).hexdigest()
        return {
            "scaleless_zero": True,
            "scaleless_reason": scale_reason,
            "scaleless_witness": witness,
            "pak_sector_hash": zero_hash,
            "pak_integral_hash": zero_hash,
            "canonical_permutation": list(range(n_active)),
            "kinematic_renaming": {},
        }

    # Characteristic polynomial P = U * F (exact Alexey Pak arXiv:1111.0868)
    P_exact = _poly_mul(U, F)
    P_norm, kin_rename = _normalize_kinematic_symbols(P_exact)

    # 1. Sector-level canonicalization (ignoring propagator powers nu_e -> identifies isomorphic topologies)
    sector_perm, sector_rows = _pak_canonicalize_poly(P_norm, n_active, edge_weights=None)
    sector_payload = json.dumps(
        {"n_active": n_active, "sector_rows": sector_rows},
        sort_keys=True,
        default=str,
    )
    pak_sector_hash = hashlib.sha256(sector_payload.encode("utf-8")).hexdigest()

    # 2. Integral-level canonicalization (preserving exact active_exponents + exact kinematic names + numerators)
    if numerator_exponents and not momentum_basis:
        raise ValueError("Numerator identity requires the original momentum basis")
    cuts = [0] * n_active if active_cuts is None else list(active_cuts)
    weights = list(zip(active_exponents, cuts, strict=True))
    int_perm, int_rows = _pak_canonicalize_poly(P_exact, n_active, edge_weights=weights)
    canon_nu = [int(active_exponents[c]) for c in int_perm]
    int_payload = json.dumps(
        {
            "n_active": n_active,
            "canon_exponents": canon_nu,
            "cuts": [cuts[c] for c in int_perm],
            "momentum_basis": momentum_basis,
            "int_rows": int_rows,
            "conventions": conventions_key,
        },
        sort_keys=True,
        default=str,
    )
    pak_integral_hash = hashlib.sha256(int_payload.encode("utf-8")).hexdigest()

    return {
        "scaleless_zero": False,
        "scaleless_reason": "non_scaleless",
        "scaleless_witness": None,
        "pak_sector_hash": pak_sector_hash,
        "pak_integral_hash": pak_integral_hash,
        "canonical_permutation": int_perm,
        "sector_permutation": sector_perm,
        "canonical_exponents": canon_nu,
        "kinematic_renaming": kin_rename,
    }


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

    for idx_pos, nu_vec in enumerate(integrals):
        nu_list = [int(x) for x in nu_vec]
        uf = compute_symanzik_uf(loops, ext, props, kin, nu_list, conservation=cons)
        # U、F 的列置换不能证明分子或非标准圈处方在动量平移下等价。
        # 这些情况保留完整动量基，只允许传播子与其指标一起重排。
        basis = None
        if uf["numerator_exponents"] or any(p != 1 for p in prescriptions) or any(
            cut and nu <= 0 for cut, nu in zip(cuts, nu_list)
        ):
            basis = {
                "loops": loops, "external": ext, "kinematics": kin, "conservation": cons,
                "prescriptions": prescriptions, "terms": sorted(zip(props, nu_list, cuts)),
            }
        pak = pak_canonicalize_uf(
            uf["U"],
            uf["F"],
            uf["active_exponents"],
            numerator_exponents=uf["numerator_exponents"],
            active_cuts=[cuts[i] for i in uf["active_indices"]],
            momentum_basis=basis,
            conventions_key=conventions_key,
        )
        entry = {
            "input_index": idx_pos,
            "indices": nu_list,
            "active_propagator_indices": uf["active_indices"],
            "U_terms": uf["U_terms"],
            "F_terms": uf["F_terms"],
            **pak,
        }
        canonical_integrals.append(entry)

        if pak["scaleless_zero"]:
            scaleless_zeros.append(
                {
                    "input_index": idx_pos,
                    "indices": nu_list,
                    "reason": pak["scaleless_reason"],
                    "witness": pak["scaleless_witness"],
                }
            )
        else:
            ihash = pak["pak_integral_hash"]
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
            placeholders = ",".join("?" for _ in pak_hashes)
            rows = conn.execute(
                f"SELECT * FROM master_integrals_v2 WHERE pak_integral_hash IN ({placeholders})",
                tuple(pak_hashes),
            ).fetchall()
            for r in rows:
                if min_eps_order is not None and r["eps_order"] < min_eps_order:
                    continue
                rec = dict(r)
                rec["indices"] = json.loads(rec.pop("indices_json"))
                rec["analytic_mpmath"] = json.loads(rec.pop("analytic_mpmath_json") or "null")
                rec["numeric_points"] = json.loads(rec.pop("numeric_points_json") or "null")
                hits[rec["pak_integral_hash"]] = rec
                conn.execute(
                    "UPDATE master_integrals_v2 SET hit_count = hit_count + 1 WHERE pak_integral_hash = ?",
                    (rec["pak_integral_hash"],),
                )
            conn.commit()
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


class SubTropicaLibraryIndex:
    """Read-only lazy O(1) SQLite index over a user's locally installed SubTropica/library-bundled/.

    STRICT LICENSE COMPLIANCE:
    - FeynALL NEVER copies or redistributes SubTropica library-bundled data.
    - This index reads solely from the user's local SubTropica installation directory at runtime
      for deterministic physics lookup (zero ML training/evaluation) and surfaces LICENSE-DATA attribution.
    """

    def __init__(self, index_db_path: str | Path | None = None) -> None:
        self.db_path = Path(index_db_path) if index_db_path else (resolve_data_dir() / "subtropica_lib_index.sqlite")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS library_entries (
                    cni TEXT PRIMARY KEY,
                    nickel_index TEXT,
                    canonical_name TEXT,
                    loops INTEGER,
                    num_propagators INTEGER,
                    mass_scales INTEGER,
                    function_class TEXT,
                    genus INTEGER,
                    edge_mass_pattern TEXT,
                    ext_leg_signature TEXT,
                    has_results INTEGER NOT NULL,
                    max_eps_order INTEGER,
                    entry_rel_path TEXT NOT NULL,
                    results_rel_path TEXT,
                    alphabet_json TEXT,
                    result_tex_preview TEXT,
                    results_meta_json TEXT
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_lib_shape ON library_entries(loops, num_propagators, mass_scales)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_lib_fclass ON library_entries(function_class)")
            conn.commit()

    def build_index(self, subtropica_dir: str | Path, *, force: bool = False) -> dict[str, Any]:
        """Lazily index all entry.json & results.json under a local SubTropica installation."""
        t0 = time.perf_counter()
        base = Path(subtropica_dir).expanduser().resolve()
        lib_dir = base / "library-bundled" if (base / "library-bundled").is_dir() else base
        if not lib_dir.is_dir():
            raise FileNotFoundError(f"SubTropica library-bundled directory not found at: {lib_dir}")

        manifest_path = lib_dir / "manifest.json"
        commit_sha = "unknown"
        if manifest_path.is_file():
            try:
                commit_sha = json.loads(manifest_path.read_text(encoding="utf-8")).get("commitSHA", "unknown")
            except json.JSONDecodeError:
                pass

        with self._connect() as conn:
            if not force:
                cur_sha = conn.execute("SELECT value FROM meta WHERE key='commit_sha'").fetchone()
                cur_dir = conn.execute("SELECT value FROM meta WHERE key='lib_dir'").fetchone()
                if cur_sha and cur_dir and cur_sha["value"] == commit_sha and cur_dir["value"] == normalize_posix_path(lib_dir):
                    cnt = conn.execute("SELECT COUNT(*) AS n, SUM(has_results) AS r FROM library_entries").fetchone()
                    return {
                        "rebuilt": False,
                        "commit_sha": commit_sha,
                        "lib_dir": normalize_posix_path(lib_dir),
                        "entries_indexed": int(cnt["n"] or 0),
                        "entries_with_results": int(cnt["r"] or 0),
                        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                        "attribution": SUBTROPICA_DATA_ATTRIBUTION,
                    }

            conn.execute("DELETE FROM library_entries")
            rows_to_insert: list[tuple[Any, ...]] = []
            for entry_file in sorted(lib_dir.rglob("entry.json")):
                try:
                    data = json.loads(entry_file.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                cni = data.get("CNickelIndex")
                if not cni:
                    continue
                nickel = cni.split(":", 1)[0]
                mc = data.get("MassConfig") or {}
                results_file = entry_file.parent / "results.json"
                has_res = 1 if results_file.is_file() else 0

                analytic_results = [
                    r for r in (data.get("Results") or [])
                    if isinstance(r, dict) and r.get("resultDataId")
                ]
                max_eps = max((int(r["epsOrder"]) for r in analytic_results if isinstance(r.get("epsOrder"), int)), default=None)
                alphabet = analytic_results[0].get("alphabet", []) if analytic_results else []
                preview = analytic_results[0].get("resultTeXPreview", "") if analytic_results else ""

                rows_to_insert.append(
                    (
                        cni,
                        nickel,
                        data.get("CanonicalName", ""),
                        data.get("Loops"),
                        data.get("NumPropagators"),
                        data.get("MassScales"),
                        data.get("FunctionClass", ""),
                        int(data.get("Genus", 0) or 0),
                        mc.get("edgeMassPattern", ""),
                        mc.get("extLegSignature", ""),
                        has_res,
                        max_eps,
                        normalize_posix_path(entry_file.relative_to(lib_dir)),
                        normalize_posix_path(results_file.relative_to(lib_dir)) if has_res else None,
                        json.dumps(alphabet),
                        preview,
                        json.dumps(analytic_results),
                    )
                )

            conn.executemany(
                """
                INSERT OR REPLACE INTO library_entries VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                rows_to_insert,
            )
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('commit_sha', ?)", (commit_sha,))
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('lib_dir', ?)", (normalize_posix_path(lib_dir),))
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('indexed_at', ?)", (datetime.now(timezone.utc).isoformat(),))
            conn.commit()

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        with_results = sum(1 for r in rows_to_insert if r[10] == 1)
        return {
            "rebuilt": True,
            "commit_sha": commit_sha,
            "lib_dir": normalize_posix_path(lib_dir),
            "entries_indexed": len(rows_to_insert),
            "entries_with_results": with_results,
            "elapsed_ms": round(elapsed_ms, 2),
            "attribution": SUBTROPICA_DATA_ATTRIBUTION,
        }

    def lookup_cni(self, cni: str, *, load_compressed_results: bool = True) -> dict[str, Any] | None:
        """O(1) lookup by CNickelIndex; flags elliptic / Genus >= 1 for instant AMFlow routing."""
        t0 = time.perf_counter()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM library_entries WHERE cni = ?", (cni,)).fetchone()
            if row is None:
                return None
            lib_dir_row = conn.execute("SELECT value FROM meta WHERE key='lib_dir'").fetchone()
            lib_dir = Path(lib_dir_row["value"]) if lib_dir_row else None

        rec = dict(row)
        rec["alphabet"] = json.loads(rec.pop("alphabet_json") or "[]")
        rec["results_meta"] = json.loads(rec.pop("results_meta_json") or "[]")
        rec["has_results"] = bool(rec["has_results"])
        is_elliptic = (rec.get("function_class", "").lower() == "elliptic") or (int(rec.get("genus") or 0) >= 1)
        rec["early_route_to_amflow"] = is_elliptic
        rec["routing_hint"] = "amflow_only_elliptic" if is_elliptic else ("library_hit" if rec["has_results"] else "subtropica_compute")
        rec["attribution"] = SUBTROPICA_DATA_ATTRIBUTION

        if load_compressed_results and rec["has_results"] and lib_dir and rec["results_rel_path"]:
            rpath = lib_dir / rec["results_rel_path"]
            if rpath.is_file():
                rec["results_payload"] = json.loads(rpath.read_text(encoding="utf-8"))

        rec["lookup_ms"] = round((time.perf_counter() - t0) * 1000.0, 4)
        return rec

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
            "lib_dir": meta.get("lib_dir"),
            "commit_sha": meta.get("commit_sha"),
            "indexed_at": meta.get("indexed_at"),
            "entries": int(row["entries"]),
            "with_results": int(row["with_results"]),
            "elliptic_count": int(row["elliptic_count"]),
            "attribution": SUBTROPICA_DATA_ATTRIBUTION,
        }
