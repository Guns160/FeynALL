"""Deterministic Jinja2 script & config generator targeting plugins/feynall/templates/."""

from __future__ import annotations

import functools
import hashlib
import json
import os
import posixpath
import re
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path, PurePosixPath
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from feynall_mcp.accel.pak_canon import canonicalize_family_integrals
from feynall_mcp.accel.upstream_forks import resolve_engine_path
from feynall_mcp.conventions import (
    _format_wl_numeric_val,
    choose_amflow_recursion_mode,
    compute_amflow_epsorder,
    detect_kinematic_region,
    detect_linear_propagators,
    dimension_base,
    kinematics_to_centerdot,
    qft_to_msbar_factor,
    to_centerdot_expr,
    translate_family_to_kira,
)
from feynall_mcp.encoding import (
    _validate_workspace_member,
    encode_wl_path,
    encode_wl_string,
    has_non_ascii,
    normalize_posix_path,
    resolve_plugin_root,
    validate_identifier,
    wl_family_symbol,
)
from feynall_mcp.nowolfram import (
    AMFLOW_CPP_OUTPUT_NAME,
    AMFLOW_CPP_REQUEST_NAME,
    AMFLOW_CPP_TEMPLATE_NAME,
    build_amflow_cpp_spec,
    build_amflow_cpp_template_context,
)
from feynall_mcp.physics_checks import (
    INVARIANTS_REPORT_NAME,
    INVARIANTS_TEMPLATE_NAME,
    build_invariants_context,
)
from feynall_mcp.pysecdec_aux import (
    PYSECDEC_OUTPUT_NAME,
    PYSECDEC_SUBDIR,
    build_pysecdec_spec,
    select_amflow_only_masters,
)
from feynall_mcp.wl_guard import sanitize_header_comment, validate_wl_math_expr

STAGE_DEFAULT_DIR: dict[str, str] = {
    "feynrules": "01_model",
    "feynarts": "02_diagrams",
    "feyncalc": "03_amplitude",
    "feyncalc_auto": "03_amplitude",
    "ibp_kira": "04_ibp",
    "ibp_fire": "04_ibp",
    "ibp_blade": "04_ibp",
    "subtropica": "05_analytic",
    "amflow": "05_numeric",
    "amflow_cpp": "05_numeric",
    "pysecdec_aux": f"05_numeric/{PYSECDEC_SUBDIR}",
    "assemble": "06_report",
    "physics_invariants": "06_report",
}


def get_templates_dir(override: str | Path | None = None) -> Path:
    """Locate plugins/feynall/templates/ cleanly across Codex, Claude, and local dev."""
    if override is not None:
        return Path(override).expanduser().resolve()
    return resolve_plugin_root() / "templates"


@functools.lru_cache(maxsize=16)
def _jinja_env_cached(templates_dir: str) -> Environment:
    # One Environment per templates dir keeps Jinja's compiled-template cache warm;
    # auto_reload (default True) re-checks mtimes, so edited templates still reload.
    return Environment(
        loader=FileSystemLoader(templates_dir),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,
    )


def _jinja_env(templates_dir: Path) -> Environment:
    return _jinja_env_cached(str(templates_dir))


def render_template(
    template_name: str,
    context: dict[str, Any],
    *,
    templates_dir: str | Path | None = None,
) -> str:
    """Render any named template from plugins/feynall/templates/."""
    tdir = get_templates_dir(templates_dir)
    env = _jinja_env(tdir)
    tmpl = env.get_template(template_name)
    return tmpl.render(**context)


def _extract_primary_family(spec: dict[str, Any]) -> dict[str, Any]:
    family = _primary_family_data(spec)
    if "family_id" in family:
        validate_identifier(family["family_id"], "family_id")
    return family


def _primary_family_data(spec: dict[str, Any]) -> dict[str, Any]:
    if "families" in spec and spec["families"]:
        return spec["families"][0]
    if "physics" in spec:
        phys = spec["physics"]
        return {
            "family_id": phys.get("family_id", spec.get("id", "fam1")),
            "loops": phys.get("loops", ["k1", "k2"]),
            "external_momenta": phys.get("external_momenta", []),
            "conservation": phys.get("conservation", []),
            "kinematics_wl": phys.get("kinematics_wl", []),
            "mass_dimensions": phys.get("mass_dimensions", {}),
            "propagators_wl": phys.get("propagators_wl", []),
            "propagators_centerdot_wl": phys.get("propagators_centerdot_wl"),
            "feynman_prescriptions": phys.get("prescriptions"),
            "cut_vector": phys.get("cut_vector"),
            "amplitude_terms": [],
        }
    return spec


def _extract_target_indices(spec: dict[str, Any], family: dict[str, Any], options: dict[str, Any]) -> list[list[int]]:
    count = len(family.get("propagators_wl", []))
    rows = options.get("integrals")
    if rows is None:
        entries = spec.get("master_integrals") or spec.get("target_integrals") or family.get("amplitude_terms")
        rows = [item["indices"] for item in entries] if entries else [[1] * max(count, 1)]
    if not isinstance(rows, (tuple, list)) or not rows:
        raise ValueError("integrals must contain one or more integer index vectors")
    for row in rows:
        if (not isinstance(row, (list, tuple)) or len(row) != count
                or any(type(value) is not int for value in row)):
            raise ValueError("Each target integral requires one integer index per propagator")
    return [list(row) for row in rows]


def _dimension_base(opts, spec, fam, ws: Path) -> int:
    dimension = opts.get("dimension") or (spec.get("conventions") or {}).get("dimension") or fam.get("dimension")
    if dimension is None and (ws / "project.json").is_file():
        project = json.loads((ws / "project.json").read_text(encoding="utf-8"))
        dimension = (project.get("conventions") or {}).get("dimension")
    return dimension_base(dimension or "4 - 2*eps")


def _generate_pysecdec_aux(
    ws: Path,
    spec_file: Path,
    spec: dict[str, Any],
    opts: dict[str, Any],
    templates_dir: str | Path | None,
) -> dict[str, Any]:
    """Generate the pySecDec cross-check driver, but only for AMFlow-only masters.

    The gate (``select_amflow_only_masters``) needs an explicit ``amflow_only`` mapping
    ``{integral_id: reason}``; when nothing qualifies, no file is written and
    ``applicable`` is False, so pySecDec stays disabled for every other master.
    """
    numeric_file = _validate_workspace_member(
        opts.get("numeric_path") or ws / "05_numeric" / "master_integrals_numeric.json", ws, write=False
    )
    if not numeric_file.is_file():
        raise ValueError(f"AMFlow numeric file not found: {numeric_file} (pySecDec only cross-checks AMFlow results)")
    numeric_bytes = numeric_file.read_bytes()
    numeric_data = json.loads(numeric_bytes)
    analytic_opt = opts.get("analytic_path")
    analytic_file = _validate_workspace_member(
        analytic_opt or ws / "05_analytic" / "master_integrals_analytic.json", ws, write=False
    )
    if analytic_opt and not analytic_file.is_file():
        raise ValueError(f"analytic_path not found: {analytic_file}")
    analytic_data = json.loads(analytic_file.read_text(encoding="utf-8")) if analytic_file.is_file() else None

    amflow_only = opts.get("amflow_only") or {}
    if not isinstance(amflow_only, dict):
        raise ValueError("amflow_only must be a mapping {integral_id: reason}")
    selection = select_amflow_only_masters(numeric_data, analytic_data, amflow_only)
    base = {
        "stage": "pysecdec_aux",
        "selection": selection,
        "numeric_source": normalize_posix_path(numeric_file),
        "analytic_source": normalize_posix_path(analytic_file) if analytic_data is not None else None,
    }
    if not selection["applicable"]:
        return {
            **base,
            "applicable": False,
            "generated_files": [],
            "entry_script_path": None,
            "reason": "No AMFlow-only master selected; pySecDec stays disabled. " + selection["policy"],
        }

    fam = _extract_primary_family(spec)
    clean_props = [re.sub(r"\bGlobal`", "", str(p)) for p in fam.get("propagators_wl", [])]
    clean_loops = [re.sub(r"\bGlobal`", "", str(l)) for l in fam.get("loops", [])]
    linear = detect_linear_propagators(clean_props, clean_loops)
    if linear:
        # Verified on the VM: pySecDec returns NaN error estimates for linear (HQET/eikonal)
        # propagators in FeynALL's setup, so the cross-check would be meaningless.
        return {
            **base,
            "applicable": False,
            "generated_files": [],
            "entry_script_path": None,
            "reason": f"Family has linear propagators {linear}; the pySecDec cross-check supports quadratic propagators only.",
        }

    file_point = numeric_data.get("kin_point") or {}
    opt_point = opts.get("numeric_point") or opts.get("numeric") or {}
    if opt_point and file_point:
        def _norm(p: dict[str, Any]) -> dict[str, str]:
            return {str(k): str(v).replace(" ", "") for k, v in p.items()}
        try:
            same = {k: Fraction(str(v)) for k, v in _norm(opt_point).items()} == {
                k: Fraction(str(v)) for k, v in _norm(file_point).items()
            }
        except (ValueError, ZeroDivisionError):
            same = _norm(opt_point) == _norm(file_point)
        if not same:
            raise ValueError(f"numeric_point {opt_point} differs from the AMFlow file kin_point {file_point}")
    numeric_point = opt_point or file_point

    d0 = _dimension_base(opts, spec, fam, ws)
    psd_spec = build_pysecdec_spec(
        fam, selection, numeric_data=numeric_data, numeric_point=numeric_point, d0=d0, options=opts
    )

    stage_sub = opts.get("output_subdir") or STAGE_DEFAULT_DIR["pysecdec_aux"]
    out_dir = _validate_workspace_member(ws / stage_sub, ws, write=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    target_ws = opts.get("target_workspace_root")
    custom_out_json = opts.get("output_json_path")
    if target_ws:
        root = normalize_posix_path(target_ws).rstrip("/")
        output_json = (
            normalize_posix_path(str(custom_out_json))
            if custom_out_json
            else f"{root}/{stage_sub}/{PYSECDEC_OUTPUT_NAME}"
        )
        numeric_target = f"{root}/{normalize_posix_path(numeric_file.relative_to(ws))}"
    else:
        if custom_out_json:
            output_json = normalize_posix_path(_validate_workspace_member(custom_out_json, ws, write=True))
        else:
            output_json = normalize_posix_path(out_dir / PYSECDEC_OUTPUT_NAME)
        numeric_target = normalize_posix_path(numeric_file)

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    header = sanitize_header_comment(
        opts.get("header_comment") or f"Generated by FeynALL at {timestamp} from {spec_file.name}"
    )
    numeric_sha = hashlib.sha256(numeric_bytes).hexdigest()
    ctx = {
        "header_comment": header,
        "spec_json_literal": repr(json.dumps(psd_spec, sort_keys=True)),
        "output_json_literal": repr(output_json),
        "build_dir_literal": repr("build"),
        "numeric_path_literal": repr(numeric_target),
        "numeric_sha256_literal": repr(numeric_sha),
    }
    rendered = render_template("pysecdec_aux.py.j2", ctx, templates_dir=templates_dir)
    fname = opts.get("output_filename") or f"run_pysecdec_aux_{fam['family_id']}.py"
    entry_script = _validate_workspace_member(out_dir / fname, ws, write=True)
    entry_script.write_text(rendered, encoding="utf-8")
    sel_path = out_dir / "selection.json"
    sel_path.write_text(
        json.dumps({**selection, "numeric_sha256": numeric_sha, "spec": psd_spec}, indent=2) + "\n",
        encoding="utf-8",
    )
    preview = "\n".join(rendered.splitlines()[:25])
    return {
        **base,
        "applicable": True,
        "generated_files": [normalize_posix_path(entry_script), normalize_posix_path(sel_path)],
        "entry_script_path": normalize_posix_path(entry_script),
        "output_json_path": output_json,
        "contour_deformation": psd_spec["contour_deformation"],
        "kinematic_region": psd_spec["kinematic_region"],
        "ascii_safe_encoded": has_non_ascii(str(ws)),
        "preview_snippet": preview,
    }


def _validate_wl_list(
    items: list[Any],
    *,
    field_name: str,
    allow_feyncalc: bool = False,
    allow_rules: bool = True,
) -> list[str]:
    if not isinstance(items, (tuple, list)):
        raise ValueError(f"{field_name} must be an array")
    return [
        validate_wl_math_expr(
            str(item),
            field_name=f"{field_name}[{idx}]",
            allow_feyncalc=allow_feyncalc,
            allow_rules=allow_rules,
        )
        for idx, item in enumerate(items)
    ]


def _feynarts_exclusions(rules: Any) -> list[str]:
    """Accept topology predicate definitions as used in the published examples."""
    if not rules:
        return []
    entries = [rules] if isinstance(rules, str) else rules
    if not isinstance(entries, (list, tuple)):
        raise ValueError("exclude_rules_wl must be a topology predicate or list of predicates")
    result = []
    for rule in entries:
        match = re.fullmatch(
            r"\s*(\$ExcludeTopologies\[[A-Za-z$][A-Za-z0-9$]*\])\s*=\s*(.+?&)\s*;?\s*",
            rule if isinstance(rule, str) else "",
        )
        if not match:
            raise ValueError("Expected $ExcludeTopologies[name] = predicate & in exclude_rules_wl")
        predicate = validate_wl_math_expr(match[2], field_name="exclude_rules_wl")
        result.append(f"{match[1]} = {predicate};")
    return result


def _diagram_indices(indices: Any) -> list[int]:
    if isinstance(indices, str) and re.fullmatch(r"\s*\{\s*(?:\d+(?:\s*,\s*\d+)*)?\s*}\s*", indices):
        indices = [int(n) for n in re.findall(r"\d+", indices)]
    if not isinstance(indices, (list, tuple)) or any(type(n) is not int or n < 1 for n in indices):
        raise ValueError("selected_indices must be a list of positive integers")
    return list(indices)


def _generate_physics_invariants(
    ws: Path,
    spec_file: Path,
    spec: dict[str, Any],
    spec_sha256: str,
    opts: dict[str, Any],
    templates_dir: str | Path | None,
) -> dict[str, Any]:
    """Generate the Stage 6 physical invariants audit script (06_report/run_physics_invariants.wl)."""
    stage_sub = opts.get("output_subdir") or STAGE_DEFAULT_DIR["physics_invariants"]
    out_dir = _validate_workspace_member(ws / stage_sub, ws, write=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    header = sanitize_header_comment(
        opts.get("header_comment") or f"Generated by FeynALL at {timestamp} from {spec_file.name}"
    )

    inv_opts = dict(opts)
    inv_opts["header_comment"] = header
    if "dimension_wl" not in inv_opts and (spec.get("conventions") or {}).get("dimension"):
        inv_opts["dimension_wl"] = str(spec["conventions"]["dimension"])
    if "target_max_eps_order" not in inv_opts and spec.get("target_max_eps_order") is not None:
        inv_opts["target_max_eps_order"] = spec["target_max_eps_order"]
    if "output_json_path" not in inv_opts:
        inv_opts["output_json_path"] = out_dir / INVARIANTS_REPORT_NAME

    out_json_resolved = _validate_workspace_member(inv_opts["output_json_path"], ws, write=True)
    inv_opts["output_json_path"] = out_json_resolved

    ctx = build_invariants_context(inv_opts, ws)
    fname = opts.get("output_filename") or "run_physics_invariants.wl"
    entry_script = _validate_workspace_member(out_dir / fname, ws, write=True)
    if len({spec_file, entry_script, out_json_resolved}) != 3:
        raise ValueError("Invariant script, specification and result must be distinct files")
    # Bind both the conventions and the exact generated checks, including
    # expressions supplied inline, so editing/regenerating them invalidates PASS.
    for path in (spec_file, entry_script):
        rel = normalize_posix_path(path.relative_to(ws))
        key = encode_wl_string(rel, quote=True)
        record = next((pf for pf in ctx["provenance_files"] if pf["key_wl"] == key), None)
        if record is None:
            record = {"key_wl": key, "path_wl": encode_wl_path(path, quote=True)}
            ctx["provenance_files"].append(record)
        elif path == entry_script:
            raise ValueError("Invariant script would overwrite its expression input")
        if path == spec_file:
            # The spec can also supply the expression. Bind its generation-time
            # conventions even when it already has an expression record.
            record["expected_sha256"] = spec_sha256
    rendered = render_template(INVARIANTS_TEMPLATE_NAME, ctx, templates_dir=templates_dir)
    entry_script.write_text(rendered, encoding="utf-8")

    checks_enabled = [
        name for name, enabled in (("gauge_xi", ctx["enable_gauge_xi"]), ("ward", ctx["enable_ward"])) if enabled
    ]
    preview = "\n".join(rendered.splitlines()[:25])
    return {
        "stage": "physics_invariants",
        "generated_files": [normalize_posix_path(entry_script)],
        "entry_script_path": normalize_posix_path(entry_script),
        "output_json_path": normalize_posix_path(out_json_resolved),
        "checks_enabled": checks_enabled,
        "use_feyncalc": bool(ctx["use_feyncalc"]),
        "ascii_safe_encoded": has_non_ascii(str(ws)) or has_non_ascii(str(spec_file)),
        "preview_snippet": preview,
    }


def _generate_amflow_cpp(
    ws: Path,
    spec_file: Path,
    spec: dict[str, Any],
    opts: dict[str, Any],
    templates_dir: str | Path | None,
) -> dict[str, Any]:
    """Generate the optional Wolfram-free Stage 5 amflow-cpp Python driver & JSON request."""
    fam = _extract_primary_family(spec)
    if len(spec.get("families") or []) > 1:
        raise ValueError("amflow_cpp needs one family per request")
    targets = opts.get("integrals")
    if targets is None:
        targets = spec.get("master_integrals") or spec.get("target_integrals") or fam.get("amplitude_terms")
    if not targets and "integrals" not in opts:
        targets = [[1] * len(fam.get("propagators_wl") or fam.get("propagators") or [])]
    if not isinstance(targets, (list, tuple)):
        raise ValueError("amflow_cpp integrals must be an array")
    for item in targets:
        if isinstance(item, dict) and item.get("family_id") and item["family_id"] != fam.get("family_id"):
            raise ValueError("Integral family_id does not match the selected amflow_cpp family")
    integral_ids = opts.get("integral_ids")
    num_pt = opts.get("numeric_point", opts.get("numeric", spec.get("kin_point", {})))
    if not isinstance(num_pt, dict):
        raise ValueError("numeric_point must be an object of real kinematic parameters")
    missing = set(fam.get("mass_dimensions") or {}) - num_pt.keys()
    if missing:
        raise ValueError(f"Missing numeric_point values for {sorted(missing)}")
    d0 = _dimension_base(opts, spec, fam, ws)
    goal_digits = opts.get("precision_digits", opts.get("goal_digits", 30))
    target_max_ord = opts.get("target_max_eps_order", spec.get("target_max_eps_order", 0))
    threads = opts.get("threads", 4)
    apply_msbar = opts.get("apply_msbar_factor", True)
    if type(apply_msbar) is not bool:
        raise ValueError("apply_msbar_factor must be a boolean")
    target_ws = opts.get("target_workspace_root")
    # Auto-discovery belongs on the worker, which may have a different home,
    # PATH, or operating system from the machine generating this script.
    amflow_cli = opts.get("amflow_cli")
    kira_exe = opts.get("kira_executable")
    fermat_exe = opts.get("fermat_executable")
    stage_sub = opts.get("output_subdir") or STAGE_DEFAULT_DIR["amflow_cpp"]
    out_dir = _validate_workspace_member(ws / stage_sub, ws, write=True)
    work_dir = normalize_posix_path(opts.get("work_dir") or f"./amflow_cpp_work_{fam['family_id']}")
    if work_dir.startswith("~"):
        raise ValueError("Use an explicit or stage-relative work_dir, without home expansion")
    work_path = None
    if not target_ws or not PurePosixPath(work_dir).is_absolute():
        work_path = _validate_workspace_member(out_dir / work_dir, ws, write=True)
        if work_path == ws or work_path == out_dir:
            raise ValueError("Use a dedicated work_dir for amflow_cpp")

    cpp_spec = build_amflow_cpp_spec(
        fam,
        targets,
        num_pt,
        d0=d0,
        goal_digits=goal_digits,
        target_max_eps_order=target_max_ord,
        work_dir=work_dir,
        threads=threads,
        kira_executable=kira_exe,
        fermat_executable=fermat_exe,
        working_pre=opts.get("working_pre"),
        chop_pre=opts.get("chop_pre"),
        apply_msbar_factor=apply_msbar,
        silent_mode=opts.get("silent_mode", True),
        integral_ids=integral_ids,
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    custom_out_json = opts.get("output_json_path")
    req_filename = opts.get("request_filename") or f"amflow_cpp_request_{fam['family_id']}.json"
    req_sidecar = _validate_workspace_member(out_dir / req_filename, ws, write=True)
    fname = opts.get("output_filename") or f"run_amflow_cpp_{fam['family_id']}.py"
    entry_script = _validate_workspace_member(out_dir / fname, ws, write=True)
    if len({spec_file, entry_script, req_sidecar}) != 3:
        raise ValueError("amflow_cpp request, script and input must be distinct")

    if target_ws:
        root = PurePosixPath(posixpath.normpath(normalize_posix_path(target_ws)))
        if not root.is_absolute():
            raise ValueError("target_workspace_root must be an absolute path on the worker")

        def on_target(local_path: Path) -> PurePosixPath:
            return root / local_path.relative_to(ws).as_posix()

        source, driver, request_file = map(on_target, (spec_file, entry_script, req_sidecar))
        worker_work = on_target(work_path) if work_path is not None else None
        output = on_target(out_dir) / AMFLOW_CPP_OUTPUT_NAME
        if custom_out_json:
            raw = driver.parent / normalize_posix_path(custom_out_json)
            output = PurePosixPath(posixpath.normpath(str(raw)))
        if not output.is_relative_to(root) or output == root:
            raise ValueError("amflow_cpp output must be inside target_workspace_root")
    else:
        root = PurePosixPath(ws.as_posix())
        worker_work = PurePosixPath(work_path.as_posix())
        output_path = _validate_workspace_member(custom_out_json or out_dir / AMFLOW_CPP_OUTPUT_NAME, ws, write=True)
        source, driver, request_file, output = (
            PurePosixPath(p.as_posix()) for p in (spec_file, entry_script, req_sidecar, output_path)
        )
    if output in (source, driver, request_file):
        raise ValueError("amflow_cpp output must not overwrite the request, script or input")
    output_json = str(output)

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    header = sanitize_header_comment(
        opts.get("header_comment") or f"Generated by FeynALL (amflow-cpp) at {timestamp} from {spec_file.name}"
    )
    ctx = build_amflow_cpp_template_context(
        cpp_spec,
        output_json_path=output_json,
        request_json_path=str(request_file),
        amflow_cli=amflow_cli,
        kira_executable=kira_exe,
        fermat_executable=fermat_exe,
        header_comment=header,
    )
    # Runners collect only the staged script directory. Preserve the relative
    # path of artifacts outside the stage, even if the filenames are identical.
    def staged_name(path: PurePosixPath) -> str:
        if path.is_relative_to(driver.parent):
            return str(path.relative_to(driver.parent))
        return str(path.relative_to(root)) if path.is_relative_to(root) else path.name

    staged_request, staged_output = staged_name(request_file), staged_name(output)
    if staged_request == driver.name:
        staged_request = f"requests/{staged_request}"
    while staged_output in (staged_request, driver.name):
        staged_output = f"results/{staged_output}"

    # The driver carries the entire request. Only explicitly named relative
    # executables can require accompanying files when a runner stages it.
    ctx["staged_tools_json"] = json.dumps({
        key: str(value) for key, value in (
            ("amflow_cli", amflow_cli), ("kira", kira_exe), ("fermat", fermat_exe),
        ) if value
    })

    ctx["staged_artifacts_literal"] = repr({
        "request": staged_request,
        "output": staged_output,
        "source": str(source),
        "generator_source": spec_file.as_posix(),
        "driver": str(driver),
        "staged_source": staged_name(source) if source.is_relative_to(driver.parent) else None,
        "target_workspace": bool(target_ws),
        "work_root": staged_name(worker_work) if worker_work is not None else work_dir,
    })
    rendered = render_template(AMFLOW_CPP_TEMPLATE_NAME, ctx, templates_dir=templates_dir)
    req_sidecar.parent.mkdir(parents=True, exist_ok=True)
    entry_script.parent.mkdir(parents=True, exist_ok=True)
    req_sidecar.write_text(json.dumps(cpp_spec["request"], indent=2) + "\n", encoding="utf-8")
    entry_script.write_text(rendered, encoding="utf-8")

    preview = "\n".join(rendered.splitlines()[:25])
    return {
        "stage": "amflow_cpp",
        "wolfram_free": True,
        "generated_files": [normalize_posix_path(entry_script), normalize_posix_path(req_sidecar)],
        "entry_script_path": normalize_posix_path(entry_script),
        "request_json_path": normalize_posix_path(req_sidecar),
        "output_json_path": output_json,
        "amflow_cli": amflow_cli,
        "eps_order": cpp_spec["eps_order"],
        "msbar_factor_applied": cpp_spec["msbar_factor_applied"],
        "ascii_safe_encoded": has_non_ascii(str(ws)) or has_non_ascii(str(spec_file)),
        "preview_snippet": preview,
    }


def generate_stage_scripts(
    *,
    stage: str,
    workspace_dir: str | Path,
    spec_path: str | Path,
    options: dict[str, Any] | None = None,
    templates_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Generate deterministic, reproducible .wl / YAML / Python scripts for a pipeline stage."""
    opts = dict(options or {})
    ws = Path(workspace_dir).expanduser().resolve()
    spec_file = _validate_workspace_member(spec_path, ws, write=False)
    spec_bytes = spec_file.read_bytes()
    spec = json.loads(spec_bytes.decode("utf-8"))

    if stage == "pysecdec_aux":
        return _generate_pysecdec_aux(ws, spec_file, spec, opts, templates_dir)
    if stage == "physics_invariants":
        return _generate_physics_invariants(
            ws, spec_file, spec, hashlib.sha256(spec_bytes).hexdigest(), opts, templates_dir,
        )
    if stage == "amflow_cpp":
        return _generate_amflow_cpp(ws, spec_file, spec, opts, templates_dir)

    stage_sub = opts.get("output_subdir") or STAGE_DEFAULT_DIR.get(stage, "scripts")
    out_dir = _validate_workspace_member(ws / stage_sub, ws, write=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    header = sanitize_header_comment(
        opts.get("header_comment") or f"Generated by FeynALL at {timestamp} from {spec_file.name}"
    )
    ascii_escaped = has_non_ascii(str(ws)) or has_non_ascii(str(spec_file))

    generated_files: list[str] = []
    entry_script: Path | None = None

    if stage == "feynrules":
        fr_path = opts.get("fr_file") or spec.get("source_fr") or ""
        ascii_escaped = ascii_escaped or has_non_ascii(str(fr_path))
        lag_sym = validate_wl_math_expr(
            str(opts.get("lagrangian_symbol") or spec.get("lagrangian_symbol", "LQCD2")),
            field_name="lagrangian_symbol",
            allow_rules=False,
        )
        ctx = {
            "header_comment": header,
            "fr_file_wl": encode_wl_path(fr_path, quote=True),
            "lagrangian_symbol": lag_sym,
            "output_name_wl": encode_wl_path(spec.get("model_name", "Model"), quote=True),
            "output_dir_wl": encode_wl_path(out_dir, quote=True),
            "run_hermiticity_check": bool(opts.get("run_hermiticity_check", True)),
        }
        rendered = render_template("feynrules_export.wl.j2", ctx, templates_dir=templates_dir)
        entry_script = out_dir / "run_feynrules.wl"
        entry_script.write_text(rendered, encoding="utf-8")
        generated_files.append(normalize_posix_path(entry_script))

    elif stage == "feynarts":
        name = spec.get("model_name", "Model")
        model_prefix = opts.get("model_prefix") or spec.get("feynarts_model_prefix") or str(ws / "01_model" / name / name)
        ascii_escaped = ascii_escaped or has_non_ascii(str(model_prefix))
        proc_in = (spec.get("process") or {}).get("incoming") or opts.get("incoming") or ["F[1]", "S[1]"]
        proc_out = (spec.get("process") or {}).get("outgoing") or opts.get("outgoing") or ["F[1]"]
        process_wl = validate_wl_math_expr(
            str(opts.get("process_wl") or ("{" + ", ".join(proc_in) + "} -> {" + ", ".join(proc_out) + "}")),
            field_name="process_wl",
            allow_rules=True,
        )
        prefactor_wl = validate_wl_math_expr(
            str(opts.get("prefactor_wl", spec.get("prefactor_option", 1))),
            field_name="prefactor_wl",
            allow_rules=False,
        )
        excl_particles = opts.get("exclude_particles_wl", [])
        if isinstance(excl_particles, list):
            excl_particles = _validate_wl_list(excl_particles, field_name="exclude_particles_wl", allow_rules=False)
        elif isinstance(excl_particles, str) and excl_particles.strip():
            excl_particles = validate_wl_math_expr(excl_particles, field_name="exclude_particles_wl", allow_rules=False)
        excl_list = opts.get(
            "exclude_list_wl",
            spec.get("exclude_topologies") or ["Tadpoles", "WFCorrections"],
        )
        if isinstance(excl_list, list):
            excl_list = _validate_wl_list(excl_list, field_name="exclude_list_wl", allow_rules=False)
        elif isinstance(excl_list, str) and excl_list.strip():
            excl_list = validate_wl_math_expr(excl_list, field_name="exclude_list_wl", allow_rules=False)
        ctx = {
            "header_comment": header,
            "model_prefix_wl": encode_wl_path(model_prefix, quote=True),
            "generic_model_wl": encode_wl_path(
                opts.get("generic_model") or spec.get("generic_model") or model_prefix,
                quote=True,
            ),
            "loop_order": int(opts.get("loop_order", spec.get("loop_order", 2))),
            "process_wl": process_wl,
            "exclude_rules_wl": _feynarts_exclusions(opts.get("exclude_rules_wl")),
            "exclude_particles_wl": excl_particles,
            "exclude_list_wl": excl_list,
            "prefactor_wl": prefactor_wl,
            "output_dir_wl": encode_wl_path(out_dir, quote=True),
            "selected_indices": _diagram_indices(opts.get(
                "selected_indices", [d["index"] for d in spec.get("selected_diagrams", [])],
            )),
            "paint_pdf": bool(opts.get("paint_pdf", False)),
        }
        rendered = render_template("feynarts_gen.wl.j2", ctx, templates_dir=templates_dir)
        entry_script = out_dir / "run_feynarts.wl"
        entry_script.write_text(rendered, encoding="utf-8")
        generated_files.append(normalize_posix_path(entry_script))

    elif stage == "feyncalc":
        fam = _extract_primary_family(spec)
        amp_file = opts.get("amp_file") or spec.get("amp_file") or str(ws / "02_diagrams" / "amp_N11.m")
        ascii_escaped = ascii_escaped or has_non_ascii(str(amp_file))
        out_json = out_dir / "amplitude_family.json"
        out_m = out_dir / f"{fam['family_id']}_unreduced.m"
        kinematics = opts.get("kinematics_wl", fam.get("kinematics_wl", []))
        if isinstance(kinematics, str):
            kinematics = [kinematics]
        loops_wl = _validate_wl_list(fam["loops"], field_name="loops_wl", allow_rules=False)
        ext_moms_wl = _validate_wl_list(fam.get("external_momenta", []), field_name="external_momenta_wl", allow_rules=False)
        kinematics_wl = _validate_wl_list(kinematics, field_name="kinematics_wl", allow_feyncalc=True, allow_rules=True)
        propagators_wl = _validate_wl_list(
            fam["propagators_wl"], field_name="propagators_wl", allow_feyncalc=True, allow_rules=False
        )
        raw_proj = str(opts.get("projector_wl", "") or "")
        projector_wl = (
            validate_wl_math_expr(raw_proj, field_name="projector_wl", allow_feyncalc=True, allow_rules=True)
            if raw_proj.strip()
            else ""
        )
        fa_rules = _validate_wl_list(
            opts.get("fa_rules_wl", []), field_name="fa_rules_wl", allow_feyncalc=True, allow_rules=True
        )
        measure_raw = validate_wl_math_expr(
            str(spec.get("qft_to_target_measure_wl") or qft_to_msbar_factor(len(loops_wl))),
            field_name="measure_wl",
            allow_rules=False,
        )
        family_data = {k: fam[k] for k in (
            "family_id", "loops", "external_momenta", "mass_dimensions", "conservation",
            "propagators_wl", "propagator_types", "isps", "cut_vector", "feynman_prescriptions",
        ) if k in fam}
        family_data["kinematics_wl"] = kinematics_wl
        ctx = {
            "header_comment": header,
            "amp_file_wl": encode_wl_path(amp_file, quote=True),
            "family_id": fam["family_id"],
            "loops_wl": loops_wl,
            "external_momenta_wl": ext_moms_wl,
            "kinematics_wl": kinematics_wl,
            "propagators_wl": propagators_wl,
            "projector_wl": projector_wl,
            "family_json_wl": encode_wl_string(json.dumps(family_data), quote=True),
            "diagram_label_wl": encode_wl_string(str(opts.get("diagram_label") or spec.get("diagram_label") or Path(amp_file).stem), quote=True),
            "measure_wl": encode_wl_string(measure_raw, quote=True),
            "fa_rules_wl": fa_rules,
            "incoming_momenta": _validate_wl_list(
                opts.get("incoming_momenta", []), field_name="incoming_momenta", allow_rules=False
            ),
            "outgoing_momenta": _validate_wl_list(
                opts.get("outgoing_momenta", []), field_name="outgoing_momenta", allow_rules=False
            ),
            "output_json_wl": encode_wl_path(out_json, quote=True),
            "output_m_wl": encode_wl_path(out_m, quote=True),
            # Opt-in only: default keeps $LoadAddOns = {"FeynArts"} (no extra load time).
            "load_feynhelpers": bool(opts.get("load_feynhelpers", spec.get("load_feynhelpers", False))),
        }
        rendered = render_template("feyncalc_reduce.wl.j2", ctx, templates_dir=templates_dir)
        entry_script = out_dir / f"run_feyncalc_{fam['family_id']}.wl"
        entry_script.write_text(rendered, encoding="utf-8")
        generated_files.append(normalize_posix_path(entry_script))

    elif stage == "feyncalc_auto":
        s3 = spec.get("stage3") if isinstance(spec.get("stage3"), dict) else spec
        amp_files_raw = opts.get("amp_files") or spec.get("amp_files")
        if not amp_files_raw:
            single = opts.get("amp_file") or spec.get("amp_file")
            amp_files_raw = [single] if single else []
        if not amp_files_raw:
            raise ValueError("feyncalc_auto requires at least one amp_file or amp_files entry")
        amp_files_wl = [encode_wl_path(p, quote=True) for p in amp_files_raw]
        for p in amp_files_raw:
            ascii_escaped = ascii_escaped or has_non_ascii(str(p))

        loops = _validate_wl_list(
            opts.get("loops") or s3.get("loops") or [f"k{i}" for i in range(1, int(opts.get("loop_order", 2)) + 1)],
            field_name="loops_wl",
            allow_rules=False,
        )
        ext_moms = _validate_wl_list(
            opts.get("external_momenta", s3.get("external_momenta", [])),
            field_name="external_momenta_wl",
            allow_rules=False,
        )
        conservation = _validate_wl_list(
            opts.get("conservation", s3.get("conservation", [])),
            field_name="conservation_wl",
            allow_rules=True,
        )
        kinematics = opts.get("kinematics_wl", s3.get("kinematics_wl", []))
        if isinstance(kinematics, str):
            kinematics = [kinematics]
        kinematics = _validate_wl_list(kinematics, field_name="kinematics_wl", allow_feyncalc=True, allow_rules=True)
        mass_dims = opts.get("mass_dimensions", s3.get("mass_dimensions", {}))
        fam_prefix = validate_identifier(opts.get("family_prefix") or s3.get("family_prefix") or "fam", "family_prefix")
        out_json = opts.get("output_json_path") or (out_dir / "amplitude_family.json")

        raw_proj = str(opts.get("projector_wl", s3.get("projector_wl", "")) or "")
        projector_wl = (
            validate_wl_math_expr(raw_proj, field_name="projector_wl", allow_feyncalc=True, allow_rules=True)
            if raw_proj.strip()
            else ""
        )
        fa_rules = _validate_wl_list(
            opts.get("fa_rules_wl", s3.get("fa_rules_wl", [])),
            field_name="fa_rules_wl",
            allow_feyncalc=True,
            allow_rules=True,
        )
        measure_raw = validate_wl_math_expr(
            str(
                opts.get("qft_to_target_measure_wl")
                or spec.get("qft_to_target_measure_wl")
                or qft_to_msbar_factor(len(loops))
            ),
            field_name="measure_wl",
            allow_rules=False,
        )

        ctx = {
            "header_comment": header,
            "amp_files_wl": amp_files_wl,
            "output_dir_wl": encode_wl_path(out_dir, quote=True),
            "output_json_wl": encode_wl_path(out_json, quote=True),
            "loops_wl": loops,
            "external_momenta_wl": ext_moms,
            "conservation_wl": conservation,
            "kinematics_wl": kinematics,
            "mass_dimensions_json_wl": encode_wl_string(json.dumps(mass_dims), quote=True),
            "projector_wl": projector_wl,
            "fa_rules_wl": fa_rules,
            "incoming_momenta": _validate_wl_list(
                opts.get("incoming_momenta", s3.get("incoming_momenta", [])),
                field_name="incoming_momenta",
                allow_rules=False,
            ),
            "outgoing_momenta": _validate_wl_list(
                opts.get("outgoing_momenta", s3.get("outgoing_momenta", [])),
                field_name="outgoing_momenta",
                allow_rules=False,
            ),
            "family_prefix": fam_prefix,
            "auto_complete_isps": bool(opts.get("auto_complete_isps", s3.get("auto_complete_isps", True))),
            "pak_dedup": bool(opts.get("pak_dedup", s3.get("pak_dedup", True))),
            # Opt-in only: default keeps $LoadAddOns = {"FeynArts"} (no extra load time).
            "load_feynhelpers": bool(opts.get("load_feynhelpers", s3.get("load_feynhelpers", False))),
            "diagram_label_wl": encode_wl_string(
                str(opts.get("diagram_label") or spec.get("process_id") or spec.get("diagram_label") or fam_prefix),
                quote=True,
            ),
            "measure_wl": encode_wl_string(measure_raw, quote=True),
        }
        rendered = render_template("feyncalc_auto_family.wl.j2", ctx, templates_dir=templates_dir)
        entry_script = out_dir / f"run_feyncalc_auto_{fam_prefix}.wl"
        entry_script.write_text(rendered, encoding="utf-8")
        generated_files.append(normalize_posix_path(entry_script))

    elif stage == "ibp_kira":
        fam = _extract_primary_family(spec)
        targets = _extract_target_indices(spec, fam, opts)
        kira_data = translate_family_to_kira(fam, targets)["target_expressions"]

        cfg_dir = out_dir / "config"
        cfg_dir.mkdir(parents=True, exist_ok=True)

        fam_yaml = render_template(
            "kira_integralfamilies.yaml.j2",
            {
                "family_id": kira_data["family_id"],
                "loops": kira_data["loops"],
                "propagators_kira": kira_data["propagators_kira"],
                "top_level_sectors": kira_data["top_level_sectors"],
            },
            templates_dir=templates_dir,
        )
        fam_path = cfg_dir / "integralfamilies.yaml"
        fam_path.write_text(fam_yaml, encoding="utf-8")
        generated_files.append(normalize_posix_path(fam_path))

        mass_invs = kira_data["kinematic_invariants"]
        one_sym = opts.get("symbol_to_replace_by_one") or (mass_invs[0][0] if mass_invs else "")
        kin_yaml = render_template(
            "kira_kinematics.yaml.j2",
            {
                "incoming_momenta": kira_data["incoming_momenta"],
                "outgoing_momenta": kira_data["outgoing_momenta"],
                "momentum_conservation": kira_data["momentum_conservation"],
                "kinematic_invariants": mass_invs,
                "scalarproduct_rules": kira_data["scalarproduct_rules"],
                "symbol_to_replace_by_one": one_sym,
            },
            templates_dir=templates_dir,
        )
        kin_path = cfg_dir / "kinematics.yaml"
        kin_path.write_text(kin_yaml, encoding="utf-8")
        generated_files.append(normalize_posix_path(kin_path))

        target_file_name = validate_identifier(opts.get("target_file", "targets"), "target_file")
        target_file = out_dir / target_file_name
        target_file.write_text("\n".join(kira_data["target_integrals"]) + "\n", encoding="utf-8")
        generated_files.append(normalize_posix_path(target_file))

        r_max = int(opts.get("r_max", max((sum(a for a in v if a > 0) for v in targets), default=5) + 1))
        s_max = int(opts.get("s_max", max((sum(-a for a in v if a < 0) for v in targets), default=1) + 1))
        jobs_yaml = render_template(
            "kira_jobs.yaml.j2",
            {
                "family_id": kira_data["family_id"],
                "top_level_sectors": kira_data["top_level_sectors"],
                "r_max": r_max,
                "s_max": s_max,
                "target_file": target_file_name,
                "run_firefly": bool(opts.get("run_firefly", True)),
                "run_triangular": bool(opts.get("run_triangular", False)),
                "run_back_substitution": bool(opts.get("run_back_substitution", False)),
            },
            templates_dir=templates_dir,
        )
        entry_script = out_dir / "jobs.yaml"
        entry_script.write_text(jobs_yaml, encoding="utf-8")
        generated_files.append(normalize_posix_path(entry_script))

    elif stage == "ibp_fire":
        fam = _extract_primary_family(spec)
        targets = _extract_target_indices(spec, fam, opts)
        ctx = {
            "header_comment": header,
            "family_id": fam["family_id"],
            "loops_wl": _validate_wl_list(fam["loops"], field_name="loops_wl", allow_rules=False),
            "external_momenta_wl": _validate_wl_list(
                fam.get("external_momenta", []), field_name="external_momenta_wl", allow_rules=False
            ),
            "kinematics_wl": _validate_wl_list(fam.get("kinematics_wl", []), field_name="kinematics_wl", allow_rules=True),
            "propagators_wl": _validate_wl_list(fam["propagators_wl"], field_name="propagators_wl", allow_rules=False),
            "targets_wl": ["{" + ", ".join(str(a) for a in vec) + "}" for vec in targets],
            "output_dir_wl": encode_wl_path(out_dir, quote=True),
        }
        rendered = render_template("fire7_prep.wl.j2", ctx, templates_dir=templates_dir)
        entry_script = out_dir / f"prep_fire7_{fam['family_id']}.wl"
        entry_script.write_text(rendered, encoding="utf-8")
        generated_files.append(normalize_posix_path(entry_script))

    elif stage == "ibp_blade":
        fam = _extract_primary_family(spec)
        targets = _extract_target_indices(spec, fam, opts)
        size = len(fam["propagators_wl"])
        if not size:
            raise ValueError("Blade needs at least one propagator")
        top = [int(any(t[i] > 0 for t in targets)) for i in range(size)]
        cuts = fam.get("cut_vector") or [0] * size
        # Blade prescriptions are per-propagator, so AMFlow's per-loop prescriptions cannot be reused directly.
        pres = opts.get("blade_prescriptions")
        if len(cuts) != size or any(type(c) is not int or c not in (0, 1) for c in cuts):
            raise ValueError("Invalid Blade cut vector")
        if pres is not None and (len(pres) != size or any(type(v) is not int or v not in (-1, 0, 1) for v in pres)):
            raise ValueError("Invalid Blade propagator prescriptions")
        if pres is None and any(v != 1 for v in (fam.get('feynman_prescriptions') or [])):
            raise ValueError("Specify blade_prescriptions for nonstandard loop prescriptions")
        blade_dir = opts.get("blade_dir")
        ascii_escaped = ascii_escaped or has_non_ascii(str(blade_dir or ""))
        amp_terms = opts.get("amplitude_terms") or fam.get("amplitude_terms") or []
        emit_ibp = bool(opts.get("emit_ibp_reduction_json", bool(amp_terms)))
        scaleless_zero = opts.get("scaleless_zero_integrals", [])
        if not isinstance(scaleless_zero, (list, tuple)) or any(
            not isinstance(v, (list, tuple)) or len(v) != size or any(type(a) is not int for a in v)
            for v in scaleless_zero
        ):
            raise ValueError("scaleless_zero_integrals needs one integer index per propagator")
        if scaleless_zero:
            # generate_script can be called independently of the pipeline. Recheck claims
            # against this family, including its masses and external kinematics.
            pak = canonicalize_family_integrals(fam, scaleless_zero)
            for item in pak["canonical_integrals"]:
                if not item["scaleless_zero"]:
                    raise ValueError(
                        f"scaleless_zero_integrals: {item['indices']} is not proven scaleless in {fam['family_id']}"
                    )
        ibp_json = opts.get("ibp_reduction_json_path") or (out_dir / "ibp_reduction.json")
        ctx = {
            "header_comment": header,
            "blade_dir_wl": encode_wl_path(blade_dir, quote=True) if blade_dir else None,
            "conservation_wl": _validate_wl_list(
                fam.get("conservation", []), field_name="conservation_wl", allow_rules=True
            ),
            "top_sector_wl": list(map(str, top)),
            "cut_wl": list(map(str, cuts)),
            "blade_prescriptions_wl": list(map(str, pres)) if pres is not None else None,
            "family_id": fam["family_id"],
            "family_wl": wl_family_symbol(fam["family_id"]),
            "loops_wl": _validate_wl_list(fam["loops"], field_name="loops_wl", allow_rules=False),
            "external_momenta_wl": _validate_wl_list(
                fam.get("external_momenta", []), field_name="external_momenta_wl", allow_rules=False
            ),
            "kinematics_wl": _validate_wl_list(fam.get("kinematics_wl", []), field_name="kinematics_wl", allow_rules=True),
            "propagators_wl": _validate_wl_list(fam["propagators_wl"], field_name="propagators_wl", allow_rules=False),
            "targets_wl": ["{" + ", ".join(str(a) for a in vec) + "}" for vec in targets],
            "threads": int(opts.get("threads", 4)),
            "output_dir_wl": encode_wl_path(out_dir, quote=True),
            "emit_ibp_reduction_json": emit_ibp,
            "ibp_reduction_json_wl": encode_wl_path(ibp_json, quote=True),
            "amplitude_terms_json_wl": encode_wl_string(json.dumps(amp_terms), quote=True),
            "scaleless_zero_json_wl": encode_wl_string(json.dumps(scaleless_zero), quote=True),
        }
        rendered = render_template("blade_run.wl.j2", ctx, templates_dir=templates_dir)
        entry_script = out_dir / f"run_blade_{fam['family_id']}.wl"
        entry_script.write_text(rendered, encoding="utf-8")
        generated_files.append(normalize_posix_path(entry_script))

    elif stage == "subtropica":
        fam = _extract_primary_family(spec)
        targets = _extract_target_indices(spec, fam, opts)
        loops = _validate_wl_list(fam["loops"], field_name="loops_wl", allow_rules=False)
        ext = _validate_wl_list(fam.get("external_momenta", []), field_name="external_momenta_wl", allow_rules=False)
        raw_props = _validate_wl_list(fam["propagators_wl"], field_name="propagators_wl", allow_rules=False)
        raw_kin = _validate_wl_list(fam.get("kinematics_wl", []), field_name="kinematics_wl", allow_rules=True)
        prop_cd = _validate_wl_list(
            fam.get("propagators_centerdot_wl") or [to_centerdot_expr(p, loops, ext) for p in raw_props],
            field_name="prop_centerdot_wl",
            allow_rules=False,
        )
        kin_cd = _validate_wl_list(
            kinematics_to_centerdot(raw_kin, loops, ext),
            field_name="kin_centerdot_wl",
            allow_rules=True,
        )
        conv = spec.get("conventions", {})
        target_ws = opts.get("target_workspace_root")
        if target_ws:
            out_json_target: str | Path = f"{normalize_posix_path(target_ws).rstrip('/')}/{stage_sub}/master_integrals_analytic.json"
            ascii_escaped = ascii_escaped or has_non_ascii(str(target_ws))
        else:
            out_json_target = opts.get("output_json_path") or (out_dir / "master_integrals_analytic.json")
            ascii_escaped = ascii_escaped or has_non_ascii(str(out_json_target))
        st_dir = opts.get("subtropica_dir")
        if not st_dir and not target_ws:
            st_dir = resolve_engine_path("subtropica", ws)
        if not st_dir and not target_ws:
            bundled = resolve_plugin_root() / "engines" / "subtropica"
            if (bundled / "SubTropica.wl").is_file():
                st_dir = str(bundled)
        polymake_path = opts.get("polymake_path") or (None if target_ws else os.environ.get("FEYNALL_POLYMAKE_PATH"))
        ascii_escaped = ascii_escaped or has_non_ascii(str(st_dir or "")) or has_non_ascii(str(polymake_path or ""))
        raw_sub = opts.get("subtraction")
        subtraction = "Automatic" if raw_sub is None else str(raw_sub).strip()
        if subtraction not in {"Automatic", "Damped", "Undamped"}:
            raise ValueError(
                f"Unsupported SubTropica subtraction mode {raw_sub!r}. "
                "Expected 'Automatic', 'Damped', or 'Undamped'."
            )
        norm_wl = validate_wl_math_expr(
            str(opts.get("normalization_wl") or conv.get("subtropica_custom_normalization_wl") or "Automatic"),
            field_name="normalization_wl",
            allow_rules=False,
        )
        raw_gauge = str(opts.get("gauge_wl") or conv.get("subtropica_gauge_wl") or "")
        gauge_wl = (
            validate_wl_math_expr(raw_gauge, field_name="gauge_wl", allow_rules=True)
            if raw_gauge.strip()
            else ""
        )
        ctx = {
            "header_comment": header,
            "d0": _dimension_base(opts, spec, fam, ws),
            "subtropica_dir_wl": encode_wl_path(st_dir, quote=True) if st_dir else None,
            "polymake_path_wl": encode_wl_path(polymake_path, quote=True) if polymake_path else None,
            "family_id": fam["family_id"],
            "loops_wl": loops,
            "prop_centerdot_wl": prop_cd,
            "kin_centerdot_wl": kin_cd,
            "exponents_list": ["{" + ", ".join(str(a) for a in vec) + "}" for vec in targets],
            "order": int(opts.get("order", 0)),
            "method_polys_and_pairs": opts.get("method_polys_and_pairs", "Standard"),
            "subtraction": subtraction,
            "normalization_wl": norm_wl,
            "gauge_wl": gauge_wl,
            "apply_universal_sign": bool(
                opts.get("apply_universal_sign", conv.get("subtropica_apply_universal_sign", True))
            ),
            "rationalize": opts.get("rationalize", "Automatic"),
            "use_hyperflint": None if opts.get("use_hyperflint") is None else bool(opts["use_hyperflint"]),
            "use_hyperform": opts.get("integrator") == "HyperFORM",
            "output_json_wl": encode_wl_path(out_json_target, quote=True),
        }
        rendered = render_template("subtropica_eval.wl.j2", ctx, templates_dir=templates_dir)
        fname = opts.get("output_filename") or f"run_subtropica_{fam['family_id']}.wl"
        entry_script = _validate_workspace_member(out_dir / fname, ws, write=True)
        entry_script.write_text(rendered, encoding="utf-8")
        generated_files.append(normalize_posix_path(entry_script))

    elif stage == "amflow":
        fam = _extract_primary_family(spec)
        targets = _extract_target_indices(spec, fam, opts)
        loops = _validate_wl_list(fam["loops"], field_name="loops_wl", allow_rules=False)
        n_loops = len(loops)
        props = _validate_wl_list(fam["propagators_wl"], field_name="propagators_wl", allow_rules=False)
        kin_wl = _validate_wl_list(fam.get("kinematics_wl", []), field_name="kinematics_wl", allow_rules=True)
        legs_wl = _validate_wl_list(fam.get("external_momenta", []), field_name="legs_wl", allow_rules=False)
        conservation_wl = _validate_wl_list(fam.get("conservation", []), field_name="conservation_wl", allow_rules=True)
        num_pt = opts.get("numeric_point") or opts.get("numeric") or {k: 1 for k in fam.get("mass_dimensions", {})}
        numeric_wl = [
            validate_wl_math_expr(
                f"{k} -> {_format_wl_numeric_val(v)}",
                field_name=f"numeric_point[{k!r}]",
                allow_rules=True,
            )
            for k, v in num_pt.items()
        ]

        has_linear = bool(detect_linear_propagators(props, loops))
        kin_region = detect_kinematic_region(kin_wl, numeric_point=num_pt, has_linear=has_linear)
        rec_mode = choose_amflow_recursion_mode(kin_region, has_linear)
        target_max_ord = int(opts.get("target_max_eps_order", spec.get("target_max_eps_order", 0)))
        amflow_eps = compute_amflow_epsorder(target_max_ord, n_loops, headroom=int(opts.get("headroom", 2)))

        amflow_dir = opts.get("amflow_dir")
        if not amflow_dir and not opts.get("target_workspace_root"):
            amflow_dir = resolve_engine_path("amflow", ws)
        if not amflow_dir and not opts.get("target_workspace_root"):
            bundled = resolve_plugin_root() / "engines" / "amflow"
            if (bundled / "AMFlow.m").is_file():
                amflow_dir = str(bundled)
        amflow_dir = amflow_dir or "AMFlow"
        ascii_escaped = ascii_escaped or has_non_ascii(str(amflow_dir))
        target_ws = opts.get("target_workspace_root")
        if target_ws:
            out_json_target = f"{normalize_posix_path(target_ws).rstrip('/')}/{stage_sub}/master_integrals_numeric.json"
            ascii_escaped = ascii_escaped or has_non_ascii(str(target_ws))
        else:
            out_json_target = opts.get("output_json_path") or (out_dir / "master_integrals_numeric.json")
            ascii_escaped = ascii_escaped or has_non_ascii(str(out_json_target))

        prescriptions = fam.get("feynman_prescriptions") or [1] * n_loops
        cuts = fam.get("cut_vector") or [0] * len(props)
        blade_dir = opts.get("blade_dir")
        ascii_escaped = ascii_escaped or has_non_ascii(str(blade_dir or ""))
        reducer = opts.get("ibp_reducer") or ("Blade" if blade_dir else "")
        if reducer not in {"", "Blade", "FiniteFlow+LiteRed", "FIRE+LiteRed", "Kira"}:
            raise ValueError("Unsupported AMFlow ibp_reducer")
        if blade_dir and reducer != "Blade":
            raise ValueError("blade_dir requires the Blade reducer")
        if opts.get("de_solver") is not None:
            raw_solver = str(opts["de_solver"]).strip().upper()
        else:
            solver_dir = Path(amflow_dir) / "diffeq_solver"
            has_cpp = not target_ws and any((solver_dir / name).is_file() for name in ("desolver", "link"))
            raw_solver = "CPP" if has_cpp else "MMA"
        if raw_solver not in {"CPP", "C++", "MMA"}:
            raise ValueError("Unsupported AMFlow de_solver")
        de_solver = "CPP" if raw_solver in {"C++", "CPP"} else raw_solver

        if len(prescriptions) != n_loops or len(cuts) != len(props):
            raise ValueError("AMFlow Prescription/Cut length mismatch")
        if any(type(x) is not int or x not in (-1, 0, 1) for x in prescriptions):
            raise ValueError("AMFlow prescriptions must be -1, 0 or 1")
        if any(type(x) is not int or x not in (0, 1) for x in cuts):
            raise ValueError("AMFlow cuts must be 0 or 1")
        family_wl = wl_family_symbol(fam["family_id"])
        ctx = {
            "header_comment": header,
            "d0": _dimension_base(opts, spec, fam, ws),
            "amflow_dir_wl": encode_wl_path(amflow_dir, quote=True),
            "family_id": fam["family_id"],
            "family_wl": family_wl,
            "loops_wl": loops,
            "legs_wl": legs_wl,
            "conservation_wl": conservation_wl,
            "replacement_wl": kin_wl,
            "propagators_wl": props,
            "prescriptions_wl": [str(x) for x in prescriptions],
            "cut_wl": [str(x) for x in cuts],
            "numeric_wl": numeric_wl,
            # Recorded verbatim so downstream checks (pySecDec aux) reuse exactly this point.
            "kin_point_wl": "<|" + ", ".join(
                f"{encode_wl_string(str(k), quote=True)} -> {encode_wl_string(str(v), quote=True)}"
                for k, v in num_pt.items()
            ) + "|>",
            "targets_wl": [f"j[{family_wl}, {', '.join(str(a) for a in vec)}]" for vec in targets],
            "precision_digits": int(opts.get("precision_digits", 30)),
            "target_max_eps_order": target_max_ord,
            "amflow_epsorder": amflow_eps,
            "recursion_mode": rec_mode,
            "de_solver": de_solver,
            "ibp_reducer": reducer,
            "skip_reduction": bool(opts.get("skip_reduction", False)),
            "blade_dir_wl": encode_wl_path(blade_dir, quote=True) if blade_dir else "",
            "threads": int(opts.get("threads", 4)),
            "apply_msbar_factor": bool(opts.get("apply_msbar_factor", True)),
            "output_json_wl": encode_wl_path(out_json_target, quote=True),
        }
        rendered = render_template("amflow_solve.wl.j2", ctx, templates_dir=templates_dir)
        fname = opts.get("output_filename") or f"run_amflow_{fam['family_id']}.wl"
        entry_script = _validate_workspace_member(out_dir / fname, ws, write=True)
        entry_script.write_text(rendered, encoding="utf-8")
        generated_files.append(normalize_posix_path(entry_script))

    elif stage == "assemble":
        fam_id = validate_identifier(opts.get("family_id") or spec.get("family_id", "fam1"), "family_id")
        out_json = opts.get("output_json_path") or (out_dir / "assembled_summary.json")
        stripped_pref = validate_wl_math_expr(
            str(opts.get("stripped_prefactor_wl", spec.get("stripped_prefactor_wl", "1"))),
            field_name="stripped_prefactor_wl",
            allow_rules=False,
        )
        measure_raw = validate_wl_math_expr(
            str(opts.get("qft_to_target_measure_wl") or spec.get("qft_to_target_measure_wl") or "1"),
            field_name="measure_wl",
            allow_rules=False,
        )
        dim_raw = validate_wl_math_expr(
            str((spec.get("conventions") or {}).get("dimension", "4 - 2*eps")),
            field_name="dimension_wl",
            allow_rules=False,
        )
        ctx = {
            "header_comment": header,
            "family_id": fam_id,
            "ibp_rules_file_wl": encode_wl_path(opts.get("ibp_rules_file", ws / "04_ibp" / "ibp_reduction.json"), quote=True),
            "analytic_file_wl": encode_wl_path(opts.get("analytic_file", ws / "05_analytic" / "master_integrals_analytic.json"), quote=True),
            "numeric_file_wl": encode_wl_path(opts.get("numeric_file", ws / "05_numeric" / "master_integrals_numeric.json"), quote=True),
            "stripped_prefactor_wl": encode_wl_string(stripped_pref, quote=True),
            "measure_wl": encode_wl_string(measure_raw, quote=True),
            "target_max_eps_order": int(opts.get("target_max_eps_order", spec.get("target_max_eps_order", 0))),
            "dimension_wl": encode_wl_string(dim_raw, quote=True),
            "output_json_wl": encode_wl_path(out_json, quote=True),
        }
        rendered = render_template("assemble_report.wl.j2", ctx, templates_dir=templates_dir)
        entry_script = out_dir / f"assemble_{fam_id}.wl"
        entry_script.write_text(rendered, encoding="utf-8")
        generated_files.append(normalize_posix_path(entry_script))

    else:
        raise ValueError(
            f"Unsupported stage {stage!r}. Expected one of: {sorted(STAGE_DEFAULT_DIR)}"
        )

    assert entry_script is not None
    preview = "\n".join(entry_script.read_text(encoding="utf-8").splitlines()[:25])
    return {
        "stage": stage,
        "generated_files": generated_files,
        "entry_script_path": normalize_posix_path(entry_script),
        "ascii_safe_encoded": ascii_escaped,
        "preview_snippet": preview,
    }
