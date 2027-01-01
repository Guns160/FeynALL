#!/usr/bin/env python3
"""Replace just the managed feynall-fast checkout after testing it in a fresh kernel."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
PLUGIN = SCRIPTS.parent / "plugins/feynall"
if not PLUGIN.is_dir():  # Standalone plugin export
    PLUGIN = SCRIPTS.parent
PROBE = PLUGIN / "mcp_server/src/feynall_mcp/hyperflint_check.wl"
MANIFEST = PLUGIN / "engines/subtropica/PATCH_VERSION.json"


def find_kernel(explicit: str | None) -> Path:
    if explicit:
        kernel = Path(explicit).expanduser().absolute()
        if os.access(kernel, os.X_OK) and kernel.is_file():
            return kernel
        raise RuntimeError(f"Cannot run kernel {kernel}")
    for exe in ("WolframKernel", "MathKernel", "math"):
        if found := shutil.which(exe):
            return Path(found).absolute()
    for root in (Path("/Applications"), Path.home() / "Applications"):
        for app in ("Wolfram", "Mathematica", "Wolfram Engine"):
            for exe in ("WolframKernel", "MathKernel"):
                kernel = root / f"{app}.app/Contents/MacOS" / exe
                if kernel.is_file() and os.access(kernel, os.X_OK):
                    return kernel
    raise RuntimeError("Specify the WolframKernel executable with --kernel.")


def fetch_pinned(checkout: Path, pin: dict, source: Path | None) -> None:
    # Never execute build scripts from a moving branch. LFS binaries are
    # deliberately omitted because both native targets are built locally.
    env = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1")
    repo = str(source.resolve(strict=True)) if source else pin["fork_repo"]
    ref = f"refs/tags/{pin['fork_tag']}"
    subprocess.run(["git", "init", "--quiet", str(checkout)], check=True, env=env)
    git = ["git", "-C", str(checkout)]
    subprocess.run([*git, "fetch", "--quiet", "--depth=1", "--no-tags", repo, f"{ref}:{ref}"], check=True, env=env)
    head = subprocess.check_output([*git, "rev-parse", ref + "^{commit}"], text=True, env=env).strip()
    if head != pin["fork_commit"]:
        raise RuntimeError(f"Unexpected commit {head} for {pin['fork_tag']}, expected {pin['fork_commit']}")
    subprocess.run([*git, "remote", "add", "origin", pin["fork_repo"]], check=True, env=env)
    subprocess.run([*git, "checkout", "--quiet", "--detach", head], check=True, env=env)


SPQR_PIN = {
    "fork_repo": "https://github.com/Giu989/SPQR.git",
    "fork_tag": "v1.0.4",
    "fork_commit": "96851c3d92f4b6553038086a8fa429d2fdee21ed",
}


def paired_finiteflow(engines: Path) -> Path:
    darwin = sys.platform == "darwin"
    platform_dir = "apple-silicon" if darwin else "linux"
    blade = Path(os.getenv("FEYNALL_BLADE_DIR") or engines / "blade" / platform_dir / "blade").expanduser()
    library = "fflowmlink.dylib" if darwin else "fflowmlink.so"
    for dep in (blade.parent / "dep", blade / "dep"):
        if (dep / "mathlink/FiniteFlow.m").is_file() and (dep / library).is_file():
            return dep.resolve()
    raise RuntimeError("Set FEYNALL_BLADE_DIR to a Blade installation with its matching FiniteFlow library.")


def install_spqr(checkout: Path, dep: Path) -> None:
    """Keep both optional packages local to SubTropica, including its verification kernel."""
    src = checkout.parent / "spqr-source"
    fetch_pinned(src, SPQR_PIN, None)
    spqr = checkout / "SPQR"
    shutil.copytree(src / "Kernel", spqr / "Kernel")
    shutil.copyfile(src / "PacletInfo.wl", spqr / "PacletInfo.wl")
    (spqr / "noupdate").touch()  # SPQR's documented switch to disable network access on load.
    (spqr / "Kernel/init.m").write_text("""With[{root = DirectoryName[$InputFileName, 2]},
  PacletDirectoryLoad[root];
  Get[FileNameJoin[{root, "Kernel", "SPQR.wl"}]]
]
""")
    ff = checkout / "FiniteFlow"
    (ff / "Kernel").mkdir(parents=True)
    (ff / "dep").symlink_to(dep, target_is_directory=True)
    (ff / "Kernel/init.m").write_text("""With[{base = FileNameJoin[{DirectoryName[$InputFileName, 2], "dep"}]},
  If[!MemberQ[$LibraryPath, base], PrependTo[$LibraryPath, base]];
  Get[FileNameJoin[{base, "mathlink", "FiniteFlow.m"}]]
]
""")


def verify(checkout: Path, kernel: Path, version: str) -> None:
    env = dict(os.environ, FEYNALL_CHECK_SUBTROPICA=str(checkout),
               FEYNALL_ENGINES_DIR=str(checkout.parent.parent), OMP_NUM_THREADS="1")
    with tempfile.TemporaryDirectory(prefix="feynall-check-") as wd:
        proc = subprocess.run([str(kernel), "-noinit", "-noprompt", "-script", str(PROBE)], cwd=wd,
                              env=env, capture_output=True, text=True, timeout=120, errors="replace")
    lines = [s.split("|", 1)[1] for s in proc.stdout.splitlines() if s.startswith("FEYNALL_HF|")]
    info = json.loads(lines[0]) if len(lines) == 1 else {}
    library = checkout / "HyperFLINT/build-release" / (
        "libhyperflint_librarylink.dylib" if sys.platform == "darwin" else "libhyperflint_librarylink.so"
    )
    if (proc.returncode or info.get("matched") is not True or info.get("verified") is not True
            or info.get("required_version") != version or info.get("version") != version
            or info.get("namespace_leak") is not False or "General::stnsleak" in proc.stdout + proc.stderr
            or not info.get("path") or not library.samefile(info["path"])):
        raise RuntimeError(f"LibraryLink verification failed at {checkout}\n{(proc.stdout + proc.stderr)[-2000:]}")
    print(f"Verified HyperFLINT {version} with hf_find_lr_orders at {library}", flush=True)
    if (checkout / "SPQR/noupdate").is_file():
        if info.get("spqr_verified") is not True:
            raise RuntimeError("FiniteFlow/SPQR failed its exact quotient and remainder check.")
        print("Verified FiniteFlow/SPQR polynomial division", flush=True)
    elif "falling back to PolynomialQuotient" in proc.stdout:
        print("FiniteFlow/SPQR is a separate optional backend for partial fractions and could not load.", file=sys.stderr)


def repair(engines: Path, pin: dict, kernel: Path, source: Path | None, with_spqr: bool = False) -> None:
    parent = engines / "subtropica"
    target = parent / "feynall-fast"
    if target.is_symlink() or (target.exists() and (
        not (target / "SubTropica.wl").is_file() or (target / ".git").is_file()
    )):
        raise RuntimeError(f"Refusing to move a symlink, linked worktree or unrelated directory at {target}")
    dep = paired_finiteflow(engines) if with_spqr else None
    parent.mkdir(parents=True, exist_ok=True)
    original = target.stat().st_ino if target.exists() else None
    with tempfile.TemporaryDirectory(dir=parent, prefix=".repair-") as tmp:
        staging = Path(tmp)
        checkout = staging / "subtropica/feynall-fast"
        checkout.parent.mkdir()
        fetch_pinned(checkout, pin, source)
        if dep:
            install_spqr(checkout, dep)
        (checkout / ".git/info").mkdir(parents=True, exist_ok=True)
        with (checkout / ".git/info/exclude").open("a") as local:
            local.write("\n/HyperFLINT/build-release/\n/HyperFLINT/bin/\n/HyperFLINT/third_party/macos-*/\n")
            if dep:
                local.write("/SPQR/\n/FiniteFlow/\n")
        env = dict(os.environ, FEYNALL_ENGINES_DIR=str(staging))
        sdk = kernel.resolve().parents[1] / "SystemFiles/IncludeFiles/C"
        if (sdk / "WolframLibrary.h").is_file():
            env.setdefault("WOLFRAM_LIBRARY_INCLUDE_DIR", str(sdk))
        subprocess.run(["bash", str(SCRIPTS / "build_hyperflint.sh"), str(checkout)],
                       check=True, env=env)
        # Do not relocate a CMake cache full of absolute staging paths.
        build = checkout / "HyperFLINT/build-release"
        artifacts = staging / "objects"
        build.rename(artifacts)
        build.mkdir()
        for name in ("hyperflint", "hyperflint-cli", "libhyperflint_librarylink.dylib", "libhyperflint_librarylink.so"):
            if (artifacts / name).is_file():
                (artifacts / name).rename(build / name)
        verify(checkout, kernel, pin["upstream_version"])

        if target.is_symlink() or (target.stat().st_ino if target.exists() else None) != original:
            raise RuntimeError("The installation changed during this build. Refusing to overwrite it.")
        backup = parent / f"feynall-fast.backup-{staging.name.removeprefix('.repair-')}"
        if original is not None:
            print(f"Keeping the previous installation at {backup}", flush=True)
            target.rename(backup)
        try:
            checkout.rename(target)
            verify(target, kernel, pin["upstream_version"])
        except BaseException:
            if not checkout.exists() and target.exists():
                target.rename(checkout)
            if original is not None:
                backup.rename(target)
            raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Local Git repository containing the pinned SubTropica tag")
    parser.add_argument("--with-spqr", action="store_true", help="Add SPQR and use Blade's paired FiniteFlow for partial fractions")
    parser.add_argument("--kernel", help="Path to WolframKernel or MathKernel")
    parser.add_argument("--dry-run", action="store_true", help="Show the target and pin without fetching or writing")
    args = parser.parse_args()
    raw = os.getenv("FEYNALL_ENGINES_DIR") or os.getenv("FEYNALL_ENGINES_ROOT")
    engines = Path(raw).expanduser().resolve() if raw else Path.home() / ".feynall/engines"
    pin = json.loads(MANIFEST.read_text(encoding="utf-8"))
    print(f"{pin['fork_tag']} ({pin['fork_commit']}) -> {engines / 'subtropica/feynall-fast'}", flush=True)
    if args.dry_run and args.with_spqr:
        print(f"SPQR {SPQR_PIN['fork_tag']} with FiniteFlow from {paired_finiteflow(engines)}")
    if not args.dry_run:
        repair(engines, pin, find_kernel(args.kernel), args.source, args.with_spqr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"HyperFLINT repair failed: {exc}")
