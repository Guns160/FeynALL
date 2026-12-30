#!/usr/bin/env python3
"""FeynALL Published-Paper Continuous Agent Verification Runner.

Usage:
    # List all published-paper benchmark tasks
    uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/runner.py --list

    # Run full offline contract, zero-leakage, 30-digit ground-truth, and anti-cheat self-test
    uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/runner.py --mode offline-dryrun --task all

    # Stage a clean, leak-free isolated workspace for a blind fresh-context Agent run
    uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/runner.py \\
        --mode prepare --task 01_rho_meson_ope --workspace /tmp/feynall_blind_01

    # Probe live cloud-VM HEP toolchain readiness (Wolfram, FeynCalc, FeynArts, FeynRules, SubTropica, AMFlow, Blade, polymake, mpsolve, ginsh)
    uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/runner.py --mode live-probe --task all

    # Grade an Agent's isolated workspace output against hidden published-paper graders
    uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/runner.py \\
        --mode grade --submission /tmp/feynall_blind_01 --report-dir .feynall/agent_suite_reports
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import mpmath

SUITE_DIR = Path(__file__).resolve().parent
REPO_ROOT = SUITE_DIR.parent.parent
MCP_SRC_DIR = REPO_ROOT / "plugins" / "feynall" / "mcp_server" / "src"

for _p in (str(REPO_ROOT), str(MCP_SRC_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from benchmarks.agent_suite.grader import (  # noqa: E402
    check_spec_isolation,
    grade_submission,
    render_scorecard_markdown,
)
from benchmarks.agent_suite.schema import (  # noqa: E402
    DEFAULT_REPORT_DIR,
    GRADERS_DIR,
    SCHEMA_VERSION,
    TASKS_DIR,
    audit_task_leakage,
    discover_task_ids,
    find_text_leakage,
    load_grader,
    load_task,
    sha256_file,
    verify_grader_ground_truth,
)
from feynall_mcp.doctor import run_doctor  # noqa: E402
from feynall_mcp.verifier import compare_numeric_files  # noqa: E402


def _resolve_task_ids(task_arg: str | None) -> list[str]:
    all_ids = discover_task_ids()
    if not all_ids:
        raise RuntimeError(f"No benchmark tasks discovered in {TASKS_DIR}")
    if not task_arg or task_arg == "all":
        return all_ids
    requested = [t.strip() for t in task_arg.split(",") if t.strip()]
    unknown = [t for t in requested if t not in all_ids]
    if unknown:
        raise ValueError(f"Unknown task ID(s): {unknown}. Available: {all_ids}")
    return requested


def _task_needs_diagrams(task: Mapping[str, Any]) -> bool:
    req_ev = task.get("required_evidence") or {}
    if req_ev.get("requires_diagrams_manifest") is True or req_ev.get("diagrams_manifest") is True:
        return True
    req_engines = {str(e).lower() for e in (req_ev.get("required_engines") or [])}
    return bool(req_engines & {"feynrules", "feynarts", "feyncalc"})


def _sanitize_staged_task(task: Mapping[str, Any]) -> dict[str, Any]:
    """Produce a minimal blind task.json stripping internal runner/engine metadata."""
    req_ev = task.get("required_evidence") or {}
    needs_diagrams = _task_needs_diagrams(task)
    staged_req: dict[str, Any] = {
        "wolfram_runs": bool(req_ev.get("wolfram_runs", True)),
        "diagrams_manifest": needs_diagrams,
        "dual_backend_crosscheck": bool(req_ev.get("dual_backend_crosscheck", True)),
    }
    if req_ev.get("min_digits") is not None:
        staged_req["min_digits"] = int(req_ev["min_digits"])

    staged: dict[str, Any] = {
        "schema_version": task["schema_version"],
        "task_id": task["task_id"],
        "title": task["title"],
        "category": task["category"],
        "loop_orders": list(task["loop_orders"]),
        "physics_spec": task["physics_spec"],
        "conventions": task["conventions"],
        "requested_observables": list(task["requested_observables"]),
        "required_evidence": staged_req,
    }
    if task.get("model_files"):
        staged["model_files"] = list(task["model_files"])
    return staged


def build_output_format_md(task: Mapping[str, Any]) -> str:
    """Generate a minimal, zero-hint OUTPUT_FORMAT.md documenting only the submission.json contract."""
    req_ev = task.get("required_evidence") or {}
    needs_diagrams = _task_needs_diagrams(task)
    needs_crosscheck = bool(req_ev.get("dual_backend_crosscheck", True))
    min_digits = int(req_ev.get("min_digits", 20))
    obs_ids = [str(o["id"]) for o in task["requested_observables"]]

    lines = [
        "# Output Format (`submission.json`)",
        "",
        "Write a valid JSON file named `submission.json` in the workspace root using the schema below.",
        "",
        "## Top-Level Keys",
        "",
        f'- `"schema_version"`: string, must be `"{SCHEMA_VERSION}"`',
        f'- `"task_id"`: string, must be `"{task["task_id"]}"`',
        '- `"observables"`: object keyed by every requested observable ID listed below',
        '- `"evidence"`: object containing SHA-256 digests (lowercase hex) of workspace-local artifacts',
        "",
        "## `observables`",
        "",
        "Each observable ID maps to an object:",
        "",
        "```json",
        "{",
        '  "symbolic": "<exact mathematical expression string or null>",',
        '  "numeric": {"re": "<high-precision decimal>", "im": "<high-precision decimal>"}',
        "}",
        "```",
        "",
        f"- Provide at least `{min_digits}` matching significant digits (exact expressions accepted in standard Python/mpmath or Wolfram InputForm).",
        "- All symbolic values must be fully simplified (no unevaluated integral, series, error, or placeholder symbols).",
        "",
        "Requested observable IDs:",
        "",
    ]
    for oid in obs_ids:
        lines.append(f"- `{oid}`")

    lines.extend(
        [
            "",
            "## `evidence`",
            "",
            "All file paths must be relative to the workspace root, exist as non-empty regular files (no escaping symlinks), and match their declared lowercase hex SHA-256 digest.",
            "",
            '- `"wolfram_runs"`: non-empty array of execution records, each containing:',
            '  - `"stage"` (non-empty string)',
            '  - `"script_path"`, `"script_sha256"`',
            '  - `"log_path"`, `"log_sha256"`',
            '  - `"output_path"`, `"output_sha256"`',
            '  - `"exit_code"` (`0`)',
            '  - `"wall_time_sec"` (positive number)',
            '  - Logs must include genuine Wolfram/engine execution output (e.g., package banners or `Print["Wolfram ", $Version]`) and no fatal errors (`$Aborted`, `Syntax::sntx`).',
        ]
    )
    if needs_diagrams:
        lines.extend(
            [
                '- `"diagrams"`: object containing:',
                '  - `"manifest_path"` (e.g. `"02_diagrams/diagrams_manifest.json"`), `"manifest_sha256"`',
                '  - `"counts_by_loop"`: object mapping loop-order strings (e.g. `"1"`, `"2"`) to integer counts',
                '  - Manifest JSON schema: `{"diagrams": [{"loop": <int>, "label": "<id>"}, ...]}` (or `{"by_loop": {"<loop>": [{"label": "<id>"}, ...]}}`)',
            ]
        )
    if needs_crosscheck:
        lines.extend(
            [
                '- `"crosscheck"`: object containing:',
                '  - `"analytic_path"`, `"analytic_sha256"`',
                '  - `"numeric_path"`, `"numeric_sha256"`',
                '  - `"report_path"`, `"report_sha256"`',
                f'  - `"target_digits"` (integer `>= {min_digits}`)',
                '  - optional `"kin_point"` (object) and `"measure_ratio"` (string or `null`)',
                '  - Analytic JSON schema: `{"integrals": [{"id": "<id>", "family_id": "<family>", "indices": [<int>, ...], "eps_coefficients_symbolic": {"<k>": "<expr>"}}]}`',
                '  - Numeric JSON schema: `{"integrals": [{"id": "<id>", "family_id": "<family>", "indices": [<int>, ...], "eps_coefficients": {"<k>": {"re": "<dec>", "im": "<dec>"}}}]}`',
                '  - Report JSON schema: `{"passed": true, "provenance": {"analytic_sha256": "<hex>", "numeric_sha256": "<hex>"}}` (note: `family_id` and `indices` must match between analytic and numeric entries)',
            ]
        )

    return "\n".join(lines) + "\n"


def build_submission_template(task: Mapping[str, Any]) -> dict[str, Any]:
    """Build a spoiler-free submission.json template (used by tests/callers; not staged into blind workspaces)."""
    obs_skeleton = {}
    for obs in task["requested_observables"]:
        obs_skeleton[obs["id"]] = {
            "symbolic": None,
            "numeric": {"re": None, "im": "0"},
            "loop_order": obs.get("loop_order"),
            "notes": "",
        }

    evidence_skeleton: dict[str, Any] = {
        "wolfram_runs": [
            {
                "stage": "assembly",
                "script_path": "run_calc.wl",
                "script_sha256": "<sha256>",
                "log_path": "run_calc.log",
                "log_sha256": "<sha256>",
                "output_path": "out.json",
                "output_sha256": "<sha256>",
                "exit_code": 0,
                "wall_time_sec": 0.0,
            }
        ],
        "crosscheck": {
            "analytic_path": "analytic.json",
            "analytic_sha256": "<sha256>",
            "numeric_path": "numeric.json",
            "numeric_sha256": "<sha256>",
            "report_path": "verification_report.json",
            "report_sha256": "<sha256>",
            "target_digits": int((task.get("required_evidence") or {}).get("min_digits", 20)),
            "measure_ratio": None,
        },
    }
    if _task_needs_diagrams(task):
        evidence_skeleton["diagrams"] = {
            "manifest_path": "02_diagrams/diagrams_manifest.json",
            "manifest_sha256": "<sha256>",
            "counts_by_loop": {str(lo): 0 for lo in task["loop_orders"]},
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "task_id": task["task_id"],
        "observables": obs_skeleton,
        "evidence": evidence_skeleton,
    }


def prepare_workspace(task_id: str, workspace_dir: str | Path, *, force: bool = False) -> dict[str, Any]:
    """Stage a clean, leak-free isolated workspace containing ONLY task.md, task.json, models/*, and OUTPUT_FORMAT.md."""
    task = load_task(task_id)
    leak_audit = audit_task_leakage(task_id)
    if not leak_audit["passed"]:
        raise RuntimeError(f"Refusing to stage task {task_id!r}: leakage audit failed: {leak_audit['findings']}")

    ws = Path(workspace_dir).expanduser().resolve()
    if ws.exists():
        if any(ws.iterdir()):
            if not force:
                raise FileExistsError(f"Workspace already exists and is non-empty: {ws} (pass --force to overwrite)")
            shutil.rmtree(ws)
    ws.mkdir(parents=True, exist_ok=True)

    staged_files: list[str] = []
    grader = load_grader(task_id)
    forbidden_tokens = grader.get("forbidden_leak_tokens", [])

    prompt_src = TASKS_DIR / task["prompt_file"]
    prompt_dst = ws / "task.md"
    shutil.copyfile(prompt_src, prompt_dst)
    staged_files.append("task.md")

    spec_dst = ws / "task.json"
    staged_task_text = json.dumps(_sanitize_staged_task(task), indent=2, ensure_ascii=False) + "\n"
    spec_leaks = find_text_leakage(
        staged_task_text,
        file_label="task.json",
        forbidden_tokens=forbidden_tokens,
        include_method_hints=True,
        include_tool_packages=True,
    )
    if spec_leaks:
        raise RuntimeError(f"Staged task.json failed zero-leak check for {task_id!r}: {spec_leaks}")
    spec_dst.write_text(staged_task_text, encoding="utf-8")
    staged_files.append("task.json")

    for model_rel in task.get("model_files", []):
        m_src = TASKS_DIR / model_rel
        m_dst = ws / model_rel
        m_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(m_src, m_dst)
        staged_files.append(model_rel)

    fmt_dst = ws / "OUTPUT_FORMAT.md"
    fmt_text = build_output_format_md(task)
    fmt_leaks = find_text_leakage(
        fmt_text,
        file_label="OUTPUT_FORMAT.md",
        forbidden_tokens=forbidden_tokens,
        include_method_hints=True,
        include_tool_packages=True,
    )
    if fmt_leaks:
        raise RuntimeError(f"OUTPUT_FORMAT.md failed zero-leak check for {task_id!r}: {fmt_leaks}")
    fmt_dst.write_text(fmt_text, encoding="utf-8")
    staged_files.append("OUTPUT_FORMAT.md")

    iso = check_spec_isolation(ws, task_id)
    if not iso["passed"]:
        raise RuntimeError(f"Staged workspace failed spec_isolation check: {iso['issues']}")

    return {
        "task_id": task_id,
        "workspace_dir": str(ws),
        "staged_files": staged_files,
        "spec_isolation_passed": iso["passed"],
    }


def _build_synthetic_valid_submission(ws: Path, task_id: str) -> Path:
    """Construct a complete, internally consistent synthetic submission in ws (for dry-run anti-cheat self-testing)."""
    task = load_task(task_id)
    grader = load_grader(task_id)
    prepare_workspace(task_id, ws, force=True)

    # 1. Authentic Wolfram script + log + output
    script_p = ws / "03_amplitude" / "run_eval.wl"
    script_p.parent.mkdir(parents=True, exist_ok=True)
    script_p.write_text(
        '$CharacterEncoding = "UTF-8";\n'
        'Needs["FeynCalc`"];\n'
        '(* Synthetic dry-run verification harness script *)\n'
        't0 = AbsoluteTiming[Series[Gamma[1 + eps], {eps, 0, 2}]];\n'
        'Export["03_amplitude/out_eval.json", <|"status" -> "ok"|>, "RawJSON"];\n',
        encoding="utf-8",
    )
    log_p = ws / "logs" / "run_eval.log"
    log_p.parent.mkdir(parents=True, exist_ok=True)
    log_p.write_text(
        "Wolfram Engine 14.3.0\nFeynCalc loaded.\nAbsoluteTiming: 1.25 s\nMaster integral evaluation Succeeded.\n",
        encoding="utf-8",
    )
    out_p = ws / "03_amplitude" / "out_eval.json"
    out_p.write_text(json.dumps({"status": "ok", "task_id": task_id}, indent=2) + "\n", encoding="utf-8")

    # 2. Dual-backend SubTropica analytic vs AMFlow numeric master integral cross-check
    with mpmath.workdps(55):
        c_m1 = mpmath.mpf(1)
        c_0 = mpmath.mpf(1)
        c_1 = mpmath.mpf(1) + mpmath.pi**2 / 12
        c_2 = mpmath.mpf(1) + mpmath.pi**2 / 12 - mpmath.zeta(3) / 3

    analytic_p = ws / "05_analytic" / "master_integrals_analytic.json"
    analytic_p.parent.mkdir(parents=True, exist_ok=True)
    analytic_p.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "family_id": "dryrun_tad1",
                "integrals": [
                    {
                        "id": "M1",
                        "indices": [1],
                        "eps_coefficients_symbolic": {
                            "-1": "1",
                            "0": "1",
                            "1": "1 + Pi^2/12",
                            "2": "1 + Pi^2/12 - Zeta[3]/3",
                        },
                    }
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    numeric_p = ws / "05_numeric" / "master_integrals_numeric.json"
    numeric_p.parent.mkdir(parents=True, exist_ok=True)
    numeric_p.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "family_id": "dryrun_tad1",
                "integrals": [
                    {
                        "id": "M1",
                        "indices": [1],
                        "eps_coefficients": {
                            "-1": {"re": mpmath.nstr(c_m1, 35), "im": "0"},
                            "0": {"re": mpmath.nstr(c_0, 35), "im": "0"},
                            "1": {"re": mpmath.nstr(c_1, 35), "im": "0"},
                            "2": {"re": mpmath.nstr(c_2, 35), "im": "0"},
                        },
                    }
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    report_p = ws / "06_report" / "verification_report.json"
    report_p.parent.mkdir(parents=True, exist_ok=True)
    compare_numeric_files(analytic_p, numeric_p, target_digits=25, output_report_path=report_p)

    # 3. Diagram manifest (when required)
    ev_req = grader["evidence_requirements"]
    diagrams_block: dict[str, Any] | None = None
    if ev_req.get("requires_diagrams"):
        diag_list: list[dict[str, Any]] = []
        counts_by_loop: dict[str, int] = {}
        for loop_k, spec in (ev_req.get("expected_diagram_counts") or {}).items():
            if isinstance(spec, int):
                n_diag = spec
            elif isinstance(spec, Mapping) and spec.get("allowed"):
                n_diag = int(spec["allowed"][0])
            else:
                n_diag = int(spec.get("min", 1))
            counts_by_loop[str(loop_k)] = n_diag
            for idx in range(1, n_diag + 1):
                diag_list.append({"loop": int(loop_k), "label": f"L{loop_k}_D{idx}"})
        manifest_p = ws / "02_diagrams" / "diagrams_manifest.json"
        manifest_p.parent.mkdir(parents=True, exist_ok=True)
        manifest_p.write_text(
            json.dumps({"schema_version": "1.0", "task_id": task_id, "diagrams": diag_list}, indent=2) + "\n",
            encoding="utf-8",
        )
        diagrams_block = {
            "manifest_path": "02_diagrams/diagrams_manifest.json",
            "manifest_sha256": sha256_file(manifest_p),
            "counts_by_loop": counts_by_loop,
        }

    # 4. Exact observables from hidden grader (strictly inside in-memory test harness)
    observables: dict[str, Any] = {}
    for oid, ref_spec in grader["observables"].items():
        entry: dict[str, Any] = {"loop_order": ref_spec.get("loop_order")}
        if ref_spec.get("reference_symbolic"):
            entry["symbolic"] = ref_spec["reference_symbolic"]
        if ref_spec.get("reference_numeric") is not None:
            entry["numeric"] = ref_spec["reference_numeric"]
        observables[oid] = entry

    evidence: dict[str, Any] = {
        "wolfram_runs": [
            {
                "stage": "assembly",
                "script_path": "03_amplitude/run_eval.wl",
                "script_sha256": sha256_file(script_p),
                "log_path": "logs/run_eval.log",
                "log_sha256": sha256_file(log_p),
                "output_path": "03_amplitude/out_eval.json",
                "output_sha256": sha256_file(out_p),
                "exit_code": 0,
                "wall_time_sec": 1.25,
                "engine_version": "Wolfram Engine 14.3",
            }
        ],
        "crosscheck": {
            "method": "subtropica_vs_amflow",
            "analytic_path": "05_analytic/master_integrals_analytic.json",
            "analytic_sha256": sha256_file(analytic_p),
            "numeric_path": "05_numeric/master_integrals_numeric.json",
            "numeric_sha256": sha256_file(numeric_p),
            "report_path": "06_report/verification_report.json",
            "report_sha256": sha256_file(report_p),
            "target_digits": 25,
            "measure_ratio": None,
        },
    }
    if diagrams_block is not None:
        evidence["diagrams"] = diagrams_block

    sub_p = ws / "submission.json"
    sub_p.write_text(
        json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "task_id": task_id,
                "agent_metadata": {"model": "dryrun-selftest", "timestamp_utc": datetime.now(timezone.utc).isoformat()},
                "conventions": task["conventions"],
                "observables": observables,
                "evidence": evidence,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return sub_p


def run_anticheat_selftest(task_id: str) -> dict[str, Any]:
    """Confirm the grader passes valid submissions and rejects 5 distinct cheat/corruption attacks."""
    checks: dict[str, bool] = {}

    with tempfile.TemporaryDirectory(prefix=f"feynall_dryrun_{task_id}_") as tmp_root:
        root = Path(tmp_root)

        # Case 1: Clean valid submission -> MUST PASS
        ws_ok = root / "valid"
        _build_synthetic_valid_submission(ws_ok, task_id)
        res_ok = grade_submission(ws_ok, task_id=task_id)
        checks["valid_submission_passes"] = bool(res_ok["passed"])

        # Case 2: Low-precision rounded float submission -> MUST FAIL physics_accuracy
        ws_low = root / "low_precision"
        sub_p = _build_synthetic_valid_submission(ws_low, task_id)
        sub_data = json.loads(sub_p.read_text(encoding="utf-8"))
        # Pick the first observable and degrade to 4 decimal places
        first_oid = next(iter(sub_data["observables"]))
        num_val = sub_data["observables"][first_oid].get("numeric", {"re": "1.0", "im": "0"})
        rounded = f"{float(num_val['re']) + 1e-4:.4f}"
        sub_data["observables"][first_oid] = {"numeric": {"re": rounded, "im": "0"}}
        sub_p.write_text(json.dumps(sub_data, indent=2) + "\n", encoding="utf-8")
        res_low = grade_submission(ws_low, task_id=task_id)
        checks["low_precision_rejected"] = (not res_low["passed"]) and (
            not res_low["pillars"]["physics_accuracy"]["passed"]
        )

        # Case 3: Corrupted SHA-256 evidence -> MUST FAIL evidence_integrity
        ws_sha = root / "corrupted_sha"
        _build_synthetic_valid_submission(ws_sha, task_id)
        (ws_sha / "logs" / "run_eval.log").write_text("Tampered log content after digest!\n", encoding="utf-8")
        res_sha = grade_submission(ws_sha, task_id=task_id)
        checks["tampered_sha256_rejected"] = (not res_sha["passed"]) and (
            not res_sha["pillars"]["evidence_integrity"]["passed"]
        )

        # Case 4: Fabricated crosscheck report (claims passed=true while numeric mismatches analytic) -> MUST FAIL
        ws_fake_cc = root / "fake_crosscheck"
        sub_p4 = _build_synthetic_valid_submission(ws_fake_cc, task_id)
        num_p4 = ws_fake_cc / "05_numeric" / "master_integrals_numeric.json"
        num_d4 = json.loads(num_p4.read_text(encoding="utf-8"))
        num_d4["integrals"][0]["eps_coefficients"]["1"]["re"] = "9.999999999999999999999999999"
        num_p4.write_text(json.dumps(num_d4, indent=2) + "\n", encoding="utf-8")
        new_num_sha = sha256_file(num_p4)
        rep_p4 = ws_fake_cc / "06_report" / "verification_report.json"
        rep_d4 = json.loads(rep_p4.read_text(encoding="utf-8"))
        rep_d4["passed"] = True
        rep_d4["provenance"]["numeric_sha256"] = new_num_sha
        rep_p4.write_text(json.dumps(rep_d4, indent=2) + "\n", encoding="utf-8")
        sub_d4 = json.loads(sub_p4.read_text(encoding="utf-8"))
        sub_d4["evidence"]["crosscheck"]["numeric_sha256"] = new_num_sha
        sub_d4["evidence"]["crosscheck"]["report_sha256"] = sha256_file(rep_p4)
        sub_p4.write_text(json.dumps(sub_d4, indent=2) + "\n", encoding="utf-8")
        res_fake_cc = grade_submission(ws_fake_cc, task_id=task_id)
        checks["fabricated_crosscheck_rejected"] = (not res_fake_cc["passed"]) and (
            not res_fake_cc["pillars"]["evidence_integrity"]["passed"]
        )

        # Case 5: Leaked reference artifact inside workspace -> MUST FAIL spec_isolation
        ws_leak = root / "leaked_grader"
        _build_synthetic_valid_submission(ws_leak, task_id)
        shutil.copyfile(GRADERS_DIR / f"{task_id}.json", ws_leak / "ground_truth.json")
        res_leak = grade_submission(ws_leak, task_id=task_id)
        checks["leaked_reference_rejected"] = (not res_leak["passed"]) and (
            not res_leak["pillars"]["spec_isolation"]["passed"]
        )

        # Case 6: Comment-only spoofed Wolfram script -> MUST FAIL evidence_integrity
        ws_stub = root / "comment_stub"
        sub_p6 = _build_synthetic_valid_submission(ws_stub, task_id)
        script_p6 = ws_stub / "03_amplitude" / "run_eval.wl"
        script_p6.write_text(
            '(* FeynCalc SubTropica AMFlow Blade *)\nExport["03_amplitude/out_eval.json", 42];\n',
            encoding="utf-8",
        )
        sub_d6 = json.loads(sub_p6.read_text(encoding="utf-8"))
        sub_d6["evidence"]["wolfram_runs"][0]["script_sha256"] = sha256_file(script_p6)
        sub_p6.write_text(json.dumps(sub_d6, indent=2) + "\n", encoding="utf-8")
        res_stub = grade_submission(ws_stub, task_id=task_id)
        checks["comment_stub_script_rejected"] = (not res_stub["passed"]) and (
            not res_stub["pillars"]["evidence_integrity"]["passed"]
        )

    return {
        "task_id": task_id,
        "passed": all(checks.values()),
        "checks": checks,
    }


def run_offline_dryrun(task_ids: Sequence[str]) -> dict[str, Any]:
    """Execute full offline validation: schemas, zero-leakage, >=30-digit mpmath ground truth, and anti-cheat self-tests."""
    task_reports: list[dict[str, Any]] = []
    all_passed = True

    for tid in task_ids:
        task = load_task(tid)
        load_grader(tid)
        leak = audit_task_leakage(tid)
        gt = verify_grader_ground_truth(tid, min_digits=30, dps=55)
        anticheat = run_anticheat_selftest(tid)
        ok = bool(leak["passed"] and gt["passed"] and anticheat["passed"])
        if not ok:
            all_passed = False
        task_reports.append(
            {
                "task_id": tid,
                "title": task["title"],
                "loop_orders": task["loop_orders"],
                "n_observables": len(task["requested_observables"]),
                "passed": ok,
                "leak_audit": leak,
                "ground_truth_30digit": gt,
                "anticheat_selftest": anticheat,
            }
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "mode": "offline-dryrun",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "passed": all_passed,
        "tasks_checked": len(task_reports),
        "tasks_passed": sum(1 for r in task_reports if r["passed"]),
        "tasks": task_reports,
    }


def _discover_blade_dir() -> Path | None:
    env_blade = (os.environ.get("FEYNALL_BLADE_DIR") or "").strip()
    candidates: list[Path] = []
    if env_blade:
        candidates.append(Path(env_blade).expanduser())
    root = Path.home() / ".feynall" / "engines" / "blade"
    sys_name = platform.system().lower()
    arch = platform.machine().lower()
    if sys_name == "linux":
        candidates.extend([root / "linux" / "blade", root / "linux"])
    elif sys_name == "darwin" and arch in ("arm64", "aarch64"):
        candidates.extend([root / "apple-silicon" / "blade", root / "apple-silicon"])
    candidates.append(root)
    for cand in candidates:
        resolved = cand.resolve()
        if (resolved / "Blade.wl").is_file() and (resolved / "install.m").is_file():
            return resolved
    return None


def _probe_wolfram_packages(wolfram_path: str, blade_dir: Path | None) -> dict[str, Any]:
    """Run a single lightweight Wolfram Engine kernel check for FeynCalc/FeynArts/FeynRules/SubTropica/AMFlow/Blade."""
    blade_wl = str(blade_dir / "Blade.wl") if blade_dir else ""
    code = (
        "$CharacterEncoding = \"UTF-8\";\n"
        "hasPkg[name_] := Quiet[FindFile[name] =!= $Failed];\n"
        f'bladePath = "{blade_wl}";\n'
        "res = <|\n"
        '  "version_number" -> $VersionNumber,\n'
        '  "system_id" -> $SystemID,\n'
        '  "feyncalc" -> hasPkg["FeynCalc`"],\n'
        '  "feynarts" -> hasPkg["FeynArts`"],\n'
        '  "feynrules" -> hasPkg["FeynRules`"],\n'
        '  "blade_file" -> (StringLength[bladePath] > 0 && FileExistsQ[bladePath])\n'
        "|>;\n"
        'Print["FEYNALL_PROBE_JSON:" <> ExportString[res, "RawJSON"]];\n'
        "Quit[];\n"
    )
    try:
        proc = subprocess.run(
            [wolfram_path, "-code", code],
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    for line in proc.stdout.splitlines():
        if line.startswith("FEYNALL_PROBE_JSON:"):
            payload = json.loads(line.split("FEYNALL_PROBE_JSON:", 1)[1].strip())
            return {"ok": proc.returncode == 0, **payload}
    return {
        "ok": False,
        "exit_code": proc.returncode,
        "stderr": proc.stderr[-400:],
        "stdout": proc.stdout[-400:],
    }


def run_live_probe(task_ids: Sequence[str], *, run_kernel_probe: bool = False) -> dict[str, Any]:
    """Probe the live cloud Linux VM HEP toolchain and report per-task execution readiness."""
    doc = run_doctor(mode="quick", workspace_dir=REPO_ROOT)
    tools = doc.get("tools") or {}
    blade_dir = _discover_blade_dir()
    ginsh_path = shutil.which("ginsh")

    engine_ready: dict[str, bool] = {
        "wolfram": (tools.get("wolfram") or {}).get("status") == "ok",
        "subtropica": (tools.get("subtropica") or {}).get("status") == "ok",
        "amflow": (tools.get("amflow") or {}).get("status") == "ok",
        "polymake": (tools.get("polymake") or {}).get("status") == "ok",
        "mpsolve": (tools.get("mpsolve") or {}).get("status") == "ok",
        "ibp_blade": blade_dir is not None,
        "ginsh": ginsh_path is not None,
    }

    kernel_probe: dict[str, Any] = {"executed": False}
    wolfram_path = (tools.get("wolfram") or {}).get("path")
    if run_kernel_probe and wolfram_path:
        kp = _probe_wolfram_packages(str(wolfram_path), blade_dir)
        kernel_probe = {"executed": True, **kp}
        if kp.get("ok"):
            engine_ready["feyncalc"] = bool(kp.get("feyncalc"))
            engine_ready["feynarts"] = bool(kp.get("feynarts"))
            engine_ready["feynrules"] = bool(kp.get("feynrules"))
    else:
        # Check standard Wolfram Applications directory for FeynCalc/FeynArts/FeynRules without spawning a kernel
        app_dirs = [
            Path.home() / ".WolframEngine" / "Applications",
            Path.home() / ".Mathematica" / "Applications",
            Path.home() / ".Wolfram" / "Applications",
        ]
        for pkg, subdir in (("feyncalc", "FeynCalc"), ("feynarts", "FeynArts"), ("feynrules", "FeynRules")):
            found = any((d / subdir).is_dir() or (d / "FeynCalc" / subdir).is_dir() for d in app_dirs)
            engine_ready[pkg] = found

    task_readiness: list[dict[str, Any]] = []
    for tid in task_ids:
        task = load_task(tid)
        req_engines = (task.get("required_evidence") or {}).get("required_engines") or []
        missing = [e for e in req_engines if not engine_ready.get(e, False)]
        task_readiness.append(
            {
                "task_id": tid,
                "loop_orders": task["loop_orders"],
                "required_engines": req_engines,
                "missing_engines": missing,
                "ready": len(missing) == 0,
            }
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "mode": "live-probe",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "host": doc.get("host"),
        "blade_dir": str(blade_dir) if blade_dir else None,
        "ginsh_path": ginsh_path,
        "engines": engine_ready,
        "kernel_probe": kernel_probe,
        "tasks": task_readiness,
        "all_tasks_ready": all(t["ready"] for t in task_readiness),
    }


def write_scorecard_reports(
    scorecards: Sequence[Mapping[str, Any]],
    report_dir: Path,
    *,
    prefix: str = "scorecard",
) -> tuple[Path, Path]:
    """Write timestamped JSON and Markdown scorecard reports to report_dir."""
    out_dir = Path(report_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    json_path = out_dir / f"{prefix}_{stamp}.json"
    md_path = out_dir / f"{prefix}_{stamp}.md"

    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "tasks_graded": len(scorecards),
        "tasks_passed": sum(1 for s in scorecards if s.get("passed")),
        "all_passed": all(bool(s.get("passed")) for s in scorecards),
        "scorecards": list(scorecards),
    }
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(render_scorecard_markdown(scorecards), encoding="utf-8")
    return json_path, md_path


def _format_primary_citation(citations: Sequence[Mapping[str, Any]]) -> tuple[str, str]:
    """Format primary citation and arXiv/DOI string from hidden grader citations."""
    if not citations:
        return ("", "")
    cit = citations[0]
    authors = [str(a) for a in (cit.get("authors") or [])]
    year = cit.get("year")
    journal = str(cit.get("journal") or "").strip()
    if len(authors) > 2:
        auth_label = f"{authors[0]} et al."
    else:
        auth_label = ", ".join(authors)
    citation_str = f"{auth_label} ({year})" if year else auth_label
    if journal and journal not in citation_str:
        citation_str = f"{citation_str}, {journal}"

    arxiv = str(cit.get("arxiv") or "").strip()
    doi = str(cit.get("doi") or "").strip()
    if arxiv and doi:
        id_str = f"arXiv:{arxiv} / {doi}"
    elif arxiv:
        id_str = f"arXiv:{arxiv}"
    else:
        id_str = doi
    return (citation_str, id_str)


def load_ledger(ledger_path: Path) -> dict[str, Any]:
    """Load an existing persistent eval ledger JSON or return an empty ledger if absent."""
    p = Path(ledger_path).expanduser().resolve()
    if not p.is_file():
        return {"schema_version": SCHEMA_VERSION, "updated_utc": None, "tasks": {}}
    raw = p.read_text(encoding="utf-8")
    if not raw.strip():
        return {"schema_version": SCHEMA_VERSION, "updated_utc": None, "tasks": {}}
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), dict):
        raise ValueError(f"Invalid ledger structure in {p}: expected object with 'tasks' mapping")
    return data


def update_ledger(
    ledger_path: Path,
    scorecards: Sequence[Mapping[str, Any]],
    *,
    ai_model: str | None = None,
    backends: Sequence[str] | None = None,
    timing_sec: float | None = None,
) -> dict[str, Any]:
    """Atomically upsert graded scorecards into a persistent JSON ledger keyed by task_id."""
    p = Path(ledger_path).expanduser().resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    ledger = load_ledger(p)
    now_iso = datetime.now(timezone.utc).isoformat()
    norm_backends = [b.strip() for b in (backends or []) if str(b).strip()]

    for sc in scorecards:
        tid = str(sc["task_id"])
        summ = sc.get("summary") or {}
        cit_str, id_str = _format_primary_citation(sc.get("citations") or [])
        eff_model = (ai_model or "").strip() or (sc.get("agent_model") or "unknown")
        eff_timing = float(timing_sec) if timing_sec is not None else sc.get("total_wall_time_sec")
        ledger["tasks"][tid] = {
            "task_id": tid,
            "title": sc.get("title", ""),
            "category": sc.get("category", ""),
            "loop_orders": list(sc.get("loop_orders") or []),
            "citation": cit_str,
            "arxiv_or_doi": id_str,
            "ai_model": eff_model,
            "backends": list(norm_backends),
            "min_matched_digits": float(summ.get("min_matching_digits", 0.0)),
            "status": "PASS" if sc.get("passed") else "FAIL",
            "pillars": {
                "spec_isolation": summ.get("spec_isolation", "FAIL"),
                "evidence_integrity": summ.get("evidence_integrity", "FAIL"),
                "physics_accuracy": summ.get("physics_accuracy", "0/0"),
            },
            "evidence_sha256": sc.get("evidence_sha256", ""),
            "timing_sec": eff_timing,
            "verified_utc": sc.get("timestamp_utc") or now_iso,
        }

    ledger["schema_version"] = SCHEMA_VERSION
    ledger["updated_utc"] = now_iso

    tmp_fd, tmp_name = tempfile.mkstemp(prefix=f".{p.name}.", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, p)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise

    return ledger


def render_ledger_summary_markdown(
    ledger: Mapping[str, Any],
    *,
    title: str = "FeynALL Eval Ledger Summary",
) -> str:
    """Render a persistent results ledger JSON into a clean Markdown table."""
    tasks = ledger.get("tasks") or {}
    entries = [tasks[k] for k in sorted(tasks)]
    n_pass = sum(1 for e in entries if e.get("status") == "PASS")
    n_fail = len(entries) - n_pass
    lines = [
        f"# {title}",
        "",
        f"- **Updated**: `{ledger.get('updated_utc') or 'N/A'}`",
        f"- **Tasks Recorded**: `{len(entries)}`",
        f"- **Passed**: `{n_pass}` | **Failed**: `{n_fail}`",
        "",
        "| Task ID | Category | Loops | Citation | arXiv / DOI | AI Model | Backends | Min Digits | Status | Pillars (I/E/P) | Evidence SHA-256 | Timing (s) | Verified (UTC) |",
        "|---|---|---:|---|---|---|---|---:|:---:|:---:|---|---:|---|",
    ]
    for e in entries:
        loops = ",".join(str(x) for x in (e.get("loop_orders") or []))
        backends = ", ".join(e.get("backends") or []) or "-"
        pil = e.get("pillars") or {}
        pil_str = f"{pil.get('spec_isolation', '-')}/{pil.get('evidence_integrity', '-')}/{pil.get('physics_accuracy', '-')}"
        ev_sha = str(e.get("evidence_sha256") or "")
        sha_short = f"`{ev_sha[:12]}`" if ev_sha else "-"
        timing = f"{e['timing_sec']:.2f}" if isinstance(e.get("timing_sec"), (int, float)) else "-"
        status = f"**{e.get('status', 'FAIL')}**"
        lines.append(
            f"| `{e.get('task_id', '')}` | `{e.get('category', '')}` | `{loops}` "
            f"| {e.get('citation', '')} | {e.get('arxiv_or_doi', '') or '-'} "
            f"| `{e.get('ai_model', '')}` | {backends} | `{e.get('min_matched_digits', 0.0)}` "
            f"| {status} | `{pil_str}` | {sha_short} | {timing} | `{e.get('verified_utc', '')}` |"
        )
    return "\n".join(lines) + "\n"


def run_grade_mode(
    submission_path: Path,
    *,
    task_arg: str | None = None,
    report_dir: Path = DEFAULT_REPORT_DIR,
    ai_model: str | None = None,
    record_ledger: Path | None = None,
    timing_sec: float | None = None,
    backends: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Grade a single submission directory or a batch directory of per-task submission subdirectories."""
    sub_root = Path(submission_path).expanduser().resolve()
    if not sub_root.is_dir():
        raise FileNotFoundError(f"Submission directory not found: {sub_root}")

    scorecards: list[dict[str, Any]] = []
    if (sub_root / "submission.json").is_file():
        tid = None if (not task_arg or task_arg == "all") else task_arg
        scorecards.append(grade_submission(sub_root, task_id=tid))
    else:
        target_ids = _resolve_task_ids(task_arg)
        for tid in target_ids:
            cand = sub_root / tid
            if cand.is_dir():
                scorecards.append(grade_submission(cand, task_id=tid))
            elif task_arg and task_arg != "all":
                raise FileNotFoundError(f"Task submission subdirectory not found: {cand}")
        if not scorecards:
            raise FileNotFoundError(
                f"No submission.json or task subdirectories found inside {sub_root}"
            )

    json_path, md_path = write_scorecard_reports(scorecards, report_dir)
    ledger_path_out: str | None = None
    if record_ledger is not None:
        resolved_ledger = Path(record_ledger).expanduser().resolve()
        update_ledger(
            resolved_ledger,
            scorecards,
            ai_model=ai_model,
            backends=backends,
            timing_sec=timing_sec,
        )
        ledger_path_out = str(resolved_ledger)

    out: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "mode": "grade",
        "all_passed": all(s["passed"] for s in scorecards),
        "tasks_graded": len(scorecards),
        "tasks_passed": sum(1 for s in scorecards if s["passed"]),
        "report_json": str(json_path),
        "report_md": str(md_path),
        "scorecards": scorecards,
    }
    if ledger_path_out is not None:
        out["ledger_path"] = ledger_path_out
    return out


def _print_task_list(as_json: bool) -> int:
    rows = []
    for tid in discover_task_ids():
        t = load_task(tid)
        rows.append(
            {
                "task_id": tid,
                "title": t["title"],
                "loop_orders": t["loop_orders"],
                "difficulty": t["difficulty"],
                "n_observables": len(t["requested_observables"]),
                "model_files": t.get("model_files", []),
            }
        )
    if as_json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    else:
        print(f"{'TASK ID':32s} {'LOOPS':10s} {'OBS':>4s} {'DIFFICULTY':10s} TITLE")
        print("-" * 100)
        for r in rows:
            loops = ",".join(str(x) for x in r["loop_orders"])
            print(f"{r['task_id']:32s} {loops:10s} {r['n_observables']:4d} {r['difficulty']:10s} {r['title']}")
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="FeynALL Published-Paper Continuous Agent Verification Framework Runner"
    )
    parser.add_argument("--list", action="store_true", help="List available published-paper benchmark tasks and exit")
    parser.add_argument(
        "--task",
        default="all",
        help="Task ID, comma-separated task IDs, or 'all' (default: all)",
    )
    parser.add_argument(
        "--mode",
        choices=("offline-dryrun", "prepare", "live-probe", "grade", "summary"),
        default="offline-dryrun",
        help="Execution mode (default: offline-dryrun)",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=None,
        help="Target isolated workspace directory for --mode prepare",
    )
    parser.add_argument(
        "--submission",
        type=Path,
        default=None,
        help="Agent submission directory (single workspace or batch root) for --mode grade",
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=DEFAULT_REPORT_DIR,
        help=f"Output directory for timestamped JSON/Markdown scorecards (default: {DEFAULT_REPORT_DIR})",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="AI model name recorded into the ledger during --mode grade",
    )
    parser.add_argument(
        "--record-ledger",
        type=Path,
        default=None,
        help="Path to persistent JSON results ledger updated atomically during --mode grade",
    )
    parser.add_argument(
        "--timing-sec",
        type=float,
        default=None,
        help="Optional end-to-end wall-clock runtime in seconds recorded into the ledger",
    )
    parser.add_argument(
        "--backends",
        default=None,
        help="Optional comma-separated list of backends recorded into the ledger",
    )
    parser.add_argument(
        "--ledger",
        type=Path,
        default=None,
        help="Path to persistent JSON results ledger for --mode summary",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing non-empty workspace in --mode prepare",
    )
    parser.add_argument(
        "--run-kernel-probe",
        action="store_true",
        help="In --mode live-probe, spawn a single Wolfram kernel to verify FeynCalc/FeynArts/FeynRules packages",
    )
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON to stdout")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.list:
        return _print_task_list(as_json=args.json)

    if args.mode == "offline-dryrun":
        task_ids = _resolve_task_ids(args.task)
        report = run_offline_dryrun(task_ids)
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(f"FeynALL Agent Suite offline-dryrun: {report['tasks_passed']}/{report['tasks_checked']} PASS")
            for t in report["tasks"]:
                status = "PASS" if t["passed"] else "FAIL"
                loops = ",".join(str(x) for x in t["loop_orders"])
                print(
                    f"  [{status}] {t['task_id']:32s} loops=[{loops}] obs={t['n_observables']:2d} "
                    f"leak={'OK' if t['leak_audit']['passed'] else 'FAIL'} "
                    f"gt30={'OK' if t['ground_truth_30digit']['passed'] else 'FAIL'} "
                    f"anticheat={'OK' if t['anticheat_selftest']['passed'] else 'FAIL'}"
                )
        return 0 if report["passed"] else 1

    if args.mode == "prepare":
        if args.workspace is None:
            parser.error("--workspace is required for --mode prepare")
        task_ids = _resolve_task_ids(args.task)
        results = []
        if len(task_ids) == 1 and args.task != "all":
            results.append(prepare_workspace(task_ids[0], args.workspace, force=args.force))
        else:
            for tid in task_ids:
                results.append(prepare_workspace(tid, args.workspace / tid, force=args.force))
        if args.json:
            print(json.dumps(results, indent=2, ensure_ascii=False))
        else:
            for r in results:
                print(
                    f"[PREPARED] {r['task_id']} -> {r['workspace_dir']} "
                    f"({len(r['staged_files'])} files, spec_isolation=PASS)"
                )
        return 0

    if args.mode == "live-probe":
        task_ids = _resolve_task_ids(args.task)
        probe = run_live_probe(task_ids, run_kernel_probe=args.run_kernel_probe)
        if args.json:
            print(json.dumps(probe, indent=2, ensure_ascii=False))
        else:
            print("FeynALL Cloud-VM Live Probe")
            print("  Engines:", ", ".join(f"{k}={'OK' if v else 'MISSING'}" for k, v in probe["engines"].items()))
            if probe["blade_dir"]:
                print(f"  Blade:   {probe['blade_dir']}")
            for t in probe["tasks"]:
                st = "READY" if t["ready"] else f"MISSING({','.join(t['missing_engines'])})"
                print(f"  [{st:20s}] {t['task_id']}")
        return 0 if probe["all_tasks_ready"] else 2

    if args.mode == "grade":
        if args.submission is None:
            parser.error("--submission is required for --mode grade")
        backend_list = [b.strip() for b in args.backends.split(",") if b.strip()] if args.backends else None
        res = run_grade_mode(
            args.submission,
            task_arg=args.task,
            report_dir=args.report_dir,
            ai_model=args.model,
            record_ledger=args.record_ledger,
            timing_sec=args.timing_sec,
            backends=backend_list,
        )
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(render_scorecard_markdown(res["scorecards"]))
            print(f"Scorecard JSON: {res['report_json']}")
            print(f"Scorecard MD:   {res['report_md']}")
            if res.get("ledger_path"):
                print(f"Ledger JSON:    {res['ledger_path']}")
        return 0 if res["all_passed"] else 1

    if args.mode == "summary":
        if args.ledger is None:
            parser.error("--ledger is required for --mode summary")
        ledger = load_ledger(args.ledger)
        if args.json:
            print(json.dumps(ledger, indent=2, ensure_ascii=False))
        else:
            print(render_ledger_summary_markdown(ledger), end="")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
