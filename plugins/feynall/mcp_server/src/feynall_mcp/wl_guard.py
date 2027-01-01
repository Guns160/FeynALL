"""Wolfram Language input security guard and trusted executable path validation.

Pure-Python, MIT clean-room guards preventing code injection when untrusted
physics specs (propagators, kinematics, projectors, header comments) are
rendered into generated ``.wl`` scripts, and preventing execution of binaries
planted inside temp or workspace directories.
"""

from __future__ import annotations

import re
from functools import lru_cache

from feynall_mcp._trusted_paths import (
    WLSecurityError as WLSecurityError,
    _CONTROL_OR_BREAK_RE,
    validate_trusted_executable_path as validate_trusted_executable_path,
)

_CONTROL_OR_BREAK_RUN_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+")

# Wolfram Language dangerous execution, process, filesystem, network, dynamic-eval, and kernel-control heads.
DANGEROUS_WL_HEADS: frozenset[str] = frozenset(
    {
        # Required core blocklist (process / IO / network / dynamic evaluation / kernel control)
        "Run",
        "RunProcess",
        "StartProcess",
        "Import",
        "Export",
        "Get",
        "Put",
        "PutAppend",
        "OpenRead",
        "OpenWrite",
        "OpenAppend",
        "BinaryRead",
        "BinaryWrite",
        "DeleteFile",
        "DeleteDirectory",
        "CopyFile",
        "RenameFile",
        "CreateFile",
        "CreateDirectory",
        "SetDirectory",
        "URLFetch",
        "URLRead",
        "URLDownload",
        "ExternalEvaluate",
        "StartExternalSession",
        "ToExpression",
        "ReadString",
        "WriteString",
        "FilePrint",
        "LibraryFunctionLoad",
        "Install",
        "Uninstall",
        "Quit",
        "Exit",
        "Abort",
        "LinkLaunch",
        "SystemOpen",
        "Environment",
        "SetEnvironment",
        "NotebookEvaluate",
        "EvaluatePacket",
        # Defense-in-depth dynamic symbol / IO / remote / link / library heads
        "Symbol",
        "Needs",
        "DumpSave",
        "Save",
        "Read",
        "ReadList",
        "ReadLine",
        "Write",
        "WriteLine",
        "FindFile",
        "FindList",
        "FileNames",
        "URLExecute",
        "URLSubmit",
        "HTTPRequest",
        "ExternalFunction",
        "ExternalObject",
        "RemoteRun",
        "RemoteRunProcess",
        "RemoteEvaluate",
        "CloudEvaluate",
        "CloudGet",
        "CloudPut",
        "CloudImport",
        "CloudExport",
        "LibraryLoad",
        "LibraryUnload",
        "LoadDynamicLibrary",
        "LinkOpen",
        "LinkConnect",
        "LinkCreate",
        "LinkRead",
        "LinkWrite",
        "SocketConnect",
        "SocketOpen",
        "SocketListen",
        "FrontEndExecute",
        "FrontEndTokenExecute",
        "NotebookOpen",
        "NotebookImport",
        "NotebookSave",
        "KillProcess",
        "ProcessDirectory",
        "RunThrough",
        "SetSystemOptions",
        "Unprotect",
    }
)

# Case-sensitive WL symbol boundary match (WL identifiers use [A-Za-z0-9$]; ` is context separator).
_DANGEROUS_HEAD_RE = re.compile(
    r"(?<![A-Za-z0-9$])("
    + "|".join(sorted(DANGEROUS_WL_HEADS, key=len, reverse=True))
    + r")(?![A-Za-z0-9$])"
)

# Pure algebraic / formatting heads permitted after postfix `//`.
_ALLOWED_POSTFIX_HEADS: frozenset[str] = frozenset(
    {
        "Simplify",
        "FullSimplify",
        "Expand",
        "ExpandAll",
        "Factor",
        "Together",
        "Cancel",
        "Apart",
        "Collect",
        "Normal",
        "ComplexExpand",
        "PowerExpand",
        "TrigExpand",
        "TrigReduce",
        "FunctionExpand",
        "Rationalize",
        "N",
        "Re",
        "Im",
        "Conjugate",
        "Abs",
        "Chop",
        "InputForm",
        "StandardForm",
        "TraditionalForm",
        "TeXForm",
    }
)

# Additional FeynCalc pure algebraic heads permitted after postfix `//` when allow_feyncalc=True.
_ALLOWED_FEYNCALC_POSTFIX_HEADS: frozenset[str] = frozenset(
    {
        "FCI",
        "FCE",
        "FC",
        "Contract",
        "DiracSimplify",
        "DiracTrace",
        "DiracOrder",
        "DiracTrick",
        "SUNSimplify",
        "SUNTrace",
        "Calc",
        "TID",
        "Collect2",
        "FeynAmpDenominatorExplicit",
        "FeynAmpDenominatorCombine",
        "FeynAmpDenominatorSimplify",
        "ScalarProductExpand",
        "MomentumExpand",
        "MomentumCombine",
        "EpsEvaluate",
        "TrickMandelstam",
        "ChangeDimension",
        "FCTraceFactor",
        "FCTraceExpand",
        "FCLoopIsolate",
        "FCApart",
    }
)

# Matches postfix `//` while excluding `//.` (ReplaceRepeated), `://` (URIs), and `///`.
_POSTFIX_OP_RE = re.compile(r"(?<![/:])//(?![./])")
_POSTFIX_HEAD_RE = re.compile(r"\s*([A-Za-z][A-Za-z0-9]*)(?![A-Za-z0-9$`])")

# Lexer-escape obfuscation (`\:xxxx`, `\|xxxxxx`, `\.xx`, `\[Raw...]`) that could hide dangerous heads/operators.
_WL_OBFUSCATION_ESCAPE_RE = re.compile(r"\\(?::|\||\.|\[Raw)")

# Disallowed assignment operators (always rejected).
_ALWAYS_FORBIDDEN_ASSIGN_RE = re.compile(r":=|\^=|/:")
# FeynCalc kinematic definitions can assign scalar products, e.g. SP[p, p] = mb^2.
_FC_PRODUCT_LHS_RE = re.compile(
    r"(?:FeynCalc`)?(?:ScalarProduct|CartesianScalarProduct|C?SP[DE]?)\s*\[(.+)\]"
)
_BARE_SET_RE = re.compile(r"(?<![=!<>:^])=(?!=)")
# Rule / replacement operators — controlled by allow_rules.
_RULE_OP_RE = re.compile(r"->|:>|(?<!/)/\.|//\.|\\\[Rule(?:Delayed)?\]")

_OPEN_TO_CLOSE = {"(": ")", "[": "]", "{": "}"}
_CLOSE_CHARS = frozenset(_OPEN_TO_CLOSE.values())


def sanitize_header_comment(text: str) -> str:
    """Strip all line-breaking/control characters and reject unbalanced Wolfram ``(*`` / ``*)`` delimiters.

    Guarantees that interpolated header comments can never break out of ``(* ... *)``
    Wolfram comments (or ``# ...`` Python comments) into executable code.
    """
    if not isinstance(text, str):
        raise WLSecurityError(f"Header comment must be a string, got {type(text).__name__}")

    cleaned = _CONTROL_OR_BREAK_RUN_RE.sub(" ", text).strip()

    depth = 0
    i = 0
    n = len(cleaned)
    while i < n:
        if cleaned.startswith("(*", i):
            depth += 1
            i += 2
        elif cleaned.startswith("*)", i):
            depth -= 1
            if depth < 0:
                raise WLSecurityError("Unbalanced Wolfram comment delimiter '*)' in header comment")
            i += 2
        else:
            i += 1
    if depth != 0:
        raise WLSecurityError("Unbalanced Wolfram comment delimiter '(*' in header comment")

    return cleaned


def _check_balanced_delimiters(expr: str, field_name: str) -> None:
    """Verify balanced ``()``, ``[]``, ``{}`` and properly terminated double-quoted strings."""
    stack: list[str] = []
    in_string = False
    i = 0
    n = len(expr)
    while i < n:
        ch = expr[i]
        if in_string:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
        elif ch in _OPEN_TO_CLOSE:
            stack.append(_OPEN_TO_CLOSE[ch])
        elif ch in _CLOSE_CHARS:
            if not stack or stack[-1] != ch:
                raise WLSecurityError(f"{field_name} has unbalanced delimiter {ch!r}")
            stack.pop()
        i += 1

    if in_string:
        raise WLSecurityError(f"{field_name} has an unterminated string literal")
    if stack:
        raise WLSecurityError(f"{field_name} has unclosed delimiter(s): expected {''.join(reversed(stack))!r}")


def validate_wl_math_expr(
    expr: str,
    *,
    field_name: str = "expression",
    allow_feyncalc: bool = False,
    allow_rules: bool = True,
) -> str:
    """Validate a Wolfram Language mathematical/physics expression against code-injection constructs.

    Preserves legitimate physics syntax (propagators, kinematics, ``CenterDot``, ``SFAD``,
    ``FVD``, ``GSD``, ``DiracTrace``, ``SUNDelta``, ``PolyLog``, ``Hlog``, ``Zeta``, ``Gamma``,
    ``EulerGamma``, ``GaugeXi``, ``Pi``, ``I``, ``d``, ``eps``, etc.) while rejecting statement
    separators, comment breakout, stream/file operators, disallowed postfix calls, and any
    dangerous Wolfram execution/IO/system heads.
    """
    if not isinstance(expr, str):
        raise WLSecurityError(f"{field_name} must be a string, got {type(expr).__name__}")
    # Only cache small immutable strings, never failed validations or user reports.
    check = _checked_math if len(expr) <= 512 else _checked_math.__wrapped__
    return check(expr, field_name, allow_feyncalc, allow_rules)


@lru_cache(maxsize=2048)
def _checked_math(expr: str, field_name: str, allow_feyncalc: bool, allow_rules: bool) -> str:
    if _CONTROL_OR_BREAK_RE.search(expr):
        raise WLSecurityError(f"{field_name} contains disallowed control or line-breaking characters")

    stripped = expr.strip()
    if not stripped:
        raise WLSecurityError(f"{field_name} must be a non-empty Wolfram expression")

    if "(*" in stripped or "*)" in stripped:
        raise WLSecurityError(f"{field_name} contains disallowed Wolfram comment delimiter ('(*' or '*)')")

    if ";" in stripped:
        raise WLSecurityError(f"{field_name} contains disallowed statement separator ';'")

    if "<<" in stripped:
        raise WLSecurityError(f"{field_name} contains disallowed Get operator '<<'")

    if ">>" in stripped:
        raise WLSecurityError(f"{field_name} contains disallowed Put/PutAppend operator '>>'")

    if "!!" in stripped:
        raise WLSecurityError(f"{field_name} contains disallowed FilePrint operator '!!'")

    if _WL_OBFUSCATION_ESCAPE_RE.search(stripped):
        raise WLSecurityError(f"{field_name} contains disallowed Wolfram character-escape sequence")

    if _ALWAYS_FORBIDDEN_ASSIGN_RE.search(stripped):
        raise WLSecurityError(f"{field_name} contains disallowed assignment operator")

    if assignment := _BARE_SET_RE.search(stripped):
        lhs = stripped[:assignment.start()].strip()
        rhs = stripped[assignment.end():].strip()
        product = _FC_PRODUCT_LHS_RE.fullmatch(lhs) if allow_feyncalc else None
        if not product or not rhs or rhs == "." or _BARE_SET_RE.search(rhs):
            raise WLSecurityError(f"{field_name} contains disallowed Set operator '='")
        # A match must span a single product, without a trailing expression.
        _check_balanced_delimiters(product[1], field_name)
        _check_balanced_delimiters(rhs, field_name)

    if not allow_rules and _RULE_OP_RE.search(stripped):
        raise WLSecurityError(f"{field_name} contains disallowed rule/replacement operator")

    dangerous = _DANGEROUS_HEAD_RE.search(stripped)
    if dangerous is not None:
        raise WLSecurityError(
            f"{field_name} contains disallowed Wolfram symbol/head {dangerous.group(1)!r}"
        )

    allowed_postfix = (
        _ALLOWED_POSTFIX_HEADS | _ALLOWED_FEYNCALC_POSTFIX_HEADS
        if allow_feyncalc
        else _ALLOWED_POSTFIX_HEADS
    )
    for match in _POSTFIX_OP_RE.finditer(stripped):
        head_match = _POSTFIX_HEAD_RE.match(stripped, match.end())
        if head_match is None or head_match.group(1) not in allowed_postfix:
            target = head_match.group(1) if head_match is not None else stripped[match.end() :].strip()[:24]
            raise WLSecurityError(
                f"{field_name} contains disallowed postfix '//' target {target!r}"
            )

    _check_balanced_delimiters(stripped, field_name)
    return stripped
