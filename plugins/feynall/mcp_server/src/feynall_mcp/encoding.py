"""Cross-OS path encoding, Wolfram ASCII escaping, and workspace security guards."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from functools import lru_cache
import tempfile
from pathlib import Path
from typing import Iterable, Sequence

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_WIN_DRIVE_RE = re.compile(r"^([A-Za-z]):[\\/](.*)$")
_WSL_MNT_RE = re.compile(r"^/mnt/([A-Za-z])(?:/(.*))?$")


class PathSecurityError(ValueError):
    """Raised when a path escapes its permitted workspace or fails validation."""


class IdentifierValidationError(ValueError):
    """Raised when an identifier fails strict allowlist validation."""


def resolve_plugin_root() -> Path:
    """Resolve the FeynALL plugin root directory across Codex, Claude, and local dev."""
    for env_key in ("FEYNALL_PLUGIN_ROOT", "PLUGIN_ROOT", "CLAUDE_PLUGIN_ROOT"):
        val = os.environ.get(env_key, "").strip()
        if val and not val.startswith("${"):
            candidate = Path(val).expanduser()
            if candidate.exists():
                return candidate.resolve()
    # src/feynall_mcp/encoding.py -> src/feynall_mcp -> src -> mcp_server -> plugins/feynall
    return Path(__file__).resolve().parents[3]


def resolve_data_dir() -> Path:
    """Resolve persistent FeynALL user/plugin data directory (~/.feynall fallback)."""
    for env_key in ("FEYNALL_DATA_DIR", "PLUGIN_DATA", "CLAUDE_PLUGIN_DATA"):
        val = os.environ.get(env_key, "").strip()
        if val and not val.startswith("${"):
            data_dir = Path(val).expanduser()
            data_dir.mkdir(parents=True, exist_ok=True)
            return data_dir.resolve()
    default_dir = Path.home() / ".feynall"
    default_dir.mkdir(parents=True, exist_ok=True)
    return default_dir.resolve()


@lru_cache(maxsize=16)
def _search_prefixes(search_path: str) -> tuple[str, ...]:
    # Cache only string manipulation. An install, permission change or removal
    # must be visible on the next call even if the PATH did not change.
    return tuple(os.path.join(directory, "") for directory in dict.fromkeys(search_path.split(os.pathsep)))


def find_on_path(name: str, search_path: str | None = None) -> str | None:
    """Check a bare POSIX command against a shared PATH, preserving Windows PATHEXT."""
    if os.name != "posix" or "/" in name or not search_path:
        return shutil.which(name, path=search_path)
    for prefix in _search_prefixes(search_path):
        candidate = prefix + name
        if os.access(candidate, os.X_OK) and os.path.isfile(candidate):
            return candidate
    return None


def normalize_posix_path(path: str | Path) -> str:
    """Normalize Windows or POSIX paths to forward slashes for Wolfram Language."""
    raw = str(path).strip()
    if not raw:
        return ""
    is_unc = raw.startswith("\\\\") or raw.startswith("//")
    normalized = raw.replace("\\", "/")
    if is_unc:
        normalized = "//" + re.sub(r"/+", "/", normalized.lstrip("/"))
    else:
        normalized = re.sub(r"/+", "/", normalized)
    if len(normalized) > 1 and normalized.endswith("/") and not re.match(r"^[A-Za-z]:/$", normalized):
        normalized = normalized.rstrip("/")
    return normalized


def has_non_ascii(text: str) -> bool:
    """Return True if text contains any non-ASCII code point (e.g. CJK folder names)."""
    return any(ord(ch) > 0x7F for ch in text)


def encode_wl_string(text: str, *, escape_non_ascii: bool = True, quote: bool = False) -> str:
    """Encode a string for Wolfram Language, escaping non-ASCII as 7-bit \\:xxxx.

    Using Wolfram's native \\:xxxx (BMP) / \\|xxxxxx (non-BMP) escapes guarantees that
    generated .wl scripts are pure 7-bit ASCII on disk and decode identically under
    Windows Chinese CP936/GBK, macOS UTF-8, and Linux UTF-8 locales.
    """
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif escape_non_ascii and code > 0x7F:
            if code <= 0xFFFF:
                out.append(f"\\:{code:04x}")
            else:
                out.append(f"\\|{code:06x}")
        else:
            out.append(ch)
    body = "".join(out)
    return f'"{body}"' if quote else body


def encode_wl_path(path: str | Path, *, quote: bool = True) -> str:
    """Normalize a filesystem path to forward slashes and encode it for Wolfram Language."""
    posix = normalize_posix_path(path)
    return encode_wl_string(posix, escape_non_ascii=True, quote=quote)


def encode_wl_path_inner(path: str | Path) -> str:
    """Normalize and ASCII-escape a path without surrounding double quotes."""
    return encode_wl_path(path, quote=False)


def validate_identifier(value: str, field_name: str = "identifier") -> str:
    """Validate an identifier against strict shell-safe and path-safe allowlist rules."""
    if not isinstance(value, str) or not value:
        raise IdentifierValidationError(f"{field_name} must be a non-empty string")
    if "\x00" in value or ".." in value or "/" in value or "\\" in value:
        raise IdentifierValidationError(
            f"{field_name} contains forbidden path or null characters: {value!r}"
        )
    if not _SAFE_ID_RE.fullmatch(value):
        raise IdentifierValidationError(
            f"{field_name} must match {_SAFE_ID_RE.pattern}: got {value!r}"
        )
    return value


def wl_family_symbol(family_id: str) -> str:
    """Keep public IDs intact while using a single unambiguous engine symbol.

    Underscores are Wolfram patterns, punctuation is arithmetic, and capitalized
    names can resolve to built-ins. Reserve the prefix to avoid aliasing a user
    ID with an encoded one. A bounded name also fits engine cache directories.
    """
    validate_identifier(family_id, "family_id")
    prefix = "feynallFamily"
    # Local or assigned names in the templates can capture a family inside j[...] or BL[...].
    if (
        re.fullmatch(r"[a-z][A-Za-z0-9]*", family_id)
        and not family_id.startswith(prefix)
        and family_id not in {
            "d", "eps", "j", "targets", "reduced", "masters", "rules", "outDir", "outJson",
            "tStart", "tSetup", "tReduce", "tSolve", "tPost", "summaryAssoc", "nLoops",
            "targetMaxOrd", "safeEpsOrder", "precisionDigits", "sol", "applyMsbar", "resultsList",
            "bladeDir", "feynallMsgLog", "feynallCollectMessages", "feynallCleanStr",
        }
    ):
        return family_id
    return prefix + hashlib.sha256(family_id.encode("ascii")).hexdigest()[:32]


def validate_workspace_path(
    path: str | Path,
    workspace_root: str | Path,
    *,
    allow_readonly_roots: Sequence[str | Path] = (),
    write: bool = False,
) -> Path:
    """Resolve and enforce workspace confinement for file read/write operations."""
    return _validate_workspace_member(
        path, Path(workspace_root).expanduser().resolve(), allow_readonly_roots=allow_readonly_roots, write=write,
    )


def _validate_workspace_member(
    path: str | Path, ws_resolved: Path, *, allow_readonly_roots: Sequence[str | Path] = (), write: bool = False,
) -> Path:
    """Use an already resolved root for one operation. Resolve every candidate afresh."""
    raw = str(path)
    if "\x00" in raw:
        raise PathSecurityError("Path must not contain null bytes")

    candidate_raw = Path(raw).expanduser()
    if not candidate_raw.is_absolute():
        candidate = (ws_resolved / candidate_raw).resolve()
    else:
        candidate = candidate_raw.resolve()

    # Resolve symlinks first. Ordinary workspace I/O needs no plugin-data
    # directory creation, nor filesystem lookups for the optional roots.
    if candidate.is_relative_to(ws_resolved) or candidate.is_relative_to(resolve_data_dir()):
        return candidate
    if not write:
        for extra in allow_readonly_roots:
            if extra and candidate.is_relative_to(Path(extra).expanduser().resolve()):
                return candidate

    action = "write" if write else "read"
    raise PathSecurityError(
        f"Refused to {action} path outside permitted workspace boundaries: {candidate} "
        f"(workspace root: {ws_resolved})"
    )


def windows_to_wsl_path(win_path: str) -> str:
    """Convert a Windows drive path (e.g. E:/foo/bar) to its WSL2 /mnt/<drive> path."""
    raw = str(win_path).strip()
    if raw.startswith("/"):
        return normalize_posix_path(raw)
    match = _WIN_DRIVE_RE.match(raw)
    if not match:
        return normalize_posix_path(raw)
    drive = match.group(1).lower()
    rest = normalize_posix_path(match.group(2)).lstrip("/")
    return f"/mnt/{drive}/{rest}" if rest else f"/mnt/{drive}"


def wsl_to_windows_path(wsl_path: str) -> str:
    """Convert a WSL2 /mnt/<drive>/... path back to a forward-slash Windows path."""
    raw = normalize_posix_path(wsl_path)
    match = _WSL_MNT_RE.match(raw)
    if not match:
        return raw
    drive = match.group(1).upper()
    rest = (match.group(2) or "").lstrip("/")
    return f"{drive}:/{rest}" if rest else f"{drive}:/"


def is_ascii_path(path: str | Path) -> bool:
    """Return True if the resolved path string consists purely of ASCII characters."""
    return not has_non_ascii(str(path))


def get_ascii_scratch_root(custom_root: str | None = None) -> Path:
    """Return an ASCII-only scratch directory safe for Kira, FIRE, polymake, and AMFlow."""
    candidates: list[Path] = []
    if custom_root and custom_root != "auto":
        candidates.append(Path(custom_root).expanduser())

    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            candidates.append(Path(local_app) / "feynall" / "runs")
        candidates.append(Path("C:/feynall_runs"))
    else:
        candidates.append(resolve_data_dir() / "runs")
        candidates.append(Path(tempfile.gettempdir()) / "feynall_runs")

    for cand in candidates:
        if is_ascii_path(cand):
            cand.mkdir(parents=True, exist_ok=True)
            return cand.resolve()

    # Ultimate pure-ASCII fallback
    fallback = Path(tempfile.gettempdir()) / "feynall_ascii_runs"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback.resolve()


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_dir_manifest(
    root: Path,
    *,
    exclude_dirs: Iterable[str] = ("tmp", "ff_save", ".git", "__pycache__"),
    exclude_suffixes: Iterable[str] = (".db", ".db-wal", ".db-shm", ".kch"),
) -> dict[str, str]:
    """Compute relative-path -> SHA-256 manifest for a directory tree."""
    root_resolved = root.resolve()
    excl_dirs = set(exclude_dirs)
    excl_sufs = tuple(exclude_suffixes)
    manifest: dict[str, str] = {}
    if not root_resolved.exists():
        return manifest

    for dirpath, dirnames, filenames in os.walk(root_resolved):
        dirnames[:] = sorted(d for d in dirnames if d not in excl_dirs)
        for fname in sorted(filenames):
            if fname.endswith(excl_sufs):
                continue
            full = Path(dirpath) / fname
            if full.is_file():
                rel = normalize_posix_path(full.relative_to(root_resolved))
                manifest[rel] = sha256_file(full)
    return manifest
