"""Wolfram Language input security guard and trusted executable path validation.

Pure-Python, MIT clean-room guards preventing code injection when untrusted
physics specs (propagators, kinematics, projectors, header comments) are
rendered into generated ``.wl`` scripts, and preventing execution of binaries
planted inside temp or workspace directories.
"""

from __future__ import annotations

import os
import platform
import re
import tempfile
from pathlib import Path

# All ASCII C0 controls, DEL, C1 controls (incl. U+0085 NEL), and Unicode line/paragraph separators.
_CONTROL_OR_BREAK_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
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
# Single `=` (Set) — allowed only when allow_feyncalc=True (e.g. ScalarProduct[p, p] = mb^2).
_BARE_SET_RE = re.compile(r"(?<![=!<>:^])=(?!=)")
# Rule / replacement operators — controlled by allow_rules.
_RULE_OP_RE = re.compile(r"->|:>|(?<!/)/\.|//\.|\\\[Rule(?:Delayed)?\]")

_OPEN_TO_CLOSE = {"(": ")", "[": "]", "{": "}"}
_CLOSE_CHARS = frozenset(_OPEN_TO_CLOSE.values())


class WLSecurityError(ValueError):
    """Raised when untrusted input contains disallowed Wolfram code-execution constructs or untrusted paths."""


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

    if not allow_feyncalc and _BARE_SET_RE.search(stripped):
        raise WLSecurityError(f"{field_name} contains disallowed Set operator '=' (pass allow_feyncalc=True if intended)")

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


def _path_variants(raw_path: str | Path) -> list[Path]:
    """Return absolute and symlink-resolved Path variants for safe containment checks."""
    out: list[Path] = []
    text = str(raw_path).strip()
    if not text:
        return out
    try:
        expanded = Path(text).expanduser()
    except RuntimeError:
        return out
    abs_p = Path(os.path.abspath(str(expanded)))
    out.append(abs_p)
    try:
        res_p = abs_p.resolve()
        if res_p not in out:
            out.append(res_p)
    except OSError:
        pass
    return out


def _is_under_any(variants: list[Path], blocked_roots: list[Path]) -> Path | None:
    for cand in variants:
        for root in blocked_roots:
            try:
                cand.relative_to(root)
                return root
            except ValueError:
                continue
    return None


def validate_trusted_executable_path(
    exe_path: str | Path,
    *,
    workspace_dir: str | Path | None = None,
    allow_unsafe: bool = False,
) -> Path:
    """Validate that an executable path is not located in a temp or workspace directory.

    Rejects paths inside ``tempfile.gettempdir()`` (``/tmp``, ``/var/tmp``, ``TMPDIR``, etc.)
    or inside ``workspace_dir`` (following symlinks) unless ``allow_unsafe=True`` or
    ``FEYNALL_ALLOW_UNSAFE_LOCATIONS=1``.
    """
    raw = str(exe_path).strip()
    if not raw or "\x00" in raw or _CONTROL_OR_BREAK_RE.search(raw):
        raise WLSecurityError(f"Invalid executable path: {exe_path!r}")

    expanded = Path(raw).expanduser()
    variants = _path_variants(expanded)
    if not variants:
        raise WLSecurityError(f"Cannot resolve executable path: {exe_path!r}")
    resolved = variants[-1]

    if allow_unsafe or os.environ.get("FEYNALL_ALLOW_UNSAFE_LOCATIONS", "").strip() == "1":
        return resolved

    if not expanded.is_absolute():
        raise WLSecurityError(
            f"Refusing relative executable path {exe_path!r} "
            "(set allow_unsafe=True or FEYNALL_ALLOW_UNSAFE_LOCATIONS=1 to override)"
        )

    if workspace_dir is not None and str(workspace_dir).strip():
        ws_roots = _path_variants(workspace_dir)
        matched_ws = _is_under_any(variants, ws_roots)
        if matched_ws is not None:
            raise WLSecurityError(
                f"Refusing untrusted executable inside workspace directory ({matched_ws}): {resolved} "
                "(set FEYNALL_ALLOW_UNSAFE_LOCATIONS=1 to override)"
            )

    temp_strs: list[str] = [tempfile.gettempdir()]
    for env_key in ("TMPDIR", "TEMP", "TMP"):
        val = os.environ.get(env_key, "").strip()
        if val and val not in temp_strs:
            temp_strs.append(val)
    if platform.system().lower() != "windows":
        for sys_tmp in ("/tmp", "/var/tmp", "/private/tmp", "/private/var/tmp"):
            if sys_tmp not in temp_strs:
                temp_strs.append(sys_tmp)

    temp_roots: list[Path] = []
    for t in temp_strs:
        for v in _path_variants(t):
            if v not in temp_roots:
                temp_roots.append(v)

    matched_tmp = _is_under_any(variants, temp_roots)
    if matched_tmp is not None:
        raise WLSecurityError(
            f"Refusing untrusted executable inside temporary directory ({matched_tmp}): {resolved} "
            "(set FEYNALL_ALLOW_UNSAFE_LOCATIONS=1 to override)"
        )

    return resolved
