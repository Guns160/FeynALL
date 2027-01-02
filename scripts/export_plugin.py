#!/usr/bin/env python3
"""Export clean platform-specific FeynALL plugin bundles from canonical plugins/feynall/.

Supports:
  - antigravity : dist/antigravity/feynall/ (+ optional ZIP)
  - codex       : dist/codex/feynall/ + dist/codex/.agents/plugins/marketplace.json (+ optional ZIP)
  - claude      : dist/claude/feynall/ + dist/claude/.claude-plugin/marketplace.json (+ Cowork-ready ZIP)
  - all         : builds all three targets
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Iterable

REPO_ROOT = Path(__file__).resolve().parent.parent
CANONICAL_PLUGIN = REPO_ROOT / "plugins" / "feynall"

IGNORE_DIR_NAMES = {
    "__pycache__",
    ".venv",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".feynall",
    ".git",
}
IGNORE_FILE_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini", "desolver", "link"}
IGNORE_SUFFIXES = {".pyc", ".pyo"}

# AMFlow's C++/WSTP executables are platform- and toolchain-specific.  The
# default bundle must remain source-only; users can build them outside exports.
ENGINE_BINARY_NAMES = {"desolver", "link"}
ENGINE_BINARY_SUFFIXES = {".dylib", ".so", ".dll", ".exe"}
PRIVATE_PATH_MARKERS = (
    b"/Users/",
    b"/data/home/",
    b"/private/",
    b"xiao-liu/",
    b"xiao6@",
    rb"\\wsl.localhost\\",
)

SHARED_ITEMS = [
    "README.md",
    "LICENSE",
    "assets",
    "skills",
    "mcp_server",
    "templates",
]

# 只复制发布清单中的源码，避免先将本地二进制或受限积分库写进 ZIP 再报错。
ENGINE_FILES = {
    'subtropica': {'Kernel/init.m', 'SubTropica.wl', 'HyperIntica.wl', 'PolynomialQuotientFF.wl',
                   'mzv.wl', 'LICENSE', 'LICENSE-DATA', 'README.md', 'PATCH_VERSION.json'},
    'amflow': {'AMFlow.m', 'diffeq_solver/DESolver.m', 'LICENSE.md', 'PATCH_VERSION.json',
               'README.md', 'README-upstream.md', 'ibp_interface/FiniteFlow+LiteRed/sup.m',
               *(f'ibp_interface/{adapter}/{file}' for adapter in ('Blade','FIRE+LiteRed','FiniteFlow+LiteRed','Kira')
                 for file in ('install.m', 'interface.m'))},
}

TARGET_SPECIFIC_ITEMS: dict[str, list[str]] = {
    "antigravity": [
        "plugin.json",
        "mcp_config.json",
        "rules",
    ],
    "codex": [
        "plugin.json",
        "mcp.json",
        ".codex-plugin",
        ".mcp.json",
    ],
    "claude": [
        ".claude-plugin",
        ".mcp.json",
        "agents",
    ],
}

TARGET_FORBIDDEN_PATHS: dict[str, list[str]] = {
    "antigravity": [
        ".claude-plugin",
        ".codex-plugin",
        ".mcp.json",
        "mcp.json",
        "agents",
        "bin",
        "CLAUDE.md",
    ],
    "codex": [
        ".claude-plugin",
        "mcp_config.json",
        "rules",
        "agents",
        "bin",
        "CLAUDE.md",
    ],
    "claude": [
        "plugin.json",
        "mcp.json",
        "mcp_config.json",
        ".codex-plugin",
        "rules",
        "bin",
        "CLAUDE.md",
    ],
}


def _ignore_filter(_src: str, names: list[str]) -> set[str]:
    ignored: set[str] = set()
    for name in names:
        if name in IGNORE_DIR_NAMES or name in IGNORE_FILE_NAMES:
            ignored.add(name)
        elif any(name.endswith(suf) for suf in IGNORE_SUFFIXES):
            ignored.add(name)
    return ignored


def _contains_private_path(path: Path) -> bool:
    try:
        data = path.read_bytes()
    except OSError:
        return False
    return any(marker in data for marker in PRIVATE_PATH_MARKERS)


def _bundle_files(plugin_dir: Path) -> list[Path]:
    return sorted(p for p in plugin_dir.rglob("*") if p.is_file())


def _copy_entry(src: Path, dst: Path) -> None:
    if not src.exists():
        return
    if src.is_dir():
        shutil.copytree(src, dst, ignore=_ignore_filter, dirs_exist_ok=True)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _runtime_project(server: Path) -> None:
    """Export only the locked runtime graph, retaining every platform, wheel and hash.

    Resolve nothing at export time. Copy the original package blocks verbatim
    except for the local project's dev/SDK extras. The repo keeps its full lock.
    """
    try:
        import tomllib
    except ImportError:  # Python 3.10 with the development extra
        import tomli as tomllib

    project, lock = server / "pyproject.toml", server / "uv.lock"
    config = project.read_text(encoding="utf-8")
    config = re.sub(r"(?ms)^\[project\.optional-dependencies\]\n.*?(?=^\[)", "", config)
    name = tomllib.loads(config)["project"]["name"]
    data = lock.read_text(encoding="utf-8")
    packages = tomllib.loads(data)["package"]
    header, *blocks = data.split("[[package]]")
    required = {name}
    while True:
        deps = {d["name"] for p in packages if p["name"] in required for d in p.get("dependencies", [])}
        if deps <= required:
            break
        required.update(deps)

    output = [header]
    for pkg, block in zip(packages, blocks, strict=True):
        if pkg["name"] not in required:
            continue
        if pkg["name"] == name:
            block = re.sub(r"(?ms)^\[package\.optional-dependencies\]\n.*?(?=^\[)", "", block)
            block = "".join(line for line in block.splitlines(keepends=True)
                            if "extra == " not in line and not line.startswith("provides-extras ="))
        output.append(block)
    runtime = "[[package]]".join(output).rstrip() + "\n"
    if {p["name"] for p in tomllib.loads(runtime)["package"]} != required:
        raise ValueError("Incomplete runtime lockfile")
    project.write_text(config, encoding="utf-8")
    lock.write_text(runtime, encoding="utf-8")


def _zip_directory(plugin_dir: Path, zip_path: Path) -> Path:
    """Create a deterministic ZIP with a single top-level directory `feynall/`."""
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    parent = plugin_dir.parent
    files = sorted(p for p in plugin_dir.rglob("*") if p.is_file())
    with zipfile.ZipFile(zip_path, "w") as zf:
        for file_path in files:
            arcname = file_path.relative_to(parent).as_posix()
            entry = zipfile.ZipInfo(arcname)  # fixed timestamp independent of checkout time
            entry.create_system = 3
            mode = 0o755 if file_path.stat().st_mode & stat.S_IXUSR else 0o644
            entry.external_attr = (stat.S_IFREG | mode) << 16
            zf.writestr(entry, file_path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return zip_path


def export_target(target: str, out_root: Path, make_zip: bool) -> dict[str, Path]:
    if target not in TARGET_SPECIFIC_ITEMS:
        raise ValueError(f"Unsupported target: {target}")

    version = _load_json(CANONICAL_PLUGIN / "plugin.json")["version"]
    target_dir = out_root / target
    plugin_dst = target_dir / "feynall"
    if target_dir.exists():
        shutil.rmtree(target_dir)
    plugin_dst.mkdir(parents=True, exist_ok=True)

    for rel in SHARED_ITEMS + TARGET_SPECIFIC_ITEMS[target]:
        _copy_entry(CANONICAL_PLUGIN / rel, plugin_dst / rel)
    _runtime_project(plugin_dst / "mcp_server")
    for engine, entries in ENGINE_FILES.items():
        for name in sorted(entries):
            rel = Path('engines') / engine / name
            source = CANONICAL_PLUGIN / rel
            if not source.is_file() or source.is_symlink():
                raise ValueError(f'Missing or linked runtime source: {rel}')
            _copy_entry(source, plugin_dst / rel)
    # 只分发构建脚本，不随导出执行它或复制本机依赖。
    for script in ("build_amflow_blade_macos.sh", "build_hyperflint.sh", "repair_hyperflint.py"):
        source = REPO_ROOT if script == "build_amflow_blade_macos.sh" else CANONICAL_PLUGIN
        _copy_entry(source / "scripts" / script, plugin_dst / "scripts" / script)

    artifacts: dict[str, Path] = {"plugin_dir": plugin_dst}

    if target == "codex":
        mkt = _load_json(REPO_ROOT / ".agents" / "plugins" / "marketplace.json")
        for entry in mkt.get("plugins", []):
            if entry.get("name") == "feynall":
                entry["source"] = {"source": "local", "path": "./feynall"}
        mkt_dst = target_dir / ".agents" / "plugins" / "marketplace.json"
        _write_json(mkt_dst, mkt)
        artifacts["marketplace"] = mkt_dst
    elif target == "claude":
        mkt = _load_json(REPO_ROOT / ".claude-plugin" / "marketplace.json")
        for entry in mkt.get("plugins", []):
            if entry.get("name") == "feynall":
                entry["source"] = "./feynall"
        mkt_dst = target_dir / ".claude-plugin" / "marketplace.json"
        _write_json(mkt_dst, mkt)
        artifacts["marketplace"] = mkt_dst
    elif target == "antigravity":
        agy_index = {"entries": [{"path": "."}]}
        idx_dst = target_dir / ".agents" / "plugins.json"
        _write_json(idx_dst, agy_index)
        artifacts["plugins_index"] = idx_dst

    if make_zip:
        zip_path = target_dir / f"feynall-{target}-v{version}.zip"
        _zip_directory(plugin_dst, zip_path)
        artifacts["zip"] = zip_path

    return artifacts


def verify_target(target: str, artifacts: dict[str, Path]) -> list[str]:
    errors: list[str] = []
    plugin_dir = artifacts["plugin_dir"]

    for forbidden in TARGET_FORBIDDEN_PATHS[target]:
        if (plugin_dir / forbidden).exists():
            errors.append(f"[{target}] Forbidden path present in bundle: {forbidden}")

    required_common = ["README.md", "LICENSE", "assets/icon.png", "skills",
                       "templates/_blade_default.wl", "mcp_server/src/feynall_mcp/blade_check.wl",
                       "mcp_server/src/feynall_mcp/hyperflint_check.wl",
                       "scripts/build_amflow_blade_macos.sh", "scripts/build_hyperflint.sh",
                       "scripts/repair_hyperflint.py", "skills/feynall-run/scripts/masters.py",
                       "skills/feynall-run/scripts/masters.wl", "skills/feynall-run/scripts/local_jobs.py"]
    required_by_target = {
        "antigravity": ["plugin.json", "mcp_config.json", "rules/AGENTS.md"],
        "codex": ["plugin.json", "mcp.json", ".codex-plugin/plugin.json", ".mcp.json"],
        "claude": [".claude-plugin/plugin.json", ".mcp.json", "agents/convention-auditor.md"],
    }

    # Every target must carry the exact source-only MIT engine inventories for
    # both AMFlow and SubTropica, with no platform binaries, no CC BY-NC-SA
    # library-bundled data, and no machine-specific paths leaked from local installs.
    for engine_name, expected_files in ENGINE_FILES.items():
        engine_root = plugin_dir / "engines" / engine_name
        actual_files = (
            {p.relative_to(engine_root).as_posix() for p in _bundle_files(engine_root)}
            if engine_root.exists()
            else set()
        )
        for rel in sorted(expected_files - actual_files):
            errors.append(f"[{target}] Missing engine path: engines/{engine_name}/{rel}")
        for rel in sorted(actual_files - expected_files):
            errors.append(f"[{target}] Unexpected engine path: engines/{engine_name}/{rel}")
        for path in _bundle_files(engine_root) if engine_root.exists() else []:
            if path.name in ENGINE_BINARY_NAMES or path.suffix.lower() in ENGINE_BINARY_SUFFIXES:
                errors.append(f"[{target}] Engine binary must not be exported: {path.relative_to(plugin_dir)}")
            if _contains_private_path(path):
                errors.append(f"[{target}] Private path marker in engine file: {path.relative_to(plugin_dir)}")
    if (plugin_dir / "engines" / "subtropica" / "library-bundled").exists():
        errors.append(f"[{target}] CC BY-NC-SA library-bundled data must not be exported")

    for rel in required_common + required_by_target[target]:
        if not (plugin_dir / rel).exists():
            errors.append(f"[{target}] Missing required path: {rel}")

    if "zip" in artifacts:
        zip_path = artifacts["zip"]
        if not zip_path.exists():
            errors.append(f"[{target}] Expected ZIP missing: {zip_path}")
        else:
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = zf.namelist()
                local = {p.relative_to(plugin_dir.parent).as_posix(): p for p in _bundle_files(plugin_dir)}
                if len(names) != len(local) or set(names) != set(local):
                    errors.append(f"[{target}] ZIP contents do not match the verified directory")
                else:
                    for name, path in local.items():
                        if zf.read(name) != path.read_bytes():
                            errors.append(f"[{target}] ZIP changed payload {name}")
                if any(n.startswith("feynall/bin/") for n in names):
                    errors.append(f"[{target}] ZIP contains forbidden feynall/bin/")
                if any("\\" in n for n in names):
                    errors.append(f"[{target}] ZIP contains backslash entry paths")
                if len(names) > 5000:
                    errors.append(f"[{target}] ZIP exceeds 5000 entries ({len(names)})")

    if target == "codex":
        pjson = _load_json(plugin_dir / "plugin.json")
        mjson = _load_json(plugin_dir / "mcp.json")
        if pjson.get("$schema") != "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json":
            errors.append("[codex] plugin.json must pin Agent Plugins 1.0.0 schema")
        if mjson.get("$schema") != "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json":
            errors.append("[codex] mcp.json must pin Agent Plugins 1.0.0 schema")
        for sname, scfg in mjson.get("mcpServers", {}).items():
            if "extensions" in scfg:
                errors.append(f"[codex] mcp.json server '{sname}' must not have per-server extensions")

    if target == "antigravity":
        rules_file = plugin_dir / "rules" / "AGENTS.md"
        if rules_file.exists() and rules_file.stat().st_size >= 4096:
            errors.append(f"[antigravity] rules/AGENTS.md exceeds 4 KB ({rules_file.stat().st_size} bytes)")
        mcfg = _load_json(plugin_dir / "mcp_config.json")
        if "feynall" not in mcfg.get("mcpServers", {}):
            errors.append("[antigravity] mcp_config.json missing mcpServers.feynall")

    return errors


def build_global_antigravity_mcp_snippet() -> dict:
    mcp_dir = (CANONICAL_PLUGIN / "mcp_server").resolve()
    return {
        "mcpServers": {
            "feynall": {
                "command": "uv",
                "args": [
                    "run",
                    "--directory",
                    mcp_dir.as_posix(),
                    "--locked",
                    "--exact",
                    "feynall-mcp",
                ],
                "env": {
                    "UV_PROJECT_ENVIRONMENT": ".venv",
                    "FEYNALL_CLIENT": "antigravity",
                    "FEYNALL_PLUGIN_ROOT": CANONICAL_PLUGIN.resolve().as_posix(),
                },
            }
        }
    }


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export clean platform-specific FeynALL plugin bundles (Antigravity, Codex, Claude)."
    )
    parser.add_argument(
        "--target",
        choices=["all", "antigravity", "codex", "claude"],
        default="all",
        help="Target platform bundle(s) to export (default: all).",
    )
    parser.add_argument(
        "--out",
        default="dist",
        help="Output directory relative to repo root or absolute path (default: dist).",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify exported bundle layouts, manifests, and ZIP archives.",
    )
    parser.add_argument(
        "--zip",
        action="store_true",
        help="Package exported bundle(s) into single-root ZIP archives.",
    )
    parser.add_argument(
        "--optimize-zip", action="store_true",
        help="Recompress release archives with advancecomp (advzip). Implies --zip and --verify.",
    )
    parser.add_argument(
        "--print-global-antigravity-mcp",
        action="store_true",
        help="Print an absolute-path ~/.gemini/config/mcp_config.json snippet for local Antigravity testing and exit.",
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def main(argv: Iterable[str] | None = None) -> int:
    args = parse_args(argv)

    if args.print_global_antigravity_mcp:
        print(json.dumps(build_global_antigravity_mcp_snippet(), indent=2))
        return 0

    out_root = Path(args.out)
    if not out_root.is_absolute():
        out_root = REPO_ROOT / out_root

    targets = ["antigravity", "codex", "claude"] if args.target == "all" else [args.target]
    all_errors: list[str] = []

    for tgt in targets:
        artifacts = export_target(tgt, out_root, make_zip=args.zip or args.optimize_zip)
        if args.optimize_zip:
            subprocess.run(["advzip", "-z", "-4", "-i", "4", str(artifacts["zip"])], check=True)
        print(f"Exported [{tgt}] -> {artifacts['plugin_dir']}")
        if "marketplace" in artifacts:
            print(f"  marketplace: {artifacts['marketplace']}")
        if "plugins_index" in artifacts:
            print(f"  plugins_index: {artifacts['plugins_index']}")
        if "zip" in artifacts:
            print(f"  zip: {artifacts['zip']}")
        if args.verify or args.optimize_zip:
            errs = verify_target(tgt, artifacts)
            all_errors.extend(errs)

    if all_errors:
        print("Verification FAILED:", file=sys.stderr)
        for err in all_errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    if args.verify or args.optimize_zip:
        print(f"Verification PASSED for targets: {', '.join(targets)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
