"""FeynALL Local MCP Server (stdio, with optional full SDK embedding).

Exposes 19 HEP pipeline & compute orchestration tools and 5 read-only resources,
cooperating seamlessly with Wolfram Official Cloud MCP (Tier B) and Local MCP (Tier C).
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Callable, Literal, TypeVar

from pydantic import Field, ValidationError

from feynall_mcp import __version__
from feynall_mcp.conventions import TargetTool, convert_conventions as _convert_conventions
from feynall_mcp.doctor import load_cached_doctor, run_doctor
from feynall_mcp.encoding import (
    has_non_ascii,
    normalize_posix_path,
    validate_identifier,
    validate_workspace_path,
)
from feynall_mcp.jobs import (
    cancel_job as _cancel_job,
    fetch_job_outputs as _fetch_job_outputs,
    get_job_logs as _get_job_logs,
    get_job_record,
    list_jobs,
    lookup_job_workspace,
    lookup_workspace_by_id,
    poll_job_status as _poll_job_status,
    register_workspace_index,
    run_wolfram_eval_quick,
    submit_job as _submit_job,
)
from feynall_mcp.pysecdec_aux import SIGMA_TOLERANCE_MAX, SIGMA_TOLERANCE_MIN, compare_pysecdec_aux_files
from feynall_mcp.profiles import (
    load_global_profiles,
    load_profiles,
    save_global_profiles,
    save_workspace_routing,
    test_profile_connectivity,
)
from feynall_mcp.accel.cnickel import UNTRUSTED_DATA_NOTICE
from feynall_mcp.accel.pak_canon import (
    MICacheStore,
    SubTropicaLibraryIndex,
    canonicalize_family_integrals,
)
from feynall_mcp.accel.parallel_orchestrator import TelemetryStore
from feynall_mcp.accel.polymake_daemon import manage_daemon as _manage_daemon
from feynall_mcp.accel.upstream_forks import (
    AccelMode,
    EngineName,
    ForkChannel,
    configure_accel as _configure_accel,
    get_accel_status as _get_accel_status,
    install_fork as _install_fork,
    switch_fork as _switch_fork,
)

# Strictly reserve stdout for JSON-RPC stdio frames; send server logs to stderr only.
logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="[feynall-mcp] %(levelname)s %(message)s")
logger = logging.getLogger("feynall_mcp")

# Concise <= 512-char server-level routing instructions (critical for Codex/Claude/Antigravity auto-routing)
SERVER_INSTRUCTIONS = (
    "FeynALL Tier-A HEP MCP: FeynRules, FeynArts, FeynCalc, Kira/FIRE7/Blade, SubTropica, AMFlow, "
    "WSL2/SSH/Slurm async jobs, conventions, verification, and 10x accel (pak_canonicalize -> mi_cache_lookup -> "
    "daemon_manage warm polymake -> accel_profile). Never block on long runs: use submit_job+job_status+job_fetch_outputs. "
    "Wolfram Cloud MCP (Tier B): WL docs/fast stateless MZV checks only (never local HEP). "
    "Wolfram Local MCP (Tier C, Mma 15+): .nb I/O or linting only."
)

assert len(SERVER_INSTRUCTIONS) <= 512, f"SERVER_INSTRUCTIONS too long: {len(SERVER_INSTRUCTIONS)}"

# Pipeline scripts call these functions directly. Collect handlers without
# importing the MCP transport or generating its schemas until it is used.
_Handler = TypeVar("_Handler", bound=Callable[..., Any])
_tools: list[Callable[..., Any]] = []
_tool_annotations: dict[str, dict[str, bool]] = {}
_resources: dict[str, Callable[..., str]] = {}


def _tool(
    handler: _Handler | None = None,
    *,
    read_only: bool = False,
    destructive: bool = False,
    idempotent: bool = False,
    open_world: bool = False,
) -> Any:
    def register(fn: _Handler) -> _Handler:
        _tools.append(fn)
        _tool_annotations[fn.__name__] = {
            "readOnlyHint": bool(read_only),
            "destructiveHint": bool(destructive),
            "idempotentHint": bool(idempotent),
            "openWorldHint": bool(open_world),
        }
        return fn

    if handler is not None:
        return register(handler)
    return register


def _resource(uri: str) -> Callable[[_Handler], _Handler]:
    def register(handler: _Handler) -> _Handler:
        _resources[uri] = handler
        return handler

    return register


_STAGE_DIRS = (
    "01_model",
    "02_diagrams",
    "03_amplitude",
    "04_ibp",
    "05_analytic",
    "05_numeric",
    "06_report",
)


# ---------------------------------------------------------------------------
# Group A: Synchronous Fast Tools (10 tools)
# ---------------------------------------------------------------------------


@_tool(open_world=True)
def env_doctor(
    mode: Literal["quick", "verify"] = "quick",
    profile: str | None = None,
    install_wsl_shims: bool = False,
    workspace_dir: str | None = None,
    verify_blade: bool = False,
) -> dict[str, Any]:
    """Inspect local OS, Wolfram kernels, HEP packages, Apple Silicon Kira safety, WSL2 and remote profiles.

    With mode="verify", set verify_blade=True to run a trusted Blade installation on two one-loop
    bubble identities (up to 120 seconds). Otherwise Blade discovery checks installation files only.
    """
    return run_doctor(
        mode=mode,
        profile=profile,
        install_wsl_shims=install_wsl_shims,
        workspace_dir=workspace_dir,
        verify_blade=verify_blade,
    )


@_tool(open_world=True)
def profile_manage(
    action: Literal["list", "show", "set_routing", "upsert", "test"],
    profile_name: str | None = None,
    stage_routing: dict[str, str] | None = None,
    profile_config: dict[str, Any] | None = None,
    workspace_dir: str | None = None,
    scope: Literal["workspace", "global"] = "workspace",
) -> dict[str, Any]:
    """List, inspect, update, or test compute profiles (local, wsl2, ssh, slurm) and per-stage routing."""
    if action in ("upsert", "set_routing"):
        if scope == "workspace" and (not workspace_dir or not Path(workspace_dir).expanduser().is_dir()):
            raise ValueError("An existing workspace_dir is required for scope='workspace'")
        cfg = load_global_profiles() if scope == "global" else {}
    else:
        cfg = load_profiles(workspace_dir if scope == "workspace" else None)

    if action == "list":
        return {
            "default_profile": cfg["default_profile"],
            "active_routing": cfg["stage_routing"],
            "profiles": {k: {"type": v.get("type", "local"), "host": v.get("host"), "distro": v.get("distro")} for k, v in cfg["profiles"].items()},
        }

    if action == "show":
        if not profile_name or profile_name not in cfg["profiles"]:
            raise ValueError(f"Profile {profile_name!r} not found. Available: {sorted(cfg['profiles'])}")
        return {"profile_name": profile_name, "config": cfg["profiles"][profile_name], "active_routing": cfg["stage_routing"]}

    if action == "set_routing":
        if not stage_routing:
            raise ValueError("stage_routing dict is required for action='set_routing'")
        if scope == "workspace" and workspace_dir:
            path = save_workspace_routing(workspace_dir, stage_routing)
            updated = load_profiles(workspace_dir)
            return {"saved_to": normalize_posix_path(path), "active_routing": updated["stage_routing"]}
        for st, pf in stage_routing.items():
            validate_identifier(st, "stage")
            validate_identifier(pf, "profile")
            cfg.setdefault("stage_routing", {})[st] = pf
        path = save_global_profiles(cfg)
        return {"saved_to": normalize_posix_path(path), "active_routing": load_profiles()["stage_routing"]}

    if action == "upsert":
        if not profile_name or not profile_config:
            raise ValueError("profile_name and profile_config are required for action='upsert'")
        validate_identifier(profile_name, "profile_name")
        if scope == "workspace":
            path = save_workspace_routing(workspace_dir, {}, profiles={profile_name: profile_config})
            cfg = load_profiles(workspace_dir)
        else:
            cfg.setdefault("profiles", {})[profile_name] = profile_config
            path = save_global_profiles(cfg)
            cfg = load_profiles()
        return {"saved_to": normalize_posix_path(path), "profile_name": profile_name, "profiles": sorted(cfg["profiles"])}

    if action == "test":
        target = profile_name or cfg["default_profile"]
        if target not in cfg["profiles"]:
            raise ValueError(f"Profile {target!r} not found.")
        return {"test_result": test_profile_connectivity(target, cfg["profiles"][target])}

    raise ValueError(f"Unsupported action: {action!r}")


@_tool
def project_manage(
    action: Literal["init", "inspect"],
    workspace_dir: str,
    name: str | None = None,
    conventions: dict[str, Any] | None = None,
    external_readonly_inputs: list[str] | None = None,
) -> dict[str, Any]:
    """Initialize or inspect a 6-stage FeynALL calculation workspace (01_model/..06_report/ + project.json)."""
    ws = Path(workspace_dir).expanduser().resolve()
    proj_file = ws / "project.json"

    if action == "init":
        ws.mkdir(parents=True, exist_ok=True)
        for sub in _STAGE_DIRS:
            (ws / sub).mkdir(parents=True, exist_ok=True)
        (ws / ".feynall").mkdir(parents=True, exist_ok=True)

        from feynall_mcp.schemas import ConventionsSpec, ProjectSpec

        conv_obj = ConventionsSpec(**(conventions or {}))
        proj_name = name or ws.name or "feynall_project"
        spec = ProjectSpec(
            project_name=proj_name,
            workspace_root=normalize_posix_path(ws),
            conventions=conv_obj,
            external_readonly_inputs=[normalize_posix_path(p) for p in (external_readonly_inputs or [])],
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        proj_file.write_text(spec.model_dump_json(indent=2) + "\n", encoding="utf-8")
        ws_id = "".join(ch if ch.isalnum() or ch in "_-." else "_" for ch in proj_name).strip("_") or "workspace"
        register_workspace_index(ws_id, ws)
    elif action == "inspect":
        if not ws.exists():
            raise FileNotFoundError(f"Workspace directory does not exist: {ws}")
    else:
        raise ValueError(f"Unsupported action: {action!r}")

    proj_data = json.loads(proj_file.read_text(encoding="utf-8")) if proj_file.exists() else {}
    stages_status: dict[str, Any] = {}
    artifacts_index: list[str] = []
    for sub in _STAGE_DIRS:
        sd = ws / sub
        files = sorted(normalize_posix_path(p.relative_to(ws)) for p in sd.rglob("*") if p.is_file()) if sd.exists() else []
        stages_status[sub] = {"exists": sd.exists(), "file_count": len(files), "files": files[:20]}
        artifacts_index.extend(files[:20])

    return {
        "project_json_path": normalize_posix_path(proj_file),
        "project": proj_data,
        "unicode_path_mode": has_non_ascii(str(ws)),
        "stages_status": stages_status,
        "artifacts_index": artifacts_index,
        "recent_jobs": list_jobs(ws, limit=10) if (ws / ".feynall" / "jobs.db").exists() else [],
    }


@_tool(read_only=True, idempotent=True)
def spec_validate(
    schema_type: Literal[
        "project",
        "model_spec",
        "diagrams_manifest",
        "amplitude_family",
        "ibp_reduction",
        "master_integrals",
        "master_integrals_analytic",
        "master_integrals_numeric",
        "verification",
        "verification_report",
        "benchmark",
        "process_pipeline",
        "process_result",
    ],
    path: str,
    workspace_dir: str | None = None,
) -> dict[str, Any]:
    """Validate a pipeline JSON contract against strict Pydantic v2 schemas and physics cardinality checks."""
    target = Path(path)
    if workspace_dir:
        target = validate_workspace_path(target, workspace_dir, write=False)
    else:
        target = target.expanduser().resolve()

    if not target.exists():
        return {"valid": False, "errors": [f"File not found: {target}"], "warnings": [], "normalized_summary": {}}

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"valid": False, "errors": [f"Invalid JSON: {exc}"], "warnings": [], "normalized_summary": {}}

    from feynall_mcp.schemas import SCHEMA_REGISTRY

    model_cls = SCHEMA_REGISTRY[schema_type]
    try:
        validated = model_cls.model_validate(raw)
    except ValidationError as exc:
        errs = [f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors()]
        return {"valid": False, "errors": errs, "warnings": [], "normalized_summary": {}}

    warnings: list[str] = []
    if schema_type == "amplitude_family":
        for fam in validated.families:  # type: ignore[attr-defined]
            n_l = len(fam.loops)
            # Same convention as feyncalc_auto_family.wl.j2: a conservation rule only removes an
            # external momentum when its LHS is one of the listed external momenta.
            cons_lhs = {str(rule).split("->", 1)[0].strip() for rule in fam.conservation if "->" in str(rule)}
            n_e = len([e for e in fam.external_momenta if str(e).strip() not in cons_lhs])
            expected_complete = n_l * (n_l + 1) // 2 + n_l * n_e
            if len(fam.propagators_wl) != expected_complete:
                warnings.append(
                    f"Family {fam.family_id!r} has {len(fam.propagators_wl)} propagators "
                    f"(complete basis for L={n_l}, E={n_e} has N={expected_complete})."
                )

    return {
        "valid": True,
        "schema_type": schema_type,
        "errors": [],
        "warnings": warnings,
        "normalized_summary": validated.model_dump(exclude_none=True),
    }


@_tool(read_only=True, idempotent=True)
def convert_conventions(
    family_spec_path: str,
    source_tool: str,
    target_tool: TargetTool,
    integrals: list[list[int]],
    workspace_dir: str | None = None,
    target_max_eps_order: int = 0,
    headroom: int = 2,
    numeric_point: dict[str, int | float | str] | None = None,
    precision_digits: int = 30,
    apply_universal_sign: bool = True,
    apply_msbar_factor: bool = True,
) -> dict[str, Any]:
    """Deterministically translate integral families, signs, CenterDot syntax, AMFlow epsorder, and measure factors."""
    spec_p = Path(family_spec_path)
    if workspace_dir:
        spec_p = validate_workspace_path(spec_p, workspace_dir, write=False)
    else:
        spec_p = spec_p.expanduser().resolve()

    raw = json.loads(spec_p.read_text(encoding="utf-8"))
    if "families" in raw and raw["families"]:
        family = raw["families"][0]
    elif "physics" in raw:
        phys = raw["physics"]
        family = {
            "family_id": phys.get("family_id", raw.get("id", "fam1")),
            "loops": phys["loops"],
            "external_momenta": phys.get("external_momenta", []),
            "conservation": phys.get("conservation", []),
            "kinematics_wl": phys.get("kinematics_wl", []),
            "mass_dimensions": phys.get("mass_dimensions", {}),
            "propagators_wl": phys["propagators_wl"],
            "feynman_prescriptions": phys.get("prescriptions"),
            "cut_vector": phys.get("cut_vector"),
        }
    else:
        family = raw

    return _convert_conventions(
        family=family,
        source_tool=source_tool,
        target_tool=target_tool,
        integrals=integrals,
        target_max_eps_order=target_max_eps_order,
        headroom=headroom,
        numeric_point=numeric_point,
        precision_digits=precision_digits,
        apply_universal_sign=apply_universal_sign,
        apply_msbar_factor=apply_msbar_factor,
    )


@_tool
def generate_script(
    stage: Literal[
        "feynrules",
        "feynarts",
        "feyncalc",
        "feyncalc_auto",
        "ibp_kira",
        "ibp_fire",
        "ibp_blade",
        "subtropica",
        "amflow",
        "amflow_cpp",
        "pysecdec_aux",
        "assemble",
        "physics_invariants",
    ],
    workspace_dir: str,
    spec_path: str,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate clean, ASCII-safe, human-reproducible .wl / YAML / Python scripts for a FeynALL pipeline stage.

    Common options keys:
      - target_workspace_root (str): Override embedded output paths for cross-OS script generation (escaped via Wolfram \\:XXXX).
      - output_filename (str): Custom generated script filename inside the stage folder.
      - integrals (list[list[int]]): Override target integral index vectors.
      - subtropica: order (int), dimension (D0 - 2*eps), subtropica_dir (str), polymake_path (str), method_polys_and_pairs ("Standard"|"Geometric"), apply_universal_sign (bool), use_hyperflint (bool, default false).
        integrator="HyperFORM" opts into a separately installed HyperFORM and FORM 5 on the worker.
      - feyncalc: amp_file, incoming_momenta, outgoing_momenta, fa_rules_wl, projector_wl. Supply a complete ordered propagator basis.
        load_feynhelpers (bool, default false; also feyncalc_auto): also load FeynHelpers (PaXEvaluate/LToolsEvaluate/FerSolve)
        wired to the Fermat/LoopTools installed by setup_deps.sh --with-extras. Off by default to keep FeynCalc start-up fast.
      - amflow: dimension (D0 - 2*eps), numeric_point (dict[str, int|float|str]), precision_digits (int), target_max_eps_order (int), de_solver ("MMA" for source-only or remote installs, "CPP" auto-selected for local solver binaries; explicit override supported), amflow_dir (str), threads (int), apply_msbar_factor (bool), ibp_reducer ("Blade"|"Kira"|"FiniteFlow+LiteRed"|"FIRE+LiteRed"), blade_dir (worker directory containing Blade.wl and install.m).
      - amflow_cpp (optional Wolfram-free Stage 5 backend via external MIT amflow-cpp): dimension (D0 - 2*eps), numeric_point (real rational/decimal scalars only), precision_digits (int), target_max_eps_order (int), threads (int), apply_msbar_factor (bool), amflow_cli (str), kira_executable (str), fermat_executable (str). Quadratic uncut +i0 propagators only; emits a standalone Python driver + request JSON producing canonical 05_numeric/master_integrals_numeric.json.
      - ibp_blade: blade_dir (worker path), threads (int), blade_prescriptions (one integer per propagator, distinct from AMFlow loop prescriptions),
        scaleless_zero_integrals (index vectors rechecked by Pak/Lee before omission from the reduction).
      - ibp_kira: r (int), s (int), threads (int), symbol_to_replace_by_one (str).
      - pysecdec_aux (optional auxiliary cross-check, AMFlow-only masters ONLY): amflow_only (dict id -> reason, reasons:
        nolr|elliptic|physicalpoint|subtropica_failed|early_route_to_amflow; required, otherwise nothing is generated),
        numeric_path, analytic_path (masters with an analytic result are refused unless reason is physicalpoint),
        numeric_point (defaults to the AMFlow file kin_point), epsrel (1e-4), timeout_sec (1800), threads (4),
        contour_deformation ("auto"|bool). Returns applicable=False and writes nothing when no master qualifies.
        Run the script with the pySecDec interpreter (submit_job does this), then call compare_pysecdec_aux.
      - physics_invariants: gauge_xi (dict: expression_wl|expression_file, json_key, symbols, test_points, kinematics_wl) and/or
        ward (dict: expression_wl|expression_file, json_key, momentum, index, momentum_replacements, kinematics_wl, transverse_drops);
        writes 06_report/physics_invariants.json (checked by export_report; failed or stale invariants block PASS).
    """
    from feynall_mcp.templates import generate_stage_scripts

    return generate_stage_scripts(
        stage=stage,
        workspace_dir=workspace_dir,
        spec_path=spec_path,
        options=options,
    )


@_tool(destructive=True, open_world=True)
def wolfram_eval_quick(
    workspace_dir: str,
    code: str | None = None,
    script_path: str | None = None,
    profile: str | None = None,
    timeout_sec: int = 30,
) -> dict[str, Any]:
    """Run a bounded (<=60s) Wolfram Language snippet or script locally and save the reproducible .wl file."""
    return run_wolfram_eval_quick(
        workspace_dir=workspace_dir,
        code=code,
        script_path=script_path,
        profile=profile,
        timeout_sec=timeout_sec,
    )


@_tool
def compare_numeric(
    analytic_path: str,
    numeric_path: str,
    kin_point: dict[str, float | str] | None = None,
    target_digits: int = 15,
    measure_ratio: str | None = None,
    workspace_dir: str | None = None,
) -> dict[str, Any]:
    """Compare analytic epsilon-series (SubTropica/closed form) vs numerical series (AMFlow) order-by-order using mpmath.

    If measure_ratio is provided (e.g. "-1", "exp(EulerGamma*eps)", "-exp(2*EulerGamma*eps)"),
    it multiplies the numeric series before comparison: `numeric(eps) * measure_ratio(eps) == analytic(eps)`.
    """
    from feynall_mcp.verifier import compare_numeric_files

    return compare_numeric_files(
        analytic_path=analytic_path,
        numeric_path=numeric_path,
        kin_point=kin_point,
        target_digits=target_digits,
        measure_ratio=measure_ratio,
        workspace_dir=workspace_dir,
    )


@_tool
def compare_pysecdec_aux(
    workspace_dir: str,
    numeric_path: str | None = None,
    pysecdec_path: str | None = None,
    sigma_tolerance: Annotated[float, Field(strict=True, ge=SIGMA_TOLERANCE_MIN, le=SIGMA_TOLERANCE_MAX)] = 5.0,
) -> dict[str, Any]:
    """Auxiliary AMFlow-vs-pySecDec check for AMFlow-only masters (no analytic result); writes 06_report/pysecdec_aux_report.json.

    Verdict per eps order uses pySecDec's error estimate: consistent if |diff| <= sigma_tolerance*sigma, inconclusive if
    pySecDec's error exceeds 10% of the value, inconsistent otherwise. sigma_tolerance must lie in [1, 10]. Never certifies
    PASS; 'inconsistent' or 'stale' (report no longer bound to the current AMFlow/pySecDec files) blocks PASS.
    """
    return compare_pysecdec_aux_files(
        workspace_dir=workspace_dir,
        numeric_path=numeric_path,
        pysecdec_path=pysecdec_path,
        sigma_tolerance=sigma_tolerance,
    )


@_tool
def export_report(
    workspace_dir: str,
    formats: list[Literal["latex", "markdown", "mathematica_bundle"]] | None = None,
    include_diagrams: bool = True,
) -> dict[str, Any]:
    """Compile verified analytic/numeric results and reproducible scripts into LaTeX, Markdown, and Mathematica bundle."""
    from feynall_mcp.verifier import export_calculation_report

    return export_calculation_report(
        workspace_dir=workspace_dir,
        formats=formats or ["latex", "markdown", "mathematica_bundle"],
        include_diagrams=include_diagrams,
    )


# ---------------------------------------------------------------------------
# Group B: Asynchronous Compute Job Tools (5 tools)
# ---------------------------------------------------------------------------


@_tool(destructive=True, open_world=True)
def submit_job(
    workspace_dir: str,
    stage: str,
    entry_script_or_config: str,
    profile: str | None = None,
    resources: dict[str, Any] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Stage inputs to ASCII local/WSL2/SSH/Slurm scratch, launch detached compute job, and return job_id immediately."""
    return _submit_job(
        workspace_dir=workspace_dir,
        stage=stage,
        entry_script_or_config=entry_script_or_config,
        profile=profile,
        resources=resources,
        dry_run=dry_run,
    )


@_tool(open_world=True)
def job_status(
    workspace_dir: str,
    job_id: str,
    wait_seconds: int = 0,
) -> dict[str, Any]:
    """Check status & parsed progress of an async job (optional short-poll capped at 25s; never hangs)."""
    return _poll_job_status(workspace_dir=workspace_dir, job_id=job_id, wait_seconds=wait_seconds)


@_tool(read_only=True, idempotent=True, open_world=True)
def job_logs(
    workspace_dir: str,
    job_id: str,
    stream: Literal["stdout", "stderr", "tool"] = "stdout",
    tail_lines: int = 80,
) -> dict[str, Any]:
    """Read bounded tail of stdout, stderr, or tool-specific logs for a local, WSL2, or remote job."""
    return _get_job_logs(workspace_dir=workspace_dir, job_id=job_id, stream=stream, tail_lines=tail_lines)


@_tool(open_world=True)
def job_fetch_outputs(
    workspace_dir: str,
    job_id: str,
    include_scratch: bool = False,
) -> dict[str, Any]:
    """Pull completed outputs from staged/remote scratch into the local workspace and verify checksums."""
    return _fetch_job_outputs(workspace_dir=workspace_dir, job_id=job_id, include_scratch=include_scratch)


@_tool(destructive=True, open_world=True)
def job_cancel(
    workspace_dir: str,
    job_id: str,
) -> dict[str, Any]:
    """Cleanly cancel a running or queued local, WSL2, SSH, or Slurm job."""
    return _cancel_job(workspace_dir=workspace_dir, job_id=job_id)


# ---------------------------------------------------------------------------
# Group C: Phase-2 Acceleration & Cache Tools (4 tools)
# ---------------------------------------------------------------------------


def _load_family_list(spec_path: str, workspace_dir: str | None = None) -> list[dict[str, Any]]:
    p = Path(spec_path)
    p = validate_workspace_path(p, workspace_dir, write=False) if workspace_dir else p.expanduser().resolve()
    raw = json.loads(p.read_text(encoding="utf-8"))
    if "families" in raw and isinstance(raw["families"], list):
        return raw["families"]
    if "physics" in raw:
        phys = raw["physics"]
        return [
            {
                "family_id": phys.get("family_id", raw.get("id", "fam1")),
                "loops": phys["loops"],
                "external_momenta": phys.get("external_momenta", []),
                "conservation": phys.get("conservation", []),
                "kinematics_wl": phys.get("kinematics_wl", []),
                "propagators_wl": phys["propagators_wl"],
                "cut_vector": phys.get("cut_vector"),
                "feynman_prescriptions": phys.get("feynman_prescriptions", phys.get("prescriptions")),
            }
        ]
    return [raw]


@_tool(read_only=True, idempotent=True)
def pak_canonicalize(
    family_spec_path: str,
    integrals: list[list[int]],
    workspace_dir: str | None = None,
    deduplicate_across_families: bool = False,
    conventions_key: str = "metric=+---|d=4-2*eps|measure=msbar",
) -> dict[str, Any]:
    """Compute exact Symanzik (U,F), prune Lee scaleless zeros, and deduplicate integrals via Alexey Pak canonicalization."""
    families = _load_family_list(family_spec_path, workspace_dir)
    if not deduplicate_across_families or len(families) == 1:
        return canonicalize_family_integrals(families[0], integrals, conventions_key=conventions_key)

    per_family = [canonicalize_family_integrals(fam, integrals, conventions_key=conventions_key) for fam in families]
    seen_hashes: dict[str, dict[str, Any]] = {}
    scaleless: list[dict[str, Any]] = []
    for pf in per_family:
        scaleless.extend({"family_id": pf["family_id"], **z} for z in pf["scaleless_zeros"])
        for rep in pf["unique_representatives"]:
            seen_hashes.setdefault(rep["pak_integral_hash"], {"family_id": pf["family_id"], **rep})
    return {
        "families_checked": [pf["family_id"] for pf in per_family],
        "unique_count": len(seen_hashes),
        "scaleless_count": len(scaleless),
        "unique_representatives": list(seen_hashes.values()),
        "scaleless_zeros": scaleless,
        "per_family": per_family,
    }


@_tool
def mi_cache_lookup(
    action: Literal["lookup", "store", "stats", "index_library"],
    pak_hashes: list[str] | None = None,
    cni_keys: list[str] | None = None,
    entry: dict[str, Any] | None = None,
    subtropica_dir: str | None = None,
    min_eps_order: int | None = None,
    force_reindex: bool = False,
    graph_edges: list[Any] | None = None,
    graph_nodes: list[Any] | None = None,
    cni: str | None = None,
    library_query: str | None = None,
    subtropica_root: str | None = None,
) -> dict[str, Any]:
    """Query or update the master-integral SQLite cache and local SubTropica v1/v2 library index.

    Supports Pak hashes, direct ``cni`` / ``cni_keys``, zero-kernel graph canonicalization
    (``graph_edges`` + ``graph_nodes`` -> ``CNickelIndex``), and keyword ``library_query``.
    """
    target_root = subtropica_root or subtropica_dir

    if action == "stats":
        return {"mi_cache": MICacheStore().stats(), "subtropica_library": SubTropicaLibraryIndex().stats()}

    if action == "store":
        if not entry or "pak_integral_hash" not in entry:
            raise ValueError("entry dict containing 'pak_integral_hash' is required for action='store'")
        return MICacheStore().store(entry)

    if action == "index_library":
        target_dir = target_root
        if not target_dir:
            st_info = _get_accel_status()["resolved_paths"]["subtropica"]
            target_dir = st_info.get("path")
        if not target_dir:
            raise ValueError("subtropica_dir or subtropica_root is required (or install/register SubTropica via accel_profile)")
        return SubTropicaLibraryIndex().build_index(target_dir, force=force_reindex)

    if action == "lookup":
        mi_hits = MICacheStore().lookup(pak_hashes, min_eps_order=min_eps_order) if pak_hashes else {}
        lib_hits: dict[str, Any] = {}
        elliptic_routes: list[str] = []
        out: dict[str, Any] = {
            "mi_cache_hits": mi_hits,
            "library_hits": lib_hits,
            "elliptic_early_routes": elliptic_routes,
            "hit_count": len(mi_hits),
        }
        all_cni_keys = list(cni_keys or [])
        if cni is not None:
            all_cni_keys.append(cni)
        if not (target_root or all_cni_keys) and graph_edges is None and graph_nodes is None and library_query is None:
            return out

        lib_idx = SubTropicaLibraryIndex()
        if target_root:
            lib_idx.build_index(target_root, force=force_reindex)

        for key_cni, hit in lib_idx.lookup_cnis(all_cni_keys).items():
            if hit.get("early_route_to_amflow"):
                elliptic_routes.append(key_cni)
            order = hit.get("max_eps_order")
            if min_eps_order is None or (hit.get("has_results") and order is not None and order >= min_eps_order):
                lib_hits[key_cni] = hit

        if graph_edges is not None or graph_nodes is not None:
            if graph_edges is None or graph_nodes is None:
                raise ValueError("Both graph_edges and graph_nodes are required for graph lookup (use graph_nodes=[] for vacuum)")
            graph_res = lib_idx.lookup_graph(graph_edges, graph_nodes, load_compressed_results=True)
            g_cni = graph_res["cni"]
            out["computed_cni"] = g_cni
            out["graph_lookup"] = graph_res
            if graph_res.get("match") == "exact" and isinstance(graph_res.get("entry"), dict):
                g_entry = graph_res["entry"]
                if g_entry.get("early_route_to_amflow") and g_cni not in elliptic_routes:
                    elliptic_routes.append(g_cni)
                g_order = g_entry.get("max_eps_order")
                if min_eps_order is None or (g_entry.get("has_results") and g_order is not None and g_order >= min_eps_order):
                    lib_hits.setdefault(g_cni, g_entry)

        if library_query is not None:
            out["library_search"] = lib_idx.search(query=library_query, load_compressed_results=False)

        if all_cni_keys or graph_edges is not None or library_query is not None or lib_hits:
            out["untrusted_data_notice"] = UNTRUSTED_DATA_NOTICE

        out["hit_count"] = len(mi_hits) + len(lib_hits)
        return out

    raise ValueError(f"Unsupported mi_cache_lookup action: {action!r}")


@_tool
def daemon_manage(
    action: Literal["status", "start", "stop", "restart", "benchmark", "install_shim"],
    daemon: Literal["polymake"] = "polymake",
    workers: int = 2,
    transport: Literal["unix", "tcp"] = "unix",
    wsl_distro: str | None = None,
    backend: Literal["auto", "polymake", "perl_mock"] = "auto",
) -> dict[str, Any]:
    """Manage the persistent warm polymake worker daemon, SQLite tropical cache, drop-in shim, and cold-vs-warm benchmark."""
    return _manage_daemon(
        action=action,
        daemon=daemon,
        workers=workers,
        transport=transport,
        wsl_distro=wsl_distro,
        backend=backend,
    )


@_tool(open_world=True)
def accel_profile(
    action: Literal["status", "configure", "install_fork", "switch_fork", "telemetry"],
    mode: AccelMode | None = None,
    overrides: dict[str, Any] | None = None,
    engine: EngineName | None = None,
    channel: ForkChannel = "feynall-fast",
    subtropica_channel: ForkChannel | None = None,
    amflow_channel: ForkChannel | None = None,
    local_source_path: str | None = None,
    commit_pin: str | None = None,
    dry_run: bool = False,
    benchmark_id: str | None = None,
    workspace_dir: str | None = None,
) -> dict[str, Any]:
    """Configure Phase-2 acceleration modes, install/switch upstream vs Guns160 fast forks, and inspect speedup telemetry."""
    if action == "status":
        return {
            **_get_accel_status(workspace_dir),
            "mi_cache": MICacheStore().stats(),
            "daemon": _manage_daemon(action="status"),
            "telemetry": TelemetryStore().speedup_summary(benchmark_id),
        }
    if action == "configure":
        return _configure_accel(mode=mode, overrides=overrides, workspace_dir=workspace_dir)
    if action == "install_fork":
        if engine is None:
            raise ValueError("engine ('subtropica' or 'amflow') is required for action='install_fork'")
        return _install_fork(
            engine=engine,
            channel=channel,
            commit_pin=commit_pin,
            local_source_path=local_source_path,
            dry_run=dry_run,
        )
    if action == "switch_fork":
        return _switch_fork(
            subtropica_channel=subtropica_channel,
            amflow_channel=amflow_channel,
            workspace_dir=workspace_dir,
        )
    if action == "telemetry":
        return TelemetryStore().speedup_summary(benchmark_id)
    raise ValueError(f"Unsupported accel_profile action: {action!r}")


# ---------------------------------------------------------------------------
# Read-Only MCP Resources (5 resources: 3 static + 2 templated)
# ---------------------------------------------------------------------------


@_resource("feynall://env/capabilities")
def resource_env_capabilities() -> str:
    """Cached Environment Doctor capabilities and tool readiness report."""
    return json.dumps(load_cached_doctor(), indent=2, ensure_ascii=False)


@_resource("feynall://profiles")
def resource_profiles() -> str:
    """Active FeynALL execution profiles and per-stage routing table."""
    return json.dumps(load_profiles(), indent=2, ensure_ascii=False)


@_resource("feynall://accel/status")
def resource_accel_status() -> str:
    """Live snapshot of Phase-2 acceleration channels, warm polymake daemon, caches, and speedup telemetry."""
    payload = {
        **_get_accel_status(),
        "mi_cache": MICacheStore().stats(),
        "subtropica_library": SubTropicaLibraryIndex().stats(),
        "daemon": _manage_daemon(action="status"),
        "telemetry": TelemetryStore().speedup_summary(),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


@_resource("feynall://workspace/{id}/status")
def resource_workspace_status(id: str) -> str:
    """6-stage pipeline completion dashboard for a registered workspace slug."""
    validate_identifier(id, "workspace_id")
    ws = lookup_workspace_by_id(id)
    if ws is None or not ws.exists():
        return json.dumps({"error": f"Workspace {id!r} not registered. Run project_manage(action='init') first."}, indent=2)
    return json.dumps(project_manage(action="inspect", workspace_dir=str(ws)), indent=2, ensure_ascii=False)


@_resource("feynall://jobs/{job_id}")
def resource_job_metadata(job_id: str) -> str:
    """Live metadata, command preview, and output paths for a tracked compute job."""
    validate_identifier(job_id, "job_id")
    ws = lookup_job_workspace(job_id)
    if ws is None or not ws.exists():
        return json.dumps({"error": f"Job {job_id!r} not found in global registry."}, indent=2)
    rec = get_job_record(ws, job_id)
    return json.dumps(rec, indent=2, ensure_ascii=False)


@cache
def _get_mcp() -> Any:
    try:
        from mcp.server.mcpserver import MCPServer
    except ImportError:  # pragma: no cover - mcp 1.x
        from mcp.server.fastmcp import FastMCP as MCPServer

    try:
        from mcp.types import ToolAnnotations
    except ImportError:  # pragma: no cover
        ToolAnnotations = None  # type: ignore[assignment,misc]

    app = MCPServer(name="feynall", instructions=SERVER_INSTRUCTIONS)
    for handler in _tools:
        hints = _tool_annotations.get(handler.__name__)
        if ToolAnnotations is not None and hints is not None:
            app.tool(annotations=ToolAnnotations(**hints))(handler)
        else:
            app.tool()(handler)
    for uri, handler in _resources.items():
        app.resource(uri, mime_type="application/json")(handler)
    return app


def __getattr__(name: str) -> Any:
    """Keep server.mcp available to SDK clients without loading it for local callers."""
    if name == "mcp":
        return _get_mcp()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def main() -> None:
    """Run FeynALL MCP server over stdio."""
    from feynall_mcp.hyperflint_auto import schedule

    logger.info("Starting feynall-mcp v%s over stdio", __version__)
    schedule()
    from feynall_mcp.stdio import serve

    serve(_tools, _tool_annotations, _resources, SERVER_INSTRUCTIONS)


if __name__ == "__main__":
    main()
