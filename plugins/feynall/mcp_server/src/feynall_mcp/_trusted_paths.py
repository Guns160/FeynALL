"""Local executable path policy, also used by standalone runners."""

import os
import platform
import re
import tempfile
from pathlib import Path

_CONTROL_OR_BREAK_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")


class WLSecurityError(ValueError):
    """Raised when untrusted input contains disallowed Wolfram code-execution constructs or untrusted paths."""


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
