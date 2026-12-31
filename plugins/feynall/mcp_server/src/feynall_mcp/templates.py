"""Deterministic Jinja2 script & config generator targeting plugins/feynall/templates/."""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from feynall_mcp.accel.pak_canon import canonicalize_family_integrals
from feynall_mcp.accel.upstream_forks import resolve_engine_paths
from feynall_mcp.conventions import (
    _format_wl_numeric_val,
    choose_amflow_recursion_mode,
    compute_amflow_epsorder,
    detect_kinematic_region,
    detect_linear_propagators,
    kinematics_to_centerdot,
    qft_to_msbar_factor,
    to_centerdot_expr,
    translate_family_to_kira,
)
from feynall_mcp.encoding import (
    encode_wl_path,
    encode_wl_string,
    has_non_ascii,
    normalize_posix_path,
    resolve_plugin_root,
    validate_workspace_path,
)
from feynall_mcp.pysecdec_aux import (
    PYSECDEC_OUTPUT_NAME,
    PYSECDEC_SUBDIR,
    build_pysecdec_spec,
    select_amflow_only_masters,
)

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
    "pysecdec_aux": f"05_numeric/{PYSECDEC_SUBDIR}",
    "assemble": "06_report",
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
    if options.get("integrals"):
        return [list(v) for v in options["integrals"]]
    if spec.get("master_integrals"):
        return [list(m["indices"]) for m in spec["master_integrals"]]
    if spec.get("target_integrals"):
        return [list(t["indices"]) for t in spec["target_integrals"]]
    if family.get("amplitude_terms"):
        return [list(t["indices"]) for t in family["amplitude_terms"]]
    n_props = len(family.get("propagators_wl", []))
    return [[1] * max(n_props, 1)]


def _dimension_base(opts, spec, fam, ws: Path) -> int:
    dimension = opts.get("dimension") or (spec.get("conventions") or {}).get("dimension") or fam.get("dimension")
    if dimension is None and (ws / "project.json").is_file():
        project = json.loads((ws / "project.json").read_text(encoding="utf-8"))
        dimension = (project.get("conventions") or {}).get("dimension")
    match = re.fullmatch(r"\s*([1-9][0-9]*)\s*-\s*2\s*\*?\s*eps\s*", str(dimension or "4 - 2*eps"))
    if not match:
        raise ValueError("dimension must be D0 - 2*eps with positive integer D0")
    return int(match[1])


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
    numeric_file = validate_workspace_path(
        opts.get("numeric_path") or ws / "05_numeric" / "master_integrals_numeric.json", ws, write=False
    )
    if not numeric_file.is_file():
        raise ValueError(f"AMFlow numeric file not found: {numeric_file} (pySecDec only cross-checks AMFlow results)")
    numeric_bytes = numeric_file.read_bytes()
    numeric_data = json.loads(numeric_bytes)
    analytic_opt = opts.get("analytic_path")
    analytic_file = validate_workspace_path(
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
    out_dir = validate_workspace_path(ws / stage_sub, ws, write=True)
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
            output_json = normalize_posix_path(validate_workspace_path(custom_out_json, ws, write=True))
        else:
            output_json = normalize_posix_path(out_dir / PYSECDEC_OUTPUT_NAME)
        numeric_target = normalize_posix_path(numeric_file)

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    header = opts.get("header_comment") or f"Generated by FeynALL at {timestamp} from {spec_file.name}"
    numeric_sha = hashlib.sha256(numeric_bytes).hexdigest()
    ctx = {
        "header_comment": re.sub(r"[\x00-\x1f\x7f\x85\u2028\u2029]", " ", header),
        "spec_json_literal": repr(json.dumps(psd_spec, sort_keys=True)),
        "output_json_literal": repr(output_json),
        "build_dir_literal": repr("build"),
        "numeric_path_literal": repr(numeric_target),
        "numeric_sha256_literal": repr(numeric_sha),
    }
    rendered = render_template("pysecdec_aux.py.j2", ctx, templates_dir=templates_dir)
    fname = opts.get("output_filename") or f"run_pysecdec_aux_{fam['family_id']}.py"
    entry_script = validate_workspace_path(out_dir / fname, ws, write=True)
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


def generate_stage_scripts(
    *,
    stage: str,
    workspace_dir: str | Path,
    spec_path: str | Path,
    options: dict[str, Any] | None = None,
    templates_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Generate deterministic, reproducible .wl / YAML scripts for a pipeline stage."""
    opts = dict(options or {})
    ws = Path(workspace_dir).expanduser().resolve()
    spec_file = validate_workspace_path(spec_path, ws, write=False)
    spec = json.loads(spec_file.read_text(encoding="utf-8"))

    if stage == "pysecdec_aux":
        return _generate_pysecdec_aux(ws, spec_file, spec, opts, templates_dir)

    stage_sub = opts.get("output_subdir") or STAGE_DEFAULT_DIR.get(stage, "scripts")
    out_dir = validate_workspace_path(ws / stage_sub, ws, write=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    header = opts.get("header_comment") or f"Generated by FeynALL at {timestamp} from {spec_file.name}"
    ascii_escaped = has_non_ascii(str(ws)) or has_non_ascii(str(spec_file))

    generated_files: list[str] = []
    entry_script: Path | None = None

    if stage == "feynrules":
        fr_path = opts.get("fr_file") or spec.get("source_fr") or ""
        ascii_escaped = ascii_escaped or has_non_ascii(str(fr_path))
        ctx = {
            "header_comment": header,
            "fr_file_wl": encode_wl_path(fr_path, quote=True),
            "lagrangian_symbol": opts.get("lagrangian_symbol") or spec.get("lagrangian_symbol", "LQCD2"),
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
        process_wl = opts.get("process_wl") or (
            "{" + ", ".join(proc_in) + "} -> {" + ", ".join(proc_out) + "}"
        )
        ctx = {
            "header_comment": header,
            "model_prefix_wl": encode_wl_path(model_prefix, quote=True),
            "generic_model_wl": encode_wl_path(
                opts.get("generic_model") or spec.get("generic_model") or model_prefix,
                quote=True,
            ),
            "loop_order": int(opts.get("loop_order", spec.get("loop_order", 2))),
            "process_wl": process_wl,
            "exclude_rules_wl": opts.get("exclude_rules_wl", ""),
            "exclude_particles_wl": opts.get("exclude_particles_wl", []),
            "exclude_list_wl": opts.get(
                "exclude_list_wl",
                spec.get("exclude_topologies") or ["Tadpoles", "WFCorrections"],
            ),
            "prefactor_wl": str(opts.get("prefactor_wl", spec.get("prefactor_option", 1))),
            "output_dir_wl": encode_wl_path(out_dir, quote=True),
            "selected_indices": opts.get(
                "selected_indices",
                [d["index"] for d in spec.get("selected_diagrams", [])],
            ),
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
        family_data = {k: fam[k] for k in (
            "family_id", "loops", "external_momenta", "mass_dimensions", "conservation",
            "propagators_wl", "propagator_types", "isps", "cut_vector", "feynman_prescriptions",
        ) if k in fam}
        family_data["kinematics_wl"] = kinematics
        ctx = {
            "header_comment": header,
            "amp_file_wl": encode_wl_path(amp_file, quote=True),
            "family_id": fam["family_id"],
            "loops_wl": fam["loops"],
            "external_momenta_wl": fam.get("external_momenta", []),
            "kinematics_wl": kinematics,
            "propagators_wl": fam["propagators_wl"],
            "projector_wl": opts.get("projector_wl", ""),
            "family_json_wl": encode_wl_string(json.dumps(family_data), quote=True),
            "diagram_label_wl": encode_wl_string(str(opts.get("diagram_label") or spec.get("diagram_label") or Path(amp_file).stem), quote=True),
            "measure_wl": encode_wl_string(spec.get("qft_to_target_measure_wl") or qft_to_msbar_factor(len(fam["loops"])), quote=True),
            "fa_rules_wl": opts.get("fa_rules_wl", []),
            "incoming_momenta": opts.get("incoming_momenta", []),
            "outgoing_momenta": opts.get("outgoing_momenta", []),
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

        loops = opts.get("loops") or s3.get("loops") or [f"k{i}" for i in range(1, int(opts.get("loop_order", 2)) + 1)]
        ext_moms = opts.get("external_momenta", s3.get("external_momenta", []))
        conservation = opts.get("conservation", s3.get("conservation", []))
        kinematics = opts.get("kinematics_wl", s3.get("kinematics_wl", []))
        if isinstance(kinematics, str):
            kinematics = [kinematics]
        mass_dims = opts.get("mass_dimensions", s3.get("mass_dimensions", {}))
        fam_prefix = str(opts.get("family_prefix") or s3.get("family_prefix") or "fam")
        out_json = opts.get("output_json_path") or (out_dir / "amplitude_family.json")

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
            "projector_wl": opts.get("projector_wl", s3.get("projector_wl", "")),
            "fa_rules_wl": opts.get("fa_rules_wl", s3.get("fa_rules_wl", [])),
            "incoming_momenta": opts.get("incoming_momenta", s3.get("incoming_momenta", [])),
            "outgoing_momenta": opts.get("outgoing_momenta", s3.get("outgoing_momenta", [])),
            "family_prefix": fam_prefix,
            "auto_complete_isps": bool(opts.get("auto_complete_isps", s3.get("auto_complete_isps", True))),
            "pak_dedup": bool(opts.get("pak_dedup", s3.get("pak_dedup", True))),
            # Opt-in only: default keeps $LoadAddOns = {"FeynArts"} (no extra load time).
            "load_feynhelpers": bool(opts.get("load_feynhelpers", s3.get("load_feynhelpers", False))),
            "diagram_label_wl": encode_wl_string(
                str(opts.get("diagram_label") or spec.get("process_id") or spec.get("diagram_label") or fam_prefix),
                quote=True,
            ),
            "measure_wl": encode_wl_string(
                opts.get("qft_to_target_measure_wl")
                or spec.get("qft_to_target_measure_wl")
                or qft_to_msbar_factor(len(loops)),
                quote=True,
            ),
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

        target_file_name = opts.get("target_file", "targets")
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
            "loops_wl": fam["loops"],
            "external_momenta_wl": fam.get("external_momenta", []),
            "kinematics_wl": fam.get("kinematics_wl", []),
            "propagators_wl": fam["propagators_wl"],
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
        if not size or not targets or any(len(t) != size or any(type(a) is not int for a in t) for t in targets):
            raise ValueError("Blade needs one integer index per propagator")
        top = [int(any(t[i] > 0 for t in targets)) for i in range(size)]
        cuts = fam.get("cut_vector") or [0] * size
        # Blade prescriptions are per-propagator, so AMFlow's per-loop prescriptions cannot be reused directly.
        pres = opts.get("blade_prescriptions")
        if len(cuts) != size or any(c not in (0, 1) for c in cuts):
            raise ValueError("Invalid Blade cut vector")
        if pres is not None and (len(pres) != size or any(v not in (-1, 0, 1) for v in pres)):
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
            "conservation_wl": fam.get("conservation", []),
            "top_sector_wl": list(map(str, top)),
            "cut_wl": list(map(str, cuts)),
            "blade_prescriptions_wl": list(map(str, pres)) if pres is not None else None,
            "family_id": fam["family_id"],
            "loops_wl": fam["loops"],
            "external_momenta_wl": fam.get("external_momenta", []),
            "kinematics_wl": fam.get("kinematics_wl", []),
            "propagators_wl": fam["propagators_wl"],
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
        loops = fam["loops"]
        ext = fam.get("external_momenta", [])
        prop_cd = fam.get("propagators_centerdot_wl") or [to_centerdot_expr(p, loops, ext) for p in fam["propagators_wl"]]
        kin_cd = kinematics_to_centerdot(fam.get("kinematics_wl", []), loops, ext)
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
            st_dir = resolve_engine_paths(ws)["subtropica"]["path"]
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
            "normalization_wl": opts.get("normalization_wl") or conv.get("subtropica_custom_normalization_wl") or "Automatic",
            "gauge_wl": opts.get("gauge_wl") or conv.get("subtropica_gauge_wl") or "",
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
        entry_script = validate_workspace_path(out_dir / fname, ws, write=True)
        entry_script.write_text(rendered, encoding="utf-8")
        generated_files.append(normalize_posix_path(entry_script))

    elif stage == "amflow":
        fam = _extract_primary_family(spec)
        targets = _extract_target_indices(spec, fam, opts)
        loops = fam["loops"]
        n_loops = len(loops)
        props = fam["propagators_wl"]
        kin_wl = fam.get("kinematics_wl", [])
        num_pt = opts.get("numeric_point") or opts.get("numeric") or {k: 1 for k in fam.get("mass_dimensions", {})}

        has_linear = bool(detect_linear_propagators(props, loops))
        kin_region = detect_kinematic_region(kin_wl, numeric_point=num_pt, has_linear=has_linear)
        rec_mode = choose_amflow_recursion_mode(kin_region, has_linear)
        target_max_ord = int(opts.get("target_max_eps_order", spec.get("target_max_eps_order", 0)))
        amflow_eps = compute_amflow_epsorder(target_max_ord, n_loops, headroom=int(opts.get("headroom", 2)))

        amflow_dir = opts.get("amflow_dir")
        if not amflow_dir and not opts.get("target_workspace_root"):
            amflow_dir = resolve_engine_paths(ws)["amflow"]["path"]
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
        ctx = {
            "header_comment": header,
            "d0": _dimension_base(opts, spec, fam, ws),
            "amflow_dir_wl": encode_wl_path(amflow_dir, quote=True),
            "family_id": fam["family_id"],
            "loops_wl": loops,
            "legs_wl": fam.get("external_momenta", []),
            "conservation_wl": fam.get("conservation", []),
            "replacement_wl": kin_wl,
            "propagators_wl": props,
            "prescriptions_wl": [str(x) for x in prescriptions],
            "cut_wl": [str(x) for x in cuts],
            "numeric_wl": [f"{k} -> {_format_wl_numeric_val(v)}" for k, v in num_pt.items()],
            # Recorded verbatim so downstream checks (pySecDec aux) reuse exactly this point.
            "kin_point_wl": "<|" + ", ".join(
                f"{encode_wl_string(str(k), quote=True)} -> {encode_wl_string(str(v), quote=True)}"
                for k, v in num_pt.items()
            ) + "|>",
            "targets_wl": [f"j[{fam['family_id']}, {', '.join(str(a) for a in vec)}]" for vec in targets],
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
        entry_script = validate_workspace_path(out_dir / fname, ws, write=True)
        entry_script.write_text(rendered, encoding="utf-8")
        generated_files.append(normalize_posix_path(entry_script))

    elif stage == "assemble":
        fam_id = opts.get("family_id") or spec.get("family_id", "fam1")
        out_json = opts.get("output_json_path") or (out_dir / "assembled_summary.json")
        ctx = {
            "header_comment": header,
            "family_id": fam_id,
            "ibp_rules_file_wl": encode_wl_path(opts.get("ibp_rules_file", ws / "04_ibp" / "ibp_reduction.json"), quote=True),
            "analytic_file_wl": encode_wl_path(opts.get("analytic_file", ws / "05_analytic" / "master_integrals_analytic.json"), quote=True),
            "numeric_file_wl": encode_wl_path(opts.get("numeric_file", ws / "05_numeric" / "master_integrals_numeric.json"), quote=True),
            "stripped_prefactor_wl": encode_wl_string(str(opts.get("stripped_prefactor_wl", spec.get("stripped_prefactor_wl", "1"))), quote=True),
            "measure_wl": encode_wl_string(opts.get("qft_to_target_measure_wl") or spec.get("qft_to_target_measure_wl") or "1", quote=True),
            "target_max_eps_order": int(opts.get("target_max_eps_order", spec.get("target_max_eps_order", 0))),
            "dimension_wl": encode_wl_string((spec.get("conventions") or {}).get("dimension", "4 - 2*eps"), quote=True),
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
