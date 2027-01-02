"""Compute profile management (~/.feynall/profiles.yaml + workspace .feynall.json)."""

from __future__ import annotations

import copy
import json
import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any, Literal

import yaml

from feynall_mcp.encoding import (
    resolve_data_dir,
    validate_identifier,
    validate_workspace_path,
)

ProfileType = Literal["local", "wsl2", "ssh", "slurm"]

DEFAULT_STAGE_ROUTING: dict[str, str] = {
    "feynrules": "local",
    "feynarts": "local",
    "feyncalc": "local",
    "ibp": "local",
    "subtropica": "local",
    "amflow": "local",
}


def default_profiles_config() -> dict[str, Any]:
    """Return cross-OS sensible default compute profiles."""
    sys_name = platform.system().lower()
    profiles: dict[str, Any] = {
        "local": {
            "type": "local",
            "wolframscript": "auto",
            "max_threads": max(1, min(os.cpu_count() or 4, 8)),
            "ascii_scratch_root": "auto",
            "tools": {},
        }
    }
    routing = dict(DEFAULT_STAGE_ROUTING)
    if sys_name == "windows":
        profiles["wsl2-ubuntu"] = {
            "type": "wsl2",
            "distro": "Ubuntu",
            "scratch_root": "~/.feynall/runs",
            "tools": {
                "polymake": "/usr/bin/polymake",
                "kira": "kira",
                "fermat": "fer64",
                "fire7": "FIRE7",
            },
        }
        routing["ibp"] = "wsl2-ubuntu"

    return {
        "default_profile": "local",
        "stage_routing": routing,
        "profiles": profiles,
    }


def global_profiles_path(*, data_dir: Path | None = None) -> Path:
    """Path to user-global ~/.feynall/profiles.yaml (or FEYNALL_DATA_DIR/profiles.yaml)."""
    return (data_dir if data_dir is not None else resolve_data_dir()) / "profiles.yaml"


def workspace_config_path(workspace_dir: str | Path) -> Path:
    """Path to optional project-scoped .feynall.json override."""
    return Path(workspace_dir).expanduser().resolve() / ".feynall.json"


def load_global_profiles(*, data_dir: Path | None = None) -> dict[str, Any]:
    """只读取全局文件，写入时不混入默认值或工作区覆盖项。"""
    path = global_profiles_path(data_dir=data_dir)
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}


def load_profiles(workspace_dir: str | Path | None = None, *, data_dir: Path | None = None) -> dict[str, Any]:
    """Load merged global (~/.feynall/profiles.yaml) and optional workspace (.feynall.json) config."""
    cfg = default_profiles_config()

    raw = load_global_profiles(data_dir=data_dir)
    if isinstance(raw, dict):
        if "default_profile" in raw:
            cfg["default_profile"] = raw["default_profile"]
        if isinstance(raw.get("stage_routing"), dict):
            cfg["stage_routing"].update(raw["stage_routing"])
        if isinstance(raw.get("profiles"), dict):
            for name, pdata in raw["profiles"].items():
                if isinstance(pdata, dict):
                    cfg["profiles"][name] = copy.deepcopy(pdata)

    if workspace_dir is not None:
        wpath = workspace_config_path(workspace_dir)
        if wpath.exists():
            raw_ws = json.loads(wpath.read_text(encoding="utf-8"))
            if isinstance(raw_ws, dict):
                if "default_profile" in raw_ws:
                    cfg["default_profile"] = raw_ws["default_profile"]
                if isinstance(raw_ws.get("stage_routing"), dict):
                    cfg["stage_routing"].update(raw_ws["stage_routing"])
                if isinstance(raw_ws.get("profiles"), dict):
                    for name, pdata in raw_ws["profiles"].items():
                        if isinstance(pdata, dict):
                            cfg["profiles"][name] = copy.deepcopy(pdata)

    return cfg


def save_global_profiles(config: dict[str, Any]) -> Path:
    """Persist compute profiles cleanly to global profiles.yaml."""
    gpath = global_profiles_path()
    gpath.parent.mkdir(parents=True, exist_ok=True)
    gpath.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return gpath


def save_workspace_routing(
    workspace_dir: str | Path,
    stage_routing: dict[str, str],
    *,
    default_profile: str | None = None,
    profiles: dict[str, dict[str, Any]] | None = None,
) -> Path:
    """只更新工作区指定的路由或配置，保留其他设置。"""
    ws = Path(workspace_dir).expanduser().resolve()
    wpath = validate_workspace_path(ws / ".feynall.json", ws, write=True)
    existing: dict[str, Any] = {}
    if wpath.exists():
        existing = json.loads(wpath.read_text(encoding="utf-8"))
    if default_profile is not None:
        validate_identifier(default_profile, "default_profile")
        existing["default_profile"] = default_profile
    routing = dict(existing.get("stage_routing", {}))
    for stage, prof in stage_routing.items():
        validate_identifier(stage, "stage")
        validate_identifier(prof, "profile")
        routing[stage] = prof
    if stage_routing:
        existing["stage_routing"] = routing
    if profiles:
        existing.setdefault("profiles", {}).update(profiles)
    wpath.write_text(json.dumps(existing, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return wpath


def resolve_profile_for_stage(
    stage: str,
    *,
    explicit_profile: str | None = None,
    workspace_dir: str | Path | None = None,
) -> tuple[str, dict[str, Any]]:
    """Resolve (profile_name, profile_dict) for a given stage or explicit override."""
    cfg = load_profiles(workspace_dir)
    profiles = cfg["profiles"]
    routing = cfg["stage_routing"]

    # Map granular stages like ibp_kira / ibp_fire / ibp_blade -> ibp
    canonical_stage = "ibp" if stage.startswith("ibp") else stage
    chosen = explicit_profile or routing.get(stage) or routing.get(canonical_stage) or cfg.get("default_profile", "local")

    if chosen not in profiles:
        raise ValueError(f"Profile {chosen!r} not found. Available profiles: {sorted(profiles)}")
    return chosen, copy.deepcopy(profiles[chosen])


def test_profile_connectivity(profile_name: str, profile: dict[str, Any]) -> dict[str, Any]:
    """Safely test connectivity/readiness for local, wsl2, ssh, or slurm profiles."""
    ptype = profile.get("type", "local")
    if ptype == "local":
        return {
            "profile": profile_name,
            "type": "local",
            "ok": True,
            "detail": f"Local host ({platform.system()} {platform.machine()}) ready.",
        }

    if ptype == "wsl2":
        distro = str(profile.get("distro", "Ubuntu"))
        validate_identifier(distro, "wsl_distro")
        if not shutil.which("wsl.exe"):
            return {
                "profile": profile_name,
                "type": "wsl2",
                "ok": False,
                "detail": "wsl.exe not found on PATH (only available on Windows hosts).",
            }
        proc = subprocess.run(
            ["wsl.exe", "-d", distro, "--", "echo", "feynall_wsl_ok"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        ok = proc.returncode == 0 and "feynall_wsl_ok" in proc.stdout
        return {
            "profile": profile_name,
            "type": "wsl2",
            "ok": ok,
            "detail": proc.stdout.strip() if ok else (proc.stderr.strip() or f"exit {proc.returncode}"),
        }

    if ptype in ("ssh", "slurm"):
        host = str(profile.get("host", "")).strip()
        if not host:
            return {"profile": profile_name, "type": ptype, "ok": False, "detail": "Missing 'host' field."}
        validate_identifier(host, "ssh_host")
        ssh_bin = shutil.which("ssh") or shutil.which("ssh.exe")
        if not ssh_bin:
            return {"profile": profile_name, "type": ptype, "ok": False, "detail": "OpenSSH client not found."}
        remote_cmd = "echo feynall_ssh_ok" if ptype == "ssh" else "echo feynall_ssh_ok && sbatch --version"
        proc = subprocess.run(
            [
                ssh_bin,
                "-o",
                "BatchMode=yes",
                "-o",
                "ConnectTimeout=10",
                host,
                remote_cmd,
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        ok = proc.returncode == 0 and "feynall_ssh_ok" in proc.stdout
        return {
            "profile": profile_name,
            "type": ptype,
            "ok": ok,
            "detail": proc.stdout.strip() if ok else (proc.stderr.strip() or f"exit {proc.returncode}"),
        }

    return {"profile": profile_name, "type": ptype, "ok": False, "detail": f"Unknown profile type: {ptype}"}
