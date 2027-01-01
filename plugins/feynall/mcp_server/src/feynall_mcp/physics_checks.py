"""Physical invariant checks (Ward contraction, symbolic R_xi independence) and blind .fr audit sanitization.

Template contract for ``physics_invariants.wl.j2``
--------------------------------------------------
``build_invariants_context(opts, ws)`` returns a StrictUndefined-safe Jinja2 context
containing every key listed in ``INVARIANTS_REQUIRED_CONTEXT_KEYS``:

- ``header_comment`` (str): single-line ASCII-safe script header comment.
- ``output_json_wl`` (str): quoted ASCII-escaped WL path to ``06_report/physics_invariants.json``.
- ``workspace_root_wl`` (str): quoted ASCII-escaped WL path to the workspace root.
- ``eps_symbol`` (str): dimensional-regularization symbol name (default ``"eps"``).
- ``dimension_wl`` (str): quoted WL expression for spacetime dimension (default ``'"4 - 2*eps"'``).
- ``target_max_eps_order`` (int | None): explicit max epsilon order, or ``None`` to infer.
- ``use_feyncalc`` (bool): load ``FeynCalc``` only when FeynCalc heads appear or explicitly requested.
- ``provenance_files`` (list[dict[str, str]]): ``[{"key_wl": ..., "path_wl": ...}, ...]`` hashed at runtime.
- ``enable_gauge_xi`` (bool): whether the symbolic/numeric ``GaugeXi`` independence check runs.
- ``gauge_xi`` (dict): ``source_kind``, ``expression_str_wl``, ``file_path_wl``, ``json_key_wl``,
  ``symbols_wl``, ``kinematics_wl``, ``test_points_wl``.
- ``enable_ward`` (bool): whether the Ward longitudinal contraction check runs.
- ``ward`` (dict): ``source_kind``, ``expression_str_wl``, ``file_path_wl``, ``json_key_wl``,
  ``momentum_wl``, ``index_wl``, ``momentum_replacements_wl``, ``kinematics_wl``,
  ``transverse_drops_wl``.
"""

from __future__ import annotations

import hashlib
import json
import re
from fractions import Fraction
from pathlib import Path
from typing import Any, Mapping, Sequence

from feynall_mcp.encoding import (
    encode_wl_path,
    encode_wl_string,
    normalize_posix_path,
    sha256_file,
    validate_workspace_path,
)

INVARIANTS_REPORT_NAME = "physics_invariants.json"
INVARIANTS_TEMPLATE_NAME = "physics_invariants.wl.j2"
INVARIANTS_VALID_VERDICTS = frozenset({"ok", "failed", "not_applicable"})

INVARIANTS_REQUIRED_CONTEXT_KEYS: tuple[str, ...] = (
    "header_comment",
    "output_json_wl",
    "workspace_root_wl",
    "eps_symbol",
    "dimension_wl",
    "target_max_eps_order",
    "use_feyncalc",
    "provenance_files",
    "enable_gauge_xi",
    "gauge_xi",
    "enable_ward",
    "ward",
)

_METADATA_KEYS: tuple[str, ...] = (
    "M$ModelName",
    "M$Information",
    "M$Description",
)
_METADATA_KEY_SET = frozenset(_METADATA_KEYS)

_BLIND_AUDIT_PROMPT = (
    "Blind Reverse-Lagrangian Audit (zero prior context): reconstruct the complete Lagrangian "
    "in LaTeX solely from the supplied `sanitized_fr` FeynRules source without inferring any "
    "external paper or model name. List every field, representation, and interaction term "
    "together with its exact coupling constant, overall sign, symmetry/normalization factor "
    "(e.g., 1/2, 1/4!), chirality projector (ProjP/ProjM or P_L/P_R), covariant-derivative "
    "sign convention, and color/flavor index factor (T^a, f^{abc}, delta_{ij}). Flag any "
    "missing HC[...], sign inconsistency, or non-Hermitian term."
)

# Forbidden Wolfram heads / symbols that could execute OS commands, perform I/O, or mutate kernel state.
_FORBIDDEN_WL_HEADS: frozenset[str] = frozenset(
    {
        "Abort",
        "Apply",
        "BinaryDeserialize",
        "BinaryRead",
        "BinaryReadList",
        "BinaryWrite",
        "Block",
        "Clear",
        "ClearAll",
        "CloudDeploy",
        "CloudEvaluate",
        "CloudGet",
        "CloudPut",
        "CompoundExpression",
        "Compress",
        "CopyDirectory",
        "CopyFile",
        "CreateDirectory",
        "CreateFile",
        "DeleteDirectory",
        "DeleteFile",
        "Dialog",
        "Do",
        "DownValues",
        "DumpSave",
        "Encode",
        "Environment",
        "Evaluate",
        "Exit",
        "Export",
        "ExportString",
        "ExternalEvaluate",
        "FileByteCount",
        "FileNames",
        "FilePrint",
        "FindFile",
        "FixedPoint",
        "For",
        "FrontEndExecute",
        "Function",
        "Get",
        "Import",
        "ImportString",
        "In",
        "Input",
        "InputString",
        "Install",
        "LibraryFunctionLoad",
        "LibraryLoad",
        "LinkLaunch",
        "Map",
        "MapAll",
        "Module",
        "Needs",
        "Nest",
        "OpenAppend",
        "OpenRead",
        "OpenWrite",
        "Out",
        "OwnValues",
        "Pause",
        "Protect",
        "Put",
        "PutAppend",
        "Quit",
        "Read",
        "ReadList",
        "ReadString",
        "ReleaseHold",
        "Remove",
        "RenameDirectory",
        "RenameFile",
        "ResetDirectory",
        "RuleDelayed",
        "Run",
        "RunProcess",
        "Save",
        "Scan",
        "SendMail",
        "Set",
        "SetDelayed",
        "SetDirectory",
        "SetEnvironment",
        "SocketConnect",
        "SocketOpen",
        "StartExternalSession",
        "StartProcess",
        "Symbol",
        "SystemOpen",
        "Table",
        "TagSet",
        "TagSetDelayed",
        "TimeConstrained",
        "ToExpression",
        "Uncompress",
        "Unprotect",
        "UpSet",
        "UpSetDelayed",
        "URLDownload",
        "URLExecute",
        "URLFetch",
        "URLRead",
        "While",
        "With",
        "Write",
        "WriteString",
    }
)

_PLAIN_WL_SYMBOL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{0,63}$")
_INDEXED_WL_SYMBOL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{0,63}(?:\[[A-Za-z0-9,\s]{1,64}\])?$")
_IDENT_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*")
_SAFE_WL_EXPR_RE = re.compile(r"^[A-Za-z0-9\s+\-*/^.,()\[\]{}]+$")
_SAFE_WL_RULE_RE = re.compile(r"^[A-Za-z0-9\s+\-*/^.,()\[\]{}>]+$")
_GLOBAL_CTX_RE = re.compile(r"(?<![A-Za-z0-9`])Global`")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_JSON_KEY_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")

_FEYNCALC_HEAD_RE = re.compile(
    r"(?<![A-Za-z0-9])("
    r"FVD|FV|MTD|MT|SPD|SP|GAD|GA|GSD|GS|DiracGamma|DiracTrace|TR|"
    r"Pair|LorentzIndex|Momentum|FCI|FCE|Eps|LC|LCD|"
    r"Spinor|SpinorU|SpinorV|SpinorUBar|SpinorVBar|"
    r"Polarization|PolarizationVector|FAD|SFAD|GFAD|CFAD|"
    r"SUNF|SUNT|SUNTF|SUND|SUNDelta"
    r")(?![A-Za-z0-9])"
)


class WLValidationError(ValueError):
    """Raised when a Wolfram expression or symbol fails safety validation."""


# ---------------------------------------------------------------------------
# 1. Blind Reverse-Lagrangian Audit Sanitizer (.fr)
# ---------------------------------------------------------------------------


def _is_ident_char(ch: str) -> bool:
    return ch.isalnum() or ch in ("_", "$")


def _strip_wl_comments(text: str) -> tuple[str, int]:
    """Strip nested Wolfram ``(* ... *)`` comments while preserving string literals."""
    out: list[str] = []
    n = len(text)
    i = 0
    in_string = False
    comment_depth = 0
    removed_comments = 0
    need_sep_before = False

    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""

        if comment_depth > 0:
            if ch == "(" and nxt == "*":
                comment_depth += 1
                i += 2
                continue
            if ch == "*" and nxt == ")":
                comment_depth -= 1
                i += 2
                if comment_depth == 0:
                    after = text[i] if i < n else ""
                    if need_sep_before and after and _is_ident_char(after):
                        out.append(" ")
                    need_sep_before = False
                continue
            i += 1
            continue

        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue

        if ch == "(" and nxt == "*":
            comment_depth = 1
            removed_comments += 1
            prev = out[-1] if out else ""
            need_sep_before = bool(prev and _is_ident_char(prev))
            i += 2
            continue

        out.append(ch)
        i += 1

    return "".join(out), removed_comments


def _strip_metadata_assignments(text: str) -> tuple[str, list[str]]:
    """Strip top-level identifying FeynRules metadata assignments cleanly."""
    out: list[str] = []
    removed_keys: list[str] = []
    n = len(text)
    i = 0
    in_string = False
    depth = 0

    while i < n:
        ch = text[i]

        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue

        if ch in "([{":
            depth += 1
            out.append(ch)
            i += 1
            continue

        if ch in ")]}":
            depth = max(0, depth - 1)
            out.append(ch)
            i += 1
            continue

        # Check for a top-level metadata key assignment (M$ModelName / M$Information / M$Description).
        if depth == 0 and ch == "M" and i + 1 < n and text[i + 1] == "$":
            prev_ch = text[i - 1] if i > 0 else ""
            if not (prev_ch and (prev_ch.isalnum() or prev_ch in ("_", "$", "`"))):
                j = i + 2
                while j < n and (text[j].isalnum() or text[j] in ("_", "$")):
                    j += 1
                ident = text[i:j]
                if ident in _METADATA_KEY_SET:
                    # Skip horizontal/vertical whitespace between identifier and assignment operator.
                    k = j
                    while k < n and text[k] in " \t\r\n":
                        k += 1
                    op_end = -1
                    if text[k : k + 2] == ":=":
                        op_end = k + 2
                    elif k < n and text[k] == "=" and text[k : k + 2] != "==":
                        op_end = k + 1

                    if op_end != -1:
                        if ident not in removed_keys:
                            removed_keys.append(ident)
                        # Consume balanced RHS expression through terminating ';' (or statement-ending newline).
                        p = op_end
                        rhs_depth = 0
                        rhs_in_string = False
                        seen_rhs_token = False
                        last_non_ws = ""
                        while p < n:
                            c = text[p]
                            if rhs_in_string:
                                if c == "\\" and p + 1 < n:
                                    p += 2
                                    continue
                                if c == '"':
                                    rhs_in_string = False
                                    last_non_ws = '"'
                                p += 1
                                continue
                            if c == '"':
                                rhs_in_string = True
                                seen_rhs_token = True
                                p += 1
                                continue
                            if c in "([{":
                                rhs_depth += 1
                                seen_rhs_token = True
                                last_non_ws = c
                                p += 1
                                continue
                            if c in ")]}":
                                rhs_depth = max(0, rhs_depth - 1)
                                seen_rhs_token = True
                                last_non_ws = c
                                p += 1
                                continue
                            if rhs_depth == 0:
                                if c == ";":
                                    p += 1
                                    break
                                if c == "\n" and seen_rhs_token and last_non_ws not in "+-*/,=><&|.~:":
                                    break
                            if c not in " \t\r\n":
                                seen_rhs_token = True
                                last_non_ws = c
                            p += 1

                        # Trim horizontal whitespace immediately before the removed line if nothing else sits on it.
                        while out and out[-1] in " \t":
                            out.pop()
                        while p < n and text[p] in " \t":
                            p += 1
                        if p < n and text[p] == "\r":
                            p += 1
                        if p < n and text[p] == "\n" and (not out or out[-1] == "\n"):
                            p += 1
                        i = p
                        continue

        out.append(ch)
        i += 1

    cleaned = "".join(out)
    # Collapse runs of 3+ blank lines while preserving readable structure.
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = cleaned.strip()
    if cleaned:
        cleaned += "\n"
    return cleaned, removed_keys


def sanitize_fr_for_blind_audit(fr_text: str) -> dict[str, Any]:
    """Strip comments and identifying metadata from a FeynRules ``.fr`` model for blind audit.

    Strips nested Wolfram ``(* ... *)`` comments (preserving string literals) and top-level
    ``M$ModelName``, ``M$Information``, and ``M$Description`` assignments while strictly
    preserving all physics definitions (``M$ClassesDescription``, ``M$Parameters``,
    ``M$GaugeGroups``, ``M$InteractionOrderHierarchy``, Lagrangians, ``CheckHermiticity``).
    """
    if not isinstance(fr_text, str):
        raise TypeError("fr_text must be a string")

    sha_orig = hashlib.sha256(fr_text.encode("utf-8")).hexdigest()
    no_comments, removed_comments = _strip_wl_comments(fr_text)
    sanitized_fr, removed_metadata_keys = _strip_metadata_assignments(no_comments)
    sha_sanitized = hashlib.sha256(sanitized_fr.encode("utf-8")).hexdigest()

    return {
        "sanitized_fr": sanitized_fr,
        "removed_comments": removed_comments,
        "removed_metadata_keys": removed_metadata_keys,
        "sha256_original": sha_orig,
        "sha256_sanitized": sha_sanitized,
        "blind_audit_prompt": _BLIND_AUDIT_PROMPT,
    }


# ---------------------------------------------------------------------------
# 2. Safe WL Validation & Invariants Script Context Builder
# ---------------------------------------------------------------------------


def _check_balanced_delimiters(text: str, field_name: str) -> None:
    pairs = {"(": ")", "[": "]", "{": "}"}
    closing = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    for ch in text:
        if ch in pairs:
            stack.append(ch)
        elif ch in closing:
            if not stack or stack[-1] != closing[ch]:
                raise WLValidationError(f"{field_name} has unbalanced delimiters: {text!r}")
            stack.pop()
    if stack:
        raise WLValidationError(f"{field_name} has unclosed delimiters: {text!r}")


def _assert_no_forbidden_heads(text: str, field_name: str) -> None:
    for match in _IDENT_TOKEN_RE.finditer(text):
        tok = match.group(0)
        if tok in _FORBIDDEN_WL_HEADS:
            raise WLValidationError(f"{field_name} contains disallowed Wolfram head/symbol: {tok!r}")


def validate_wl_symbol(sym: str, field_name: str = "symbol", *, allow_indexed: bool = False) -> str:
    """Validate a Wolfram symbol (optionally indexed like ``GaugeXi[V]``) against injection."""
    if not isinstance(sym, str):
        raise WLValidationError(f"{field_name} must be a string")
    cleaned = sym.strip()
    if not cleaned:
        raise WLValidationError(f"{field_name} must be non-empty")
    if any(bad in cleaned for bad in (";", '"', "'", "`", "\\", "(*", "*)", "\n", "\r", "\x00")):
        raise WLValidationError(f"{field_name} contains disallowed characters: {sym!r}")

    pattern = _INDEXED_WL_SYMBOL_RE if allow_indexed else _PLAIN_WL_SYMBOL_RE
    if not pattern.fullmatch(cleaned):
        raise WLValidationError(f"{field_name} is not a valid Wolfram symbol: {sym!r}")
    _check_balanced_delimiters(cleaned, field_name)
    _assert_no_forbidden_heads(cleaned, field_name)
    return cleaned


def validate_wl_expression(expr: str, field_name: str = "expression", *, allow_rule: bool = False) -> str:
    """Validate a Wolfram mathematical/tensor expression against code injection."""
    if not isinstance(expr, str):
        raise WLValidationError(f"{field_name} must be a string")
    cleaned = expr.strip()
    if not cleaned:
        raise WLValidationError(f"{field_name} must be non-empty")
    if len(cleaned) > 200_000:
        raise WLValidationError(f"{field_name} exceeds maximum length (200000 chars)")
    if "\x00" in cleaned or "(*" in cleaned or "*)" in cleaned:
        raise WLValidationError(f"{field_name} contains forbidden null bytes or comment tokens")
    if any(op in cleaned for op in (";", "=", ":>", "<<", ">>", "/.", "//")):
        raise WLValidationError(f"{field_name} contains forbidden Wolfram operators (;, =, :>, <<, >>, /., //)")

    # Normalize embedded newlines/tabs to single spaces for safe single-line string encoding.
    cleaned = re.sub(r"[\r\n\t]+", " ", cleaned).strip()

    # Permit only optional Global` context prefix; reject every other context backtick (e.g., System`).
    without_global = _GLOBAL_CTX_RE.sub("", cleaned)
    if "`" in without_global:
        raise WLValidationError(f"{field_name} contains disallowed Wolfram context prefix")

    if allow_rule:
        if not _SAFE_WL_RULE_RE.fullmatch(without_global):
            raise WLValidationError(f"{field_name} contains disallowed characters: {expr!r}")
        # '>' may only appear as part of '->'
        without_arrow = without_global.replace("->", "")
        if ">" in without_arrow:
            raise WLValidationError(f"{field_name} contains disallowed '>' outside '->': {expr!r}")
        if cleaned.count("->") != 1:
            raise WLValidationError(f"{field_name} must contain exactly one '->' rule: {expr!r}")
        lhs, rhs = (part.strip() for part in cleaned.split("->", 1))
        if not lhs or not rhs:
            raise WLValidationError(f"{field_name} rule requires non-empty LHS and RHS: {expr!r}")
    else:
        if "->" in cleaned or not _SAFE_WL_EXPR_RE.fullmatch(without_global):
            raise WLValidationError(f"{field_name} contains disallowed characters: {expr!r}")

    _check_balanced_delimiters(without_global, field_name)
    _assert_no_forbidden_heads(without_global, field_name)
    return cleaned


def _validate_rational_point(value: Any, field_name: str) -> tuple[Fraction, str]:
    if isinstance(value, bool):
        raise WLValidationError(f"{field_name} must be a rational number, not bool")
    raw = str(value).strip()
    if not raw or not re.fullmatch(r"[+-]?\d+(?:/[1-9]\d*)?", raw):
        raise WLValidationError(f"{field_name} must be an exact integer or rational 'p/q', got {value!r}")
    frac = Fraction(raw)
    wl_str = str(frac.numerator) if frac.denominator == 1 else f"{frac.numerator}/{frac.denominator}"
    return frac, wl_str


def _validate_json_key(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not _JSON_KEY_RE.fullmatch(value.strip()):
        raise WLValidationError(f"{field_name} must match {_JSON_KEY_RE.pattern}, got {value!r}")
    return value.strip()


def _sanitize_header_comment(text: str) -> str:
    cleaned = re.sub(r"[\x00-\x1f\x7f\x85\u2028\u2029]", " ", text)
    cleaned = cleaned.replace("(*", "( *").replace("*)", "* )")
    return cleaned.strip()


def _detect_feyncalc_heads(text: str) -> bool:
    return bool(_FEYNCALC_HEAD_RE.search(text))


def _resolve_ws_file(path_like: str | Path, ws_resolved: Path, *, write: bool = False) -> tuple[Path, str]:
    resolved = validate_workspace_path(path_like, ws_resolved, write=write)
    try:
        rel = normalize_posix_path(resolved.relative_to(ws_resolved))
    except ValueError as exc:
        raise WLValidationError(
            f"Path must reside strictly inside workspace {ws_resolved}: {resolved}"
        ) from exc
    return resolved, rel


def _normalize_kinematics(raw: Any, field_name: str) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        items: Sequence[Any] = [raw] if raw.strip() else []
    elif isinstance(raw, Sequence) and not isinstance(raw, (bytes, bytearray)):
        items = raw
    else:
        raise WLValidationError(f"{field_name} must be a rule string or list of rule strings")
    result = []
    for item in items:
        rule = validate_wl_expression(str(item), field_name, allow_rule=True)
        if rule.count("->") != 1 or not all(side.strip() for side in rule.split("->")):
            raise WLValidationError(f"{field_name} must contain lhs -> rhs rules")
        result.append(rule)
    return result


def _resolve_check_source(
    check_opts: Mapping[str, Any],
    top_opts: Mapping[str, Any],
    ws_resolved: Path,
    *,
    prefix: str,
    provenance_map: dict[str, Path],
    input_sha256: dict[str, str],
) -> tuple[dict[str, str], str]:
    """Resolve inline vs file source for a check and return (source_fields, sample_text_for_fc_detect)."""
    expr_wl = check_opts.get("expression_wl")
    expr_file = check_opts.get("expression_file") or check_opts.get("input_file")
    if expr_wl is not None and expr_file is not None:
        raise WLValidationError(f"{prefix}: specify either expression_wl or expression_file, not both")

    if expr_wl is None and expr_file is None:
        top_expr = top_opts.get("expression_wl")
        top_file = top_opts.get("expression_file") or top_opts.get("input_file")
        if top_expr is not None and top_file is not None:
            raise WLValidationError("Specify either top-level expression_wl or expression_file, not both")
        expr_wl = top_expr
        expr_file = top_file

    json_key = _validate_json_key(
        check_opts.get("json_key") or top_opts.get("json_key") or "assembled_amplitude_wl",
        f"{prefix}.json_key",
    )

    if expr_wl is not None:
        valid_expr = validate_wl_expression(expr_wl, f"{prefix}.expression_wl")
        return (
            {
                "source_kind": "inline",
                "expression_str_wl": encode_wl_string(valid_expr, quote=True),
                "file_path_wl": '""',
                "json_key_wl": encode_wl_string(json_key, quote=True),
            },
            valid_expr,
        )

    target_file = expr_file if expr_file is not None else (ws_resolved / "06_report" / "assembled_summary.json")
    resolved, rel_key = _resolve_ws_file(target_file, ws_resolved, write=False)
    provenance_map[rel_key] = resolved
    sample_text = ""
    if resolved.is_file():
        input_sha256[rel_key] = sha256_file(resolved)
        try:
            raw_text = resolved.read_text(encoding="utf-8", errors="replace")
            if resolved.suffix.lower() == ".json":
                parsed = json.loads(raw_text)
                if isinstance(parsed, dict) and isinstance(parsed.get(json_key), str):
                    sample_text = parsed[json_key]
            else:
                sample_text = raw_text
        except (OSError, ValueError):
            sample_text = ""

    source_kind = "json" if resolved.suffix.lower() == ".json" else "wl_file"
    return (
        {
            "source_kind": source_kind,
            "expression_str_wl": '""',
            "file_path_wl": encode_wl_path(resolved, quote=True),
            "json_key_wl": encode_wl_string(json_key, quote=True),
        },
        sample_text,
    )


def _empty_gauge_xi_ctx() -> dict[str, Any]:
    return {
        "source_kind": "none",
        "expression_str_wl": '""',
        "file_path_wl": '""',
        "json_key_wl": '"assembled_amplitude_wl"',
        "symbols_wl": [],
        "kinematics_wl": [],
        "test_points_wl": ['"1"', '"7/3"'],
    }


def _empty_ward_ctx() -> dict[str, Any]:
    return {
        "source_kind": "none",
        "expression_str_wl": '""',
        "file_path_wl": '""',
        "json_key_wl": '"assembled_amplitude_wl"',
        "momentum_wl": '""',
        "index_wl": '""',
        "momentum_replacements_wl": [],
        "kinematics_wl": [],
        "transverse_drops_wl": [],
    }


def build_invariants_context(opts: Mapping[str, Any], ws: Path) -> dict[str, Any]:
    """Validate options and build the StrictUndefined-safe Jinja2 context for ``physics_invariants.wl.j2``.

    Supports orthogonal ``gauge_xi`` (symbolic + two-point rational ``GaugeXi`` independence)
    and ``ward`` (longitudinal contraction + 4D ``DiracGamma[5]`` trace audit) checks.
    """
    if not isinstance(opts, Mapping):
        raise WLValidationError("opts must be a mapping")
    ws_resolved = Path(ws).expanduser().resolve()

    header = _sanitize_header_comment(
        str(opts.get("header_comment") or "Generated by FeynALL physics_invariants")
    )
    eps_symbol = validate_wl_symbol(str(opts.get("eps_symbol") or "eps"), "eps_symbol")
    dim_expr = validate_wl_expression(str(opts.get("dimension_wl") or "4 - 2*eps"), "dimension_wl")

    raw_max_order = opts.get("target_max_eps_order")
    if raw_max_order is None:
        target_max_eps_order: int | None = None
    elif isinstance(raw_max_order, bool) or not isinstance(raw_max_order, int):
        raise WLValidationError("target_max_eps_order must be an integer or None")
    elif raw_max_order < -10 or raw_max_order > 20:
        raise WLValidationError("target_max_eps_order out of supported range [-10, 20]")
    else:
        target_max_eps_order = raw_max_order

    out_path_raw = opts.get("output_json_path") or (ws_resolved / "06_report" / INVARIANTS_REPORT_NAME)
    out_resolved, _ = _resolve_ws_file(out_path_raw, ws_resolved, write=True)

    # Normalize gauge_xi config
    raw_gxi = opts.get("gauge_xi")
    enable_gauge_xi = False
    gxi_opts: Mapping[str, Any] = {}
    if isinstance(raw_gxi, bool):
        enable_gauge_xi = raw_gxi
    elif isinstance(raw_gxi, Mapping):
        enable_gauge_xi = bool(raw_gxi.get("enabled", True))
        gxi_opts = raw_gxi
    elif raw_gxi is not None:
        raise WLValidationError("gauge_xi option must be a bool, mapping, or None")

    # Normalize ward config
    raw_ward = opts.get("ward")
    enable_ward = False
    ward_opts: Mapping[str, Any] = {}
    if isinstance(raw_ward, bool):
        if raw_ward:
            raise WLValidationError("ward option must be a mapping providing 'momentum' and 'index'")
    elif isinstance(raw_ward, Mapping):
        enable_ward = bool(raw_ward.get("enabled", True))
        ward_opts = raw_ward
    elif raw_ward is not None:
        raise WLValidationError("ward option must be a mapping, False, or None")

    if not enable_gauge_xi and not enable_ward:
        raise WLValidationError("At least one check ('gauge_xi' or 'ward') must be enabled")

    provenance_map: dict[str, Path] = {}
    input_sha256: dict[str, str] = {}
    fc_detect_samples: list[str] = []

    gauge_xi_ctx = _empty_gauge_xi_ctx()
    if enable_gauge_xi:
        src_fields, sample = _resolve_check_source(
            gxi_opts,
            opts,
            ws_resolved,
            prefix="gauge_xi",
            provenance_map=provenance_map,
            input_sha256=input_sha256,
        )
        fc_detect_samples.append(sample)

        raw_syms = gxi_opts.get("symbols") or gxi_opts.get("xi_symbols") or ["GaugeXi"]
        if isinstance(raw_syms, str):
            raw_syms = [raw_syms]
        if not isinstance(raw_syms, Sequence) or not raw_syms:
            raise WLValidationError("gauge_xi.symbols must be a non-empty list of Wolfram symbols")
        validated_syms = [validate_wl_symbol(str(s), "gauge_xi.symbols", allow_indexed=True) for s in raw_syms]

        raw_pts = gxi_opts.get("test_points") or ["1", "7/3"]
        if not isinstance(raw_pts, Sequence) or isinstance(raw_pts, (str, bytes)) or len(raw_pts) < 2:
            raise WLValidationError("gauge_xi.test_points must contain at least 2 distinct rational numbers")
        parsed_pts = [_validate_rational_point(p, "gauge_xi.test_points") for p in raw_pts[:2]]
        if parsed_pts[0][0] == parsed_pts[1][0]:
            raise WLValidationError("gauge_xi.test_points must contain two distinct rational values")

        gxi_kin = _normalize_kinematics(gxi_opts.get("kinematics_wl"), "gauge_xi.kinematics_wl")
        for symbol in validated_syms:
            name = symbol.split("[", 1)[0]
            if any(re.search(rf"(?<![\w$]){re.escape(name)}(?![\w$])", rule) for rule in gxi_kin):
                raise WLValidationError("Gauge independence cannot be checked by fixing the gauge in kinematics")
        fc_detect_samples.extend(gxi_kin)

        gauge_xi_ctx = {
            **src_fields,
            "symbols_wl": [encode_wl_string(s, quote=True) for s in validated_syms],
            "kinematics_wl": [encode_wl_string(r, quote=True) for r in gxi_kin],
            "test_points_wl": [encode_wl_string(pt[1], quote=True) for pt in parsed_pts],
        }

    ward_ctx = _empty_ward_ctx()
    if enable_ward:
        src_fields, sample = _resolve_check_source(
            ward_opts,
            opts,
            ws_resolved,
            prefix="ward",
            provenance_map=provenance_map,
            input_sha256=input_sha256,
        )
        fc_detect_samples.append(sample)

        raw_mom = ward_opts.get("momentum")
        raw_idx = ward_opts.get("index")
        if not raw_mom or not raw_idx:
            raise WLValidationError("ward check requires both 'momentum' and 'index'")
        mom = validate_wl_symbol(str(raw_mom), "ward.momentum")
        idx = validate_wl_symbol(str(raw_idx), "ward.index")

        raw_mrep = ward_opts.get("momentum_replacements") or {}
        if not isinstance(raw_mrep, Mapping):
            raise WLValidationError("ward.momentum_replacements must be a mapping {symbol: expr}")
        mrep_wl: list[dict[str, str]] = []
        for k, v in raw_mrep.items():
            lhs = validate_wl_symbol(str(k), "ward.momentum_replacements key")
            rhs = validate_wl_expression(str(v), f"ward.momentum_replacements[{lhs}]")
            fc_detect_samples.append(rhs)
            mrep_wl.append(
                {
                    "lhs_wl": encode_wl_string(lhs, quote=True),
                    "rhs_wl": encode_wl_string(rhs, quote=True),
                }
            )

        ward_kin = _normalize_kinematics(ward_opts.get("kinematics_wl"), "ward.kinematics_wl")
        fc_detect_samples.extend(ward_kin)

        raw_drops = ward_opts.get("transverse_drops") or []
        if not isinstance(raw_drops, Sequence) or isinstance(raw_drops, (str, bytes)):
            raise WLValidationError("ward.transverse_drops must be a list of [momentum, index] pairs")
        drops_wl: list[dict[str, str]] = []
        for pair in raw_drops:
            if isinstance(pair, Mapping):
                p_mom = pair.get("momentum")
                p_idx = pair.get("index")
            elif isinstance(pair, Sequence) and not isinstance(pair, (str, bytes)) and len(pair) == 2:
                p_mom, p_idx = pair[0], pair[1]
            else:
                raise WLValidationError(f"Each transverse_drops entry must be [momentum, index], got {pair!r}")
            if not isinstance(p_mom, str) or not isinstance(p_idx, str):
                raise WLValidationError("Both momentum and index are required in transverse_drops")
            if p_idx.strip() == idx:
                raise WLValidationError("Cannot drop the longitudinal index being tested")
            drops_wl.append(
                {
                    "momentum_wl": encode_wl_string(
                        validate_wl_symbol(str(p_mom), "ward.transverse_drops momentum"), quote=True
                    ),
                    "index_wl": encode_wl_string(
                        validate_wl_symbol(str(p_idx), "ward.transverse_drops index"), quote=True
                    ),
                }
            )

        ward_ctx = {
            **src_fields,
            "momentum_wl": encode_wl_string(mom, quote=True),
            "index_wl": encode_wl_string(idx, quote=True),
            "momentum_replacements_wl": mrep_wl,
            "kinematics_wl": [encode_wl_string(r, quote=True) for r in ward_kin],
            "transverse_drops_wl": drops_wl,
        }

    # Load FeynCalc only when explicitly requested or when FeynCalc heads appear in inputs.
    explicit_fc = ward_opts.get("use_feyncalc") if enable_ward and "use_feyncalc" in ward_opts else opts.get("use_feyncalc")
    if explicit_fc is not None:
        if not isinstance(explicit_fc, bool):
            raise WLValidationError("use_feyncalc must be a boolean or None")
        use_feyncalc = explicit_fc
    else:
        use_feyncalc = any(_detect_feyncalc_heads(s) for s in fc_detect_samples if s)

    if out_resolved in provenance_map.values():
        raise WLValidationError("Invariant output must not overwrite a source expression")
    provenance_files = [
        {
            "key_wl": encode_wl_string(rel_key, quote=True),
            "path_wl": encode_wl_path(abs_path, quote=True),
        }
        for rel_key, abs_path in sorted(provenance_map.items())
    ]

    return {
        "header_comment": header,
        "output_json_wl": encode_wl_path(out_resolved, quote=True),
        "workspace_root_wl": encode_wl_path(ws_resolved, quote=True),
        "eps_symbol": eps_symbol,
        "dimension_wl": encode_wl_string(dim_expr, quote=True),
        "target_max_eps_order": target_max_eps_order,
        "use_feyncalc": use_feyncalc,
        "provenance_files": provenance_files,
        "input_sha256": input_sha256,
        "enable_gauge_xi": enable_gauge_xi,
        "gauge_xi": gauge_xi_ctx,
        "enable_ward": enable_ward,
        "ward": ward_ctx,
    }


# ---------------------------------------------------------------------------
# 3. Report Provenance & Integrity Loader (06_report/physics_invariants.json)
# ---------------------------------------------------------------------------


def load_current_invariants_report(
    ws: Path,
    expected_digests: Mapping[str, str] | None = None,
) -> tuple[dict[str, Any], str | None]:
    """Return ``(report, invalidation_reason)`` for ``06_report/physics_invariants.json``.

    - Returns ``({}, None)`` when ``physics_invariants.json`` does not exist.
    - Validates schema invariants (``stage``, ``verdict``, ``blocks_pass``,
      ``gamma5_4d_trace_count``, ``checks``, ``provenance.input_sha256``).
    - Confirms every path in ``provenance.input_sha256`` stays strictly inside ``ws``
      via ``validate_workspace_path``, exists on disk, matches its current SHA-256,
      and matches any overlapping keys in ``expected_digests``.
    - Returns ``({}, reason)`` on any missing, modified, escaped, or tampered state.
    """
    ws_resolved = Path(ws).expanduser().resolve()
    report_path = ws_resolved / "06_report" / INVARIANTS_REPORT_NAME
    if not report_path.exists() and not report_path.is_symlink():
        return {}, None
    if not report_path.is_file() or not report_path.resolve().is_relative_to(ws_resolved):
        return {}, f"{INVARIANTS_REPORT_NAME} is not a file inside the workspace"

    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {}, f"{INVARIANTS_REPORT_NAME} could not be parsed as JSON: {exc}"

    if not isinstance(report, dict):
        return {}, f"{INVARIANTS_REPORT_NAME} root must be a JSON object"
    if report.get("stage") != "physics_invariants":
        return {}, f"{INVARIANTS_REPORT_NAME} has invalid stage {report.get('stage')!r}"

    verdict = report.get("verdict")
    if not isinstance(verdict, str) or verdict not in INVARIANTS_VALID_VERDICTS:
        return {}, f"{INVARIANTS_REPORT_NAME} has invalid verdict {verdict!r}"

    blocks_pass = report.get("blocks_pass")
    if not isinstance(blocks_pass, bool) or blocks_pass != (verdict == "failed"):
        return {}, f"{INVARIANTS_REPORT_NAME} has inconsistent blocks_pass={blocks_pass!r} for verdict={verdict!r}"

    g5_count = report.get("gamma5_4d_trace_count")
    if isinstance(g5_count, bool) or not isinstance(g5_count, int) or g5_count < 0:
        return {}, f"{INVARIANTS_REPORT_NAME} has invalid gamma5_4d_trace_count={g5_count!r}"

    checks = report.get("checks")
    if not isinstance(checks, dict) or not checks:
        return {}, f"{INVARIANTS_REPORT_NAME} has missing or empty checks section"

    states = set()
    for name, check in checks.items():
        if name not in ("ward", "gauge_xi") or not isinstance(check, dict):
            return {}, f"{INVARIANTS_REPORT_NAME} contains an invalid check {name!r}"
        status = check.get("status")
        if not isinstance(status, str) or status not in INVARIANTS_VALID_VERDICTS:
            return {}, f"{INVARIANTS_REPORT_NAME} contains an invalid {name} status"
        states.add(status)
        if name == "ward" and "orders" in check:
            rows = check["orders"]
            if not isinstance(rows, list) or not rows or not all(
                isinstance(row, dict) and type(row.get("vanishes")) is bool for row in rows
            ):
                return {}, f"{INVARIANTS_REPORT_NAME} contains invalid Ward orders"
            if status == "ok" and not all(row["vanishes"] for row in rows):
                return {}, f"{INVARIANTS_REPORT_NAME} contradicts the Ward residuals"
        if name == "gauge_xi" and "symbols" in check:
            symbols = check["symbols"]
            if not isinstance(symbols, dict) or bool(symbols) != (status != "not_applicable"):
                return {}, f"{INVARIANTS_REPORT_NAME} has inconsistent gauge symbol coverage"
            for detail in symbols.values():
                if not isinstance(detail, dict) or type(detail.get("passed")) is not bool:
                    return {}, f"{INVARIANTS_REPORT_NAME} contains invalid gauge diagnostics"
                rows = detail.get("orders")
                if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
                    return {}, f"{INVARIANTS_REPORT_NAME} contains invalid gauge orders"
                passed = detail.get("full_symbolic_derivative_zero") is True and all(
                    row.get("passed") is True and row.get("symbolic_derivative_zero") is True
                    and row.get("spot_check_diff_zero") is True for row in rows
                )
                if detail["passed"] != passed or (status == "ok" and not passed):
                    return {}, f"{INVARIANTS_REPORT_NAME} contradicts the gauge residuals"
    derived = "failed" if "failed" in states else "ok" if "ok" in states else "not_applicable"
    if verdict != derived:
        return {}, f"{INVARIANTS_REPORT_NAME} verdict disagrees with individual checks"

    prov = report.get("provenance")
    if not isinstance(prov, dict):
        return {}, f"{INVARIANTS_REPORT_NAME} is missing provenance object"
    input_digests = prov.get("input_sha256")
    if not isinstance(input_digests, dict) or not input_digests:
        return {}, f"{INVARIANTS_REPORT_NAME} is missing provenance.input_sha256 mapping"

    raw_recorded: dict[str, str] = {}
    resolved_recorded: dict[Path, str] = {}

    for raw_path, recorded_sha in input_digests.items():
        if not isinstance(raw_path, str) or not raw_path.strip():
            return {}, f"{INVARIANTS_REPORT_NAME} contains an empty input_sha256 path"
        if not isinstance(recorded_sha, str) or not _SHA256_HEX_RE.fullmatch(recorded_sha.lower()):
            return {}, f"{INVARIANTS_REPORT_NAME} contains a malformed SHA-256 digest for {raw_path!r}"
        norm_sha = recorded_sha.lower()

        try:
            resolved = validate_workspace_path(raw_path, ws_resolved, write=False)
            resolved.relative_to(ws_resolved)
        except Exception:
            return {}, f"{INVARIANTS_REPORT_NAME} references an input file outside the workspace: {raw_path!r}"

        if not resolved.is_file():
            return {}, f"{INVARIANTS_REPORT_NAME} references a missing input file: {raw_path!r}"

        if resolved == report_path.resolve():
            return {}, f"{INVARIANTS_REPORT_NAME} cannot be its own input"
        try:
            actual_sha = sha256_file(resolved)
        except OSError as exc:
            return {}, f"{INVARIANTS_REPORT_NAME} cannot read {raw_path!r}: {exc}"
        if actual_sha != norm_sha:
            return {}, f"{INVARIANTS_REPORT_NAME} is stale: digest mismatch for {raw_path!r}"

        raw_recorded[raw_path] = norm_sha
        raw_recorded[normalize_posix_path(resolved.relative_to(ws_resolved))] = norm_sha
        resolved_recorded[resolved] = norm_sha

    if expected_digests:
        for exp_key, exp_sha in expected_digests.items():
            if not isinstance(exp_sha, str):
                return {}, f"{INVARIANTS_REPORT_NAME} expected digest for {exp_key!r} is invalid"
            exp_norm = exp_sha.lower()
            if exp_key in raw_recorded:
                if raw_recorded[exp_key] != exp_norm:
                    return {}, f"{INVARIANTS_REPORT_NAME} digest for {exp_key!r} does not match expected workspace digest"
                continue
            # Also match absolute or non-normalized paths pointing to the same workspace file.
            try:
                exp_resolved = validate_workspace_path(exp_key, ws_resolved, write=False)
                exp_resolved.relative_to(ws_resolved)
            except Exception:
                continue
            if exp_resolved in resolved_recorded and resolved_recorded[exp_resolved] != exp_norm:
                return {}, f"{INVARIANTS_REPORT_NAME} digest for {exp_key!r} does not match expected workspace digest"

    return report, None


__all__: Sequence[str] = (
    "INVARIANTS_REPORT_NAME",
    "INVARIANTS_REQUIRED_CONTEXT_KEYS",
    "INVARIANTS_TEMPLATE_NAME",
    "INVARIANTS_VALID_VERDICTS",
    "WLValidationError",
    "build_invariants_context",
    "load_current_invariants_report",
    "sanitize_fr_for_blind_audit",
    "validate_wl_expression",
    "validate_wl_symbol",
)
