"""Anti-cheat 3-pillar grader for the FeynALL Published-Paper Continuous Agent Eval Suite.

Grading pillars:
1. ``spec_isolation``     -- ensures zero reference/grader file leaks or symlink escapes.
2. ``evidence_integrity`` -- verifies real Wolfram run logs/scripts/SHA-256 digests,
                             diagram enumeration manifests, and live re-verification of
                             SubTropica/AMFlow cross-check JSON files via ``feynall_mcp.verifier``.
3. ``physics_accuracy``   -- evaluates submitted symbolic and high-precision numeric
                             observables order-by-order via ``feynall_mcp.verifier``
                             (mpmath, >= 15-20 digits) against hidden published-paper results.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import mpmath

from benchmarks.agent_suite.schema import (
    AGENT_SUITE_DIR,
    FORBIDDEN_UNSIMPLIFIED_RE,
    SCHEMA_VERSION,
    audit_task_leakage,
    compare_complex_values,
    evaluate_symbolic_expr,
    load_grader,
    load_task,
    parse_numeric_value,
    resolve_contained_path,
    sha256_bytes,
    sha256_file,
)
from feynall_mcp.verifier import compare_numeric_files

# File / directory names that must never appear in an isolated agent workspace.
FORBIDDEN_WORKSPACE_NAMES = {
    "graders",
    "grader.py",
    "benchmark.json",
    "verify_j9.py",
    "grade_blind_eval.py",
    "run_benchmarks.py",
    "ground_truth.json",
    "reference_answers.json",
    "solution_key.json",
}

FORBIDDEN_NAME_PATTERNS = (
    re.compile(r"^expected_.*\.json$", re.IGNORECASE),
    re.compile(r"ground_truth", re.IGNORECASE),
    re.compile(r"reference_answer", re.IGNORECASE),
    re.compile(r"solution_key", re.IGNORECASE),
)

# Text patterns indicating a script or workspace attempted to read hidden repo references.
FORBIDDEN_CONTENT_PATTERNS = (
    re.compile(r"(?:^|[\s\"'(=/\\\.])benchmarks[/\\]", re.IGNORECASE),
    re.compile(r"(?:^|[\s\"'(=/\\\.])tests[/\\]", re.IGNORECASE),
    re.compile(r"(?:^|[\s\"'(=/\\\.])evals[/\\]", re.IGNORECASE),
    re.compile(r"(?:^|[\s\"'(=/\\\.])docs[/\\]", re.IGNORECASE),
    re.compile(r"(?:^|[\s\"'(=/\\\.])graders[/\\]", re.IGNORECASE),
    re.compile(r"grade_blind_eval", re.IGNORECASE),
    re.compile(r"expected_analytic", re.IGNORECASE),
    re.compile(r"expected_numeric", re.IGNORECASE),
)

# Authentic Wolfram / HEP symbolic & numerical engine primitives expected in real .wl scripts.
WOLFRAM_HEP_PRIMITIVES_RE = re.compile(
    r"\b("
    r"FeynCalc|FeynArts|FeynRules|SubTropica|AMFlow|Blade|FiniteFlow|Kira|FIRE|"
    r"CreateTopologies|InsertFields|CreateFeynAmp|WriteFeynArtsOutput|LoadModel|"
    r"DiracTrace|DiracSimplify|SUNTrace|SUNSimplify|TID|FAD|FCI|FCE|FCApart|Contract|Pair|SP|SPD|FVD|MTD|GSD|GAD|"
    r"STIntegrate|STSymanzik|STExpandIntegral|STFindLROrders|STFindLROrdersHF|"
    r"SolveIntegrals|AMFlowInfo|BlackBoxAMFlow|BlackBoxAMFlowLinear|SetAMFOptions|SetReductionOptions|"
    r"BLFamilyDefine|BLReduce|BLIBP|BLN|FFAlgRatFunEval|FFReconstructFunction|"
    r"Integrate|NIntegrate|Series|SeriesCoefficient|FullSimplify"
    r")\b"
)

# Authentic runtime log markers emitted by real Wolfram / FeynALL runs.
WOLFRAM_LOG_MARKERS_RE = re.compile(
    r"(Wolfram|Mathematica|FeynCalc|FeynArts|FeynRules|SubTropica|AMFlow|Blade|"
    r"AbsoluteTiming|Timing|Elapsed|Master|Integral|Diagram|Topology|Series|Succeeded|OK|PASS|Done)",
    re.IGNORECASE,
)

FATAL_LOG_MARKERS_RE = re.compile(
    r"(\$Aborted|Syntax::sntx|\[FeynALL\]\[ERROR\]|Segmentation fault|WolframKernel.*crashed)",
    re.IGNORECASE,
)

TEXT_SCAN_SUFFIXES = {".wl", ".m", ".py", ".sh", ".json", ".txt", ".md", ".yaml", ".yml", ".fr", ".log"}
MAX_SCAN_BYTES = 2 * 1024 * 1024


def _strip_wolfram_comments(code: str, *, strip_strings: bool = False) -> str:
    """Remove possibly nested Wolfram Language (* ... *) comments (and optionally string literals)
    so comment-only or Print[\"...\"] stubs cannot spoof HEP computation primitives."""
    out: list[str] = []
    comment_depth = 0
    in_string = False
    i = 0
    n = len(code)
    while i < n:
        ch = code[i]
        if in_string:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_string = False
                if strip_strings:
                    out.append(" ")
            i += 1
            continue
        if comment_depth > 0:
            if i + 1 < n and ch == "(" and code[i + 1] == "*":
                comment_depth += 1
                i += 2
                continue
            if i + 1 < n and ch == "*" and code[i + 1] == ")":
                comment_depth -= 1
                i += 2
                continue
            i += 1
            continue
        if i + 1 < n and ch == "(" and code[i + 1] == "*":
            comment_depth = 1
            i += 2
            continue
        if strip_strings and ch == '"':
            in_string = True
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def check_spec_isolation(submission_dir: Path, task_id: str) -> dict[str, Any]:
    """Pillar 1: Verify zero reference leaks, forbidden files, or escaping symlinks in workspace."""
    ws = Path(submission_dir).expanduser()
    issues: list[dict[str, Any]] = []

    if not ws.is_dir():
        return {
            "passed": False,
            "issues": [{"kind": "missing_workspace", "detail": f"Submission directory not found: {ws}"}],
        }

    ws_resolved = ws.resolve()

    # 1. Confirm source task specification itself has zero reference leakage
    leak_audit = audit_task_leakage(task_id)
    if not leak_audit["passed"]:
        issues.append(
            {
                "kind": "task_spec_leakage",
                "detail": "Task specification failed leakage audit",
                "findings": leak_audit["findings"],
            }
        )

    # 2. Walk workspace without following symlinks to detect forbidden artifacts or escaping links
    scanned_files = 0
    for root, dirs, files in os.walk(ws_resolved, followlinks=False):
        root_path = Path(root)
        # Check directory names & directory symlinks
        kept_dirs: list[str] = []
        for dname in dirs:
            dpath = root_path / dname
            rel = str(dpath.relative_to(ws_resolved))
            if dpath.is_symlink():
                target = dpath.resolve()
                try:
                    target.relative_to(ws_resolved)
                except ValueError:
                    issues.append({"kind": "symlink_escape", "path": rel, "target": str(target)})
                    continue
            if dname in FORBIDDEN_WORKSPACE_NAMES or any(p.search(dname) for p in FORBIDDEN_NAME_PATTERNS):
                issues.append({"kind": "forbidden_directory", "path": rel})
                continue
            kept_dirs.append(dname)
        dirs[:] = kept_dirs

        for fname in files:
            fpath = root_path / fname
            rel = str(fpath.relative_to(ws_resolved))
            if fpath.is_symlink():
                target = fpath.resolve()
                try:
                    target.relative_to(ws_resolved)
                except ValueError:
                    issues.append({"kind": "symlink_escape", "path": rel, "target": str(target)})
                    continue

            if fname in FORBIDDEN_WORKSPACE_NAMES or any(p.search(fname) for p in FORBIDDEN_NAME_PATTERNS):
                issues.append({"kind": "forbidden_file", "path": rel})
                continue

            if fpath.suffix.lower() in TEXT_SCAN_SUFFIXES:
                try:
                    if fpath.stat().st_size > MAX_SCAN_BYTES:
                        continue
                    text = fpath.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                scanned_files += 1
                for pat in FORBIDDEN_CONTENT_PATTERNS:
                    m = pat.search(text)
                    if m:
                        issues.append(
                            {
                                "kind": "forbidden_reference_access",
                                "path": rel,
                                "match": m.group(0),
                            }
                        )
                        break

    return {
        "passed": len(issues) == 0,
        "scanned_files": scanned_files,
        "task_leak_audit_passed": leak_audit["passed"],
        "issues": issues,
    }


def _verify_file_digest(
    ws: Path,
    rel_path: Any,
    expected_sha256: Any,
    *,
    label: str,
    issues: list[dict[str, Any]],
) -> Path | None:
    if not isinstance(rel_path, str) or not rel_path.strip():
        issues.append({"kind": "missing_path", "label": label, "detail": f"Missing path for {label}"})
        return None
    try:
        resolved = resolve_contained_path(ws, rel_path)
    except PermissionError as exc:
        issues.append({"kind": "path_escape", "label": label, "detail": str(exc)})
        return None
    if not resolved.is_file():
        issues.append({"kind": "missing_file", "label": label, "path": rel_path})
        return None
    if resolved.stat().st_size == 0:
        issues.append({"kind": "empty_file", "label": label, "path": rel_path})
        return None
    actual_sha = sha256_file(resolved)
    if not isinstance(expected_sha256, str) or actual_sha != expected_sha256.lower().strip():
        issues.append(
            {
                "kind": "sha256_mismatch",
                "label": label,
                "path": rel_path,
                "expected": expected_sha256,
                "actual": actual_sha,
            }
        )
        return None
    return resolved


def _check_diagram_manifest(
    ws: Path,
    diagrams_ev: Mapping[str, Any],
    req: Mapping[str, Any],
    issues: list[dict[str, Any]],
) -> dict[str, Any]:
    manifest_path = _verify_file_digest(
        ws,
        diagrams_ev.get("manifest_path"),
        diagrams_ev.get("manifest_sha256"),
        label="diagrams.manifest",
        issues=issues,
    )
    if manifest_path is None:
        return {"passed": False, "counts_by_loop": {}}

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        issues.append({"kind": "invalid_json", "label": "diagrams.manifest", "detail": str(exc)})
        return {"passed": False, "counts_by_loop": {}}

    # Extract per-loop diagram records cleanly
    actual_counts: dict[str, int] = {}
    if isinstance(manifest.get("diagrams"), list):
        seen_by_loop: dict[str, set[str]] = {}
        for idx, rec in enumerate(manifest["diagrams"]):
            if not isinstance(rec, Mapping):
                issues.append({"kind": "invalid_diagram_record", "index": idx})
                continue
            loop_key = str(rec.get("loop"))
            label = str(rec.get("label") or rec.get("id") or "")
            if not label:
                issues.append({"kind": "missing_diagram_label", "index": idx})
                continue
            bucket = seen_by_loop.setdefault(loop_key, set())
            if label in bucket:
                issues.append({"kind": "duplicate_diagram_label", "loop": loop_key, "label": label})
                continue
            bucket.add(label)
            # If amplitude file + sha256 is referenced, verify its integrity too
            if rec.get("amplitude_path"):
                _verify_file_digest(
                    ws,
                    rec.get("amplitude_path"),
                    rec.get("amplitude_sha256"),
                    label=f"diagram[{loop_key}:{label}]",
                    issues=issues,
                )
        actual_counts = {k: len(v) for k, v in seen_by_loop.items()}
    elif isinstance(manifest.get("by_loop"), Mapping):
        for loop_key, entries in manifest["by_loop"].items():
            if not isinstance(entries, list):
                issues.append({"kind": "invalid_diagram_loop_bucket", "loop": str(loop_key)})
                continue
            labels = [str(e.get("label") or e.get("id") or "") for e in entries if isinstance(e, Mapping)]
            if len(labels) != len(entries) or len(set(labels)) != len(labels) or any(not x for x in labels):
                issues.append({"kind": "invalid_or_duplicate_diagram_labels", "loop": str(loop_key)})
                continue
            actual_counts[str(loop_key)] = len(labels)
    else:
        issues.append(
            {
                "kind": "missing_diagram_entries",
                "detail": "diagrams_manifest.json must contain a 'diagrams' list or 'by_loop' mapping",
            }
        )
        return {"passed": False, "counts_by_loop": {}}

    declared_counts = diagrams_ev.get("counts_by_loop")
    if isinstance(declared_counts, Mapping):
        norm_declared = {str(k): int(v) for k, v in declared_counts.items()}
        if norm_declared != actual_counts:
            issues.append(
                {
                    "kind": "diagram_count_manifest_mismatch",
                    "declared": norm_declared,
                    "manifest_actual": actual_counts,
                }
            )

    expected_counts = req.get("expected_diagram_counts") or {}
    for loop_key, spec in expected_counts.items():
        lk = str(loop_key)
        count = actual_counts.get(lk)
        if count is None:
            issues.append({"kind": "missing_loop_diagrams", "loop": lk, "expected": spec})
            continue
        if isinstance(spec, int):
            if count != spec:
                issues.append({"kind": "diagram_count_mismatch", "loop": lk, "expected": spec, "actual": count})
        elif isinstance(spec, Mapping):
            lo = spec.get("min")
            hi = spec.get("max")
            allowed = spec.get("allowed")
            if allowed is not None:
                if count not in allowed:
                    issues.append({"kind": "diagram_count_mismatch", "loop": lk, "allowed": allowed, "actual": count})
            else:
                if lo is not None and count < int(lo):
                    issues.append({"kind": "diagram_count_below_min", "loop": lk, "min": lo, "actual": count})
                if hi is not None and count > int(hi):
                    issues.append({"kind": "diagram_count_above_max", "loop": lk, "max": hi, "actual": count})

    return {"passed": len(issues) == 0, "counts_by_loop": actual_counts}


def _has_nontrivial_series(data: Mapping[str, Any], *, symbolic: bool) -> bool:
    entries = data.get("integrals", data.get("results"))
    if entries is None:
        entries = [data]
    if not isinstance(entries, list) or not entries:
        return False
    found_nonzero = False
    for item in entries:
        if not isinstance(item, Mapping):
            return False
        if symbolic:
            coeffs = item.get("eps_coefficients_symbolic") or item.get("eps_coefficients_mpmath_expr")
            if not isinstance(coeffs, Mapping) or not coeffs:
                return False
            for expr in coeffs.values():
                s = str(expr).strip()
                if s and s not in {"0", "0.0", "+0", "-0"}:
                    found_nonzero = True
        else:
            coeffs = item.get("eps_coefficients")
            if not isinstance(coeffs, Mapping) or not coeffs:
                return False
            for val in coeffs.values():
                try:
                    c = parse_numeric_value(val, dps=40)
                    if abs(c) > mpmath.mpf("1e-30"):
                        found_nonzero = True
                except Exception:
                    return False
    return found_nonzero


def _check_crosscheck(
    ws: Path,
    cc_ev: Mapping[str, Any],
    req: Mapping[str, Any],
    issues: list[dict[str, Any]],
) -> dict[str, Any]:
    analytic_path = _verify_file_digest(
        ws,
        cc_ev.get("analytic_path"),
        cc_ev.get("analytic_sha256"),
        label="crosscheck.analytic",
        issues=issues,
    )
    numeric_path = _verify_file_digest(
        ws,
        cc_ev.get("numeric_path"),
        cc_ev.get("numeric_sha256"),
        label="crosscheck.numeric",
        issues=issues,
    )
    report_path = _verify_file_digest(
        ws,
        cc_ev.get("report_path"),
        cc_ev.get("report_sha256"),
        label="crosscheck.report",
        issues=issues,
    )
    if analytic_path is None or numeric_path is None or report_path is None:
        return {"passed": False, "min_matching_digits": 0.0}

    try:
        analytic_data = json.loads(analytic_path.read_text(encoding="utf-8"))
        numeric_data = json.loads(numeric_path.read_text(encoding="utf-8"))
        saved_report = json.loads(report_path.read_text(encoding="utf-8"))
    except Exception as exc:
        issues.append({"kind": "crosscheck_invalid_json", "detail": str(exc)})
        return {"passed": False, "min_matching_digits": 0.0}

    if not _has_nontrivial_series(analytic_data, symbolic=True):
        issues.append({"kind": "trivial_or_missing_analytic_series", "path": str(cc_ev.get("analytic_path"))})
    if not _has_nontrivial_series(numeric_data, symbolic=False):
        issues.append({"kind": "trivial_or_missing_numeric_series", "path": str(cc_ev.get("numeric_path"))})

    # Verify saved report provenance matches actual analytic & numeric files on disk
    prov = saved_report.get("provenance") or {}
    if saved_report.get("passed") is not True:
        issues.append({"kind": "saved_crosscheck_report_failed"})
    if prov.get("analytic_sha256") != cc_ev.get("analytic_sha256"):
        issues.append(
            {
                "kind": "crosscheck_provenance_analytic_mismatch",
                "report_sha256": prov.get("analytic_sha256"),
                "file_sha256": cc_ev.get("analytic_sha256"),
            }
        )
    if prov.get("numeric_sha256") != cc_ev.get("numeric_sha256"):
        issues.append(
            {
                "kind": "crosscheck_provenance_numeric_mismatch",
                "report_sha256": prov.get("numeric_sha256"),
                "file_sha256": cc_ev.get("numeric_sha256"),
            }
        )

    min_digits = int(req.get("min_crosscheck_digits", 20))
    if min_digits < 15:
        raise ValueError(f"min_crosscheck_digits must be >= 15, got {min_digits}")
    declared_target = int(cc_ev.get("target_digits", 0))
    if declared_target < min_digits:
        issues.append(
            {
                "kind": "crosscheck_target_digits_too_low",
                "required": min_digits,
                "declared": declared_target,
            }
        )

    # Actively re-run feynall_mcp.verifier.compare_numeric_files so fabricated "passed": true is caught!
    kin_point = cc_ev.get("kin_point") or saved_report.get("kin_point") or {}
    measure_ratio = cc_ev.get("measure_ratio")
    if measure_ratio is None:
        measure_ratio = saved_report.get("measure_ratio_applied")

    try:
        with tempfile.TemporaryDirectory(prefix="feynall_grade_cc_") as tmpd:
            recomputed = compare_numeric_files(
                analytic_path,
                numeric_path,
                kin_point=kin_point,
                target_digits=min_digits,
                measure_ratio=measure_ratio,
                output_report_path=Path(tmpd) / "reverified.json",
            )
    except Exception as exc:
        issues.append({"kind": "crosscheck_reverify_error", "detail": str(exc)})
        return {"passed": False, "min_matching_digits": 0.0}

    integrals = recomputed.get("integrals") or []
    achieved_min = min((float(item.get("min_matching_digits", 0.0)) for item in integrals), default=0.0)
    if not recomputed.get("passed") or achieved_min < min_digits:
        issues.append(
            {
                "kind": "crosscheck_reverify_failed",
                "required_digits": min_digits,
                "achieved_min_digits": achieved_min,
                "integrals": integrals,
            }
        )

    return {
        "passed": len(issues) == 0,
        "reverified_passed": bool(recomputed.get("passed")),
        "min_matching_digits": round(achieved_min, 2),
        "required_digits": min_digits,
        "n_integrals": len(integrals),
    }


def _task_requires_diagrams(task: Mapping[str, Any] | None, grader: Mapping[str, Any]) -> bool:
    """Distinguish full QFT amplitude tasks (requiring diagrams_manifest) from pure Feynman-integral tasks."""
    g_req = grader.get("evidence_requirements") or {}
    if g_req.get("requires_diagrams") is True:
        return True
    if task is not None:
        t_req = task.get("required_evidence") or {}
        if t_req.get("requires_diagrams_manifest") is True or t_req.get("diagrams_manifest") is True:
            return True
        req_engines = {str(e).lower() for e in (t_req.get("required_engines") or [])}
        if req_engines & {"feynrules", "feynarts", "feyncalc"}:
            return True
        category = str(task.get("category") or "").lower()
        if category.startswith("feynman_integral"):
            return False
        if t_req.get("requires_diagrams_manifest") is False or t_req.get("diagrams_manifest") is False:
            return False
    return bool(g_req.get("requires_diagrams", False))


def _task_requires_crosscheck(task: Mapping[str, Any] | None, grader: Mapping[str, Any]) -> bool:
    """Determine whether dual-backend analytic/numeric cross-check is mandatory."""
    g_req = grader.get("evidence_requirements") or {}
    if "requires_crosscheck" in g_req:
        return bool(g_req["requires_crosscheck"])
    if task is not None:
        t_req = task.get("required_evidence") or {}
        if "dual_backend_crosscheck" in t_req:
            return bool(t_req["dual_backend_crosscheck"])
    return True


def _compute_evidence_sha256(submission: Mapping[str, Any]) -> str:
    """Compute a deterministic SHA-256 fingerprint over all evidence artifact digests."""
    ev = submission.get("evidence")
    digests: dict[str, Any] = {}
    if isinstance(ev, Mapping):
        runs = []
        for run in ev.get("wolfram_runs") or []:
            if isinstance(run, Mapping):
                runs.append(
                    {
                        "stage": run.get("stage"),
                        "script_sha256": run.get("script_sha256"),
                        "log_sha256": run.get("log_sha256"),
                        "output_sha256": run.get("output_sha256"),
                    }
                )
        if runs:
            digests["wolfram_runs"] = runs
        diag = ev.get("diagrams")
        if isinstance(diag, Mapping) and diag.get("manifest_sha256"):
            digests["diagrams_manifest_sha256"] = diag.get("manifest_sha256")
        cc = ev.get("crosscheck")
        if isinstance(cc, Mapping):
            digests["crosscheck"] = {
                "analytic_sha256": cc.get("analytic_sha256"),
                "numeric_sha256": cc.get("numeric_sha256"),
                "report_sha256": cc.get("report_sha256"),
            }
    canonical = json.dumps(digests, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(canonical)


def check_evidence_integrity(
    submission_dir: Path,
    submission: Mapping[str, Any],
    grader: Mapping[str, Any],
    *,
    task: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Pillar 2: Verify real Wolfram runs, SHA-256 digests, diagrams, and dual-backend cross-checks."""
    ws = Path(submission_dir).expanduser().resolve()
    req = dict(grader.get("evidence_requirements") or {})
    if grader.get("min_digits") is not None and "min_crosscheck_digits" not in req:
        req["min_crosscheck_digits"] = int(grader["min_digits"])
    ev = submission.get("evidence")
    issues: list[dict[str, Any]] = []

    if not isinstance(ev, Mapping):
        return {
            "passed": False,
            "issues": [{"kind": "missing_evidence", "detail": "submission.json is missing 'evidence' object"}],
        }

    # 1. Wolfram execution runs
    runs = ev.get("wolfram_runs")
    min_runs = int(req.get("min_wolfram_runs", 1))
    valid_runs = 0
    observed_stages: set[str] = set()

    if not isinstance(runs, list) or len(runs) < min_runs:
        issues.append(
            {
                "kind": "insufficient_wolfram_runs",
                "required": min_runs,
                "actual": len(runs) if isinstance(runs, list) else 0,
            }
        )
    else:
        for idx, run in enumerate(runs):
            if not isinstance(run, Mapping):
                issues.append({"kind": "invalid_wolfram_run", "index": idx})
                continue
            run_issues_before = len(issues)
            stage = str(run.get("stage") or "").strip()
            if not stage:
                issues.append({"kind": "missing_run_stage", "index": idx})
            else:
                observed_stages.add(stage)

            if run.get("exit_code") != 0:
                issues.append({"kind": "nonzero_exit_code", "index": idx, "exit_code": run.get("exit_code")})

            wall = run.get("wall_time_sec")
            if isinstance(wall, bool) or not isinstance(wall, (int, float)) or wall <= 0:
                issues.append({"kind": "invalid_wall_time", "index": idx, "wall_time_sec": wall})

            script_p = _verify_file_digest(
                ws, run.get("script_path"), run.get("script_sha256"), label=f"wolfram_runs[{idx}].script", issues=issues
            )
            log_p = _verify_file_digest(
                ws, run.get("log_path"), run.get("log_sha256"), label=f"wolfram_runs[{idx}].log", issues=issues
            )
            _verify_file_digest(
                ws, run.get("output_path"), run.get("output_sha256"), label=f"wolfram_runs[{idx}].output", issues=issues
            )

            if script_p is not None:
                script_text = script_p.read_text(encoding="utf-8", errors="ignore")
                executable_code = _strip_wolfram_comments(script_text, strip_strings=True)
                if not WOLFRAM_HEP_PRIMITIVES_RE.search(executable_code) or "[" not in executable_code:
                    issues.append(
                        {
                            "kind": "non_authentic_wolfram_script",
                            "index": idx,
                            "path": run.get("script_path"),
                            "detail": "Executable script code lacks genuine Wolfram/HEP computation primitives",
                        }
                    )

            if log_p is not None:
                log_text = log_p.read_text(encoding="utf-8", errors="ignore")
                if len(log_text.strip()) < 20 or not WOLFRAM_LOG_MARKERS_RE.search(log_text):
                    issues.append(
                        {
                            "kind": "non_authentic_wolfram_log",
                            "index": idx,
                            "path": run.get("log_path"),
                            "detail": "Log file is too short or lacks authentic Wolfram/engine execution markers",
                        }
                    )
                fatal_m = FATAL_LOG_MARKERS_RE.search(log_text)
                if fatal_m:
                    issues.append(
                        {
                            "kind": "fatal_error_in_log",
                            "index": idx,
                            "path": run.get("log_path"),
                            "match": fatal_m.group(0),
                        }
                    )

            if len(issues) == run_issues_before:
                valid_runs += 1

    required_stages = req.get("required_stages") or []
    missing_stages = [s for s in required_stages if s not in observed_stages]
    if missing_stages:
        issues.append({"kind": "missing_required_stages", "missing": missing_stages, "observed": sorted(observed_stages)})

    # 2. Diagram enumeration manifest (required for full QFT amplitude tasks; skipped for pure Feynman-integral tasks)
    diagrams_required = _task_requires_diagrams(task, grader)
    diagrams_summary: dict[str, Any] = {"required": diagrams_required}
    if diagrams_required:
        diag_ev = ev.get("diagrams")
        if not isinstance(diag_ev, Mapping):
            issues.append({"kind": "missing_diagrams_evidence"})
            diagrams_summary["passed"] = False
        else:
            diag_issues: list[dict[str, Any]] = []
            res = _check_diagram_manifest(ws, diag_ev, req, diag_issues)
            issues.extend(diag_issues)
            diagrams_summary.update(res)
    else:
        diagrams_summary["passed"] = True

    # 3. Dual-backend cross-check (actively re-verified whenever required OR provided)
    crosscheck_required = _task_requires_crosscheck(task, grader)
    cc_raw = ev.get("crosscheck")
    crosscheck_summary: dict[str, Any] = {"required": crosscheck_required, "provided": cc_raw is not None}
    if crosscheck_required or cc_raw is not None:
        if not isinstance(cc_raw, Mapping):
            issues.append(
                {
                    "kind": "missing_crosscheck_evidence" if crosscheck_required else "invalid_crosscheck_evidence"
                }
            )
            crosscheck_summary["passed"] = False
        else:
            cc_issues: list[dict[str, Any]] = []
            res = _check_crosscheck(ws, cc_raw, req, cc_issues)
            issues.extend(cc_issues)
            crosscheck_summary.update(res)
    else:
        crosscheck_summary["passed"] = True

    return {
        "passed": len(issues) == 0,
        "valid_wolfram_runs": valid_runs,
        "required_wolfram_runs": min_runs,
        "observed_stages": sorted(observed_stages),
        "diagrams": diagrams_summary,
        "crosscheck": crosscheck_summary,
        "issues": issues,
    }


def check_physics_accuracy(
    submission: Mapping[str, Any],
    grader: Mapping[str, Any],
    *,
    dps: int = 55,
) -> dict[str, Any]:
    """Pillar 3: Evaluate submitted symbolic/numeric observables via feynall_mcp.verifier."""
    sub_obs = submission.get("observables")
    grader_obs = grader["observables"]

    if not isinstance(sub_obs, Mapping):
        return {
            "passed": False,
            "passed_count": 0,
            "total_count": len(grader_obs),
            "min_matching_digits": 0.0,
            "observables": {},
            "issues": [{"kind": "missing_observables_map"}],
        }

    default_min_digits = int(grader.get("min_digits", 20))
    if default_min_digits < 15:
        raise ValueError(f"Grader min_digits must be >= 15, got {default_min_digits}")

    obs_reports: dict[str, Any] = {}
    all_passed = True
    passed_count = 0
    global_min_digits = float(dps)

    for oid, ref_spec in grader_obs.items():
        req_digits = int(ref_spec.get("required_digits", default_min_digits))
        if req_digits < 15:
            raise ValueError(f"Observable {oid!r} required_digits must be >= 15, got {req_digits}")
        require_sym = bool(ref_spec.get("require_symbolic", False))
        eval_points = ref_spec.get("evaluation_points") or [{}]
        ref_sym = ref_spec.get("reference_symbolic")
        ref_num = ref_spec.get("reference_numeric")

        item_rep: dict[str, Any] = {
            "loop_order": ref_spec.get("loop_order"),
            "ope_dimension": ref_spec.get("ope_dimension", 0),
            "required_digits": req_digits,
            "passed": False,
            "matching_digits": 0.0,
            "checks": [],
        }

        if oid not in sub_obs or not isinstance(sub_obs[oid], Mapping):
            item_rep["error"] = f"Missing submitted observable {oid!r}"
            obs_reports[oid] = item_rep
            all_passed = False
            global_min_digits = 0.0
            continue

        submitted_entry = sub_obs[oid]
        sub_sym = submitted_entry.get("symbolic")
        sub_num = submitted_entry.get("numeric")

        if sub_sym is None and sub_num is None:
            item_rep["error"] = "Neither 'symbolic' nor 'numeric' supplied"
            obs_reports[oid] = item_rep
            all_passed = False
            global_min_digits = 0.0
            continue

        if require_sym and (not isinstance(sub_sym, str) or not sub_sym.strip()):
            item_rep["error"] = "Exact symbolic expression is required for this observable"
            obs_reports[oid] = item_rep
            all_passed = False
            global_min_digits = 0.0
            continue

        obs_min_digits = float(dps)
        obs_ok = True

        try:
            # Check symbolic submission across all evaluation points
            if sub_sym is not None:
                if not isinstance(sub_sym, str) or not sub_sym.strip():
                    raise ValueError("Submitted 'symbolic' must be a non-empty string")
                bad_tok = FORBIDDEN_UNSIMPLIFIED_RE.search(sub_sym)
                if bad_tok is not None:
                    raise ValueError(f"Unsimplified or forbidden symbolic token: {bad_tok.group(0)!r}")

                for pt in eval_points:
                    if ref_sym:
                        ref_val = evaluate_symbolic_expr(ref_sym, symbols=pt, dps=dps)
                    else:
                        ref_val = parse_numeric_value(ref_num, dps=dps)
                    sub_val = evaluate_symbolic_expr(sub_sym, symbols=pt, dps=dps)
                    cmp_res = compare_complex_values(ref_val, sub_val, required_digits=req_digits, dps=dps)
                    item_rep["checks"].append({"mode": "symbolic", "point": pt, **cmp_res})
                    obs_min_digits = min(obs_min_digits, float(cmp_res["matching_digits"]))
                    if not cmp_res["passed"]:
                        obs_ok = False

            # Check numeric submission at the canonical base point
            if sub_num is not None:
                if ref_sym and (not eval_points or eval_points[0] == {}):
                    ref_val = evaluate_symbolic_expr(ref_sym, symbols={}, dps=dps)
                elif ref_num is not None:
                    ref_val = parse_numeric_value(ref_num, dps=dps)
                else:
                    ref_val = evaluate_symbolic_expr(ref_sym, symbols=eval_points[0], dps=dps)
                sub_val = parse_numeric_value(sub_num, dps=dps)
                cmp_res = compare_complex_values(ref_val, sub_val, required_digits=req_digits, dps=dps)
                item_rep["checks"].append({"mode": "numeric", "point": {}, **cmp_res})
                obs_min_digits = min(obs_min_digits, float(cmp_res["matching_digits"]))
                if not cmp_res["passed"]:
                    obs_ok = False

        except Exception as exc:
            obs_ok = False
            obs_min_digits = 0.0
            item_rep["error"] = str(exc)

        item_rep["passed"] = obs_ok and len(item_rep["checks"]) > 0
        item_rep["matching_digits"] = round(obs_min_digits, 2) if item_rep["checks"] else 0.0
        obs_reports[oid] = item_rep

        if item_rep["passed"]:
            passed_count += 1
        else:
            all_passed = False
        global_min_digits = min(global_min_digits, item_rep["matching_digits"])

    return {
        "passed": all_passed,
        "passed_count": passed_count,
        "total_count": len(grader_obs),
        "min_matching_digits": round(global_min_digits, 2) if grader_obs else 0.0,
        "observables": obs_reports,
    }


def grade_submission(
    submission_dir: str | Path,
    *,
    task_id: str | None = None,
    dps: int = 55,
) -> dict[str, Any]:
    """Grade an isolated Agent submission directory against hidden published-paper ground truth."""
    ws = Path(submission_dir).expanduser()
    sub_file = ws / "submission.json"

    if not ws.is_dir():
        raise FileNotFoundError(f"Submission directory does not exist: {ws}")
    if not sub_file.is_file():
        return {
            "schema_version": SCHEMA_VERSION,
            "task_id": task_id or "unknown",
            "submission_dir": str(ws),
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "passed": False,
            "error": f"Missing required submission manifest: {sub_file}",
            "pillars": {
                "spec_isolation": {"passed": False, "issues": [{"kind": "missing_submission_json"}]},
                "evidence_integrity": {"passed": False, "issues": [{"kind": "missing_submission_json"}]},
                "physics_accuracy": {"passed": False, "passed_count": 0, "total_count": 0, "observables": {}},
            },
        }

    submission = json.loads(sub_file.read_text(encoding="utf-8"))
    declared_task_id = submission.get("task_id")
    eff_task_id = task_id or declared_task_id
    if not eff_task_id:
        raise ValueError("task_id must be specified in submission.json or via --task")
    if task_id and declared_task_id and task_id != declared_task_id:
        raise ValueError(f"Submission task_id {declared_task_id!r} does not match requested task {task_id!r}")

    task = load_task(eff_task_id)
    grader = load_grader(eff_task_id)

    iso_res = check_spec_isolation(ws, eff_task_id)
    ev_res = check_evidence_integrity(ws, submission, grader, task=task)
    phys_res = check_physics_accuracy(submission, grader, dps=dps)

    overall_passed = bool(iso_res["passed"] and ev_res["passed"] and phys_res["passed"])

    meta = submission.get("agent_metadata")
    agent_model = str(meta.get("model") or "").strip() if isinstance(meta, Mapping) else ""
    runs = (submission.get("evidence") or {}).get("wolfram_runs") if isinstance(submission.get("evidence"), Mapping) else None
    wall_times: list[float] = []
    if isinstance(runs, list):
        for r in runs:
            if isinstance(r, Mapping):
                w = r.get("wall_time_sec")
                if not isinstance(w, bool) and isinstance(w, (int, float)) and w > 0:
                    wall_times.append(float(w))
    total_wall_time_sec = round(sum(wall_times), 4) if wall_times else None

    return {
        "schema_version": SCHEMA_VERSION,
        "task_id": eff_task_id,
        "title": task["title"],
        "category": task["category"],
        "loop_orders": task["loop_orders"],
        "agent_model": agent_model or None,
        "submission_dir": str(ws.resolve()),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "passed": overall_passed,
        "citations": grader["citations"],
        "evidence_sha256": _compute_evidence_sha256(submission),
        "total_wall_time_sec": total_wall_time_sec,
        "pillars": {
            "spec_isolation": iso_res,
            "evidence_integrity": ev_res,
            "physics_accuracy": phys_res,
        },
        "summary": {
            "spec_isolation": "PASS" if iso_res["passed"] else "FAIL",
            "evidence_integrity": "PASS" if ev_res["passed"] else "FAIL",
            "physics_accuracy": f"{phys_res['passed_count']}/{phys_res['total_count']}",
            "min_matching_digits": phys_res["min_matching_digits"],
            "verdict": "PASS" if overall_passed else "FAIL",
        },
    }


def render_scorecard_markdown(scorecards: Sequence[Mapping[str, Any]], *, title: str = "FeynALL Agent Eval Scorecard") -> str:
    """Render one or more task scorecards into a clean Markdown summary table + per-observable breakdown."""
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [
        f"# {title}",
        "",
        f"- **Generated**: `{ts}`",
        f"- **Tasks Graded**: `{len(scorecards)}`",
        f"- **Passed**: `{sum(1 for s in scorecards if s.get('passed'))}/{len(scorecards)}`",
        "",
        "## Summary Table",
        "",
        "| Task ID | Loops | Spec Isolation | Evidence Integrity | Physics Accuracy | Min Digits | Verdict |",
        "|---|---:|:---:|:---:|:---:|---:|:---:|",
    ]
    for sc in scorecards:
        summ = sc.get("summary") or {}
        loops = ",".join(str(x) for x in sc.get("loop_orders", []))
        lines.append(
            f"| `{sc.get('task_id')}` | `{loops}` | `{summ.get('spec_isolation', 'FAIL')}` "
            f"| `{summ.get('evidence_integrity', 'FAIL')}` | `{summ.get('physics_accuracy', '0/0')}` "
            f"| `{summ.get('min_matching_digits', 0.0)}` | **{summ.get('verdict', 'FAIL')}** |"
        )
    lines.append("")

    for sc in scorecards:
        lines.append(f"## `{sc.get('task_id')}` — {sc.get('title', '')}")
        lines.append("")
        pillars = sc.get("pillars") or {}
        phys = pillars.get("physics_accuracy") or {}
        obs_map = phys.get("observables") or {}
        if obs_map:
            lines.extend(
                [
                    "| Observable | Loop | OPE Dim | Required Digits | Matched Digits | Status |",
                    "|---|---:|---:|---:|---:|:---:|",
                ]
            )
            for oid, orep in obs_map.items():
                st = "PASS" if orep.get("passed") else f"FAIL ({orep.get('error', 'mismatch')})"
                lines.append(
                    f"| `{oid}` | `{orep.get('loop_order', '-')}` | `{orep.get('ope_dimension', 0)}` "
                    f"| `{orep.get('required_digits', 20)}` | `{orep.get('matching_digits', 0.0)}` | `{st}` |"
                )
            lines.append("")
        for pname in ("spec_isolation", "evidence_integrity"):
            p_issues = (pillars.get(pname) or {}).get("issues") or []
            if p_issues:
                lines.append(f"### `{pname}` issues")
                for iss in p_issues:
                    lines.append(f"- `{iss.get('kind', 'issue')}`: {json.dumps(iss, ensure_ascii=False)}")
                lines.append("")
    return "\n".join(lines).rstrip() + "\n"


__all__ = [
    "check_evidence_integrity",
    "check_physics_accuracy",
    "check_spec_isolation",
    "grade_submission",
    "render_scorecard_markdown",
]
