#!/usr/bin/env python3
"""Replace just the managed feynall-fast checkout after testing it in a fresh kernel."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
PLUGIN = SCRIPTS.parent
PROBE = PLUGIN / "mcp_server/src/feynall_mcp/hyperflint_check.wl"
MANIFEST = PLUGIN / "engines/subtropica/PATCH_VERSION.json"


def find_kernel(explicit: str | None) -> Path:
    if not explicit:
        for key in ("FEYNALL_WOLFRAMSCRIPT", "WOLFRAMSCRIPT_PATH"):
            path = Path(os.environ.get(key) or "")
            if path.is_absolute() and path.name in ("WolframKernel", "MathKernel", "math"):
                explicit = str(path)
                break
    if explicit:
        kernel = Path(explicit).expanduser().absolute()
        if os.access(kernel, os.X_OK) and kernel.is_file():
            return kernel
        raise RuntimeError(f"Cannot run kernel {kernel}")
    home = os.environ.get("WOLFRAM_ROOT")
    if home:
        for subdir in ("Executables", "MacOS"):
            kernel = Path(home) / subdir / "WolframKernel"
            if kernel.is_file() and os.access(kernel, os.X_OK):
                return kernel.absolute()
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
    env = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1", GIT_NO_REPLACE_OBJECTS="1",
               GIT_HTTP_LOW_SPEED_LIMIT="100", GIT_HTTP_LOW_SPEED_TIME="60")
    ref = f"refs/tags/{pin['fork_tag']}"
    subprocess.run(["git", "init", "--quiet", "--template=", str(checkout)], check=True, env=env)
    git = ["git", "-c", "core.hooksPath=/dev/null", "-C", str(checkout)]
    if source:
        fetch_from = [str(source.resolve(strict=True))]
    else:
        subprocess.run([*git, "remote", "add", "origin", pin["fork_repo"]], check=True, env=env)
        fetch_from = ["--filter=blob:none", "origin"]
    subprocess.run([*git, "fetch", "--quiet", "--depth=1", "--no-tags", *fetch_from, f"{ref}:{ref}"],
                   check=True, env=env, timeout=300)
    head = subprocess.check_output([*git, "rev-parse", ref + "^{commit}"], text=True, env=env).strip()
    if head != pin["fork_commit"]:
        raise RuntimeError(f"Unexpected commit {head} for {pin['fork_tag']}, expected {pin['fork_commit']}")
    if source and pin.get("fork_repo"):
        subprocess.run([*git, "remote", "add", "origin", pin["fork_repo"]], check=True, env=env)
    # Keep the complete integral library, sources for rebuilding, and licenses.
    # Avoid downloading the web UI, manuals or SPQR's prebuilt distribution.
    dirs = ["Kernel"] if pin == SPQR_PIN else ["Kernel", "HyperFLINT", "library-bundled", "scripts"]
    subprocess.run([*git, "sparse-checkout", "set", "--cone", *dirs], check=True, env=env)
    subprocess.run([*git, "checkout", "--quiet", "--detach", head], check=True, env=env, timeout=300)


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


class NativeFailure(RuntimeError):
    """A working kernel reported a missing, incompatible or broken native library."""


def native_library(checkout: Path) -> Path:
    return checkout / "HyperFLINT/build-release" / (
        "libhyperflint_librarylink.dylib" if sys.platform == "darwin" else "libhyperflint_librarylink.so"
    )


def verify_cli(checkout: Path, version: str) -> None:
    hf = checkout / "HyperFLINT"
    cli = next((p for p in (hf / "build-release/hyperflint", hf / "bin/hyperflint")
                if p.is_file() and os.access(p, os.X_OK)), None)
    if cli is None or not (hf / "data/mzv_reductions.json").is_file():
        raise NativeFailure("Missing HyperFLINT CLI or MZV data")
    try:
        probe = subprocess.run([str(cli), "--version"], cwd=hf, text=True, capture_output=True,
                               timeout=15, errors="replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise NativeFailure("Unable to start HyperFLINT CLI") from exc
    if probe.returncode or f"HF_VERSION: {version}" not in probe.stdout.splitlines():
        raise NativeFailure("HyperFLINT CLI version mismatch")


def verify(checkout: Path, kernel: Path, version: str, *, existing: bool = False) -> None:
    env = dict(os.environ, FEYNALL_CHECK_SUBTROPICA=str(checkout),
               FEYNALL_ENGINES_DIR=str(checkout.parent.parent), OMP_NUM_THREADS="1")
    with tempfile.TemporaryDirectory(prefix="feynall-check-") as wd:
        proc = subprocess.run([str(kernel), "-noinit", "-noprompt", "-script", str(PROBE)], cwd=wd,
                              env=env, capture_output=True, text=True, timeout=120, errors="replace")
    lines = [s.split("|", 1)[1] for s in proc.stdout.splitlines() if s.startswith("FEYNALL_HF|")]
    info = json.loads(lines[0]) if len(lines) == 1 else {}
    if proc.returncode < 0:
        raise NativeFailure(f"Verification process terminated by signal {-proc.returncode}")
    if proc.returncode or not isinstance(info, dict) or not info:
        raise RuntimeError(f"Kernel could not complete verification: {(proc.stdout + proc.stderr)[-1000:]}")
    library = native_library(checkout)
    if existing and info.get("path"):
        # Installations can legitimately put the native library in bin/ or dist/.
        loaded = Path(info["path"]).resolve()
        if loaded.is_relative_to((checkout / "HyperFLINT").resolve()) and loaded.name == library.name:
            library = loaded
    if (info.get("matched") is not True or info.get("verified") is not True
            or info.get("required_version") != version or info.get("version") != version
            or info.get("namespace_leak") is not False or "General::stnsleak" in proc.stdout + proc.stderr
            or not info.get("path") or not library.is_file() or not Path(info["path"]).is_file()
            or not library.samefile(info["path"])):
        raise NativeFailure(f"LibraryLink verification failed at {checkout}\n{(proc.stdout + proc.stderr)[-2000:]}")
    print(f"Verified HyperFLINT {version} with hf_find_lr_orders at {library}", flush=True)
    verify_cli(checkout, version)
    if not existing and (checkout / "SPQR/noupdate").is_file():
        if info.get("spqr_verified") is not True:
            raise RuntimeError("FiniteFlow/SPQR failed its exact quotient and remainder check.")
        print("Verified FiniteFlow/SPQR polynomial division", flush=True)
    elif "falling back to PolynomialQuotient" in proc.stdout:
        print("FiniteFlow/SPQR is a separate optional backend for partial fractions and could not load.", file=sys.stderr)


def repair(engines: Path, pin: dict, kernel: Path, source: Path | None, with_spqr: bool = False,
           *, before_swap=None) -> None:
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
        env = dict(os.environ, FEYNALL_ENGINES_DIR=str(staging), FEYNALL_HF_STAGE_DIR=str(staging))
        sdk = kernel.resolve().parents[1] / "SystemFiles/IncludeFiles/C"
        if (sdk / "WolframLibrary.h").is_file():
            env.setdefault("WOLFRAM_LIBRARY_INCLUDE_DIR", str(sdk))
        subprocess.run(["bash", str(SCRIPTS / "build_hyperflint.sh"), str(checkout)],
                       check=True, env=env, timeout=7200)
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
        if before_swap:
            before_swap()
            # Keep BOTH trees outside of the disposable staging area across an
            # atomic exchange. Even an interrupted worker leaves a usable path.
            checkout.rename(backup)
            try:
                exchange(target, backup)
            except OSError:
                backup.rename(checkout)
                raise
            try:
                verify(target, kernel, pin["upstream_version"])
            except BaseException:
                exchange(target, backup)
                backup.rename(checkout)
                raise
            return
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


def exchange(active: Path, candidate: Path) -> None:
    """Atomically swap two non-empty directories, or leave both unchanged."""
    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    a, b = os.fsencode(active), os.fsencode(candidate)
    if sys.platform == "darwin":
        rc = libc.renamex_np(a, b, 2)  # RENAME_SWAP
    elif sys.platform == "linux" and hasattr(libc, "renameat2"):
        rc = libc.renameat2(-100, a, -100, b, 2)  # AT_FDCWD, RENAME_EXCHANGE
    else:
        raise OSError("Atomic directory exchange is unavailable")
    if rc:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


# SHA256 of the concatenated SHA256 hex digests of runtime_files (sorted by
# relative name). Includes the old setup script's feat/feynall-10x-accel
# checkouts. A matching version string alone cannot authorize a replacement.
LEGACY_RUNTIME = {
    "c4b1505687ba836b67f67d53a1830542b05c48985c0fa9a00df12c9394232573",  # 72864be / 53a6114
    "f7501e0287e18c0d47c30a051ac1e5492abb1610f1441e95f5c399827aa57320",  # 2cfffe3
    "549b66f5d5e52cb447cf626dc1f5073d7a696e15fe4b4f590a3f590a979c5cb1",  # upstream 1.2.16
    "a328aa41337a4864510ba4941ff706ee0253f8d9289a859c6fd3f6a69b347f26",  # upstream 2.0.0
    "d5f9f11b924bc38fdbf2c2e5069efa1b9ed093844c0617879f15000d5ae0360a",  # FeynALL cc39c5b
}
LEGACY_COMMITS = {
    "72864bee2728e5794e4e9aa716a2c3f20fe36caf", "53a6114727abba2f8ae3491dd4c34f216a15f8a6",
    "2cfffe34f02ec43ec51e928b4ff9f50f2ab1fde3", "cbb4d91fdf5c261e8687ba01dfb94d65498e8b73",
    "8063773c087880e02e640e86c90f178ac6fef074",
}


def known_runtime(checkout: Path, pin: dict) -> str | None:
    """Classify only exact known releases. Leave custom builds and edits alone."""
    hashes = {}
    for rel in pin["runtime_files"]:
        item = checkout / rel
        if (item.is_symlink() or item.parent.is_symlink() or not item.is_file()
                or item.stat().st_size > 8 << 20):
            return None
        hashes[rel] = hashlib.sha256(item.read_bytes()).hexdigest()
    old = any(pin["file_sha256"][rel] != digest for rel, digest in hashes.items())
    if old:
        combined = "".join(hashes[name] for name in sorted(hashes)).encode("ascii")
        if hashlib.sha256(combined).hexdigest() not in LEGACY_RUNTIME:
            return None
    if (checkout / ".git").is_dir():
        git = ["git", "--no-optional-locks", "-c", "core.fsmonitor=false",
               "-c", "core.hooksPath=/dev/null", "-C", str(checkout)]
        head = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True, timeout=10).strip()
        if head not in LEGACY_COMMITS | {pin["fork_commit"], pin["upstream_commit"]}:
            return None
        if subprocess.run([*git, "diff", "--quiet", "--no-ext-diff", "--no-textconv", "HEAD"],
                          timeout=30).returncode:
            return None
    if any((checkout / folder).is_symlink() for folder in ("HyperFLINT", "SPQR", "FiniteFlow")):
        return None
    # The two standard bin/ links point back into build-release/. A developer
    # linking a custom library from another checkout owns that installation.
    for item in ("bin/hyperflint", "build-release/hyperflint", "bin/" + native_library(checkout).name,
                 "build-release/" + native_library(checkout).name):
        if not (checkout / "HyperFLINT" / item).resolve().is_relative_to(checkout):
            return None
    return "legacy" if old else "current"


def maintain(engines: Path, pin: dict, lock_fd: int | None = None) -> int:
    """Detached worker. No user input, privilege changes or global installs."""
    sys.path.insert(0, str(PLUGIN / "mcp_server/src"))
    from feynall_mcp import hyperflint_auto as auto

    checkout = engines / "subtropica/feynall-fast"
    if not auto.enabled() or not auto.managed_dir(checkout):
        return 0
    with auto.exclusive(checkout.parent, lock_fd):
        if not auto.due(checkout):
            return 0
        signature = auto.fingerprint(checkout)
        os.nice(12)
        os.environ.update(OMP_NUM_THREADS="1", FEYNALL_HF_JOBS="2" if (os.cpu_count() or 1) >= 4 else "1")
        step = "check"
        try:
            auto.record(checkout, "checking")
            kind = known_runtime(checkout, pin)
            if not kind:
                auto.record(checkout, "unmanaged")
                return 0
            step = "kernel"
            kernel = find_kernel(None)
            if os.getenv("FEYNALL_STRICT_TRUSTED_PATHS") == "1":
                from feynall_mcp._trusted_paths import validate_trusted_executable_path
                validate_trusted_executable_path(kernel, workspace_dir=os.getenv("FEYNALL_PROJECT_DIR"))
            if kind == "current":
                try:
                    verify(checkout, kernel, pin["upstream_version"], existing=True)
                except NativeFailure:
                    pass
                else:
                    if auto.fingerprint(checkout) != signature:
                        raise RuntimeError("The active checkout changed during verification")
                    auto.record(checkout, "verified")
                    return 0
            # Confirm the license separately, including after a native crash.
            probe = subprocess.run([str(kernel), "-noinit", "-noprompt", "-run",
                                    'Print["FEYNALL_KERNEL_OK"];Exit[0]'],
                                   capture_output=True, timeout=60, check=True)
            if b"FEYNALL_KERNEL_OK" not in probe.stdout:
                raise RuntimeError("WolframKernel unavailable")
            step = "prerequisites"
            if not all(shutil.which(tool) for tool in ("git", "cmake", "bash", "c++")):
                raise RuntimeError("Missing native build tools")
            try:
                if os.environ.get("FEYNALL_BLADE_DIR") == "":
                    raise RuntimeError("Blade discovery was explicitly disabled")
                paired_finiteflow(engines)
                spqr = True
            except RuntimeError:
                if (checkout / "SPQR").exists() or (checkout / "FiniteFlow").exists():
                    raise  # Never silently remove an installed optional backend.
                spqr = False

            def unchanged():
                if (not auto.managed_dir(checkout) or auto.fingerprint(checkout) != signature
                        or known_runtime(checkout, pin) != kind):
                    raise RuntimeError("The active checkout changed during maintenance")

            step = "repair"
            auto.record(checkout, "repairing")
            repair(engines, pin, kernel, None, spqr, before_swap=unchanged)
            auto.record(checkout, "repaired")
            return 0
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            if auto.managed_dir(checkout):
                auto.record(checkout, "failed", step=step, error=type(exc).__name__,
                            retry_after_seconds=auto.RETRY_SECONDS)
            raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Local Git repository containing the pinned SubTropica tag")
    parser.add_argument("--with-spqr", action="store_true", help="Add SPQR and use Blade's paired FiniteFlow for partial fractions")
    parser.add_argument("--kernel", help="Path to WolframKernel or MathKernel")
    parser.add_argument("--dry-run", action="store_true", help="Show the target and pin without fetching or writing")
    parser.add_argument("--auto", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--lock-fd", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--fetch-only", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    raw = os.getenv("FEYNALL_ENGINES_DIR") or os.getenv("FEYNALL_ENGINES_ROOT")
    engines = Path(raw).expanduser().resolve() if raw else Path.home() / ".feynall/engines"
    pin = json.loads(MANIFEST.read_text(encoding="utf-8"))
    print(f"{pin['fork_tag']} ({pin['fork_commit']}) -> {engines / 'subtropica/feynall-fast'}", flush=True)
    if args.dry_run and args.with_spqr:
        print(f"SPQR {SPQR_PIN['fork_tag']} with FiniteFlow from {paired_finiteflow(engines)}")
    if not args.dry_run:
        if args.auto:
            return maintain(engines, pin, args.lock_fd)
        sys.path.insert(0, str(PLUGIN / "mcp_server/src"))
        from feynall_mcp.hyperflint_auto import exclusive
        parent = engines / "subtropica"
        parent.mkdir(parents=True, exist_ok=True)
        with exclusive(parent):
            if args.fetch_only:
                target = parent / "feynall-fast"
                if target.exists() or target.is_symlink():
                    raise RuntimeError(f"Refusing to clone over {target}")
                with tempfile.TemporaryDirectory(dir=parent, prefix=".fetch-") as stage:
                    tree = Path(stage) / "checkout"
                    fetch_pinned(tree, pin, args.source)
                    tree.rename(target)
                return 0
            repair(engines, pin, find_kernel(args.kernel), args.source, args.with_spqr)
    return 0


def cli() -> None:
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"HyperFLINT repair failed: {exc}")


if __name__ == "__main__":
    cli()
