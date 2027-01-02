"""Cross-OS Environment Doctor for FeynALL (Windows/WSL2, macOS Apple Silicon/Intel, Linux/SSH)."""

from __future__ import annotations

import json
import locale
import os
import platform
import re
import shutil
import signal
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from feynall_mcp.encoding import (
    find_on_path,
    get_ascii_scratch_root,
    has_non_ascii,
    normalize_posix_path,
    resolve_data_dir,
    resolve_plugin_root,
    validate_identifier,
)
from feynall_mcp.profiles import load_profiles, test_profile_connectivity
from feynall_mcp.shims.polymake_wsl_shim import generate_polymake_wsl_cmd

_CACHE_TTL_SEC = 86400

# Forbidden GUI-subsystem Windows kernels that hang stdio streams
WINDOWS_FORBIDDEN_STDIO_KERNELS = frozenset({"mathkernel.exe", "wolframkernel.exe"})


def augmented_search_path() -> str:
    """Compensate for minimal macOS GUI app PATH (/usr/bin:/bin) by adding Homebrew & user-local prefixes."""
    current = os.environ.get("PATH", "")
    parts = [p for p in current.split(os.pathsep) if p]
    sys_name = platform.system().lower()
    machine = platform.machine().lower()

    home = Path.home()
    user_bins = [str(home / ".feynall" / "bin"), str(home / ".local" / "bin")]
    extra: list[str] = []
    if sys_name == "darwin":
        if machine in ("arm64", "aarch64"):
            extra = user_bins + ["/opt/homebrew/bin", "/opt/homebrew/sbin", "/usr/local/bin"]
        else:
            extra = user_bins + ["/usr/local/bin", "/opt/homebrew/bin"]
    elif sys_name == "linux":
        extra = user_bins + ["/usr/local/bin"]

    merged: list[str] = []
    seen: set[str] = set()
    # Avoid constructing a Path object per entry on every fresh report.
    for p in extra + parts:
        if p and p not in seen and os.path.exists(p):
            seen.add(p)
            merged.append(p)
    return os.pathsep.join(merged)


def which_augmented(executable: str, search_path: str | None = None) -> str | None:
    """Locate an executable using the OS-augmented search PATH."""
    return find_on_path(executable, search_path if search_path is not None else augmented_search_path())


# Fixed system locations checked before PATH fallback when WOLFRAMSCRIPT_PATH/FEYNALL_WOLFRAMSCRIPT are unset.
FIXED_WOLFRAMSCRIPT_LOCATIONS: tuple[str, ...] = (
    "/usr/local/bin/wolframscript",
    "/opt/homebrew/bin/wolframscript",
    "/Applications/Wolfram.app/Contents/MacOS/wolframscript",
    "/Applications/Mathematica.app/Contents/MacOS/wolframscript",
    "/usr/bin/wolframscript",
)


def wolfram_launcher_kind(path: str | Path) -> str:
    """Use the same command-line flags for explicit environment and profile paths."""
    name = Path(normalize_posix_path(path)).name.lower()
    if name in {"math", "math.exe", "wolfram", "wolfram.exe", "wolframkernel", "mathkernel"}:
        return "kernel"
    return "wolframscript"


def discover_wolfram_candidates(sys_override: str | None = None, *, search_path: str | None = None) -> list[dict[str, str]]:
    """Return ordered list of candidate Wolfram CLI launchers, avoiding Windows GUI kernels."""
    sys_name = (sys_override or platform.system()).lower()
    if search_path is None:
        search_path = augmented_search_path()
    candidates: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(path_str: str, kind: str, source: str) -> None:
        norm = normalize_posix_path(path_str)
        if sys_name == "windows" and Path(norm).name.lower() in WINDOWS_FORBIDDEN_STDIO_KERNELS:
            return
        if norm and norm not in seen:
            seen.add(norm)
            candidates.append({"path": path_str, "kind": kind, "source": source})

    env_ws = os.environ.get("FEYNALL_WOLFRAMSCRIPT", "").strip()
    env_ws_path = os.environ.get("WOLFRAMSCRIPT_PATH", "").strip()
    if env_ws:
        _add(env_ws, wolfram_launcher_kind(env_ws), "env:FEYNALL_WOLFRAMSCRIPT")
    if env_ws_path:
        _add(env_ws_path, wolfram_launcher_kind(env_ws_path), "env:WOLFRAMSCRIPT_PATH")
    has_explicit_env = bool(env_ws or env_ws_path)

    if sys_name == "windows":
        prog_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Wolfram Research"
        for product, exe_names in (
            ("Wolfram", ("wolframscript.exe", "math.exe")),
            ("Mathematica", ("wolframscript.exe", "math.exe")),
        ):
            prod_dir = prog_files / product
            if prod_dir.exists():
                versions = sorted(prod_dir.iterdir(), key=lambda p: p.name, reverse=True)
                for ver_dir in versions:
                    for exe in exe_names:
                        cand = ver_dir / exe
                        if cand.exists():
                            _add(str(cand), exe.replace(".exe", ""), f"{product}/{ver_dir.name}")
        standalone = prog_files / "WolframScript" / "wolframscript.exe"
        if standalone.exists():
            _add(str(standalone), "wolframscript", "WolframScript")
        for name in ("wolframscript.exe", "wolframscript", "math.exe"):
            found = which_augmented(name, search_path)
            if found:
                _add(found, name.replace(".exe", ""), "PATH")
    elif sys_name == "darwin":
        if not has_explicit_env:
            for fixed in FIXED_WOLFRAMSCRIPT_LOCATIONS:
                fp = Path(fixed)
                if fp.is_file() and os.access(fp, os.X_OK):
                    _add(fixed, "wolframscript", "fixed_system")
        for app in ("/Applications/Wolfram.app", "/Applications/Mathematica.app", str(Path.home() / "Applications/Wolfram.app")):
            app_p = Path(app)
            for rel, kind in (
                ("Contents/MacOS/wolframscript", "wolframscript"),
                ("Contents/MacOS/WolframKernel", "kernel"),
                ("Contents/MacOS/MathKernel", "kernel"),
            ):
                cand = app_p / rel
                if cand.exists():
                    _add(str(cand), kind, app_p.name)
        for name in ("wolframscript", "wolfram", "math"):
            found = which_augmented(name, search_path)
            if found:
                _add(found, name, "PATH")
    else:
        if not has_explicit_env:
            for fixed in FIXED_WOLFRAMSCRIPT_LOCATIONS:
                fp = Path(fixed)
                if fp.is_file() and os.access(fp, os.X_OK):
                    _add(fixed, "wolframscript", "fixed_system")
        for base in ("/usr/local/Wolfram/Wolfram", "/usr/local/Wolfram/Mathematica", "/usr/local/Wolfram/WolframEngine"):
            bp = Path(base)
            if bp.exists():
                for ver_dir in sorted(bp.iterdir(), key=lambda p: p.name, reverse=True):
                    for exe in ("Executables/wolframscript", "Executables/math"):
                        cand = ver_dir / exe
                        if cand.exists():
                            _add(str(cand), Path(exe).name, f"{bp.name}/{ver_dir.name}")
        for name in ("wolframscript", "wolfram", "math"):
            found = which_augmented(name, search_path)
            if found:
                _add(found, name, "PATH")

    return candidates


def is_wolframscript_segfault(returncode: int | None, stdout: str = "", stderr: str = "") -> bool:
    """Return True if a wolframscript exit status/output indicates a SIGSEGV crash."""
    sigsegv = int(getattr(signal, "SIGSEGV", 11))
    if returncode in (128 + sigsegv, -sigsegv):
        return True
    if returncode is not None and returncode != 0:
        if "segmentation fault" in f"{stderr}\n{stdout}".lower():
            return True
    return False


def resolve_direct_wolfram_kernel(
    ws_bin: str | None = None,
    env: dict[str, str] | None = None,
) -> str | None:
    """Resolve a direct POSIX Wolfram kernel binary (WolframKernel/wolfram/math) for SIGSEGV fallback.

    Returns None on Windows where GUI kernels hang stdio and MathLink segfault fallback is not applicable.
    """
    if platform.system().lower() == "windows":
        return None

    search_env = env if env is not None else os.environ
    search_path = search_env.get("PATH") or augmented_search_path()

    ws_path: Path | None = None
    ws_resolved: Path | None = None
    if ws_bin:
        cand_ws = ws_bin
        if os.sep not in cand_ws and "/" not in cand_ws:
            cand_ws = shutil.which(cand_ws, path=search_path) or cand_ws
        ws_path = Path(cand_ws).expanduser()
        try:
            ws_resolved = ws_path.resolve()
        except OSError:
            ws_resolved = None

    def _usable(cand: str | Path | None) -> str | None:
        if not cand:
            return None
        p = Path(cand).expanduser()
        if not p.is_file() or not os.access(p, os.X_OK):
            return None
        if ws_resolved is not None:
            try:
                if p.resolve() == ws_resolved:
                    return None
            except OSError:
                pass
        return str(p)

    # 1. Explicit WOLFRAMSCRIPT_KERNELPATH env var
    env_kernel = search_env.get("WOLFRAMSCRIPT_KERNELPATH", "").strip()
    if env_kernel:
        hit = _usable(env_kernel)
        if hit:
            return hit

    # 2. Sibling executables next to ws_bin (both literal parent and symlink-resolved parent)
    kernel_names = ("WolframKernel", "wolfram", "math")
    if ws_path is not None:
        parent_dirs: list[Path] = []
        if ws_path.parent.is_dir():
            parent_dirs.append(ws_path.parent)
        if ws_resolved is not None and ws_resolved.parent.is_dir() and ws_resolved.parent not in parent_dirs:
            parent_dirs.append(ws_resolved.parent)
        for pdir in parent_dirs:
            for name in kernel_names:
                hit = _usable(pdir / name)
                if hit:
                    return hit

    # 3. Search PATH / augmented PATH for WolframKernel, wolfram, math
    path_candidates = [search_path]
    if env is None or "PATH" not in env:
        aug = augmented_search_path()
        if aug != search_path:
            path_candidates.append(aug)
    for path_str in path_candidates:
        for name in kernel_names:
            found = shutil.which(name, path=path_str)
            hit = _usable(found)
            if hit:
                return hit

    # 4. Non-wolframscript candidates from discover_wolfram_candidates()
    for cand in discover_wolfram_candidates():
        if cand.get("kind") != "wolframscript":
            hit = _usable(cand.get("path"))
            if hit:
                return hit

    return None


def _pgid_alive(pgid: int | None) -> bool:
    """Return True if any process in POSIX process group `pgid` is still alive."""
    if platform.system().lower() == "windows" or not pgid or pgid <= 0:
        return False
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _decode_partial_output(data: str | bytes | None) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return data


def terminate_process_group(
    proc: subprocess.Popen[Any],
    *,
    pgid: int | None = None,
    grace_sec: float = 1.0,
) -> None:
    """Terminate a Popen subprocess and its entire process group/tree (SIGTERM -> grace -> SIGKILL)."""
    pid = proc.pid
    if platform.system().lower() == "windows":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                timeout=5,
                check=False,
            )
        except Exception:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            pass
        return

    my_pgid = os.getpgrp()
    target_pgid = pgid
    if target_pgid is None:
        try:
            target_pgid = os.getpgid(pid)
        except OSError:
            target_pgid = pid
    if target_pgid == my_pgid:
        target_pgid = None

    def _signal_target(sig: int) -> None:
        if target_pgid is not None and target_pgid > 0:
            try:
                os.killpg(target_pgid, sig)
                return
            except OSError:
                pass
        try:
            proc.send_signal(sig)
        except OSError:
            pass

    _signal_target(signal.SIGTERM)
    deadline = time.monotonic() + max(0.0, grace_sec)
    while time.monotonic() < deadline:
        if proc.poll() is None:
            try:
                proc.wait(timeout=0.05)
            except subprocess.TimeoutExpired:
                pass
        else:
            if target_pgid is None or not _pgid_alive(target_pgid):
                return
            time.sleep(0.05)

    _signal_target(signal.SIGKILL)
    try:
        proc.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        pass
    if target_pgid is not None:
        end_wait = time.monotonic() + 1.0
        while time.monotonic() < end_wait and _pgid_alive(target_pgid):
            time.sleep(0.02)


def _run_isolated_subprocess(
    argv: list[str],
    *,
    timeout_sec: float,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
) -> tuple[int, str, str, bool]:
    """Run a bounded command in its own process group, killing all descendants on timeout."""
    is_windows = platform.system().lower() == "windows"
    popen_kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if cwd is not None:
        popen_kwargs["cwd"] = str(cwd)
    if env is not None:
        popen_kwargs["env"] = env
    if is_windows:
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
    else:
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen(argv, **popen_kwargs)
    pgid: int | None = None
    if not is_windows:
        try:
            pgid = os.getpgid(proc.pid)
        except OSError:
            pgid = proc.pid

    try:
        stdout, stderr = proc.communicate(timeout=timeout_sec)
        rc = proc.returncode
        # If the launcher exited abnormally (e.g. wolframscript SIGSEGV), ensure no stray child kernel lingers
        if not is_windows and rc != 0 and pgid and pgid != os.getpgrp() and _pgid_alive(pgid):
            terminate_process_group(proc, pgid=pgid, grace_sec=0.5)
        return rc, stdout or "", stderr or "", False
    except subprocess.TimeoutExpired as exc:
        terminate_process_group(proc, pgid=pgid, grace_sec=1.0)
        try:
            stdout, stderr = proc.communicate(timeout=2.0)
        except subprocess.TimeoutExpired:
            stdout = _decode_partial_output(exc.stdout)
            stderr = _decode_partial_output(exc.stderr)
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
        except Exception:
            stdout = _decode_partial_output(exc.stdout)
            stderr = _decode_partial_output(exc.stderr)
        return 124, stdout or "", stderr or "", True
    except BaseException:
        terminate_process_group(proc, pgid=pgid, grace_sec=0.5)
        raise


def probe_wolfram_candidate(candidate: dict[str, str], timeout_sec: int = 15) -> dict[str, Any]:
    """Run a fast license & version probe (`1+1`) against a Wolfram CLI candidate.

    Skips exit code 69 (unactivated Wolfram Engine license).
    """
    exe = candidate["path"]
    kind = candidate["kind"]
    code = (
        'WriteString["stdout", "FEYNALL_OK|" <> ToString[$VersionNumber] <> "|" '
        '<> $UserBaseDirectory <> "|" <> $UserBasePacletsDirectory <> "\\n"]'
    )
    if kind == "wolframscript":
        argv = [exe, "-code", code]
    else:
        argv = [exe, "-noinit", "-noprompt", "-run", f"{code}; Exit[]"]

    try:
        rc, stdout, stderr, timed_out = _run_isolated_subprocess(argv, timeout_sec=timeout_sec)
    except OSError as exc:
        return {"ok": False, "path": exe, "reason": str(exc)}

    if timed_out:
        return {"ok": False, "path": exe, "exit_code": 124, "reason": f"Timed out after {timeout_sec}s"}

    if rc == 69 or "No valid password found" in (stdout + stderr):
        return {
            "ok": False,
            "path": exe,
            "exit_code": rc,
            "reason": "Unlicensed Wolfram Engine (exit code 69); skipped automatically.",
        }

    for line in stdout.splitlines():
        clean = line.strip()
        if clean.startswith("FEYNALL_OK|"):
            parts = clean.split("|")
            return {
                "ok": True,
                "path": exe,
                "kind": kind,
                "version_number": parts[1] if len(parts) > 1 else "unknown",
                "user_base_directory": parts[2] if len(parts) > 2 else "",
                "user_base_paclets_directory": parts[3] if len(parts) > 3 else "",
            }

    return {
        "ok": False,
        "path": exe,
        "exit_code": rc,
        "reason": (stderr or stdout).strip()[:300] or f"exit {rc}",
    }


def check_user_base_dir_split(active_user_base: str | None = None) -> list[str]:
    """Detect Wolfram 14.1+ vs <=14.0 $UserBaseDirectory package/paclet split warnings."""
    warnings: list[str] = []
    sys_name = platform.system().lower()
    if sys_name == "windows":
        roaming = Path(os.environ.get("APPDATA", ""))
        wolfram_dir = roaming / "Wolfram"
        mma_dir = roaming / "Mathematica"
    elif sys_name == "darwin":
        wolfram_dir = Path.home() / "Library" / "Wolfram"
        mma_dir = Path.home() / "Library" / "Mathematica"
    else:
        wolfram_dir = Path.home() / ".Wolfram"
        mma_dir = Path.home() / ".Mathematica"

    if active_user_base and "Wolfram" in active_user_base and mma_dir.exists():
        old_apps = mma_dir / "Applications"
        new_apps = wolfram_dir / "Applications"
        hep_pkgs = ("FeynCalc", "FeynArts", "FeynRules", "FeynHelpers", "AMFlow", "LiteRed")
        stranded = [p for p in hep_pkgs if (old_apps / p).exists() and not (new_apps / p).exists()]
        if stranded:
            warnings.append(
                f"Wolfram 14.1+ $UserBaseDirectory split: packages {stranded} exist in legacy "
                f"{old_apps} but not in active {new_apps}. Copy them over so Wolfram 14.1+ sees them."
            )
    return warnings


def _has_macos_quarantine(path: Path) -> bool:
    """Report a confirmed attribute without changing Gatekeeper state."""
    try:
        proc = subprocess.run(
            ["/usr/bin/xattr", "-p", "com.apple.quarantine", str(path.absolute())],
            capture_output=True, timeout=3, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0 and bool(proc.stdout.strip())


def check_macos_hyperflint_quarantine(paclets_dir: str | None = None) -> list[str]:
    """Detect macOS Gatekeeper quarantine xattrs on HyperFLINT dylibs."""
    if platform.system().lower() != "darwin":
        return []
    home = Path.home()
    bases = [
        Path(paclets_dir) / "Repository" if paclets_dir else None,
        home / "Library/Wolfram/Paclets/Repository",
        home / "Library/Mathematica/Paclets/Repository",
    ]
    alerts: list[str] = []
    for base in dict.fromkeys(bases):
        if not base or not base.exists():
            continue
        for hf_dir in base.glob("HyperFLINT*"):
            if _has_macos_quarantine(hf_dir):
                alerts.append(
                    f"HyperFLINT paclet at {hf_dir} has the macOS quarantine attribute. "
                    "Verify its source and reinstall a trusted build."
                )
    return alerts


def _valid_kira_tadpoles(content: str) -> bool:
    # accel 初始化时也会调用 doctor 的路径发现函数，延迟加载避免循环导入。
    from feynall_mcp.accel.pak_canon import parse_scalar_expr

    # 只解析探针的两条多项式替换规则，不执行 Kira 输出的代码。
    expected = {"2": "(d-2)/2*tad1[1]", "3": "(d-2)*(d-4)/8*tad1[1]"}
    body = re.fullmatch(r"\s*\{([^{}]*)\}\s*;?\s*", content)
    if not body:
        return False
    for rule in body[1].split(","):
        match = re.fullmatch(r"\s*tad1\[([23])\]\s*->\s*(.+?)\s*", rule, re.S)
        if not match or match[1] not in expected:
            return False
        rhs = re.sub(r"(?<=[\d)d\]])\s+(?=[(dt])", "*", match[2])
        if not re.fullmatch(r"(?:tad1\[1\]|[\s\d()+*/d-]|\^\s*[12]\b)+", rhs) or rhs.count("^") > 1:
            return False
        try:
            if parse_scalar_expr(rhs) != parse_scalar_expr(expected.pop(match[1])):
                return False
        except (ValueError, ZeroDivisionError, RecursionError):
            return False
    return not expected


def run_kira_arm64_correctness_probe(kira_bin: str, fermat_bin: str | None = None) -> dict[str, Any]:
    """Run a fast 1-loop exact IBP identity probe to detect Apple Silicon Kira 3.1 mod_mul corruption.

    Unpatched Kira 3.1 assumes >= 64-bit `long double` in its floating-point `mod_mul`
    path, whereas macOS arm64 `long double` is 53-bit IEEE-754. Unpatched binaries exit
    with status 0 while returning wrong rational coefficients or false zeros (upstream MR !61).
    """
    with tempfile.TemporaryDirectory(prefix="feynall_kira_check_") as tmp:
        work = Path(tmp)
        cfg_dir = work / "config"
        cfg_dir.mkdir()

        (cfg_dir / "integralfamilies.yaml").write_text(
            "integralfamilies:\n"
            '  - name: "tad1"\n'
            "    loop_momenta: [k1]\n"
            "    top_level_sectors: [1]\n"
            "    propagators:\n"
            '      - ["k1", "m2"]\n',
            encoding="utf-8",
        )
        (cfg_dir / "kinematics.yaml").write_text(
            "kinematics:\n"
            "  incoming_momenta: []\n"
            "  outgoing_momenta: []\n"
            "  kinematic_invariants:\n"
            "    - [m2, 2]\n"
            "  scalarproduct_rules: []\n"
            "  symbol_to_replace_by_one: m2\n",
            encoding="utf-8",
        )
        (work / "targets").write_text("tad1[2]\ntad1[3]\n", encoding="utf-8")
        (work / "jobs.yaml").write_text(
            "jobs:\n"
            "  - reduce_sectors:\n"
            "      sector_selection:\n"
            "        select_recursively:\n"
            "          - [tad1, 1]\n"
            "      identities:\n"
            "        ibp:\n"
            "          - {r: [t, 3], s: [0, 0]}\n"
            "      select_integrals:\n"
            "        select_mandatory_list:\n"
            "          - [tad1, targets]\n"
            "      run_initiate: true\n"
            "      run_triangular: true\n"
            "      run_firefly: true\n"
            "  - kira2math:\n"
            "      target:\n"
            "        - [tad1, targets]\n",
            encoding="utf-8",
        )

        env = dict(os.environ)
        env["PATH"] = augmented_search_path()
        if fermat_bin:
            env["FERMATPATH"] = fermat_bin

        try:
            proc = subprocess.run(
                [kira_bin, "jobs.yaml"],
                cwd=work,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"verified": False, "status": "degraded", "detail": f"Kira probe failed to execute: {exc}"}

        if proc.returncode != 0:
            return {
                "verified": False,
                "status": "degraded",
                "detail": f"Kira probe exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()[:300]}",
            }

        res_file = work / "results" / "tad1" / "kira_targets.m"
        if not res_file.exists():
            return {"verified": False, "status": "degraded", "detail": "Kira probe produced no kira_targets.m"}

        content = res_file.read_text(encoding="utf-8")
        # Exact 1-loop massive tadpole identity (with m2=1):
        # I(2) = ((d - 2)/2) * I(1), I(3) = ((d - 2)*(d - 4)/8) * I(1)
        if not _valid_kira_tadpoles(content):
            return {
                "verified": False,
                "status": "unsafe",
                "detail": (
                    "CRITICAL: Apple Silicon Kira arithmetic check FAILED (expected tad1[2], tad1[3] "
                    "to reduce to tad1[1] with exact rational d-coefficients). Likely unpatched Kira 3.1 "
                    "long-double mod_mul bug (upstream MR !61). Do NOT trust reductions from this binary!"
                ),
            }

        return {
            "verified": True,
            "status": "ok",
            "detail": "Kira functional 1-loop identity check passed (tad1[2], tad1[3] -> tad1[1]).",
        }


def _probe_wsl2_environment() -> dict[str, Any]:
    """Detect WSL2 distributions and HEP tools inside WSL2 on Windows hosts."""
    if platform.system().lower() != "windows":
        return {"available": False, "reason": "Not a Windows host"}
    wsl = shutil.which("wsl.exe")
    if not wsl:
        return {"available": False, "reason": "wsl.exe not found on PATH"}

    proc = subprocess.run([wsl, "-l", "-q"], capture_output=True, timeout=10, check=False)
    if proc.returncode != 0:
        return {"available": False, "reason": "wsl.exe -l -q failed"}

    # wsl.exe outputs UTF-16LE on Windows
    try:
        raw_text = proc.stdout.decode("utf-16-le", errors="ignore")
    except Exception:
        raw_text = proc.stdout.decode("utf-8", errors="ignore")
    distros = [line.strip().lstrip("\ufeff") for line in raw_text.splitlines() if line.strip()]
    if not distros:
        return {"available": False, "reason": "No WSL2 distributions installed"}

    default_distro = distros[0]
    validate_identifier(default_distro, "wsl_distro")
    tool_probe = subprocess.run(
        [
            wsl,
            "-d",
            default_distro,
            "--",
            "bash",
            "-lc",
            'export PATH="$HOME/.feynall/bin:$HOME/.local/bin:$PATH"; '
            "for t in polymake kira fer64 FIRE7 wolframscript form ginsh lt LoopTools; do "
            "p=$(command -v $t 2>/dev/null || true); echo \"$t=$p\"; done",
        ],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    wsl_tools: dict[str, str] = {}
    for line in tool_probe.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            if v.strip():
                wsl_tools[k.strip()] = v.strip()

    return {
        "available": True,
        "distros": distros,
        "default_distro": default_distro,
        "tools": wsl_tools,
        "ext4_scratch_note": "Kira and FIRE7 jobs stage to WSL2 native ext4 (~/.feynall/runs), avoiding slow /mnt/* 9P DrvFS.",
    }


def _probe_hep_packages_in_wolfram(wolfram_info: dict[str, Any]) -> dict[str, Any]:
    """Query installed Mathematica HEP packages/paclets in one quick kernel invocation."""
    exe = wolfram_info["path"]
    kind = wolfram_info.get("kind", "wolframscript")
    # This expression is also inlined by the AMFlow and standalone Blade
    # templates. Evaluate it on the Wolfram host, never on the generator.
    defaults = resolve_plugin_root() / "templates" / "_blade_default.wl"
    blade_default = defaults.read_text(encoding="ascii").strip() if defaults.is_file() else '""'
    wl_code = (
        # Keep the same root order as install_wl_packages.wl, including the
        # modern/legacy user directory split. No additional kernel or tree walk.
        'appDirs = DeleteDuplicates[Join['
        'FileNameJoin[{#, "Applications"}]& /@ {$UserBaseDirectory, $BaseDirectory},'
        'FileNameJoin[{$HomeDirectory, #, "Applications"}]& /@ '
        '{"Library/Wolfram", "Library/Mathematica", ".Wolfram", ".Mathematica"},'
        'If[$OperatingSystem === "Windows", FileNameJoin[{Environment["APPDATA"], #, "Applications"}]& /@ '
        '{"Wolfram","Mathematica"}, {}]]]; '
        'fcDir = SelectFirst[appDirs, DirectoryQ[FileNameJoin[{#, "FeynCalc"}]] || '
        'FileExistsQ[FileNameJoin[{#, "FeynCalc.m"}]]&, First[appDirs]]; '
        'fhDir = FileNameJoin[{fcDir, "FeynCalc", "AddOns", "FeynHelpers"}]; '
        'fhStandalone = !FileExistsQ[FileNameJoin[{fhDir, "FeynHelpers.m"}]]; '
        'If[fhStandalone, fhDir = SelectFirst[FileNameJoin[{#, "FeynHelpers"}]& /@ appDirs, '
        'FileExistsQ[FileNameJoin[{#, "FeynHelpers.m"}]]&, None]]; '
        'fullX = AnyTrue[appDirs, DirectoryQ[FileNameJoin[{#, "X"}]] || '
        'FileExistsQ[FileNameJoin[{#, "X.m"}]]&]; '
        # One bounded traversal for legacy package layouts. Only the explicit
        # or default Blade location is eligible for the optional live probe.
        'hepFiles = Quiet[FileNames[{"AMFlow.m", "Blade.wl", "FiniteFlow.m", "LiteRed*.m"}, '
        '{$UserBaseDirectory, $BaseDirectory, $HomeDirectory}, 4]]; '
        'hepNames = FileNameTake /@ hepFiles; '
        'bladeEnv = Environment["FEYNALL_BLADE_DIR"]; '
        'bladeBuiltQ[d_] := StringQ[d] && StringTrim[d] =!= "" && '
        'AllTrue[{"Blade.wl", "install.m"}, FileType[FileNameJoin[{d, #}]] === File &]; '
        'bladeDir = Quiet[If[StringQ[bladeEnv], '
        'If[bladeBuiltQ[bladeEnv], ExpandFileName[bladeEnv], ""], '
        f'{blade_default}]]; '
        'bladeLegacy = !StringQ[bladeEnv] && bladeDir === ""; '
        'If[bladeLegacy, bladeDir = SelectFirst[FileNameDrop[#, -1]& /@ '
        'Select[hepFiles, FileNameTake[#] === "Blade.wl"&], bladeBuiltQ, ""]]; '
        # LiteRed2 also ships year-stamped entry points under Source/.
        'lrDirs = Select[Join[{Environment["FEYNALL_LITERED_DIR"]}, '
        'Flatten[Table[FileNameJoin[{app, name}], {app, appDirs}, {name, {"LiteRed", "LiteRed2"}}]]], '
        'StringQ[#] && # =!= "" && DirectoryQ[#]&]; '
        'lrFiles = Quiet[FileNames["LiteRed*.m", lrDirs, 2]]; '
        'lrFile = SelectFirst[Join[lrFiles, hepFiles], '
        'StringMatchQ[FileNameTake[#], RegularExpression["LiteRed(2|[0-9]{4})?[.]m"]] && '
        'FileType[#] === File &, ""]; '
        'pkgs = <|'
        '"FeynCalc" -> (FileExistsQ[FileNameJoin[{fcDir, "FeynCalc", "FeynCalc.m"}]] || '
        'FileExistsQ[FileNameJoin[{fcDir, "FeynCalc.m"}]]),'
        '"FeynArts" -> Quiet[Length[FileNames["FeynArts.m", {$UserBaseDirectory, $BaseDirectory}, 5]] > 0],'
        '"FeynRules" -> Quiet[Length[FileNames["FeynRules.m", {$UserBaseDirectory, $BaseDirectory}, 4]] > 0],'
        '"FeynHelpers" -> StringQ[fhDir],'
        '"FeynHelpersStandalone" -> (fhStandalone && StringQ[fhDir]),'
        '"SubTropica" -> (PacletFind["SubTropica"] =!= {}),'
        '"HyperFLINT" -> (PacletFind["HyperFLINT"] =!= {}),'
        '"AMFlow" -> MemberQ[hepNames, "AMFlow.m"],'
        '"Blade" -> (bladeDir =!= ""), "BladePath" -> bladeDir, "BladeLegacy" -> bladeLegacy,'
        '"FiniteFlow" -> (PacletFind["FiniteFlow"] =!= {} || MemberQ[hepNames, "FiniteFlow.m"]),'
        '"LiteRed" -> (lrFile =!= "" || PacletFind["LiteRed"] =!= {} || PacletFind["LiteRed2"] =!= {}),'
        '"LiteRedPath" -> lrFile,'
        # Optional extras: fixed-path checks only (O(1) stat calls, no recursive scan).
        '"PackageXFull" -> fullX,'
        '"PackageX" -> (fullX || (StringQ[fhDir] && '
        'FileExistsQ[FileNameJoin[{fhDir, "ExternalTools", "OneLoopFromPackageX", "OneLoop.m"}]])),'
        '"LoopTools_MathLink" -> (StringQ[fhDir] && '
        'FileExistsQ[FileNameJoin[{fhDir, "ExternalTools", "LoopTools", "LoopTools"}]])'
        '|>; '
        'WriteString["stdout", "FEYNALL_PKGS|" <> ExportString[pkgs, "RawJSON", "Compact" -> True] <> "\\n"]'
    )
    argv = (
        [exe, "-code", wl_code]
        if kind == "wolframscript"
        else [exe, "-noinit", "-noprompt", "-run", f"{wl_code}; Exit[]"]
    )
    try:
        rc, stdout, stderr, timed_out = _run_isolated_subprocess(argv, timeout_sec=20)
        if (
            not timed_out
            and kind == "wolframscript"
            and platform.system().lower() != "windows"
            and is_wolframscript_segfault(rc, stdout, stderr)
        ):
            kernel = resolve_direct_wolfram_kernel(exe)
            if kernel:
                rc, stdout, stderr, timed_out = _run_isolated_subprocess(
                    [kernel, "-noinit", "-noprompt", "-run", f"{wl_code}; Exit[]"],
                    timeout_sec=20,
                )
        for line in stdout.splitlines():
            clean = line.strip()
            if clean.startswith("FEYNALL_PKGS|"):
                return json.loads(clean.split("|", 1)[1])
    except Exception:
        pass
    return {}


def _run_wolfram_check(
    wolfram: dict[str, Any], filename: str, env: dict[str, str], timeout: int,
) -> tuple[int, str, str, bool]:
    """Isolate native libraries and caches from the package search and install tree."""
    exe = wolfram["path"]
    kernel = exe if wolfram.get("kind") == "kernel" else resolve_direct_wolfram_kernel(exe)
    with tempfile.TemporaryDirectory(prefix="feynall_check_") as tmp:
        script = Path(tmp) / filename
        shutil.copyfile(Path(__file__).with_name(filename), script)
        argv = ([kernel, "-noinit", "-noprompt", "-script", str(script)] if kernel
                else [exe, "-file", str(script)])
        return _run_isolated_subprocess(argv, cwd=tmp, env=env, timeout_sec=timeout)


def run_blade_correctness_probe(wolfram: dict[str, Any], blade_dir: str) -> dict[str, Any]:
    """Check two exact massless bubble identities in a disposable worker."""
    env = dict(os.environ, FEYNALL_BLADE_DIR=blade_dir, OMP_NUM_THREADS="1")
    try:
        rc, stdout, stderr, timed_out = _run_wolfram_check(wolfram, "blade_check.wl", env, 120)
    except OSError as exc:
        return {"verified": False, "status": "degraded", "detail": f"Blade probe failed to run: {exc}"}
    if not timed_out and rc == 0 and "FEYNALL_BLADE_OK" in stdout.splitlines():
        return {"verified": True, "status": "ok", "detail": "Blade passed both exact one-loop bubble identities."}
    if not timed_out and rc == 3 and "FEYNALL_BLADE_MISMATCH" in stdout.splitlines():
        return {"verified": False, "status": "unsafe", "detail": "Blade returned incorrect one-loop bubble identities."}
    reason = "timed out after 120 s" if timed_out else f"failed (exit {rc})"
    detail = (stderr.strip() or stdout.strip())[-400:]
    return {"verified": False, "status": "degraded", "detail": f"Blade probe {reason}. {detail}".strip()}


def _blade_finiteflow(blade_dir: Path) -> dict[str, str] | None:
    """Identify Blade's private dependency without qualifying a standalone IBP adapter."""
    suffix = {"Darwin": ".dylib", "Windows": ".dll"}.get(platform.system(), ".so")
    for dep in (blade_dir.parent / "dep", blade_dir / "dep"):
        package = dep / "mathlink" / "FiniteFlow.m"
        library = dep / f"fflowmlink{suffix}"
        if package.is_file() and library.is_file():
            return {"package": normalize_posix_path(package), "library": normalize_posix_path(library)}
    return None


def _hyperflint_candidates(checkout: Path) -> list[Path]:
    system = platform.system()
    name = {"Darwin": "libhyperflint_librarylink.dylib", "Windows": "hyperflint_librarylink.dll"}.get(
        system, "libhyperflint_librarylink.so"
    )
    dirs = ["build-release", "build-release/bundle", "bin", "bin/bundle", ""]
    # Mirror stHFArchDir[] without picking up a dist build for a different host.
    os_dir = {"Darwin": "macos", "Linux": "linux"}.get(system)
    arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x86_64", "amd64": "x86_64"}.get(
        platform.machine().lower()
    )
    if os_dir and arch:
        dirs.append(f"dist/{os_dir}-{arch}")
    root = checkout / "HyperFLINT"
    return [path for d in dirs if (path := root / d / name).is_file()]


def _is_lfs_pointer(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            return f.readline(64).rstrip() == b"version https://git-lfs.github.com/spec/v1"
    except OSError:
        return False


def _probe_hyperflint_library(wolfram: dict[str, Any], checkout: Path) -> dict[str, Any] | None:
    """Check the library SubTropica actually selected, including its native LR call."""
    candidates = _hyperflint_candidates(checkout)
    if not candidates:
        return None
    env = dict(os.environ, FEYNALL_CHECK_SUBTROPICA=str(checkout), OMP_NUM_THREADS="1")
    result = {"backend": "librarylink", "status": "degraded"}
    try:
        rc, stdout, stderr, timed_out = _run_wolfram_check(wolfram, "hyperflint_check.wl", env, 60)
        if "General::stnsleak" in stdout + stderr:
            result["namespace_leak"] = True
        if timed_out:
            return {**result, "note": "The HyperFLINT LibraryLink check timed out."}
        if rc == 0:
            for line in stdout.splitlines():
                if not line.startswith("FEYNALL_HF|"):
                    continue
                info = json.loads(line.split("|", 1)[1])
                required, found = info["required_version"], info["version"]
                result.update(path=normalize_posix_path(info["path"]), version=found, required_version=required)
                if info.get("namespace_leak") is True:
                    result["namespace_leak"] = True
                if isinstance(info.get("spqr"), bool):
                    result["partial_fractions"] = {
                        "backend": "SPQR" if info["spqr"] else "PolynomialQuotient",
                        "verified": info.get("spqr_verified") is True,
                    }
                if info["matched"] is True and required and found == required and result["path"]:
                    if info.get("verified") is True:
                        return {**result, "status": "ok", "verified": True}
                    return {**result, "note": "HyperFLINT loaded but its native hf_find_lr_orders check failed."}
                if found and required and found != required:
                    result["note"] = f"HyperFLINT hf_version {found} does not match SubTropica {required}."
                    return result
                break
    except (OSError, ValueError, KeyError, TypeError):
        pass
    binaries = [path for path in candidates if not _is_lfs_pointer(path)]
    if not binaries:
        result.update(path=normalize_posix_path(candidates[0]), lfs_pointer=True)
        result["note"] = f"HyperFLINT has only Git LFS pointers in this checkout. No native library at {result['path']}."
    else:
        result["note"] = "HyperFLINT LibraryLink failed to load or verify. Check the library architecture and dependencies."
        if platform.system() == "Darwin":
            flagged = [normalize_posix_path(path) for path in binaries if _has_macos_quarantine(path)]
            if flagged:
                result["quarantined_paths"] = flagged
                result["note"] = (
                    "HyperFLINT LibraryLink failed to load or verify. macOS quarantine detected on "
                    + ", ".join(flagged) + ". Verify the source and rebuild locally."
                )
    return result


def _resolve_bundled_and_configured_engines(
    workspace_dir: str | Path | None = None, *, data_dir: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Discover bundled plugin engines and configured external fork checkouts for SubTropica & AMFlow."""
    # Lazy import avoids circular import since feynall_mcp.accel imports doctor path helpers.
    from feynall_mcp.accel.upstream_forks import resolve_engine_paths

    plugin_root = resolve_plugin_root()
    bundled_st_dir = plugin_root / "engines" / "subtropica"
    bundled_st_ok = (
        (bundled_st_dir / "SubTropica.wl").is_file()
        and (bundled_st_dir / "Kernel" / "init.m").is_file()
    )
    bundled_amf_dir = plugin_root / "engines" / "amflow"
    bundled_amf_ok = (bundled_amf_dir / "AMFlow.m").is_file()

    configured: dict[str, Any] = {}
    try:
        configured = resolve_engine_paths(workspace_dir, data_dir=data_dir)
    except Exception:
        configured = {}

    result: dict[str, dict[str, Any]] = {}
    for eng, bundled_dir, bundled_ok, marker in (
        ("subtropica", bundled_st_dir, bundled_st_ok, "SubTropica.wl"),
        ("amflow", bundled_amf_dir, bundled_amf_ok, "AMFlow.m"),
    ):
        cfg_rec = configured.get(eng) or {}
        cfg_path_raw = cfg_rec.get("path") if cfg_rec.get("installed") else None
        cfg_path_ok = bool(cfg_path_raw and (Path(cfg_path_raw) / marker).is_file())
        entry: dict[str, Any] = {
            "bundled_available": bundled_ok,
            "bundled_path": normalize_posix_path(bundled_dir) if bundled_ok else None,
            "configured_available": cfg_path_ok,
            "configured_path": normalize_posix_path(cfg_path_raw) if cfg_path_ok else None,
            "configured_channel": cfg_rec.get("channel") if cfg_path_ok else None,
        }
        if eng == "amflow" and cfg_path_ok and cfg_rec.get("desolver_bin"):
            entry["desolver_bin"] = cfg_rec.get("desolver_bin")
        result[eng] = entry
    return result


def run_polymake_geometry_probe(polymake_bin: str) -> dict[str, Any]:
    """Run SubTropica's real polytope+fan probe and validate its four output payloads."""
    from feynall_mcp.accel.polymake_daemon import validate_polymake_geometry_output

    with tempfile.TemporaryDirectory(prefix="feynall_polymake_check_") as tmp:
        work = Path(tmp)
        output = work / "output.pl"
        script = work / "probe.pl"
        script.write_text(
            'use application "polytope";\n'
            'use application "fan";\n'
            'local_var_names<Polynomial>(qw(x_0 x_1));\n'
            "declare $p = newton(new Polynomial('1+x_0+x_1+x_0*x_1'));\n"
            "declare $fn = normal_fan($p);\n"
            "declare $fs = $p-> FACETS;\n"
            f"open(FH, '>', \"{output}\");\n"
            "print FH '{';\n"
            "print FH '\"';\n"
            "print FH $fs;\n"
            "print FH '\",';\n"
            "print FH '\"';\n"
            "print FH $p->VERTICES;\n"
            "print FH '\",\"';\n"
            "print FH $fn -> MAXIMAL_CONES;\n"
            "print FH '\",\"';\n"
            "print FH $p->AFFINE_HULL;\n"
            "print FH '\"';\n"
            "print FH '}';\n"
            "close(FH);\n",
            encoding="ascii",
        )
        env = dict(os.environ)
        env["PATH"] = augmented_search_path()
        try:
            proc = subprocess.run(
                [polymake_bin, "--script", str(script)],
                cwd=work,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"verified": False, "status": "degraded", "exit_code": None, "detail": f"polymake probe failed to execute: {exc}"}
        payload = output.read_text(encoding="utf-8", errors="replace") if output.is_file() else ""
        ok = proc.returncode == 0 and validate_polymake_geometry_output(payload)
        return {
            "verified": ok,
            "status": "ok" if ok else "unsafe",
            "exit_code": proc.returncode,
            "output_bytes": len(payload.encode("utf-8")),
            "detail": "SubTropica polytope+fan four-payload probe passed."
            if ok
            else f"SubTropica polytope+fan probe failed validation or exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()[:300]}",
        }


def _probe_pysecdec(mode: str) -> dict[str, Any]:
    """Optional pySecDec interpreter used only for the AMFlow-only auxiliary cross-check."""
    from feynall_mcp.pysecdec_aux import find_gnu_make, resolve_pysecdec_python

    hint = "Optional: bash scripts/setup_deps.sh --with-pysecdec (Linux/macOS/WSL2), or set FEYNALL_PYSECDEC_PYTHON."
    py = resolve_pysecdec_python()
    entry: dict[str, Any] = {
        "status": "missing",
        "path": py,
        "backend": "none",
        "optional": True,
        "role": "auxiliary cross-check of AMFlow-only masters (disabled otherwise)",
        "install_hint": hint,
    }
    if not py or not Path(py).is_file():
        entry["path"] = None
        return entry
    entry.update({"status": "ok", "backend": "native"})
    if mode != "verify":
        entry["functional_probe"] = {"verified": False, "status": "not_run"}
        return entry
    try:
        proc = subprocess.run(
            [py, "-c", "import pySecDec, pySecDecContrib, sympy; print(pySecDec.__version__)"],
            capture_output=True, text=True, timeout=60, check=False,
        )
        ok = proc.returncode == 0
        entry["version"] = proc.stdout.strip() if ok else None
        detail = "" if ok else (proc.stderr or proc.stdout).strip()[-300:]
    except (OSError, subprocess.TimeoutExpired) as exc:
        ok, detail = False, f"pySecDec import probe failed: {exc}"
    make_bin, make_ver = find_gnu_make(augmented_search_path())
    cxx = which_augmented("c++") or which_augmented("g++") or which_augmented("clang++")
    entry["gnu_make"] = {"path": make_bin, "version": make_ver}
    if ok and not make_bin:
        ver_note = f" (found GNU Make {make_ver})" if make_ver else ""
        ok, detail = False, f"pySecDec needs GNU Make >= 4{ver_note} to build integration libraries (macOS: brew install make)"
    elif ok and not cxx:
        ok, detail = False, "pySecDec needs a C++ compiler (g++ or clang++) to build integration libraries"
    entry["functional_probe"] = {"verified": ok, "status": "ok" if ok else "degraded", "detail": detail or "imports OK"}
    if not ok:
        entry["status"] = "degraded"
    return entry


_EXTRAS_HINT = "Optional: bash scripts/setup_deps.sh --with-extras (Linux/macOS/WSL2); add --with-wl for Package-X/LoopTools MathLink."
_OPTIONAL_WL_EXTRAS: dict[str, str] = {
    "PackageX": "analytic one-loop integrals (FeynHelpers PaXEvaluate; OneLoop.m ships with FeynHelpers)",
    "LoopTools_MathLink": "numerical one-loop integrals inside Mathematica (FeynHelpers LToolsEvaluate)",
}
_CLI_EXTRAS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("form", ("form", "tform"), "FORM >= 5 symbolic engine (SubTropica Integrator->\"HyperFORM\")"),
    ("ginsh", ("ginsh",), "GiNaC interactive shell (SubTropica STVerify high-precision checks)"),
    ("looptools", ("lt",), "LoopTools one-loop numerics (lt CLI; MathLink exe for FeynHelpers)"),
)


def _probe_cli_version(argv: list[str], stdin: str = "", timeout: float = 5.0) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            argv, input=stdin, capture_output=True, text=True, timeout=timeout, check=False,
        )
    except (OSError, subprocess.TimeoutExpired, UnicodeError) as exc:
        return False, str(exc)
    return proc.returncode == 0, (proc.stdout or proc.stderr).strip()


def _verify_extra(key: str, entry: dict[str, Any], argv: list[str]) -> None:
    if key == "form":
        ok, output = _probe_cli_version([*argv, "-v"])
        first = output.splitlines()[0] if output else ""
        match = re.search(r"\bFORM\s+([0-9]{1,3})\.([0-9]+)(?:\.([0-9]+))?", first)
        entry["version"] = ".".join(g for g in match.groups() if g) if match else None
        passed = ok and match is not None and int(match.group(1)) >= 5
        if match and int(match.group(1)) < 5:
            entry["note"] = "FORM < 5: SubTropica HyperFORM needs FORM 5.x (setup_deps.sh --with-extras installs 5.0.2)."
        detail = first[:200]
    elif key == "ginsh":
        ok, output = _probe_cli_version(argv, stdin="1+1;\nquit;\n")
        passed = ok and any(line.strip() == "2" for line in output.splitlines())
        detail = output[-200:]
    else:
        # At unit masses and momentum the finite part is 2 - pi/sqrt(3).
        ok, output = _probe_cli_version([*argv, "1", "1", "1"])
        match = re.search(r"^\s*bb0\s*=\s*\(?\s*([+-]?\d*\.?\d+(?:[eE][+-]?\d+)?).*$", output, re.I | re.M)
        passed = ok and match is not None and abs(float(match[1]) - 0.1862006358) < 1e-5
        detail = match.group().strip()[:200] if match else output[-200:]
    entry["status"] = "ok" if passed else "degraded"
    entry["functional_probe"] = {"verified": passed, "status": entry["status"], "detail": detail}


def _probe_extras(mode: str, search_path: str | None = None) -> dict[str, dict[str, Any]]:
    """Optional FORM / ginsh / LoopTools entries.

    Quick mode only performs ``which``-style lookups (no subprocesses), so the
    default doctor cost is unchanged; verify mode adds short, bounded version probes.
    """
    out: dict[str, dict[str, Any]] = {}
    search = search_path if search_path is not None else augmented_search_path()
    for key, names, role in _CLI_EXTRAS:
        found = None
        for name in names:
            found = find_on_path(name, search)
            if found:
                break
        entry: dict[str, Any] = {
            "status": "ok" if found else "missing",
            "path": found,
            "backend": "native" if found else "none",
            "optional": True,
            "role": role,
            "install_hint": _EXTRAS_HINT,
        }
        if key == "looptools":
            mlink = find_on_path("LoopTools", search)
            if mlink:
                entry["mathlink_exe"] = mlink
        if found and mode == "verify":
            _verify_extra(key, entry, [found])
        elif found:
            entry["functional_probe"] = {"verified": False, "status": "not_run"}
        out[key] = entry
    return out


_NOWOLFRAM_HINT = (
    "Optional Wolfram-free backend: bash scripts/setup_deps.sh --with-nowolfram (Linux/macOS/WSL2), "
    "or set FEYNALL_AMFLOW_CLI / FEYNALL_BLADE_CLI."
)


def _probe_amflow_cli(executable: str) -> tuple[bool, str]:
    """Solve y'=0, y(0)=42 in the native solver. Does not require Kira."""
    from decimal import Decimal, InvalidOperation

    probe = {
        "mode": "amflow",
        "options": {"x_order": 20, "extra_x_order": 5, "silent_mode": True},
        "matrix": [[{"coeffs": ["0"]}]],
        "boundaries": [[{"mu": {"re": "0", "im": "0"}, "value": {"re": "42", "im": "0"}}]],
    }
    try:
        with tempfile.TemporaryDirectory(prefix="feynall-cli-check-") as tmp:
            path = Path(tmp) / "probe.json"
            path.write_text(json.dumps(probe), encoding="utf-8")
            ok, output = _probe_cli_version([executable, str(path)])
        if not ok:
            return False, output
        doc = json.loads(output)
        y, = doc["result"]
        if doc["mode"] == "amflow" and Decimal(str(y["re"])) == 42 and Decimal(str(y["im"])) == 0:
            return True, "Constant ODE returned 42 (solver only, no IBP reduction)"
    except (OSError, ValueError, InvalidOperation, TypeError, KeyError) as exc:
        return False, str(exc)
    return False, "Unexpected constant ODE result"


def _probe_nowolfram_tools(
    mode: str, search_path: str | None = None, *, profile_tools: dict[str, Any] | None = None,
    workspace_dir: str | Path | None = None, data_dir: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Optional Wolfram-free C++ tools (amflow_cli, blade_cli / fflowcli).

    Quick mode performs path/which lookups only (zero subprocesses, zero extra
    augmented_search_path calls). Verification uses bounded functional probes.
    """
    from feynall_mcp.nowolfram import resolve_amflow_cpp_cli, resolve_blade_cli

    search = search_path if search_path is not None else os.environ.get("PATH", "")
    data_dir = data_dir or resolve_data_dir()
    specs = (
        (
            "amflow_cli",
            resolve_amflow_cpp_cli(profile_tools, search_path=search, data_dir=data_dir),
            "Wolfram-free AMFlow C++ numerical backend (chang18/amflow-cpp, MIT)",
        ),
        (
            "blade_cli",
            resolve_blade_cli(profile_tools, search_path=search, data_dir=data_dir),
            "Optional Blade FiniteFlow CLI (fflowcli, separate from Wolfram Blade and Kira)",
        ),
    )
    out: dict[str, dict[str, Any]] = {}
    for key, found, role in specs:
        if found and os.path.basename(found) == found:
            found = shutil.which(found, path=search)
        usable = bool(found and Path(found).is_file() and os.access(found, os.X_OK))
        entry: dict[str, Any] = {
            "status": "ok" if usable else "missing",
            "path": found if usable else None,
            "backend": "native" if usable else "none",
            "optional": True,
            "role": role,
            "install_hint": _NOWOLFRAM_HINT,
        }
        if usable and mode == "verify":
            try:
                if os.environ.get("FEYNALL_STRICT_TRUSTED_PATHS", "").strip() == "1":
                    from feynall_mcp.wl_guard import validate_trusted_executable_path

                    validate_trusted_executable_path(str(found), workspace_dir=workspace_dir)
                if key == "amflow_cli":
                    ok, output = _probe_amflow_cli(str(found))
                else:
                    ok, output = _probe_cli_version([str(found), "primes", "0"])
                    ok = ok and bool(re.search(r"(?m)^prime 0 [1-9][0-9]*\s*$", output))
            except ValueError as exc:
                ok, output = False, str(exc)
            first = output.splitlines()[0][:200] if output else ""
            entry["status"] = "ok" if ok else "degraded"
            entry["functional_probe"] = {
                "verified": ok,
                "status": entry["status"],
                "detail": first or ("probe OK" if ok else "probe failed"),
            }
        elif usable:
            entry["functional_probe"] = {"verified": False, "status": "not_run"}
        out[key] = entry
    return out



def run_doctor(
    *,
    mode: Literal["quick", "verify"] = "quick",
    profile: str | None = None,
    install_wsl_shims: bool = False,
    workspace_dir: str | Path | None = None,
    verify_blade: bool = False,
) -> dict[str, Any]:
    """Run Cross-OS FeynALL Environment Doctor and persist report to doctor_cache.json."""
    if verify_blade and mode != "verify":
        raise ValueError("verify_blade=True requires mode='verify'")
    sys_name = platform.system()
    sys_lower = sys_name.lower()
    arch = platform.machine().lower()
    pref_enc = locale.getpreferredencoding(False)

    ws_str = str(workspace_dir) if workspace_dir else ""
    non_ascii_ws = bool(ws_str and has_non_ascii(ws_str))

    tools: dict[str, dict[str, Any]] = {}
    unsafe_alerts: list[str] = []
    warnings: list[str] = []
    fix_commands: list[str] = []

    if non_ascii_ws:
        warnings.append(
            f"Workspace path {ws_str!r} contains non-ASCII characters: FeynALL will automatically "
            "encode Wolfram paths with \\:xxxx ASCII escapes and stage C++/Perl tools in ASCII scratch."
        )

    # 1. Wolfram discovery
    # Snapshot the search path once per report. A later call sees newly installed tools.
    search_path = augmented_search_path()
    wl_candidates = discover_wolfram_candidates(search_path=search_path)
    active_wl: dict[str, Any] | None = None
    skipped_wl: list[dict[str, Any]] = []
    if mode == "verify" and wl_candidates:
        for cand in wl_candidates:
            probe = probe_wolfram_candidate(cand)
            if probe.get("ok"):
                active_wl = probe
                break
            skipped_wl.append(probe)
    elif wl_candidates:
        active_wl = {"ok": True, "path": wl_candidates[0]["path"], "kind": wl_candidates[0]["kind"], "unverified": True}

    if active_wl:
        tools["wolfram"] = {
            "status": "ok",
            "path": active_wl["path"],
            "version": active_wl.get("version_number", "detected"),
            "backend": "native",
            "warnings": [],
            "skipped_candidates": skipped_wl,
        }
        # Quick discovery has no kernel-provided base directories and must not
        # launch an xattr process for every installed HyperFLINT paclet.
        if mode == "verify":
            warnings.extend(check_user_base_dir_split(active_wl.get("user_base_directory")))
            warnings.extend(check_macos_hyperflint_quarantine(active_wl.get("user_base_paclets_directory")))
    else:
        tools["wolfram"] = {
            "status": "missing",
            "path": None,
            "backend": "none",
            "warnings": ["No working Mathematica / Wolfram Engine CLI found."],
            "skipped_candidates": skipped_wl,
        }
        fix_commands.append("Install Wolfram Mathematica (12.1–15+) or free Wolfram Engine, or set FEYNALL_WOLFRAMSCRIPT.")

    # 2. HEP Mathematica packages (in verify mode when Wolfram is working)
    hep_pkgs: dict[str, Any] = {}
    if active_wl and mode == "verify":
        hep_pkgs = _probe_hep_packages_in_wolfram(active_wl).copy()
        standalone = hep_pkgs.pop("FeynHelpersStandalone", False)
        full_x = hep_pkgs.pop("PackageXFull", False)
        blade_path = hep_pkgs.pop("BladePath", "")
        blade_legacy = hep_pkgs.pop("BladeLegacy", False)
        litered_path = hep_pkgs.pop("LiteRedPath", "")
        for pkg_name, present in hep_pkgs.items():
            tools[pkg_name.lower()] = {
                "status": "ok" if present else "missing",
                "backend": "wolfram_native",
            }
            if pkg_name == "Blade" and present and blade_path:
                tools["blade"].update(
                    path=normalize_posix_path(blade_path),
                    functional_probe={"verified": False, "status": "not_run"},
                )
                finiteflow = _blade_finiteflow(Path(blade_path))
                if finiteflow:
                    tools["blade"]["finiteflow"] = finiteflow
                if blade_legacy:
                    tools["blade"]["note"] = "Set FEYNALL_BLADE_DIR to this directory to use it with AMFlow."
                    if verify_blade:
                        warnings.append("Blade probe skipped for a legacy search result. Set FEYNALL_BLADE_DIR to a trusted build.")
                elif verify_blade:
                    probe = run_blade_correctness_probe(active_wl, blade_path)
                    tools["blade"].update(status=probe["status"], functional_probe=probe)
                    if probe["status"] != "ok":
                        (unsafe_alerts if probe["status"] == "unsafe" else warnings).append(probe["detail"])
            if pkg_name == "LiteRed" and litered_path:
                tools["litered"]["path"] = normalize_posix_path(litered_path)
            if pkg_name in _OPTIONAL_WL_EXTRAS:
                tools[pkg_name.lower()].update(
                    {"optional": True, "role": _OPTIONAL_WL_EXTRAS[pkg_name], "install_hint": _EXTRAS_HINT}
                )
        if standalone:
            note = "Standalone FeynHelpers found. Re-run setup with --with-wl to copy it into FeynCalc/AddOns."
            warnings.append(note)
            for key in ("feynhelpers", "packagex", "looptools_mathlink"):
                if tools.get(key, {}).get("status") == "ok" and not (key == "packagex" and full_x):
                    tools[key].update(status="degraded", note=note)

    # 2b. Bundled plugin engines & configured fork checkouts (SubTropica & AMFlow)
    data_dir = resolve_data_dir()
    engine_info = _resolve_bundled_and_configured_engines(workspace_dir, data_dir=data_dir)
    for eng in ("subtropica", "amflow"):
        einfo = engine_info[eng]
        existing = tools.get(eng)
        if existing and existing.get("status") == "ok":
            existing["bundled_available"] = einfo["bundled_available"]
            if einfo["bundled_path"]:
                existing["bundled_path"] = einfo["bundled_path"]
            if einfo["configured_available"]:
                existing["configured_path"] = einfo["configured_path"]
                existing["configured_channel"] = einfo["configured_channel"]
        elif einfo["configured_available"]:
            entry_dict: dict[str, Any] = {
                "status": "ok",
                "backend": "configured_fork",
                "channel": einfo["configured_channel"],
                "path": einfo["configured_path"],
                "bundled_available": einfo["bundled_available"],
            }
            if einfo["bundled_path"]:
                entry_dict["bundled_path"] = einfo["bundled_path"]
            if einfo.get("desolver_bin"):
                entry_dict["desolver_bin"] = einfo["desolver_bin"]
            tools[eng] = entry_dict
        elif einfo["bundled_available"]:
            tools[eng] = {
                "status": "ok",
                "backend": "bundled",
                "path": einfo["bundled_path"],
                "bundled_available": True,
            }
        elif existing is not None:
            existing["bundled_available"] = False
        else:
            tools[eng] = {
                "status": "missing",
                "path": None,
                "backend": "none",
                "bundled_available": False,
            }

    if mode == "verify" and engine_info["amflow"]["configured_available"]:
        # A separate checkout takes precedence over the patched bundled runtime.
        # Recognize older workers without loading or changing the user's engine.
        amflow_file = Path(engine_info["amflow"]["configured_path"]) / "AMFlow.m"
        try:
            with amflow_file.open("rb") as source:
                old_workers = any(re.search(rb'\$WolframPath,\s*"-noprompt",\s*"-script"', line) for line in source)
        except OSError:
            old_workers = False
        if old_workers:
            note = "External AMFlow workers may run Kernel/init.m because their launch commands omit -noinit."
            tools["amflow"]["note"] = note
            warnings.append(note)
            fix_commands.append(
                "Use the bundled AMFlow directory via options.amflow_dir or update the "
                "feynall-fast checkout to feynall-v2.0-r3 or later."
            )

    if mode == "verify" and engine_info["subtropica"].get("configured_channel") == "feynall-fast":
        from feynall_mcp.hyperflint_auto import read_state

        state = read_state(Path(engine_info["subtropica"]["configured_path"]))
        if state:
            tools["subtropica"]["hyperflint_maintenance"] = state

    if mode == "verify" and active_wl and engine_info["subtropica"]["configured_available"]:
        checkout = Path(engine_info["subtropica"]["configured_path"])
        hf = _probe_hyperflint_library(active_wl, checkout)
        if hf:
            partial = hf.pop("partial_fractions", {})
            if partial:
                tools["subtropica"]["partial_fractions"] = partial
                if partial["backend"] == "SPQR" and not partial["verified"]:
                    warnings.append("SubTropica enabled SPQR but its exact polynomial division check failed.")
            tools["hyperflint"] = hf
            if hf.get("namespace_leak"):
                warnings.append("SubTropica emitted General::stnsleak. Update the external SubTropica sources.")
            if hf["status"] != "ok":
                warnings.append(hf["note"])
            stale = hf.get("namespace_leak") or hf.get("lfs_pointer") or (
                hf["status"] != "ok" and hf.get("required_version") == "1.2.16"
            )
            maintenance = tools["subtropica"].get("hyperflint_maintenance", {})
            if maintenance.get("status") in ("checking", "repairing"):
                hf["maintenance_in_progress"] = True
            elif stale and checkout.parts[-2:] == ("subtropica", "feynall-fast"):
                fix_commands.append(
                    "To replace an outdated feynall-fast installation, run 'python3 scripts/repair_hyperflint.py "
                    "--dry-run'. Check the target directory, then rerun without --dry-run to back up and repair it. "
                    "Add --with-spqr to enable partial fractions with Blade's paired FiniteFlow."
                )
            elif hf["status"] != "ok":
                fix_commands.append(
                    "Rebuild the selected SubTropica checkout with the Wolfram SDK using "
                    "'bash scripts/setup_deps.sh --profile analytic --rebuild-hyperflint', then run STVersionInfo[]."
                )

    # 3. Native CLI tools (polymake, mpsolve, kira, fer64, FIRE7, docker, ssh, rsync, uv)
    for key, bin_names in (
        ("polymake", ("polymake",)),
        ("mpsolve", ("mpsolve",)),
        ("kira", ("kira",)),
        ("fermat", ("fer64",)),
        ("fire7", ("FIRE7", "FIRE6")),
        ("docker", ("docker",)),
        ("ssh", ("ssh", "ssh.exe")),
        ("rsync", ("rsync",)),
        ("uv", ("uv",)),
    ):
        found = None
        if key == "fermat":
            env_fer = os.environ.get("FERMATPATH", "").strip()
            if env_fer and Path(env_fer).is_file() and os.access(env_fer, os.X_OK):
                found = env_fer
        for b in bin_names:
            if found:
                break
            found = which_augmented(b, search_path)
            if found:
                break
        tools[key] = {
            "status": "ok" if found else "missing",
            "path": found,
            "backend": "native" if found else "none",
        }
        if key == "polymake":
            if mode == "verify" and found:
                probe = run_polymake_geometry_probe(found)
                tools[key]["functional_probe"] = probe
                if probe["status"] != "ok":
                    tools[key]["status"] = probe["status"]
                    unsafe_alerts.append(probe["detail"])
            else:
                tools[key]["functional_probe"] = {
                    "verified": False,
                    "status": "not_run",
                    "detail": "Quick mode only discovered the executable; no geometry verification was run.",
                }

    # 4. macOS specific checks (Apple Silicon Kira 3.1 long-double bug, Fermat arch, polymake on macOS 26+/27)
    if sys_lower == "darwin":
        if tools["polymake"]["status"] == "missing":
            warnings.append(
                "polymake not found on macOS: polymake is unavailable in Homebrew core and polymake 4.15 "
                "does not compile with Apple Clang 21 / libc++ 21 (macOS 26+/27)."
            )
            fix_commands.append(
                "Run './scripts/build_polymake_macos.sh --yes' (builds patched polymake 4.15 via Homebrew GCC or llvm@19 "
                "into ~/.local/bin/polymake), or route SubTropica to a Linux SSH/Slurm profile."
            )
    if sys_lower == "darwin" and arch in ("arm64", "aarch64"):
        if tools["kira"]["status"] == "ok" and mode == "verify":
            kira_check = run_kira_arm64_correctness_probe(
                tools["kira"]["path"],
                tools["fermat"].get("path"),
            )
            tools["kira"]["arm64_arithmetic_check"] = kira_check
            tools["kira"]["status"] = kira_check["status"]
            if kira_check["status"] == "unsafe":
                unsafe_alerts.append(kira_check["detail"])
                fix_commands.append(
                    "Rebuild Kira 3.1 with upstream MR !61 long-double precision fix or route IBP to a Linux SSH/Slurm profile."
                )
        if tools["fermat"]["status"] == "ok":
            fproc = subprocess.run(["file", tools["fermat"]["path"]], capture_output=True, text=True, check=False)
            tools["fermat"]["arch_info"] = fproc.stdout.strip()
            if "x86_64" in fproc.stdout and "arm64" not in fproc.stdout:
                warnings.append(
                    "Fermat binary is x86_64 (runs via Rosetta 2). Consider upgrading to native Apple Silicon Ferm7a (v7.9b+)."
                )
        if tools["fire7"]["status"] == "missing" and tools["docker"]["status"] == "ok":
            tools["fire7"]["status"] = "degraded"
            tools["fire7"]["backend"] = "docker"
            tools["fire7"]["note"] = "Native FIRE7 not found; Docker available (docker pull asmirnov80/fire:7.2.0)."

    # 4b. Optional extras (FORM / GiNaC ginsh / LoopTools); PATH lookups only in quick mode
    tools.update(_probe_extras(mode, search_path))

    # 5. Windows WSL2 bridge & polymake shim
    wsl_info = _probe_wsl2_environment()
    if sys_lower == "windows":
        if wsl_info.get("available"):
            wsl_tools = wsl_info.get("tools", {})
            for t in ("polymake", "kira", "fer64", "FIRE7"):
                key = "fermat" if t == "fer64" else ("fire7" if t == "FIRE7" else t)
                if t in wsl_tools and tools[key]["status"] == "missing":
                    tools[key] = {"status": "ok", "path": wsl_tools[t], "backend": "wsl2"}
            for t, key in (("form", "form"), ("ginsh", "ginsh"), ("lt", "looptools")):
                if t in wsl_tools and tools.get(key, {}).get("status") == "missing":
                    tools[key].update({"status": "ok", "path": wsl_tools[t], "backend": "wsl2"})
                    if key == "looptools" and "LoopTools" in wsl_tools:
                        tools[key]["mathlink_exe"] = wsl_tools["LoopTools"]
                    if mode == "verify":
                        _verify_extra(key, tools[key], ["wsl.exe", "-d", wsl_info["default_distro"], "--", wsl_tools[t]])
                    else:
                        tools[key]["functional_probe"] = {"verified": False, "status": "not_run"}
            if install_wsl_shims and "polymake" in wsl_tools:
                shim_dir = get_ascii_scratch_root().parent / "shims"
                cmd_path, wl_snippet = generate_polymake_wsl_cmd(
                    wsl_info["default_distro"],
                    shim_dir,
                    polymake_bin=wsl_tools["polymake"],
                )
                wsl_info["polymake_shim"] = {"cmd_path": str(cmd_path), "configure_wl": wl_snippet}
            elif "polymake" in wsl_tools:
                fix_commands.append(
                    "Run env_doctor(install_wsl_shims=True) to generate polymake-wsl.cmd for SubTropica on Windows."
                )
        else:
            warnings.append(
                "WSL2 not detected on Windows: polymake (SubTropica), Kira, FIRE7, Blade, and AMFlow 2.0 C++ solver "
                "require WSL2 Ubuntu or a remote Linux SSH/Slurm profile."
            )
            fix_commands.append("Install WSL2 Ubuntu (`wsl --install -d Ubuntu`) or configure an SSH/Slurm profile.")

    if (mode == "verify" and tools["kira"]["status"] in {"ok", "degraded"}
            and tools["fermat"]["status"] == "missing"):
        alternative = " Alternatively select Blade as the IBP reducer." if tools.get("blade", {}).get("status") == "ok" else ""
        fix_commands.append("Install Fermat (fer64) or set FERMATPATH to its executable for Kira." + alternative)

    # 5b. AMFlow IBP reducer readiness check
    if tools.get("amflow", {}).get("status") == "ok":
        has_kira_fermat = (
            tools.get("kira", {}).get("status") == "ok"
            and tools.get("fermat", {}).get("status") == "ok"
        )
        has_fire = tools.get("fire7", {}).get("status") == "ok"
        has_blade = tools.get("blade", {}).get("status") == "ok"
        has_ff_litered = (
            tools.get("finiteflow", {}).get("status") == "ok"
            and tools.get("litered", {}).get("status") == "ok"
        )
        if not (has_kira_fermat or has_fire or has_blade or has_ff_litered):
            if mode == "verify" or not active_wl:
                warnings.append(
                    "AMFlow is available, but no IBP reducer (FiniteFlow+LiteRed, Kira+Fermat, FIRE, or Blade) "
                    "was detected. AMFlow requires an IBP reducer for SolveIntegrals."
                )
            else:
                warnings.append(
                    "AMFlow is available, but no CLI IBP reducer (Kira+Fermat or FIRE) was detected "
                    "(Wolfram packages FiniteFlow+LiteRed and Blade are checked in mode='verify'). "
                    "AMFlow requires an IBP reducer (FiniteFlow+LiteRed, Kira+Fermat, FIRE, or Blade) for SolveIntegrals."
                )

    # 5c. Optional pySecDec (auxiliary cross-check of AMFlow-only masters; never required)
    tools["pysecdec"] = _probe_pysecdec(mode)

    # 5d. Optional Wolfram-free C++ tools (amflow_cli / blade_cli); zero subprocesses in quick mode
    cfg = load_profiles(workspace_dir, data_dir=data_dir)
    local = cfg["profiles"].get(profile or cfg.get("default_profile", "local"), {})
    tools.update(_probe_nowolfram_tools(
        mode, search_path, workspace_dir=workspace_dir, data_dir=data_dir,
        profile_tools=local.get("tools") if local.get("type", "local") == "local" else None,
    ))

    # 6. Configured remote SSH / Slurm profiles
    profile_checks: dict[str, Any] = {}
    target_profiles = [profile] if profile else list(cfg["profiles"].keys())
    for pname in target_profiles:
        if pname not in cfg["profiles"]:
            continue
        pdata = cfg["profiles"][pname]
        if mode == "verify" or pdata.get("type") == "local":
            profile_checks[pname] = test_profile_connectivity(pname, pdata)
        else:
            profile_checks[pname] = {"profile": pname, "type": pdata.get("type", "local"), "ok": None, "detail": "Not probed in quick mode"}

    # 7. Compute recommended routing
    recommended = dict(cfg["stage_routing"])
    remote_ok = [p for p, r in profile_checks.items() if r.get("ok") and cfg["profiles"][p].get("type") in ("slurm", "ssh")]
    if tools["kira"]["status"] == "unsafe" and remote_ok:
        recommended["ibp"] = remote_ok[0]
    elif sys_lower == "windows":
        if remote_ok:
            recommended["ibp"] = remote_ok[0]
            recommended["amflow"] = remote_ok[0]
        elif wsl_info.get("available"):
            recommended["ibp"] = "wsl2-ubuntu"

    report: dict[str, Any] = {
        "schema_version": "1.0",
        "mode": mode,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "host": {
            "os": sys_lower,
            "os_display": sys_name,
            "arch": arch,
            "locale_encoding": pref_enc,
            "ascii_scratch_root": normalize_posix_path(get_ascii_scratch_root()),
            "non_ascii_workspace_warning": non_ascii_ws,
        },
        "tools": tools,
        "wsl2": wsl_info,
        "profiles": profile_checks,
        "unsafe_alerts": unsafe_alerts,
        "warnings": warnings,
        "recommended_routing": recommended,
        "fix_commands": fix_commands,
    }

    cache_path = data_dir / "doctor_cache.json"
    # Keep the machine-readable cache compact on the quick discovery path.
    cache_path.write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return report


def load_cached_doctor() -> dict[str, Any]:
    """Read cached doctor report if fresh, else run quick doctor."""
    cache_path = resolve_data_dir() / "doctor_cache.json"
    if cache_path.exists():
        age = time.time() - cache_path.stat().st_mtime
        if age < _CACHE_TTL_SEC:
            try:
                report = json.loads(cache_path.read_text(encoding="utf-8"))
                st = report.get("tools", {}).get("subtropica", {})
                if (st.get("configured_channel") or st.get("channel")) == "feynall-fast":
                    from feynall_mcp.hyperflint_auto import read_state

                    state = read_state(Path(st.get("configured_path") or st["path"]))
                    # Never advertise a stale verification after a background swap.
                    if report.get("mode") == "verify" and st.get("hyperflint_maintenance", {}) != state:
                        report = run_doctor(mode="quick")
                        st = report["tools"]["subtropica"]
                    if state:
                        st["hyperflint_maintenance"] = state
                return report
            except (json.JSONDecodeError, KeyError, AttributeError, TypeError):
                pass
    return run_doctor(mode="quick")
