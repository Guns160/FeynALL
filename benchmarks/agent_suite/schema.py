"""Schemas, path safety, leak auditing, and mpmath evaluation utilities for the Agent Eval Suite."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

import mpmath

SCHEMA_VERSION = "1.0"

AGENT_SUITE_DIR = Path(__file__).resolve().parent
REPO_ROOT = AGENT_SUITE_DIR.parent.parent
TASKS_DIR = AGENT_SUITE_DIR / "tasks"
MODELS_DIR = TASKS_DIR / "models"
GRADERS_DIR = AGENT_SUITE_DIR / "graders"
DEFAULT_REPORT_DIR = REPO_ROOT / ".feynall" / "agent_suite_reports"
MCP_SRC_DIR = REPO_ROOT / "plugins" / "feynall" / "mcp_server" / "src"

if MCP_SRC_DIR.is_dir() and str(MCP_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(MCP_SRC_DIR))

from feynall_mcp.verifier import (  # noqa: E402
    ExpressionSecurityError,
    eval_mpmath_expr,
    normalize_wolfram_to_mpmath,
)

# Generic keys/markers that must NEVER appear in blind task specs or prompts.
GENERIC_LEAK_KEYS = (
    "expected_analytic",
    "expected_numeric",
    "reference_symbolic",
    "reference_numeric",
    "ground_truth",
    "reference_answer",
    "solution_key",
    "forbidden_leak_tokens",
)

# Strict zero-leakage patterns for citations, identifiers, author names, and method/tooling hints.
CITATION_LEAK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "arxiv_id",
        re.compile(
            r"(?:\barXiv:\s*\d{4}\.\d+(?:v\d+)?|\b(?:hep-ph|hep-th|hep-ex|hep-lat|nucl-th|math-ph)/\d{7}\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "doi",
        re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+"),
    ),
    (
        "journal_citation",
        re.compile(
            r"(?:Phys\.?\s*Rev|\bPLB\b|\bPRL\b|\bPRD\b|\bNPB\b|Nucl\.?\s*Phys|"
            r"Z\.?\s*Phys|\bJHEP\b|\bCPC\b|Comput\.?\s*Phys|Helv\.?\s*Phys|"
            r"SciPost|Eur\.?\s*Phys|Mod\.?\s*Phys|\bEqs?\.?\s*\(?D\.?\d+|\bEqs?\.?\s*\(?\d+\.\d+\)?)",
            re.IGNORECASE,
        ),
    ),
    (
        "author_name_leak",
        re.compile(
            r"\b(?:Chetyrkin|Kataev|Tkachov|Gorishnii|Surguladze|Shifman|Vainshtein|"
            r"Zakharov|SVZ|Schwinger|Sommerfield|Petermann|Gray[- ]Broadhurst|Broadhurst|"
            r"Tarrach|Djouadi|Zheng[- ]Wu|Dawson[- ]Kauffman|Grozin|Gardi|Giroux|Mizera|Salvatori)\b",
            re.IGNORECASE,
        ),
    ),
)

METHOD_HINT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "method_hint",
        re.compile(
            r"(?:Fock[- ]Schwinger|background[- ]field|verify\s+transversality|"
            r"verify\s+gauge[- ](?:parameter|invariance)|Ward\s+identit|"
            r"Furry(?:'s)?\s+theorem|compare_numeric_files|feynall_mcp|"
            r"\bSubTropica\b|\bAMFlow\b|\bHyperIntica\b|\bginsh\b|\bBlade\b|\bIBP\b|"
            r"\btropical(?:/parametric)?\s+evaluation\b|delta/period\s+placeholders|"
            r"via\s+SubTropica|via\s+AMFlow|via\s+Blade|master\s+integrals)",
            re.IGNORECASE,
        ),
    ),
)

TOOL_PACKAGE_PATTERN: tuple[str, re.Pattern[str]] = (
    "tooling_hint",
    re.compile(r"\b(?:FeynRules|FeynArts|FeynCalc)\b", re.IGNORECASE),
)

# Symbols/tokens that are never valid inside a simplified final analytical answer.
FORBIDDEN_UNSIMPLIFIED_RE = re.compile(
    r"(?:\$(?:Failed|Aborted|TimedOut)\b|"
    r"(?<![A-Za-z0-9_])("
    r"delta|HyperInt|NOLR|TryReduceZeroOnePeriod|STIntegrate|"
    r"ZeroOnePeriod|ZeroOnePeriodReduced|ZeroInfPeriod|"
    r"ZeroInfPeriodEval|ZeroInfPeriodAsMpl|ZeroInfPeriodRescale|"
    r"Mpl|mzv|Inactive|Indeterminate|DirectedInfinity|ComplexInfinity|"
    r"Missing|Failure|Integrate|NIntegrate|SeriesCoefficient|SeriesData|"
    r"ConditionalExpression|Null|NaN|Infinity"
    r")(?![A-Za-z0-9_]))"
)

# Valid real-path rational Hlog[1, {...}] syntax (accepted only when grader explicitly allows it).
_VALID_HLOG_RE = re.compile(r"(?<![A-Za-z0-9_`])(?:[A-Za-z0-9_]+`)?Hlog\[\s*1\s*,\s*\{([^}]*)\}\s*\]")

_EXTRA_MATH_FUNC_RE = re.compile(
    r"(?<![.\w])(ClausenCl|clausencl|clausen|Cl2|cl2|Cl3|cl3|Cl4|cl4|Li2|Li3|Li4)([\[\(])"
)

REQUIRED_TASK_KEYS = {
    "schema_version",
    "task_id",
    "title",
    "category",
    "loop_orders",
    "difficulty",
    "physics_spec",
    "conventions",
    "requested_observables",
    "required_evidence",
    "prompt_file",
}

REQUIRED_GRADER_KEYS = {
    "schema_version",
    "task_id",
    "citations",
    "observables",
    "evidence_requirements",
    "forbidden_leak_tokens",
}


def sha256_bytes(data: bytes) -> str:
    """Return lowercase hex SHA-256 digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Return lowercase hex SHA-256 digest of a file."""
    return sha256_bytes(path.read_bytes())


def discover_task_ids() -> list[str]:
    """Return sorted task IDs discovered from tasks/*.json."""
    if not TASKS_DIR.is_dir():
        return []
    return sorted(p.stem for p in TASKS_DIR.glob("*.json"))


def load_task(task_id: str) -> dict[str, Any]:
    """Load and validate a blind task specification from tasks/<task_id>.json."""
    path = TASKS_DIR / f"{task_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"Task spec not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    validate_task_schema(data, expected_id=task_id)
    return data


def load_grader(task_id: str) -> dict[str, Any]:
    """Load and validate a hidden grader specification from graders/<task_id>.json."""
    path = GRADERS_DIR / f"{task_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"Hidden grader spec not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    validate_grader_schema(data, expected_id=task_id)
    return data


def validate_task_schema(data: Mapping[str, Any], *, expected_id: str | None = None) -> None:
    """Validate structural contract of a blind task spec and reject embedded answers."""
    missing = REQUIRED_TASK_KEYS - set(data.keys())
    if missing:
        raise ValueError(f"Task spec missing required keys: {sorted(missing)}")
    if data["schema_version"] != SCHEMA_VERSION:
        raise ValueError(f"Unsupported task schema_version: {data['schema_version']!r}")
    if expected_id is not None and data["task_id"] != expected_id:
        raise ValueError(f"Task ID mismatch: expected {expected_id!r}, got {data['task_id']!r}")
    if not isinstance(data["loop_orders"], list) or not data["loop_orders"] or not all(
        isinstance(x, int) and x >= 1 for x in data["loop_orders"]
    ):
        raise ValueError("Task loop_orders must be a non-empty list of positive integers")
    if not isinstance(data["requested_observables"], list) or not data["requested_observables"]:
        raise ValueError("Task requested_observables must be a non-empty list")

    seen_obs: set[str] = set()
    for obs in data["requested_observables"]:
        if not isinstance(obs, dict) or not obs.get("id") or not obs.get("description"):
            raise ValueError(f"Invalid requested_observable entry: {obs!r}")
        oid = str(obs["id"])
        if oid in seen_obs:
            raise ValueError(f"Duplicate requested observable ID: {oid!r}")
        seen_obs.add(oid)
        # Ensure zero answer keys exist in task observable descriptions
        for bad_key in GENERIC_LEAK_KEYS:
            if bad_key in obs:
                raise ValueError(f"Answer leak key {bad_key!r} forbidden in task spec observable {oid!r}")

    # Check nested keys recursively for generic leak keys
    _assert_no_forbidden_keys(data, path="task")

    prompt_rel = data["prompt_file"]
    prompt_path = TASKS_DIR / prompt_rel
    if not prompt_path.is_file():
        raise FileNotFoundError(f"Task prompt markdown missing: {prompt_path}")

    for model_rel in data.get("model_files", []):
        model_path = TASKS_DIR / model_rel
        if not model_path.is_file():
            raise FileNotFoundError(f"Task model file missing: {model_path}")


def _assert_no_forbidden_keys(obj: Any, *, path: str) -> None:
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            if str(k) in GENERIC_LEAK_KEYS or str(k).startswith("expected_"):
                raise ValueError(f"Forbidden reference key {k!r} found at {path}.{k}")
            _assert_no_forbidden_keys(v, path=f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_no_forbidden_keys(item, path=f"{path}[{idx}]")


def validate_grader_schema(data: Mapping[str, Any], *, expected_id: str | None = None) -> None:
    """Validate structural contract of a hidden grader specification."""
    missing = REQUIRED_GRADER_KEYS - set(data.keys())
    if missing:
        raise ValueError(f"Grader spec missing required keys: {sorted(missing)}")
    if data["schema_version"] != SCHEMA_VERSION:
        raise ValueError(f"Unsupported grader schema_version: {data['schema_version']!r}")
    if expected_id is not None and data["task_id"] != expected_id:
        raise ValueError(f"Grader task_id mismatch: expected {expected_id!r}, got {data['task_id']!r}")
    if not isinstance(data["citations"], list) or not data["citations"]:
        raise ValueError("Grader citations must be a non-empty list")
    for cit in data["citations"]:
        if not cit.get("authors") or not cit.get("year") or not (cit.get("doi") or cit.get("arxiv")):
            raise ValueError(f"Incomplete published-paper citation: {cit!r}")
    if not isinstance(data["observables"], dict) or not data["observables"]:
        raise ValueError("Grader observables must be a non-empty mapping")

    top_min_digits = data.get("min_digits")
    if top_min_digits is not None and (
        isinstance(top_min_digits, bool) or not isinstance(top_min_digits, int) or top_min_digits < 15
    ):
        raise ValueError(f"Grader min_digits must be an int >= 15, got {top_min_digits!r}")

    ev_req = data.get("evidence_requirements")
    if isinstance(ev_req, Mapping):
        cc_digits = ev_req.get("min_crosscheck_digits")
        if cc_digits is not None and (
            isinstance(cc_digits, bool) or not isinstance(cc_digits, int) or cc_digits < 15
        ):
            raise ValueError(f"Grader min_crosscheck_digits must be an int >= 15, got {cc_digits!r}")

    for oid, spec in data["observables"].items():
        if not isinstance(spec, dict):
            raise ValueError(f"Grader observable {oid!r} must be a dict")
        if not spec.get("reference_symbolic") and not spec.get("reference_numeric"):
            raise ValueError(f"Grader observable {oid!r} requires reference_symbolic and/or reference_numeric")
        default_digits = top_min_digits if top_min_digits is not None else 20
        req_digits = spec.get("required_digits", default_digits)
        if isinstance(req_digits, bool) or not isinstance(req_digits, int) or req_digits < 15:
            raise ValueError(f"Grader observable {oid!r} required_digits must be an int >= 15, got {req_digits!r}")


def resolve_contained_path(base_dir: Path, rel_or_abs: str | Path) -> Path:
    """Resolve a path and enforce strict containment inside base_dir (blocking traversal and escaping symlinks)."""
    base = base_dir.expanduser().resolve()
    raw = Path(rel_or_abs)
    candidate = raw if raw.is_absolute() else (base / raw)

    # Reject any symlink component whose target escapes base_dir
    current = base
    if not raw.is_absolute():
        for part in raw.parts:
            if part in ("", "."):
                continue
            current = current / part
            if current.is_symlink():
                target = current.resolve()
                try:
                    target.relative_to(base)
                except ValueError as exc:
                    raise PermissionError(f"Symlink escape outside workspace: {rel_or_abs!r} -> {target}") from exc

    resolved = candidate.resolve()
    try:
        resolved.relative_to(base)
    except ValueError as exc:
        raise PermissionError(f"Path escapes workspace boundary: {rel_or_abs!r} -> {resolved}") from exc
    return resolved


def _split_args_balanced(arg_str: str) -> list[str]:
    """Split comma-separated arguments at nesting depth 0."""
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


def _expand_extra_math_syntax(expr: str) -> str:
    """Expand safe HEP math notation (Cl2/Cl3/Cl4/ClausenCl, Li2/Li3/Li4, GoldenRatio, E) into
    expressions natively accepted by ``feynall_mcp.verifier.eval_mpmath_expr``."""
    s = expr.strip()
    if not s:
        return s

    for _ in range(64):
        m = _EXTRA_MATH_FUNC_RE.search(s)
        if not m:
            break
        start = m.start()
        open_idx = m.end() - 1
        open_ch = m.group(2)
        close_ch = "]" if open_ch == "[" else ")"
        depth = 0
        close_idx = -1
        for i in range(open_idx, len(s)):
            if s[i] == open_ch:
                depth += 1
            elif s[i] == close_ch:
                depth -= 1
                if depth == 0:
                    close_idx = i
                    break
        if close_idx == -1:
            raise ValueError(f"Unbalanced delimiter in expression near {m.group(0)!r}")

        fn = m.group(1)
        fn_low = fn.lower()
        raw_inner = s[open_idx + 1 : close_idx]
        inner_args = [_expand_extra_math_syntax(a) for a in _split_args_balanced(raw_inner)]

        if fn_low in ("cl2", "cl3", "cl4"):
            if len(inner_args) != 1 or not inner_args[0]:
                raise ValueError(f"{fn} expects exactly 1 argument, got {len(inner_args)}")
            n_val = int(fn_low[2:])
            proj = "im" if n_val % 2 == 0 else "re"
            replacement = f"{proj}(polylog({n_val}, exp(I*({inner_args[0]}))))"
        elif fn_low in ("clausencl", "clausen"):
            if len(inner_args) != 2 or not all(inner_args):
                raise ValueError(f"{fn} expects exactly 2 arguments (order, angle), got {len(inner_args)}")
            try:
                n_val = int(inner_args[0])
            except ValueError as exc:
                raise ValueError(f"{fn} order must be a positive integer, got {inner_args[0]!r}") from exc
            if n_val < 1:
                raise ValueError(f"{fn} order must be a positive integer, got {n_val}")
            proj = "im" if n_val % 2 == 0 else "re"
            replacement = f"{proj}(polylog({n_val}, exp(I*({inner_args[1]}))))"
        elif fn_low in ("li2", "li3", "li4"):
            if len(inner_args) != 1 or not inner_args[0]:
                raise ValueError(f"{fn} expects exactly 1 argument, got {len(inner_args)}")
            n_val = int(fn_low[2:])
            replacement = f"polylog({n_val}, {inner_args[0]})"
        else:
            raise ValueError(f"Unsupported extra math function: {fn!r}")

        s = s[:start] + replacement + s[close_idx + 1 :]
    else:
        raise ValueError("Expression nesting limit exceeded while expanding special functions")

    s = re.sub(r"(?<![.\w])GoldenRatio\b", "((1 + sqrt(5))/2)", s)
    s = re.sub(r"(?<![.\w])E\b", "e", s)
    return s


def parse_numeric_value(val: Any, *, dps: int = 55) -> mpmath.mpc:
    """Parse a submitted or reference numeric value (dict{re,im}, str, int, float) at full precision."""
    with mpmath.workdps(dps):
        if isinstance(val, bool):
            raise ValueError("Boolean is not a valid numeric observable")
        if isinstance(val, Mapping):
            re_raw = val.get("re", "0")
            im_raw = val.get("im", "0")
            if isinstance(re_raw, bool) or isinstance(im_raw, bool):
                raise ValueError("Boolean not permitted in re/im numeric pair")
            re_val = mpmath.mpf(str(re_raw).strip())
            im_val = mpmath.mpf(str(im_raw).strip())
            result = mpmath.mpc(re_val, im_val)
        elif isinstance(val, (int, float)):
            result = mpmath.mpc(mpmath.mpf(str(val)), mpmath.mpf(0))
        elif isinstance(val, str):
            text = val.strip()
            if not text:
                raise ValueError("Empty numeric string")
            if FORBIDDEN_UNSIMPLIFIED_RE.search(text):
                raise ValueError(f"Disallowed token in numeric string: {text!r}")
            try:
                result = mpmath.mpc(mpmath.mpf(text), mpmath.mpf(0))
            except Exception:
                expanded = _expand_extra_math_syntax(text)
                result = eval_mpmath_expr(expanded, dps=dps, allow_wolfram_syntax=True)
        else:
            raise ValueError(f"Unsupported numeric value type: {type(val).__name__}")
        if not (mpmath.isfinite(result.real) and mpmath.isfinite(result.imag)):
            raise ValueError(f"Non-finite numeric value: {val!r}")
        return result


def evaluate_symbolic_expr(
    expr: str,
    *,
    symbols: Mapping[str, Any] | None = None,
    dps: int = 55,
) -> mpmath.mpc:
    """Safely evaluate a symbolic Python/mpmath or Wolfram InputForm expression via feynall_mcp.verifier."""
    if not isinstance(expr, str) or not expr.strip():
        raise ValueError("Symbolic expression must be a non-empty string")
    bad = FORBIDDEN_UNSIMPLIFIED_RE.search(expr)
    if bad is not None:
        raise ValueError(f"Unsimplified or disallowed symbolic token: {bad.group(0)!r}")
    if re.search(r"(?<![A-Za-z0-9_])Hlog(?![A-Za-z0-9_])", expr):
        raise ValueError("Unevaluated Hlog expression cannot be evaluated directly by mpmath; supply reduced symbolic form or high-precision numeric value")
    expanded = _expand_extra_math_syntax(expr)
    try:
        val = eval_mpmath_expr(expanded, dps=dps, symbols=symbols, allow_wolfram_syntax=True)
    except ExpressionSecurityError as exc:
        raise ValueError(f"Unsafe or invalid symbolic expression {expr!r}: {exc}") from exc
    if not (mpmath.isfinite(val.real) and mpmath.isfinite(val.imag)):
        raise ValueError(f"Symbolic expression evaluated to non-finite value: {expr!r}")
    return val


def compare_complex_values(
    reference: mpmath.mpc,
    submitted: mpmath.mpc,
    *,
    required_digits: int = 20,
    dps: int = 55,
    zero_thresh_exp: int = -12,
) -> dict[str, Any]:
    """Compare complex reference vs submitted value at high precision.

    Uses relative error when |ref| >= 10^zero_thresh_exp, else absolute error.
    """
    with mpmath.workdps(dps):
        ref = mpmath.mpc(reference)
        sub = mpmath.mpc(submitted)
        if not (mpmath.isfinite(ref.real) and mpmath.isfinite(ref.imag)):
            raise ValueError("Reference value is non-finite")
        if not (mpmath.isfinite(sub.real) and mpmath.isfinite(sub.imag)):
            return {
                "passed": False,
                "abs_err": "inf",
                "rel_err": "inf",
                "matching_digits": 0.0,
                "required_digits": required_digits,
                "reference_re": mpmath.nstr(ref.real, 35),
                "reference_im": mpmath.nstr(ref.imag, 35),
                "submitted_re": str(sub.real),
                "submitted_im": str(sub.imag),
            }
        abs_err = abs(ref - sub)
        scale = max(abs(ref), abs(sub))
        zero_thresh = mpmath.mpf(10) ** zero_thresh_exp
        if scale < zero_thresh:
            rel_err = abs_err
        else:
            rel_err = abs_err / scale

        if rel_err == 0:
            digits = float(dps)
        else:
            digits = max(0.0, min(float(dps), float(-mpmath.log10(rel_err))))

        passed = rel_err <= (mpmath.mpf(10) ** (-required_digits))
        return {
            "passed": bool(passed),
            "abs_err": mpmath.nstr(abs_err, 8),
            "rel_err": mpmath.nstr(rel_err, 8),
            "matching_digits": round(digits, 2),
            "required_digits": required_digits,
            "reference_re": mpmath.nstr(ref.real, 35),
            "reference_im": mpmath.nstr(ref.imag, 35),
            "submitted_re": mpmath.nstr(sub.real, 35),
            "submitted_im": mpmath.nstr(sub.imag, 35),
        }


def find_text_leakage(
    text: str,
    *,
    file_label: str = "<text>",
    forbidden_tokens: Sequence[str] = (),
    include_method_hints: bool = True,
    include_tool_packages: bool = True,
) -> list[dict[str, Any]]:
    """Scan text for generic answer keys, per-task forbidden tokens, citations/IDs/authors, and method/tooling hints."""
    findings: list[dict[str, Any]] = []
    for generic in GENERIC_LEAK_KEYS:
        if generic in text:
            findings.append({"file": file_label, "kind": "generic_answer_key", "token": generic})
    for tok in forbidden_tokens:
        if tok and tok in text:
            findings.append({"file": file_label, "kind": "forbidden_answer_token", "token": tok})
    for kind, pattern in CITATION_LEAK_PATTERNS:
        m = pattern.search(text)
        if m:
            findings.append({"file": file_label, "kind": kind, "token": m.group(0)})
    if include_method_hints:
        for kind, pattern in METHOD_HINT_PATTERNS:
            m = pattern.search(text)
            if m:
                findings.append({"file": file_label, "kind": kind, "token": m.group(0)})
    if include_tool_packages:
        kind, pattern = TOOL_PACKAGE_PATTERN
        m = pattern.search(text)
        if m:
            findings.append({"file": file_label, "kind": kind, "token": m.group(0)})
    return findings


def _strip_required_engines_copy(task_data: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of task JSON with required_evidence.required_engines removed for prose hint auditing."""
    cloned = json.loads(json.dumps(task_data))
    req_ev = cloned.get("required_evidence")
    if isinstance(req_ev, dict):
        req_ev.pop("required_engines", None)
    return cloned


def audit_task_leakage(task_id: str) -> dict[str, Any]:
    """Audit blind task files (.json, .md, .fr) for answers, citations, author names, and method/tooling hints."""
    task = load_task(task_id)
    grader = load_grader(task_id)

    task_json_path = TASKS_DIR / f"{task_id}.json"
    files_to_scan: list[Path] = [
        task_json_path,
        TASKS_DIR / task["prompt_file"],
    ]
    for model_rel in task.get("model_files", []):
        files_to_scan.append(TASKS_DIR / model_rel)

    forbidden_tokens: Sequence[str] = grader.get("forbidden_leak_tokens", [])
    findings: list[dict[str, Any]] = []

    for fpath in files_to_scan:
        content = fpath.read_text(encoding="utf-8")
        rel_name = str(fpath.relative_to(AGENT_SUITE_DIR))
        suffix = fpath.suffix.lower()
        if fpath == task_json_path:
            findings.extend(
                find_text_leakage(
                    content,
                    file_label=rel_name,
                    forbidden_tokens=forbidden_tokens,
                    include_method_hints=False,
                    include_tool_packages=False,
                )
            )
            prose_json = json.dumps(_strip_required_engines_copy(task), ensure_ascii=False)
            findings.extend(
                find_text_leakage(
                    prose_json,
                    file_label=rel_name,
                    forbidden_tokens=(),
                    include_method_hints=True,
                    include_tool_packages=True,
                )
            )
        elif suffix == ".fr":
            findings.extend(
                find_text_leakage(
                    content,
                    file_label=rel_name,
                    forbidden_tokens=forbidden_tokens,
                    include_method_hints=True,
                    include_tool_packages=False,
                )
            )
        else:
            findings.extend(
                find_text_leakage(
                    content,
                    file_label=rel_name,
                    forbidden_tokens=forbidden_tokens,
                    include_method_hints=True,
                    include_tool_packages=True,
                )
            )

    # Verify task observable IDs match grader observable IDs cleanly
    task_obs_ids = [o["id"] for o in task["requested_observables"]]
    grader_obs_ids = list(grader["observables"].keys())
    if set(task_obs_ids) != set(grader_obs_ids):
        findings.append(
            {
                "file": f"tasks/{task_id}.json",
                "kind": "observable_id_mismatch",
                "task_only": sorted(set(task_obs_ids) - set(grader_obs_ids)),
                "grader_only": sorted(set(grader_obs_ids) - set(task_obs_ids)),
            }
        )

    return {
        "task_id": task_id,
        "passed": len(findings) == 0,
        "scanned_files": [str(p.relative_to(AGENT_SUITE_DIR)) for p in files_to_scan],
        "findings": findings,
    }


def verify_grader_ground_truth(task_id: str, *, min_digits: int = 30, dps: int = 55) -> dict[str, Any]:
    """Verify every published analytical formula in a hidden grader evaluates cleanly to >=30 digits
    and matches its stored high-precision reference_numeric value."""
    grader = load_grader(task_id)
    results: dict[str, Any] = {}
    all_ok = True

    for oid, spec in grader["observables"].items():
        ref_sym = spec.get("reference_symbolic")
        ref_num = spec.get("reference_numeric")
        eval_points = spec.get("evaluation_points") or [{}]

        entry: dict[str, Any] = {"passed": True, "points": []}
        try:
            for pt in eval_points:
                if ref_sym:
                    sym_val = evaluate_symbolic_expr(ref_sym, symbols=pt, dps=dps)
                else:
                    sym_val = None
                if ref_num is not None and not pt:
                    num_val = parse_numeric_value(ref_num, dps=dps)
                else:
                    num_val = None

                if sym_val is not None and num_val is not None:
                    cmp_res = compare_complex_values(sym_val, num_val, required_digits=min_digits, dps=dps)
                    entry["points"].append({"point": pt, **cmp_res})
                    if not cmp_res["passed"]:
                        entry["passed"] = False
                elif sym_val is not None:
                    entry["points"].append(
                        {
                            "point": pt,
                            "passed": True,
                            "reference_re": mpmath.nstr(sym_val.real, 35),
                            "reference_im": mpmath.nstr(sym_val.imag, 35),
                            "matching_digits": float(dps),
                        }
                    )
                elif num_val is not None:
                    entry["points"].append(
                        {
                            "point": pt,
                            "passed": True,
                            "reference_re": mpmath.nstr(num_val.real, 35),
                            "reference_im": mpmath.nstr(num_val.imag, 35),
                            "matching_digits": float(dps),
                        }
                    )
                else:
                    entry["passed"] = False
                    entry["error"] = "Neither reference_symbolic nor reference_numeric available"
        except Exception as exc:
            entry["passed"] = False
            entry["error"] = str(exc)

        if not entry["passed"]:
            all_ok = False
        results[oid] = entry

    return {
        "task_id": task_id,
        "passed": all_ok,
        "min_digits": min_digits,
        "observables": results,
    }


__all__ = [
    "AGENT_SUITE_DIR",
    "CITATION_LEAK_PATTERNS",
    "DEFAULT_REPORT_DIR",
    "FORBIDDEN_UNSIMPLIFIED_RE",
    "GENERIC_LEAK_KEYS",
    "GRADERS_DIR",
    "METHOD_HINT_PATTERNS",
    "MODELS_DIR",
    "REPO_ROOT",
    "SCHEMA_VERSION",
    "TASKS_DIR",
    "TOOL_PACKAGE_PATTERN",
    "audit_task_leakage",
    "compare_complex_values",
    "discover_task_ids",
    "evaluate_symbolic_expr",
    "find_text_leakage",
    "load_grader",
    "load_task",
    "normalize_wolfram_to_mpmath",
    "parse_numeric_value",
    "resolve_contained_path",
    "sha256_bytes",
    "sha256_file",
    "validate_grader_schema",
    "validate_task_schema",
    "verify_grader_ground_truth",
]
