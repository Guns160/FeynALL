#!/usr/bin/env python3
"""Single-source engine bundle synchronizer and verifier for FeynALL (Issue #11).

Generates and verifies the source-only MIT runtimes under:
  - plugins/feynall/engines/subtropica/  <- Guns160/SubTropica@<fork_tag>
  - plugins/feynall/engines/amflow/      <- Guns160/AMFlow@<fork_tag>

Design invariants:
  1. Every Wolfram runtime file and upstream LICENSE file in plugins/feynall/engines/
     is copied verbatim (byte-for-byte) from a pinned annotated tag on the corresponding
     FeynALL integration branch (`feynall`).
  2. PATCH_VERSION.json records upstream_version, upstream_commit, fork_repo,
     fork_branch, fork_tag, fork_commit, and per-file SHA-256 digests (`file_sha256`).
  3. Compiled native binaries (desolver, link, hyperflint, *.so, *.dylib, *.dll, *.exe),
     CC BY-NC-SA 4.0 data (library-bundled/, ui/library.json), symlinks, and private
     machine-specific path markers are strictly rejected.

Usage:
  python3 scripts/sync_engines.py --check
  python3 scripts/sync_engines.py --check --verify-git \
      --subtropica-dir /path/to/SubTropica --amflow-dir /path/to/AMFlow
  python3 scripts/sync_engines.py --sync \
      --subtropica-dir /path/to/SubTropica --amflow-dir /path/to/AMFlow
  python3 scripts/sync_engines.py --sync --from-remote
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
ENGINES_ROOT = REPO_ROOT / "plugins" / "feynall" / "engines"

FORBIDDEN_BINARY_NAMES = {"desolver", "link", "hyperflint"}
FORBIDDEN_BINARY_SUFFIXES = {".dylib", ".so", ".dll", ".exe", ".a", ".o"}
PRIVATE_PATH_MARKERS = (
    b"/Users/",
    b"/data/home/",
    b"/private/",
    b"xiao-liu/",
    b"xiao6@",
    rb"\\wsl.localhost\\",
)

# Canonical single-source specification for bundled source-only MIT runtimes.
# Each entry maps destination path (relative to plugins/feynall/engines/<name>/)
# to source path inside the tagged fork commit.
ENGINE_SPECS: dict[str, dict[str, Any]] = {
    "subtropica": {
        "upstream_project": "https://github.com/SubTropica/SubTropica",
        "upstream_version": "2.0.0",
        "upstream_commit": "994cee43d52f56bed916014dcb54d768bd7833aa",
        "fork_repo": "https://github.com/Guns160/SubTropica.git",
        "fork_branch": "feynall",
        "fork_tag": "feynall-v2.0.0-r2",
        "fork_commit": "ae787d94f3085b78122cd4c216f6935a1a1bdc7a",
        # Local FeynALL-authored bundle files kept alongside synced fork files
        "local_files": {"README.md", "PATCH_VERSION.json"},
        "synced_files": {
            "Kernel/init.m": "Kernel/init.m",
            "SubTropica.wl": "SubTropica.wl",
            "HyperIntica.wl": "HyperIntica.wl",
            "PolynomialQuotientFF.wl": "PolynomialQuotientFF.wl",
            "mzv.wl": "mzv.wl",
            "LICENSE": "LICENSE",
            "LICENSE-DATA": "LICENSE-DATA",
        },
    },
    "amflow": {
        "upstream_project": "https://gitlab.com/multiloop-pku/amflow",
        "upstream_version": "2.0",
        "upstream_commit": "e3f29c9e247bbe1e6ca2566f2d8485f0d30dc8a3",
        "fork_repo": "https://github.com/Guns160/AMFlow.git",
        "fork_branch": "feynall",
        "fork_tag": "feynall-v2.0-r3",
        "fork_commit": "aeec257bbe5328fcab3cc5db875a3f3631425508",
        "local_files": {"README.md", "PATCH_VERSION.json"},
        "synced_files": {
            "AMFlow.m": "AMFlow.m",
            "diffeq_solver/DESolver.m": "diffeq_solver/DESolver.m",
            "LICENSE.md": "LICENSE.md",
            "README-upstream.md": "README.md",
            "ibp_interface/Blade/install.m": "ibp_interface/Blade/install.m",
            "ibp_interface/Blade/interface.m": "ibp_interface/Blade/interface.m",
            "ibp_interface/FIRE+LiteRed/install.m": "ibp_interface/FIRE+LiteRed/install.m",
            "ibp_interface/FIRE+LiteRed/interface.m": "ibp_interface/FIRE+LiteRed/interface.m",
            "ibp_interface/FiniteFlow+LiteRed/install.m": "ibp_interface/FiniteFlow+LiteRed/install.m",
            "ibp_interface/FiniteFlow+LiteRed/interface.m": "ibp_interface/FiniteFlow+LiteRed/interface.m",
            "ibp_interface/FiniteFlow+LiteRed/sup.m": "ibp_interface/FiniteFlow+LiteRed/sup.m",
            "ibp_interface/Kira/install.m": "ibp_interface/Kira/install.m",
            "ibp_interface/Kira/interface.m": "ibp_interface/Kira/interface.m",
        },
    },
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def _git_output(repo_dir: Path, *args: str) -> bytes:
    proc = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git {' '.join(args)} failed in {repo_dir}: {err}")
    return proc.stdout


def _resolve_tag_commit(repo_dir: Path, ref: str) -> str:
    return _git_output(repo_dir, "rev-parse", f"{ref}^{{commit}}").decode("ascii").strip()


def _clone_tag_shallow(repo_url: str, tag: str, dest: Path) -> Path:
    proc = subprocess.run(
        ["git", "clone", "--depth", "1", "--branch", tag, repo_url, str(dest)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git clone {repo_url}@{tag} failed: {proc.stderr.strip()}")
    return dest


def _check_clean_bytes(rel: str, data: bytes) -> list[str]:
    errors: list[str] = []
    name = Path(rel).name
    suffix = Path(rel).suffix.lower()
    if name in FORBIDDEN_BINARY_NAMES or suffix in FORBIDDEN_BINARY_SUFFIXES:
        errors.append(f"Forbidden binary file in engine bundle: {rel}")
    for marker in PRIVATE_PATH_MARKERS:
        if marker in data:
            errors.append(f"Private path marker {marker!r} found in {rel}")
    return errors


def _default_local_dir(engine: str) -> Path | None:
    cand = REPO_ROOT.parent / ("SubTropica" if engine == "subtropica" else "AMFlow")
    return cand if (cand / ".git").exists() else None


def sync_engine(
    engine: str,
    repo_dir: Path | None,
    *,
    from_remote: bool = False,
    allow_tag_override: bool = False,
) -> dict[str, Any]:
    spec = ENGINE_SPECS[engine]
    dest_root = ENGINES_ROOT / engine
    if not dest_root.is_dir():
        raise FileNotFoundError(f"Engine bundle directory missing: {dest_root}")

    tmp_ctx = tempfile.TemporaryDirectory(prefix=f"feynall-sync-{engine}-") if from_remote else None
    try:
        if from_remote:
            assert tmp_ctx is not None
            src_repo = _clone_tag_shallow(spec["fork_repo"], spec["fork_tag"], Path(tmp_ctx.name) / engine)
        else:
            src_repo = repo_dir or _default_local_dir(engine)
            if src_repo is None or not (src_repo / ".git").exists():
                raise FileNotFoundError(
                    f"Local git checkout for {engine} not found; pass --{engine}-dir or --from-remote"
                )

        resolved_commit = _resolve_tag_commit(src_repo, spec["fork_tag"])
        if not allow_tag_override and resolved_commit != spec["fork_commit"]:
            raise RuntimeError(
                f"{engine}: tag {spec['fork_tag']} resolves to {resolved_commit}, "
                f"expected pinned commit {spec['fork_commit']}"
            )

        file_hashes: dict[str, str] = {}
        for dst_rel, src_rel in sorted(spec["synced_files"].items()):
            blob = _git_output(src_repo, "show", f"{resolved_commit}:{src_rel}")
            clean_errs = _check_clean_bytes(f"{engine}/{dst_rel}", blob)
            if clean_errs:
                raise ValueError("; ".join(clean_errs))
            dst_path = dest_root / dst_rel
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            dst_path.write_bytes(blob)
            file_hashes[dst_rel] = sha256_bytes(blob)

        pv_path = dest_root / "PATCH_VERSION.json"
        meta = json.loads(pv_path.read_text(encoding="utf-8")) if pv_path.is_file() else {}
        meta["upstream_project"] = spec["upstream_project"]
        meta["upstream_version"] = spec["upstream_version"]
        meta["upstream_commit"] = spec["upstream_commit"]
        meta["fork_repo"] = spec["fork_repo"]
        meta["fork_branch"] = spec["fork_branch"]
        meta["fork_tag"] = spec["fork_tag"]
        meta["fork_commit"] = resolved_commit
        meta["sync_tool"] = "scripts/sync_engines.py"
        meta["file_sha256"] = file_hashes
        pv_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        return {
            "engine": engine,
            "fork_tag": spec["fork_tag"],
            "fork_commit": resolved_commit,
            "synced_count": len(file_hashes),
        }
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def check_engine(
    engine: str,
    repo_dir: Path | None = None,
    *,
    verify_git: bool = False,
    from_remote: bool = False,
) -> list[str]:
    errors: list[str] = []
    spec = ENGINE_SPECS[engine]
    dest_root = ENGINES_ROOT / engine
    if not dest_root.is_dir():
        return [f"[{engine}] Missing engine bundle directory: {dest_root}"]

    # 1. Exact inventory check (no extra binaries, no library-bundled/, no symlinks)
    expected_all = set(spec["synced_files"].keys()) | set(spec["local_files"])
    actual_all: set[str] = set()
    for path in sorted(dest_root.rglob("*")):
        rel = path.relative_to(dest_root).as_posix()
        if path.is_symlink():
            errors.append(f"[{engine}] Symlink forbidden in engine bundle: {rel}")
            continue
        if path.is_dir():
            if path.name == "library-bundled":
                errors.append(f"[{engine}] Forbidden CC BY-NC-SA directory present: {rel}")
            continue
        actual_all.add(rel)
        errors.extend(_check_clean_bytes(f"{engine}/{rel}", path.read_bytes()))

    for missing in sorted(expected_all - actual_all):
        errors.append(f"[{engine}] Missing expected file: {missing}")
    for extra in sorted(actual_all - expected_all):
        errors.append(f"[{engine}] Unexpected extra file: {extra}")

    # 2. PATCH_VERSION.json provenance + SHA-256 verification
    pv_path = dest_root / "PATCH_VERSION.json"
    if not pv_path.is_file():
        errors.append(f"[{engine}] Missing PATCH_VERSION.json")
        return errors

    try:
        meta = json.loads(pv_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"[{engine}] Invalid PATCH_VERSION.json: {exc}"]

    for key in ("upstream_version", "upstream_commit", "fork_repo", "fork_branch", "fork_tag", "fork_commit"):
        if meta.get(key) != spec[key]:
            errors.append(
                f"[{engine}] PATCH_VERSION.json[{key!r}]={meta.get(key)!r} != pinned {spec[key]!r}"
            )

    recorded_hashes = meta.get("file_sha256")
    if not isinstance(recorded_hashes, dict):
        errors.append(f"[{engine}] PATCH_VERSION.json missing dict 'file_sha256'")
        return errors

    if set(recorded_hashes.keys()) != set(spec["synced_files"].keys()):
        errors.append(
            f"[{engine}] PATCH_VERSION.json file_sha256 keys mismatch: "
            f"missing={sorted(set(spec['synced_files']) - set(recorded_hashes))}, "
            f"extra={sorted(set(recorded_hashes) - set(spec['synced_files']))}"
        )

    for dst_rel, expected_hash in sorted(recorded_hashes.items()):
        p = dest_root / dst_rel
        if not p.is_file():
            continue
        actual_hash = sha256_file(p)
        if actual_hash != expected_hash:
            errors.append(
                f"[{engine}] SHA-256 drift in {dst_rel}: actual={actual_hash[:12]} != recorded={str(expected_hash)[:12]} "
                "(re-run scripts/sync_engines.py --sync)"
            )

    # 3. Optional byte-for-byte verification against the pinned fork git tag
    if verify_git:
        tmp_ctx = tempfile.TemporaryDirectory(prefix=f"feynall-check-{engine}-") if from_remote else None
        try:
            if from_remote:
                assert tmp_ctx is not None
                src_repo = _clone_tag_shallow(spec["fork_repo"], spec["fork_tag"], Path(tmp_ctx.name) / engine)
            else:
                src_repo = repo_dir or _default_local_dir(engine)
                if src_repo is None or not (src_repo / ".git").exists():
                    errors.append(f"[{engine}] --verify-git requested but local repo not found")
                    return errors
            tag_commit = _resolve_tag_commit(src_repo, spec["fork_tag"])
            if tag_commit != spec["fork_commit"]:
                errors.append(
                    f"[{engine}] Git tag {spec['fork_tag']} points to {tag_commit}, expected {spec['fork_commit']}"
                )
            else:
                for dst_rel, src_rel in sorted(spec["synced_files"].items()):
                    blob = _git_output(src_repo, "show", f"{tag_commit}:{src_rel}")
                    p = dest_root / dst_rel
                    if p.is_file() and p.read_bytes() != blob:
                        errors.append(
                            f"[{engine}] Bundle file {dst_rel} differs from {spec['fork_tag']}:{src_rel}"
                        )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"[{engine}] Git verification error: {exc}")
        finally:
            if tmp_ctx is not None:
                tmp_ctx.cleanup()

    return errors


def check_export_inventory_alignment() -> list[str]:
    """Ensure ENGINE_SPECS stays strictly aligned with scripts/export_plugin.py ENGINE_FILES."""
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    try:
        import export_plugin  # type: ignore
    except Exception as exc:  # noqa: BLE001
        return [f"Could not import scripts/export_plugin.py: {exc}"]

    errors: list[str] = []
    for engine, spec in ENGINE_SPECS.items():
        sync_set = set(spec["synced_files"].keys()) | set(spec["local_files"])
        export_set = set(export_plugin.ENGINE_FILES.get(engine, set()))
        if sync_set != export_set:
            errors.append(
                f"[{engine}] Inventory mismatch vs export_plugin.py: "
                f"sync_only={sorted(sync_set - export_set)}, export_only={sorted(export_set - sync_set)}"
            )
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sync", action="store_true", help="Sync plugins/feynall/engines/ from pinned fork tags")
    mode.add_argument("--check", action="store_true", help="Verify plugins/feynall/engines/ matches pinned fork tags and SHA-256 digests")
    parser.add_argument("--engine", choices=["all", *ENGINE_SPECS.keys()], default="all")
    parser.add_argument("--subtropica-dir", type=Path, help="Local path to Guns160/SubTropica git checkout")
    parser.add_argument("--amflow-dir", type=Path, help="Local path to Guns160/AMFlow git checkout")
    parser.add_argument("--from-remote", action="store_true", help="Shallow-clone pinned tags directly from GitHub remotes")
    parser.add_argument("--verify-git", action="store_true", help="With --check, also verify byte-for-byte against git tag blobs")
    parser.add_argument("--allow-tag-override", action="store_true", help="With --sync, accept updated commit on the tag")
    args = parser.parse_args(argv)

    engines = list(ENGINE_SPECS.keys()) if args.engine == "all" else [args.engine]
    dir_map = {"subtropica": args.subtropica_dir, "amflow": args.amflow_dir}

    if args.sync:
        for eng in engines:
            res = sync_engine(
                eng,
                dir_map[eng],
                from_remote=args.from_remote,
                allow_tag_override=args.allow_tag_override,
            )
            print(f"[SYNC] {res['engine']}: {res['fork_tag']} ({res['fork_commit'][:12]}) -> {res['synced_count']} files")
        # Immediately self-verify after sync
        errors = check_export_inventory_alignment()
        for eng in engines:
            errors.extend(check_engine(eng, dir_map[eng], verify_git=not args.from_remote))
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        print("[OK] Single-source engine sync verified.")
        return 0

    errors = check_export_inventory_alignment()
    for eng in engines:
        errors.extend(
            check_engine(
                eng,
                dir_map[eng],
                verify_git=args.verify_git,
                from_remote=args.from_remote,
            )
        )
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    for eng in engines:
        spec = ENGINE_SPECS[eng]
        print(
            f"[OK] {eng}: {len(spec['synced_files'])} fork files + {len(spec['local_files'])} local files "
            f"match {spec['fork_tag']} ({spec['fork_commit'][:12]})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
