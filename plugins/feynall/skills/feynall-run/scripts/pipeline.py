"""Universal schema-driven Stage 1-6 FeynALL multi-loop pipeline (Issue #10).

Drives ANY perturbative multi-loop QFT calculation strictly from a validated
ProcessPipelineSpec JSON (schemas.py) and templates/ with ZERO per-process
hardcoded propagators or bespoke WL files:

  Stage 1: FeynRules model export & hermiticity check (model_spec.json)
  Stage 2: FeynArts topology & diagram amplitude generation (diagrams_manifest.json)
  Stage 3: FeynCalc FCFAConvert + FCLoopFindTopologies + Pak deduplication +
           automatic quadratic ISP completion (amplitude_family.json)
  Stage 4: Generic IBP reduction via Blade/Kira (ibp_reduction.json)
  Stage 5: Paired SubTropica 2.0.0 analytic || AMFlow 2.0 numeric master integrals
           cross-checked to >= target precision digits (verification_report.json)
  Stage 6: Generic amplitude assembly & analytic-numeric cross-check (process_result.json)
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parents[2]
sys.path.insert(0, str(PLUGIN / "mcp_server" / "src"))
sys.path.insert(0, str(HERE))
os.environ.setdefault("FEYNALL_PLUGIN_ROOT", str(PLUGIN))

from feynall_mcp import server  # noqa: E402
from feynall_mcp.encoding import encode_wl_path  # noqa: E402
import masters  # noqa: E402
from model_check import engine_header  # noqa: E402

DEFAULT_TIMEOUT_SEC = 2400


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _validate(ws: Path, path: Path, schema_type: str, *, allow_warnings: bool = False) -> dict[str, Any]:
    res = server.spec_validate(schema_type=schema_type, path=str(path), workspace_dir=str(ws))
    if not res["valid"]:
        raise ValueError(f"{schema_type} validation failed for {path}: {res['errors']}")
    if not allow_warnings and res.get("warnings"):
        raise ValueError(f"{schema_type} validation warnings for {path}: {res['warnings']}")
    return json.loads(path.read_text(encoding="utf-8"))


def _run_job(
    ws: Path,
    entry: Path,
    jobs: list[dict[str, Any]],
    *,
    stage: str,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
    threads: int = 1,
) -> Path:
    submission = server.submit_job(
        str(ws),
        stage,
        str(entry),
        profile="local",
        resources={"threads": threads, "stage_inputs": True},
    )
    ticket = {"workspace_dir": str(ws), "job_id": submission["job_id"]}
    print(f"[pipeline] {stage}: {entry.name} ({ticket['job_id']})", flush=True)
    deadline = time.monotonic() + timeout_sec
    try:
        while True:
            state = server.job_status(**ticket, wait_seconds=15)["state"]
            if state in {"SUCCEEDED", "FAILED", "CANCELLED"}:
                break
            if time.monotonic() > deadline:
                raise TimeoutError(f"Job timed out after {timeout_sec}s: {ticket}")
    except (KeyboardInterrupt, TimeoutError):
        server.job_cancel(**ticket)
        raise
    fetched = server.job_fetch_outputs(**ticket)
    dest = Path(fetched["dest_dir"])
    jobs.append(
        {
            "id": ticket["job_id"],
            "stage": stage,
            "state": state,
            "path": str(dest.relative_to(ws)),
            "checksums_ok": fetched["checksums_ok"],
        }
    )
    _write_json(ws / "jobs.json", jobs)
    if state != "SUCCEEDED" or not fetched["checksums_ok"]:
        tail = server.job_logs(**ticket, tail_lines=25)
        raise RuntimeError(f"Stage {stage} failed: {jobs[-1]}\n{tail}")
    return dest


def _run_quick_script(ws: Path, entry: Path, engine_root: Path | None, timeout_sec: int = 55) -> str:
    header = engine_header(engine_root)
    res = server.wolfram_eval_quick(
        workspace_dir=str(ws),
        profile="local",
        timeout_sec=timeout_sec,
        code=header + "Get[" + encode_wl_path(entry) + "]",
    )
    log_text = res["stdout"] + ("\n" + "\n".join(res["messages"]) if res.get("messages") else "")
    entry.with_suffix(".log").write_text(log_text, encoding="utf-8")
    if res["exit_code"] != 0 or "$Aborted" in res["stdout"] or "[FeynALL][ERROR]" in res["stdout"]:
        raise RuntimeError(f"Script {entry.name} failed (rc={res['exit_code']}):\n{log_text[-1500:]}")
    return res["stdout"]


def _stage1_and_stage2(
    spec: dict[str, Any],
    ws: Path,
    engine_root: Path | None,
) -> dict[int, list[Path]]:
    """Run Stage 1 (FeynRules) and Stage 2 (FeynArts) for every loop order in spec."""
    model_name = spec["model_name"]
    if spec.get("source_fr_text"):
        fr_path = ws / f"{model_name}.fr"
        fr_path.write_text(spec["source_fr_text"], encoding="utf-8")
    elif spec.get("source_fr"):
        src_fr = Path(spec["source_fr"]).expanduser().resolve()
        fr_path = ws / src_fr.name
        fr_path.write_text(src_fr.read_text(encoding="utf-8"), encoding="utf-8")
    else:
        raise ValueError("ProcessPipelineSpec requires source_fr_text or source_fr")

    prefix = ws / "01_model" / model_name / model_name
    model_spec_path = ws / "01_model" / "model_spec.json"
    _write_json(
        model_spec_path,
        {
            "schema_version": "1.0",
            "model_name": model_name,
            "lagrangian_symbol": spec.get("lagrangian_symbol", "LTotal"),
            "source_fr": str(fr_path),
            "feynarts_model_prefix": str(prefix),
            "generic_model": str(prefix),
            "process": spec["process"],
        },
    )
    _validate(ws, model_spec_path, "model_spec")

    fr_entry = Path(
        server.generate_script(
            stage="feynrules",
            workspace_dir=str(ws),
            spec_path=str(model_spec_path),
            options={"output_subdir": "01_model"},
        )["entry_script_path"]
    )
    _run_quick_script(ws, fr_entry, engine_root)
    fr_summary = json.loads((ws / "01_model" / "feynrules_summary.json").read_text(encoding="utf-8"))
    if fr_summary.get("hermiticity") != "passed":
        raise ValueError(f"FeynRules hermiticity check failed: {fr_summary}")

    amps_by_loop: dict[int, list[Path]] = {}
    for lo in spec["loop_orders"]:
        subdir = f"02_diagrams/L{lo}"
        fa_entry = Path(
            server.generate_script(
                stage="feynarts",
                workspace_dir=str(ws),
                spec_path=str(model_spec_path),
                options={
                    "loop_order": lo,
                    "exclude_list_wl": spec.get("exclude_topologies", ["Reducible"]),
                    "exclude_particles_wl": spec.get("exclude_particles", []),
                    "prefactor_wl": str(spec.get("prefactor_option", 1)),
                    "output_subdir": subdir,
                },
            )["entry_script_path"]
        )
        _run_quick_script(ws, fa_entry, engine_root)
        manifest_path = ws / subdir / "diagrams_manifest.json"
        manifest = _validate(ws, manifest_path, "diagrams_manifest")
        selected = manifest.get("selected_diagrams", [])
        if not selected:
            raise ValueError(f"Stage 2 generated 0 diagrams for loop_order={lo}")
        amp_paths = [Path(d["amp_file"]) for d in selected]
        for ap in amp_paths:
            txt = ap.read_text(encoding="utf-8")
            if "FeynAmp[GraphID[" not in txt or "$Failed" in txt:
                raise ValueError(f"Invalid FeynArts amplitude file: {ap}")
        amps_by_loop[lo] = amp_paths
        print(f"[pipeline] Stage 2 L={lo}: {len(amp_paths)} diagram(s) validated", flush=True)

    return amps_by_loop


def run_schema_driven_pipeline(
    spec_path: Path,
    ws: Path,
    *,
    engine_root: Path | None = None,
    blade_dir: Path | None = None,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
) -> dict[str, Any]:
    """Execute the full schema-driven Stage 1-6 pipeline for any ProcessPipelineSpec JSON."""
    if ws.exists():
        raise FileExistsError(f"Workspace already exists (fresh workspace required): {ws}")
    ws.mkdir(parents=True)
    os.environ.setdefault("FEYNALL_ENGINES_ROOT", str(Path.home() / ".feynall" / "engines"))
    os.environ.update(
        FEYNALL_DATA_DIR=str(ws / "data"),
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1",
        MKL_NUM_THREADS="1",
    )

    spec_raw = json.loads(spec_path.read_text(encoding="utf-8"))
    staged_spec = ws / "process_pipeline.json"
    _write_json(staged_spec, spec_raw)
    spec = _validate(ws, staged_spec, "process_pipeline")

    # Stage 0: project.json
    proj_path = ws / "project.json"
    _write_json(
        proj_path,
        {
            "schema_version": "1.0",
            "project_name": spec["process_id"],
            "workspace_root": str(ws),
            "conventions": spec.get("conventions", {}),
        },
    )
    _validate(ws, proj_path, "project")

    resolved_blade = masters.resolve_blade_dir(blade_dir)
    if not masters._is_valid_blade_dir(resolved_blade):
        raise FileNotFoundError(f"Compiled Blade installation not found at {resolved_blade}")

    jobs: list[dict[str, Any]] = []
    checks: dict[str, bool] = {}

    # Stages 1 & 2: FeynRules -> FeynArts
    amps_by_loop = _stage1_and_stage2(spec, ws, engine_root)
    checks["stage1_feynrules_hermiticity"] = True
    checks["stage2_feynarts_diagrams"] = True

    s3 = spec.get("stage3", {})
    mpol = spec.get("masters_policy", {})
    target_order = int(mpol.get("target_max_eps_order", 0))
    target_digits = int(mpol.get("precision_digits", 20))
    numeric_point = mpol.get("numeric_point", {})
    threads = int(mpol.get("threads", 1))
    subtraction = mpol.get("subtraction", "Automatic")

    families_discovered: list[str] = []
    masters_verified: dict[str, Any] = {}
    assembled_observables: dict[str, Any] = {}

    for lo in spec["loop_orders"]:
        loop_names = [f"k{i}" for i in range(1, lo + 1)]
        s3_sub = f"03_amplitude/L{lo}"
        fam_prefix = f"{s3.get('family_prefix', 'fam')}L{lo}"

        # Stage 3: Generic auto-family extraction + Pak dedup + automatic quadratic ISP completion
        s3_entry = Path(
            server.generate_script(
                stage="feyncalc_auto",
                workspace_dir=str(ws),
                spec_path=str(staged_spec),
                options={
                    "amp_files": [str(p) for p in amps_by_loop[lo]],
                    "loops": loop_names,
                    "loop_order": lo,
                    "family_prefix": fam_prefix,
                    "diagram_label": f"{spec['process_id']}_L{lo}",
                    "output_subdir": s3_sub,
                },
            )["entry_script_path"]
        )
        _run_quick_script(ws, s3_entry, engine_root, timeout_sec=55)
        amp_fam_path = ws / s3_sub / "amplitude_family.json"
        amp_fam = _validate(ws, amp_fam_path, "amplitude_family")
        if not amp_fam.get("gli_round_trip"):
            raise ValueError(f"Stage 3 algebraic GLI round-trip failed at L={lo}")
        checks[f"stage3_L{lo}_auto_family_roundtrip"] = True

        for fam in amp_fam["families"]:
            fam_id = fam["family_id"]
            families_discovered.append(fam_id)

            # Write single-family contract for Stages 4 & 5
            fam_spec_path = ws / f"03_amplitude/L{lo}/{fam_id}_family.json"
            _write_json(
                fam_spec_path,
                {
                    "schema_version": "1.0",
                    "diagram_label": f"{spec['process_id']}_{fam_id}",
                    "stripped_prefactor_wl": amp_fam.get("stripped_prefactor_wl", "1"),
                    "qft_to_target_measure_wl": amp_fam.get("qft_to_target_measure_wl", "1"),
                    "auto_discovered": True,
                    "families": [fam],
                },
            )
            _validate(ws, fam_spec_path, "amplitude_family")

            # Stage 4: Generic IBP reduction via Blade (filter scaleless zeros via Pak/Lee)
            raw_targets = [t["indices"] for t in fam["amplitude_terms"]]
            pak_info = server.pak_canonicalize(str(fam_spec_path), raw_targets, str(ws))
            # pak_canon marks Lee-scaleless integrals with ``scaleless_zero`` (never ``is_scaleless``).
            unique_non_scaleless = [
                list(item["indices"])
                for item in pak_info["canonical_integrals"]
                if not item.get("scaleless_zero", False)
            ]
            scaleless_vecs = [
                list(item["indices"])
                for item in pak_info["canonical_integrals"]
                if item.get("scaleless_zero", False)
            ]
            # Preserve unique integer index tuples in deterministic order
            seen_idx: set[tuple[int, ...]] = set()
            targets_dedup: list[list[int]] = []
            for vec in unique_non_scaleless:
                tup = tuple(vec)
                if tup not in seen_idx:
                    seen_idx.add(tup)
                    targets_dedup.append(vec)
            if not targets_dedup:
                assembled_observables[fam_id] = {"status": "scaleless_zero", "loop_order": lo}
                checks[f"stage4_{fam_id}_scaleless"] = True
                continue

            ibp_sub = f"04_ibp/{fam_id}"
            ibp_json_path = ws / ibp_sub / "ibp_reduction.json"
            ibp_entry = Path(
                server.generate_script(
                    stage="ibp_blade",
                    workspace_dir=str(ws),
                    spec_path=str(fam_spec_path),
                    options={
                        "integrals": targets_dedup,
                        "amplitude_terms": fam["amplitude_terms"],
                        "scaleless_zero_integrals": scaleless_vecs,
                        "emit_ibp_reduction_json": True,
                        "ibp_reduction_json_path": str(ibp_json_path),
                        "blade_dir": str(resolved_blade),
                        "threads": threads,
                        "output_subdir": ibp_sub,
                    },
                )["entry_script_path"]
            )
            _run_job(ws, ibp_entry, jobs, stage=f"ibp_blade_{fam_id}", timeout_sec=timeout_sec, threads=threads)
            ibp_data = _validate(ws, ibp_json_path, "ibp_reduction")
            if not ibp_data["reduction_complete"] or ibp_data["unreduced_integrals"]:
                raise ValueError(f"Incomplete IBP reduction for {fam_id}: {ibp_data}")
            checks[f"stage4_{fam_id}_ibp_complete"] = True

            master_vecs = [m["indices"] for m in ibp_data["master_integrals"]]
            if not master_vecs:
                assembled_observables[fam_id] = {"status": "reduced_to_zero", "loop_order": lo}
                continue

            # Stage 5: Dual-backend master integrals (SubTropica 2.0.0 analytic || AMFlow 2.0 numeric)
            st_sub = f"05_analytic/{fam_id}"
            amf_sub = f"05_numeric/{fam_id}"
            st_out = ws / st_sub / "master_integrals_analytic.json"
            amf_out = ws / amf_sub / "master_integrals_numeric.json"

            st_entry = Path(
                server.generate_script(
                    stage="subtropica",
                    workspace_dir=str(ws),
                    spec_path=str(fam_spec_path),
                    options={
                        "integrals": master_vecs,
                        "order": target_order,
                        "subtraction": subtraction,
                        "output_subdir": st_sub,
                        "output_json_path": "./master_integrals_analytic.json",
                    },
                )["entry_script_path"]
            )
            st_dest = _run_job(ws, st_entry, jobs, stage=f"subtropica_{fam_id}", timeout_sec=timeout_sec, threads=1)
            st_file = st_dest / "master_integrals_analytic.json"
            if not st_file.is_file():
                raise RuntimeError(f"SubTropica failed to produce {st_file}")
            st_out.parent.mkdir(parents=True, exist_ok=True)
            st_out.write_bytes(st_file.read_bytes())
            _validate(ws, st_out, "master_integrals_analytic")

            amf_entry = Path(
                server.generate_script(
                    stage="amflow",
                    workspace_dir=str(ws),
                    spec_path=str(fam_spec_path),
                    options={
                        "integrals": master_vecs,
                        "numeric_point": numeric_point,
                        "target_max_eps_order": target_order,
                        "precision_digits": max(target_digits + 5, 25),
                        "threads": threads,
                        "blade_dir": str(resolved_blade),
                        "output_subdir": amf_sub,
                        "output_json_path": "./master_integrals_numeric.json",
                    },
                )["entry_script_path"]
            )
            amf_dest = _run_job(ws, amf_entry, jobs, stage=f"amflow_{fam_id}", timeout_sec=timeout_sec, threads=threads)
            amf_file = amf_dest / "master_integrals_numeric.json"
            if not amf_file.is_file():
                raise RuntimeError(f"AMFlow failed to produce {amf_file}")
            amf_out.parent.mkdir(parents=True, exist_ok=True)
            amf_out.write_bytes(amf_file.read_bytes())
            _validate(ws, amf_out, "master_integrals_numeric")

            # Cross-verify SubTropica analytic vs AMFlow numeric master integrals
            ver_report = server.compare_numeric(
                str(st_out),
                str(amf_out),
                kin_point=numeric_point or None,
                target_digits=target_digits,
                workspace_dir=str(ws),
            )
            if not ver_report["passed"]:
                raise ValueError(f"Stage 5 dual-backend mismatch for {fam_id}: {ver_report['integrals']}")
            min_digits = min(item["min_matching_digits"] for item in ver_report["integrals"])
            checks[f"stage5_{fam_id}_dual_backend_{target_digits}d"] = True
            masters_verified[fam_id] = {
                "loop_order": lo,
                "n_masters": len(master_vecs),
                "master_indices": master_vecs,
                "min_matching_digits": min_digits,
                "analytic_sha256": sha256(st_out.read_bytes()).hexdigest(),
                "numeric_sha256": sha256(amf_out.read_bytes()).hexdigest(),
                "propagators_wl": fam["propagators_wl"],
                "auto_isps": fam.get("isps", []),
            }

            # Stage 6: Generic assembly substituting verified analytic & numeric masters
            asm_sub = f"06_report/{fam_id}"
            asm_json = ws / asm_sub / "assembled_summary.json"
            asm_entry = Path(
                server.generate_script(
                    stage="assemble",
                    workspace_dir=str(ws),
                    spec_path=str(fam_spec_path),
                    options={
                        "family_id": fam_id,
                        "ibp_rules_file": str(ibp_json_path),
                        "analytic_file": str(st_out),
                        "numeric_file": str(amf_out),
                        "stripped_prefactor_wl": "1",
                        "qft_to_target_measure_wl": "1",
                        "target_max_eps_order": target_order,
                        "output_subdir": asm_sub,
                        "output_json_path": str(asm_json),
                    },
                )["entry_script_path"]
            )
            _run_quick_script(ws, asm_entry, engine_root, timeout_sec=55)
            asm_data = json.loads(asm_json.read_text(encoding="utf-8"))
            assembled_observables[fam_id] = {
                "loop_order": lo,
                "assembled_amplitude_wl": asm_data["assembled_amplitude_wl"],
                "assembled_amplitude_tex": asm_data["assembled_amplitude_tex"],
                "numeric_amplitude_wl": asm_data["numeric_amplitude_wl"],
                "input_sha256": asm_data["input_sha256"],
            }
            checks[f"stage6_{fam_id}_assembled"] = True

    # Optional schema-driven post-assembly verification checks (e.g. exact UV poles / analytic vs numeric)
    post_checks = spec.get("assembly", {}).get("wl_checks")
    if post_checks:
        chk_script = ws / "06_report" / "run_post_checks.wl"
        chk_out = ws / "06_report" / "post_checks.json"
        asm_map_json = json.dumps(assembled_observables)
        chk_lines = [
            '$CharacterEncoding = "UTF-8";',
            f'asmMap = ImportString[{json.dumps(asm_map_json)}, "RawJSON"];',
            "postChecks = <||>;",
            "postValues = <||>;",
        ]
        for cname, expr_wl in post_checks.items():
            chk_lines.append(f'postChecks[{json.dumps(cname)}] = TrueQ[{expr_wl}];')
        for vname, expr_wl in spec.get("assembly", {}).get("wl_values", {}).items():
            chk_lines.append(f'postValues[{json.dumps(vname)}] = ToString[{expr_wl}, InputForm];')
        chk_lines.append(
            f'Export[{encode_wl_path(chk_out, quote=True)}, <|"checks" -> postChecks, "values" -> postValues|>, "RawJSON"];'
        )
        chk_lines.append('Print["[FeynALL][Stage 6] Post-assembly checks complete."];')
        chk_script.write_text("\n".join(chk_lines) + "\n", encoding="utf-8")
        _run_quick_script(ws, chk_script, engine_root, timeout_sec=55)
        post_data = json.loads(chk_out.read_text(encoding="utf-8"))
        for k, v in post_data.get("checks", {}).items():
            checks[k] = bool(v)
        assembled_observables["post_values"] = post_data.get("values", {})

    if not checks or not all(v is True for v in checks.values()):
        raise ValueError(f"One or more pipeline checks failed: {checks}")

    result_payload = {
        "schema_version": "1.0",
        "process_id": spec["process_id"],
        "pipeline_mode": "schema_driven",
        "loop_orders": spec["loop_orders"],
        "families_discovered": families_discovered,
        "master_integrals_verified": masters_verified,
        "assembled_observables": assembled_observables,
        "checks": checks,
        "jobs": jobs,
    }
    res_path = ws / "06_report" / "process_result.json"
    _write_json(res_path, result_payload)
    _validate(ws, res_path, "process_result")
    _write_json(ws / "result.json", result_payload)
    _write_json(ws / "summary.json", result_payload)
    print(
        f"[pipeline] SUCCEEDED {spec['process_id']}: "
        f"{len(families_discovered)} auto-discovered family(ies), {len(checks)} checks passed.",
        flush=True,
    )
    return result_payload


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--spec", type=Path, required=True, help="Path to ProcessPipelineSpec JSON")
    ap.add_argument("--output", type=Path, help="Fresh workspace output directory")
    ap.add_argument("--engine-root", type=Path, help="Optional Wolfram Applications directory")
    ap.add_argument("--blade-dir", type=Path, help="Compiled Blade directory")
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SEC)
    args = ap.parse_args()

    if args.output:
        ws = args.output.expanduser().resolve()
    else:
        ws = Path(tempfile.mkdtemp(prefix="feynall-pipeline-")).resolve() / args.spec.stem
    run_schema_driven_pipeline(
        args.spec.expanduser().resolve(),
        ws,
        engine_root=args.engine_root,
        blade_dir=args.blade_dir,
        timeout_sec=args.timeout,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
