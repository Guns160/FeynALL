"""Transparent Windows -> WSL2 polymake bridge for SubTropica.

SubTropica requires `polymake` for Newton polytope decomposition, which has no native
Windows build. This shim allows native Windows Mathematica / wolframscript to call
`polymake` inside WSL2 Ubuntu transparently, including staging temporary files whose
Windows paths contain non-ASCII (e.g. CJK) characters into pure-ASCII WSL `/tmp`.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from feynall_mcp.encoding import (
    has_non_ascii,
    normalize_posix_path,
    validate_identifier,
    windows_to_wsl_path,
)

_WIN_PATH_ARG_RE = re.compile(r"^[A-Za-z]:[\\/].*")


def translate_polymake_args(
    args: list[str],
    *,
    stage_non_ascii: bool = True,
) -> tuple[list[str], list[tuple[Path, str]]]:
    """Translate Windows file paths in polymake CLI arguments to WSL2 POSIX paths.

    Returns (translated_args, staged_pairs) where staged_pairs lists
    (local_win_path, wsl_tmp_path) for any non-ASCII file paths that should be copied
    into WSL2 `/tmp` before execution.
    """
    translated: list[str] = []
    staged: list[tuple[Path, str]] = []

    for arg in args:
        if _WIN_PATH_ARG_RE.match(arg):
            if stage_non_ascii and has_non_ascii(arg):
                suffix = Path(arg).suffix or ".tmp"
                wsl_tmp = f"/tmp/fl_pm_{uuid.uuid4().hex[:12]}{suffix}"
                staged.append((Path(arg), wsl_tmp))
                translated.append(wsl_tmp)
            else:
                translated.append(windows_to_wsl_path(arg))
        else:
            translated.append(arg)
    return translated, staged


def build_wsl_polymake_argv(
    distro: str,
    polymake_bin: str,
    translated_args: list[str],
) -> list[str]:
    """Construct shell-free argv list invoking polymake inside WSL2."""
    validate_identifier(distro, "wsl_distro")
    return [
        "wsl.exe",
        "-d",
        distro,
        "--",
        "env",
        "LC_ALL=C.UTF-8",
        "LANG=C.UTF-8",
        polymake_bin,
        *translated_args,
    ]


def generate_polymake_wsl_cmd(
    distro: str,
    shim_dir: Path,
    *,
    polymake_bin: str = "/usr/bin/polymake",
    python_exe: str | None = None,
) -> tuple[Path, str]:
    """Write a pure-ASCII Windows `.cmd` shim and return (cmd_path, ConfigureSubTropica snippet)."""
    validate_identifier(distro, "wsl_distro")
    shim_dir.mkdir(parents=True, exist_ok=True)
    cmd_path = shim_dir / "polymake-wsl.cmd"
    py = python_exe or sys.executable
    # The interpreter belongs to the installed package. Import with -I so neither
    # the caller's working directory nor a non-ASCII checkout enters the .cmd.
    if any(c in str(value) for c in '\r\n"' for value in (py, polymake_bin)):
        raise ValueError("Invalid executable path")
    py = str(py).replace("%", "%%")
    polymake_bin = polymake_bin.replace("%", "%%")

    cmd_body = (
        "@echo off\r\n"
        "setlocal DisableDelayedExpansion\r\n"
        "set PYTHONUTF8=1\r\n"
        f'"{py}" -I -m feynall_mcp.shims.polymake_wsl_shim --distro {distro} --polymake-bin "{polymake_bin}" -- %*\r\n'
        "exit /b %ERRORLEVEL%\r\n"
    )
    # For a non-ASCII interpreter path, let cmd read the UTF-8 path as data
    # instead of embedding it in the ASCII command itself.
    if not cmd_body.isascii():
        paths = shim_dir / "polymake-paths.txt"
        paths.write_text(f"{python_exe or sys.executable}\n{polymake_bin.replace('%%','%')}\n", encoding="utf-8")
        cmd_body = (
            "@echo off\r\nsetlocal DisableDelayedExpansion\r\n"
            "for /f \"tokens=2 delims=:\" %%P in ('chcp') do set oldcp=%%P\r\n"
            'chcp 65001 >nul\r\n<"%~dp0polymake-paths.txt" (set /p "py=" & set /p "pm=")\r\n'
            'chcp %oldcp% >nul\r\nif not defined py exit /b 1\r\nif not defined pm exit /b 1\r\n'
            '"%py%" -I -m feynall_mcp.shims.polymake_wsl_shim --distro '
            f'{distro} --polymake-bin "%pm%" -- %*\r\nexit /b %ERRORLEVEL%\r\n'
        )
    cmd_path.write_bytes(cmd_body.encode("ascii"))
    posix_cmd = normalize_posix_path(cmd_path)
    wl_snippet = f'ConfigureSubTropica[PolymakePath -> "{posix_cmd}"];'
    return cmd_path, wl_snippet


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint executed by `polymake-wsl.cmd`."""
    parser = argparse.ArgumentParser(description="FeynALL Windows -> WSL2 polymake bridge")
    parser.add_argument("--distro", default="Ubuntu", help="WSL2 distribution name")
    parser.add_argument("--polymake-bin", default="/usr/bin/polymake", help="Path to polymake in WSL2")
    parser.add_argument("polymake_args", nargs=argparse.REMAINDER)
    ns = parser.parse_args(argv)

    raw_args = list(ns.polymake_args)
    if raw_args and raw_args[0] == "--":
        raw_args = raw_args[1:]

    translated, staged = translate_polymake_args(raw_args)

    # Stage any non-ASCII Windows files into WSL2 /tmp via stdin pipe (zero shell interpolation)
    for win_file, wsl_tmp in staged:
        if win_file.exists():
            data = win_file.read_bytes()
            subprocess.run(
                ["wsl.exe", "-d", ns.distro, "--", "tee", wsl_tmp],
                input=data,
                stdout=subprocess.DEVNULL,
                check=True,
            )

    cmd = build_wsl_polymake_argv(ns.distro, ns.polymake_bin, translated)
    try:
        proc = subprocess.run(cmd, check=False)
        return proc.returncode
    finally:
        if staged:
            subprocess.run(
                ["wsl.exe", "-d", ns.distro, "--", "rm", "-f", *[p for _, p in staged]],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )


if __name__ == "__main__":
    raise SystemExit(main())
