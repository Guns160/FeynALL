"""Clean, license-isolated upstream vs FeynALL-fast fork manager (~/.feynall/engines/).

The plugin ships portable MIT runtimes; this manager handles optional external installations:
- Never bundles CC BY-NC-SA 4.0 library-bundled data or platform-specific C++/WSTP binaries into FeynALL
  (only portable MIT Wolfram runtimes live under plugins/feynall/engines/).
- Manages full side-by-side 'upstream' (1.0x baseline) and 'feynall-fast' (Guns160/SubTropica & Guns160/AMFlow
  on single-source branch feynall) external checkouts under ~/.feynall/engines/<engine>/<channel>/ with commit
  pinning, LICENSE verification, optional local C++ builds, and automatic default discovery when installed.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import yaml

from feynall_mcp.encoding import (
    encode_wl_path,
    normalize_posix_path,
    resolve_data_dir,
    validate_identifier,
)

EngineName = Literal["subtropica", "amflow"]
ForkChannel = Literal["upstream", "feynall-fast"]
AccelMode = Literal["baseline", "fast", "max"]

FORK_REGISTRY: dict[str, dict[str, dict[str, Any]]] = {
    "subtropica": {
        "upstream": {
            "repo_url": "https://github.com/SubTropica/SubTropica.git",
            "branch": "main",
            "code_license": "MIT",
            "data_license": "CC BY-NC-SA 4.0 (No ML) — library-bundled/ read-only on user machine",
            "expected_license_files": ["LICENSE", "LICENSE-DATA"],
            "entry_marker": "SubTropica.wl",
        },
        "feynall-fast": {
            "repo_url": "https://github.com/Guns160/SubTropica.git",
            "branch": "feynall",
            "code_license": "MIT",
            "data_license": "CC BY-NC-SA 4.0 (No ML) — preserved verbatim from upstream",
            "expected_license_files": ["LICENSE", "LICENSE-DATA"],
            "entry_marker": "SubTropica.wl",
        },
    },
    "amflow": {
        "upstream": {
            "repo_url": "https://gitlab.com/multiloop-pku/amflow.git",
            "branch": "master",
            "code_license": "MIT",
            "data_license": None,
            "expected_license_files": ["LICENSE.md"],
            "entry_marker": "AMFlow.m",
        },
        "feynall-fast": {
            "repo_url": "https://github.com/Guns160/AMFlow.git",
            "branch": "feynall",
            "code_license": "MIT",
            "data_license": None,
            "expected_license_files": ["LICENSE.md"],
            "entry_marker": "AMFlow.m",
        },
    },
}

ACCEL_MODE_PRESETS: dict[str, dict[str, Any]] = {
    "baseline": {
        "mode": "baseline",
        "pak_dedup": False,
        "mi_cache": False,
        "library_lookup": False,
        "polymake_daemon": False,
        "parallel_fanout": False,
        "speculative_overlap": False,
        "subtropica_channel": "upstream",
        "amflow_channel": "upstream",
    },
    "fast": {
        "mode": "fast",
        "pak_dedup": True,
        "mi_cache": True,
        "library_lookup": True,
        "polymake_daemon": True,
        "parallel_fanout": True,
        "speculative_overlap": True,
        "subtropica_channel": "feynall-fast",
        "amflow_channel": "feynall-fast",
    },
    "max": {
        "mode": "max",
        "pak_dedup": True,
        "mi_cache": True,
        "library_lookup": True,
        "polymake_daemon": True,
        "parallel_fanout": True,
        "speculative_overlap": True,
        "hyperflint_fast_flags": True,
        "amflow_cpp_desolver": True,
        "subtropica_channel": "feynall-fast",
        "amflow_channel": "feynall-fast",
    },
}


def engines_config_path(*, data_dir: Path | None = None) -> Path:
    return (data_dir if data_dir is not None else resolve_data_dir()) / "engines.yaml"


def default_engines_config() -> dict[str, Any]:
    return {
        "accel": copy.deepcopy(ACCEL_MODE_PRESETS["fast"]),
        "installed": {
            "subtropica": {},
            "amflow": {},
        },
    }


def load_engines_config(workspace_dir: str | Path | None = None) -> dict[str, Any]:
    return _read_engines_config(engines_config_path(), workspace_dir)


def _read_engines_config(epath: Path, workspace_dir: str | Path | None) -> dict[str, Any]:
    cfg = default_engines_config()
    if epath.is_file():
        raw = yaml.safe_load(epath.read_text(encoding="utf-8")) or {}
        if isinstance(raw, dict):
            if isinstance(raw.get("accel"), dict):
                cfg["accel"].update(raw["accel"])
            if isinstance(raw.get("installed"), dict):
                for eng in ("subtropica", "amflow"):
                    if isinstance(raw["installed"].get(eng), dict):
                        cfg["installed"][eng].update(raw["installed"][eng])

    if workspace_dir is not None:
        ws_cfg = Path(workspace_dir).expanduser().resolve() / ".feynall.json"
        if ws_cfg.is_file():
            try:
                raw_ws = json.loads(ws_cfg.read_text(encoding="utf-8"))
                if isinstance(raw_ws.get("accel"), dict):
                    cfg["accel"].update(raw_ws["accel"])
            except json.JSONDecodeError:
                pass
    return cfg


def save_engines_config(cfg: dict[str, Any]) -> Path:
    epath = engines_config_path()
    epath.parent.mkdir(parents=True, exist_ok=True)
    epath.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return epath


def verify_engine_checkout(engine: EngineName, checkout_dir: Path) -> dict[str, Any]:
    """Verify entry marker, MIT/data license files, and current git commit SHA."""
    spec = FORK_REGISTRY[engine]["feynall-fast"]
    marker = checkout_dir / spec["entry_marker"]
    missing_licenses = [lf for lf in spec["expected_license_files"] if not (checkout_dir / lf).is_file()]

    commit_sha: str | None = None
    if (checkout_dir / ".git").exists():
        proc = subprocess.run(
            ["git", "-C", str(checkout_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            commit_sha = proc.stdout.strip()

    desolver_bin = None
    if engine == "amflow":
        cand = checkout_dir / "diffeq_solver" / "desolver"
        if cand.is_file():
            desolver_bin = normalize_posix_path(cand)

    return {
        "valid": marker.is_file() and len(missing_licenses) == 0,
        "path": normalize_posix_path(checkout_dir),
        "entry_marker_present": marker.is_file(),
        "missing_licenses": missing_licenses,
        "commit_sha": commit_sha,
        "code_license": spec["code_license"],
        "data_license": spec["data_license"],
        "desolver_bin": desolver_bin,
    }


def install_fork(
    engine: EngineName,
    channel: ForkChannel = "feynall-fast",
    *,
    dest_dir: str | Path | None = None,
    commit_pin: str | None = None,
    local_source_path: str | Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Install or register an upstream or feynall-fast engine checkout under ~/.feynall/engines/."""
    if engine not in FORK_REGISTRY or channel not in FORK_REGISTRY[engine]:
        raise ValueError(f"Unsupported engine/channel: {engine}/{channel}")
    spec = FORK_REGISTRY[engine][channel]
    target_dir = Path(dest_dir).expanduser().resolve() if dest_dir else (resolve_data_dir() / "engines" / engine / channel)

    # Support registering an existing local checkout (offline / developer workflow)
    if local_source_path is not None:
        src = Path(local_source_path).expanduser().resolve()
        ver = verify_engine_checkout(engine, src)
        if not ver["valid"]:
            raise ValueError(f"Invalid {engine} checkout at {src}: {ver}")
        cfg = load_engines_config()
        cfg["installed"][engine][channel] = {
            "path": ver["path"],
            "repo_url": spec["repo_url"],
            "branch": spec["branch"],
            "commit_sha": commit_pin or ver["commit_sha"],
            "desolver_bin": ver["desolver_bin"],
            "registered_at": datetime.now(timezone.utc).isoformat(),
        }
        save_engines_config(cfg)
        return {"installed": True, "engine": engine, "channel": channel, "verification": ver}

    clone_cmd = ["git", "clone", "--depth", "1", "--branch", spec["branch"], spec["repo_url"], str(target_dir)]
    if dry_run:
        return {
            "dry_run": True,
            "engine": engine,
            "channel": channel,
            "target_dir": normalize_posix_path(target_dir),
            "command": clone_cmd,
            "code_license": spec["code_license"],
            "data_license": spec["data_license"],
        }

    target_dir.parent.mkdir(parents=True, exist_ok=True)
    if (target_dir / ".git").exists():
        subprocess.run(["git", "-C", str(target_dir), "fetch", "origin", spec["branch"]], check=True)
        subprocess.run(["git", "-C", str(target_dir), "checkout", commit_pin or f"origin/{spec['branch']}"], check=True)
    else:
        subprocess.run(clone_cmd, check=True)
        if commit_pin:
            subprocess.run(["git", "-C", str(target_dir), "checkout", commit_pin], check=True)

    ver = verify_engine_checkout(engine, target_dir)
    if not ver["valid"]:
        raise RuntimeError(f"Post-clone verification failed for {engine}/{channel}: {ver}")

    cfg = load_engines_config()
    cfg["installed"][engine][channel] = {
        "path": ver["path"],
        "repo_url": spec["repo_url"],
        "branch": spec["branch"],
        "commit_sha": ver["commit_sha"],
        "desolver_bin": ver["desolver_bin"],
        "installed_at": datetime.now(timezone.utc).isoformat(),
    }
    save_engines_config(cfg)
    return {"installed": True, "engine": engine, "channel": channel, "verification": ver}


def switch_fork(
    *,
    subtropica_channel: ForkChannel | None = None,
    amflow_channel: ForkChannel | None = None,
    workspace_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Switch active SubTropica and/or AMFlow fork channels cleanly."""
    cfg = load_engines_config(workspace_dir)
    if subtropica_channel is not None:
        if subtropica_channel not in ("upstream", "feynall-fast"):
            raise ValueError(f"Invalid subtropica_channel: {subtropica_channel!r}")
        cfg["accel"]["subtropica_channel"] = subtropica_channel
    if amflow_channel is not None:
        if amflow_channel not in ("upstream", "feynall-fast"):
            raise ValueError(f"Invalid amflow_channel: {amflow_channel!r}")
        cfg["accel"]["amflow_channel"] = amflow_channel

    if workspace_dir is not None:
        ws_cfg_path = Path(workspace_dir).expanduser().resolve() / ".feynall.json"
        existing: dict[str, Any] = json.loads(ws_cfg_path.read_text(encoding="utf-8")) if ws_cfg_path.is_file() else {}
        existing.setdefault("accel", {}).update(
            {
                "subtropica_channel": cfg["accel"]["subtropica_channel"],
                "amflow_channel": cfg["accel"]["amflow_channel"],
            }
        )
        ws_cfg_path.write_text(json.dumps(existing, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        saved_to = normalize_posix_path(ws_cfg_path)
    else:
        saved_to = normalize_posix_path(save_engines_config(cfg))

    return {
        "saved_to": saved_to,
        "subtropica_channel": cfg["accel"]["subtropica_channel"],
        "amflow_channel": cfg["accel"]["amflow_channel"],
        "resolved_paths": resolve_engine_paths(workspace_dir),
    }


def configure_accel(
    *,
    mode: AccelMode | None = None,
    overrides: dict[str, Any] | None = None,
    workspace_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Configure FeynALL acceleration toggles (baseline / fast / max) globally or per workspace."""
    cfg = load_engines_config(workspace_dir)
    if mode is not None:
        if mode not in ACCEL_MODE_PRESETS:
            raise ValueError(f"Unknown accel mode {mode!r}; expected baseline|fast|max")
        cfg["accel"].update(copy.deepcopy(ACCEL_MODE_PRESETS[mode]))
    if overrides:
        allowed_keys = set(ACCEL_MODE_PRESETS["max"].keys())
        for k, v in overrides.items():
            if k not in allowed_keys:
                raise ValueError(f"Unknown acceleration flag {k!r}")
            cfg["accel"][k] = v

    if workspace_dir is not None:
        ws_cfg_path = Path(workspace_dir).expanduser().resolve() / ".feynall.json"
        existing: dict[str, Any] = json.loads(ws_cfg_path.read_text(encoding="utf-8")) if ws_cfg_path.is_file() else {}
        existing["accel"] = cfg["accel"]
        ws_cfg_path.write_text(json.dumps(existing, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        saved_to = normalize_posix_path(ws_cfg_path)
    else:
        saved_to = normalize_posix_path(save_engines_config(cfg))

    return {"saved_to": saved_to, "accel": cfg["accel"], "resolved_paths": resolve_engine_paths(workspace_dir)}


def _engine_inventory(
    workspace_dir: str | Path | None, *, active_only: bool, selected: EngineName | None = None,
    data_dir: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Resolve registered and setup-script installations without writing engines.yaml."""
    config_path = engines_config_path(data_dir=data_dir)
    cfg = _read_engines_config(config_path, workspace_dir)
    roots = [config_path.parent / "engines"]
    for key in ("FEYNALL_ENGINES_DIR", "FEYNALL_ENGINES_ROOT"):
        extra = os.environ.get(key, "").strip()
        if extra:
            roots.append(Path(extra).expanduser().resolve())
    # Plugin hosts may put state in PLUGIN_DATA while setup_deps.sh installs in HOME.
    roots.append(Path.home() / ".feynall" / "engines")
    roots = list(dict.fromkeys(roots))
    installed: dict[str, Any] = {}
    for engine, channels in FORK_REGISTRY.items():
        if selected is not None and engine != selected:
            continue
        installed[engine] = {}
        for channel, spec in channels.items():
            if active_only and channel != cfg["accel"][f"{engine}_channel"]:
                continue
            record = cfg["installed"][engine].get(channel) or {}
            marker = spec["entry_marker"]
            if record.get("path") and (Path(record["path"]) / marker).is_file():
                path = Path(record["path"])
                record = dict(record)
            else:
                for root in roots:
                    path = root / engine / channel
                    if (path / marker).is_file():
                        break
                else:
                    continue
                record = {"path": normalize_posix_path(path), "commit_sha": None, "auto_discovered": True}
            if engine == "amflow":
                solver = path / "diffeq_solver" / "desolver"
                record["desolver_bin"] = normalize_posix_path(solver) if solver.is_file() else None
            installed[engine][channel] = record
    return cfg, installed


def managed_fast_checkout() -> Path | None:
    """Only maintain setup's default layout, never a workspace override or registered fork."""
    cfg, inventory = _engine_inventory(None, active_only=True, selected="subtropica")
    record = inventory["subtropica"].get("feynall-fast")
    if not record or not record.get("auto_discovered") or cfg["installed"]["subtropica"].get("feynall-fast"):
        return None
    return Path(record["path"])


def resolve_engine_path(engine: EngineName, workspace_dir: str | Path | None = None) -> str | None:
    """Resolve just the requested stage without probing unrelated engines or building load headers."""
    cfg, installed = _engine_inventory(workspace_dir, active_only=True, selected=engine)
    channel = cfg["accel"][f"{engine}_channel"]
    return installed[engine].get(channel, {}).get("path")


def resolve_engine_paths(workspace_dir: str | Path | None = None, *, data_dir: Path | None = None) -> dict[str, Any]:
    """Resolve active SubTropica & AMFlow paths and Mathematica load snippets for generate_script."""
    cfg, installed = _engine_inventory(workspace_dir, active_only=True, data_dir=data_dir)
    return _active_paths(cfg["accel"], installed)


def _active_paths(accel: dict[str, Any], installed: dict[str, Any]) -> dict[str, Any]:
    st_ch = accel["subtropica_channel"]
    amf_ch = accel["amflow_channel"]
    st_rec = installed["subtropica"].get(st_ch)
    amf_rec = installed["amflow"].get(amf_ch)

    st_header = (
        f'PacletDirectoryLoad[{encode_wl_path(st_rec["path"])}]; Needs["SubTropica`"];'
        if st_rec and st_rec.get("path")
        else 'Needs["SubTropica`"];'
    )
    amf_header = (
        f'Get[{encode_wl_path(Path(amf_rec["path"]) / "AMFlow.m")}];'
        if amf_rec and amf_rec.get("path")
        else 'Get["AMFlow.m"];'
    )

    return {
        "subtropica": {
            "channel": st_ch,
            "installed": st_rec is not None,
            "path": st_rec.get("path") if st_rec else None,
            "commit_sha": st_rec.get("commit_sha") if st_rec else None,
            "wl_load_header": st_header,
        },
        "amflow": {
            "channel": amf_ch,
            "installed": amf_rec is not None,
            "path": amf_rec.get("path") if amf_rec else None,
            "commit_sha": amf_rec.get("commit_sha") if amf_rec else None,
            "desolver_bin": amf_rec.get("desolver_bin") if amf_rec else None,
            "wl_load_header": amf_header,
        },
    }


def get_accel_status(workspace_dir: str | Path | None = None) -> dict[str, Any]:
    cfg, installed = _engine_inventory(workspace_dir, active_only=False)
    return {
        "accel": cfg["accel"],
        "fork_registry": FORK_REGISTRY,
        "installed": installed,
        "resolved_paths": _active_paths(cfg["accel"], installed),
    }
