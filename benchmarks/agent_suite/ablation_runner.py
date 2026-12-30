#!/usr/bin/env python3
"""FeynALL Pre-Registered 4-Arm Controlled Ablation Study Harness (A0-A3).

Reuses ``benchmarks.agent_suite.runner`` and ``benchmarks.agent_suite.grader``
directly without duplicating grading logic or mutating hidden graders.

Usage:
    # Stage a leak-free workspace for arm A0, A1, or A3
    uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/ablation_runner.py \
        --mode prepare --arm A0 --task 01_rho_meson_ope --workspace /tmp/abl_A0_01 --force

    # Grade a completed workspace and atomically record metrics into ablation_results.json
    uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/ablation_runner.py \
        --mode grade --arm A0 --task 01_rho_meson_ope --submission /tmp/abl_A0_01 \
        --model "<model>" --timing-sec 120.5 --backends "wolfram" --record ablation_results.json

    # Import Phase 2 baseline records for the 10 pre-registered tasks into arm A2
    uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/ablation_runner.py \
        --mode import-a2 --ledger benchmarks/agent_suite/results_50.json --record ablation_results.json

    # Generate publication-grade Markdown summary report
    uv run --project plugins/feynall/mcp_server python benchmarks/agent_suite/ablation_runner.py \
        --mode summarize --results ablation_results.json --out-md ABLATION_STUDY.md
"""

from __future__ import annotations

import argparse
import json
import os
import re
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
)
from benchmarks.agent_suite.runner import (  # noqa: E402
    build_output_format_md,
    load_ledger,
    prepare_workspace,
)
from benchmarks.agent_suite.schema import (  # noqa: E402
    FORBIDDEN_UNSIMPLIFIED_RE,
    SCHEMA_VERSION,
    find_text_leakage,
    load_grader,
    resolve_contained_path,
)

DEFAULT_CONFIG_PATH = SUITE_DIR / "ablation_config.json"
ARM_ORDER = ("A0", "A1", "A2", "A3")
FAILURE_CATEGORIES = (
    "none",
    "convention_sign_or_measure",
    "algebra_or_wrong_value",
    "unsimplified_expression",
    "missing_engine_or_timeout",
    "schema_or_evidence",
)

_TIMEOUT_OR_MISSING_ENGINE_RE = re.compile(
    r"(\$TimedOut|timed\s*out|timeout|deadline\s+exceeded|"
    r"Get::noopen|Needs::nocont|Cannot\s+open|"
    r"command\s+not\s+found|ModuleNotFoundError|ImportError|"
    r"missing\s+engine|not\s+installed|Segmentation\s+fault|"
    r"Out\s+of\s+memory|WolframKernel.*crashed|No\s+such\s+file\s+or\s+directory.*(?:wolfram|blade|amflow|subtropica|polymake|ginsh))",
    re.IGNORECASE,
)

_TIMEOUT_EXIT_CODES = {124, 137, 143, -9}

_UNSIMPLIFIED_ERROR_RE = re.compile(
    r"(unsimplified|forbidden\s+symbolic\s+token|unevaluated\s+hlog|disallowed\s+token)",
    re.IGNORECASE,
)

_SCHEMA_OBS_ERROR_RE = re.compile(
    r"(missing\s+submitted\s+observable|neither\s+'symbolic'\s+nor\s+'numeric'|exact\s+symbolic\s+expression\s+is\s+required)",
    re.IGNORECASE,
)


def _atomic_write_text(path: Path, text: str) -> None:
    """Atomically write UTF-8 text to ``path`` via tempfile + fsync + os.replace."""
    p = Path(path).expanduser().resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=f".{p.name}.", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, p)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Atomically write formatted JSON to ``path``."""
    _atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def load_ablation_config(config_path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """Load and validate the pre-registered ablation configuration JSON."""
    p = Path(config_path).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Ablation config not found: {p}")
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Ablation config must be a JSON object: {p}")

    arms = data.get("arms")
    strata = data.get("strata")
    if not isinstance(arms, dict) or set(arms.keys()) != set(ARM_ORDER):
        raise ValueError(f"Ablation config 'arms' must contain exactly {list(ARM_ORDER)}")
    if not isinstance(strata, dict) or not strata:
        raise ValueError("Ablation config 'strata' must be a non-empty mapping")

    seen: set[str] = set()
    flat_tasks: list[str] = []
    for stratum, tids in strata.items():
        if not isinstance(tids, list) or not tids:
            raise ValueError(f"Stratum {stratum!r} must map to a non-empty list of task IDs")
        for tid in tids:
            if tid in seen:
                raise ValueError(f"Duplicate task {tid!r} across strata in {p}")
            seen.add(tid)
            flat_tasks.append(str(tid))

    declared_ids = data.get("task_ids")
    if declared_ids is not None and list(declared_ids) != flat_tasks:
        raise ValueError("Ablation config 'task_ids' does not match flattened 'strata' order")

    return data


def build_task_to_stratum(config: Mapping[str, Any]) -> dict[str, str]:
    """Return mapping of ``task_id -> stratum`` from the ablation config."""
    mapping: dict[str, str] = {}
    for stratum, tids in (config.get("strata") or {}).items():
        for tid in tids:
            mapping[str(tid)] = str(stratum)
    return mapping


def _empty_results_doc(config: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "study_id": config.get("study_id", "feynall_4arm_ablation_v1"),
        "updated_utc": None,
        "results": {arm: {} for arm in ARM_ORDER},
    }


def load_ablation_results(results_path: Path, config: Mapping[str, Any]) -> dict[str, Any]:
    """Load an existing ablation results ledger or initialize an empty one."""
    p = Path(results_path).expanduser().resolve()
    if not p.is_file():
        return _empty_results_doc(config)
    raw = p.read_text(encoding="utf-8")
    if not raw.strip():
        return _empty_results_doc(config)
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("results"), dict):
        raise ValueError(f"Invalid ablation results structure in {p}: expected object with 'results' mapping")
    for arm in ARM_ORDER:
        data["results"].setdefault(arm, {})
        if not isinstance(data["results"][arm], dict):
            raise ValueError(f"Invalid results[{arm!r}] in {p}: expected mapping keyed by task_id")
    return data


def _validate_arm_and_task(
    arm: str,
    task_id: str,
    config: Mapping[str, Any],
    *,
    allowed_arms: Sequence[str] = ARM_ORDER,
) -> tuple[dict[str, Any], str]:
    if arm not in allowed_arms:
        raise ValueError(f"Unsupported arm {arm!r}; expected one of {list(allowed_arms)}")
    task_to_stratum = build_task_to_stratum(config)
    if task_id not in task_to_stratum:
        raise ValueError(
            f"Task {task_id!r} is not in the pre-registered ablation subset: {sorted(task_to_stratum)}"
        )
    return dict(config["arms"][arm]), task_to_stratum[task_id]


def prepare_ablation_workspace(
    arm: str,
    task_id: str,
    workspace_dir: str | Path,
    *,
    force: bool = False,
    config_path: Path = DEFAULT_CONFIG_PATH,
) -> dict[str, Any]:
    """Stage a leak-free isolated workspace tailored to ablation arm ``A0``, ``A1``, or ``A3``."""
    config = load_ablation_config(config_path)
    arm_cfg, stratum = _validate_arm_and_task(arm, task_id, config, allowed_arms=("A0", "A1", "A3"))

    prep = prepare_workspace(task_id, workspace_dir, force=force)
    ws = Path(prep["workspace_dir"])
    staged_task_path = ws / "task.json"
    staged_task = json.loads(staged_task_path.read_text(encoding="utf-8"))

    if not arm_cfg["requires_crosscheck"]:
        grader = load_grader(task_id)
        forbidden_tokens = grader.get("forbidden_leak_tokens", [])

        staged_task.setdefault("required_evidence", {})["dual_backend_crosscheck"] = False
        staged_task_text = json.dumps(staged_task, indent=2, ensure_ascii=False) + "\n"
        spec_leaks = find_text_leakage(
            staged_task_text,
            file_label="task.json",
            forbidden_tokens=forbidden_tokens,
            include_method_hints=True,
            include_tool_packages=True,
        )
        if spec_leaks:
            raise RuntimeError(f"Arm {arm} task.json failed zero-leak check for {task_id!r}: {spec_leaks}")
        staged_task_path.write_text(staged_task_text, encoding="utf-8")

        fmt_text = build_output_format_md(staged_task)
        fmt_leaks = find_text_leakage(
            fmt_text,
            file_label="OUTPUT_FORMAT.md",
            forbidden_tokens=forbidden_tokens,
            include_method_hints=True,
            include_tool_packages=True,
        )
        if fmt_leaks:
            raise RuntimeError(f"Arm {arm} OUTPUT_FORMAT.md failed zero-leak check for {task_id!r}: {fmt_leaks}")
        if "crosscheck" in fmt_text.lower():
            raise RuntimeError(f"Arm {arm} OUTPUT_FORMAT.md unexpectedly requires crosscheck for {task_id!r}")
        (ws / "OUTPUT_FORMAT.md").write_text(fmt_text, encoding="utf-8")

    iso = check_spec_isolation(ws, task_id)
    if not iso["passed"]:
        raise RuntimeError(f"Arm {arm} workspace failed spec_isolation check: {iso['issues']}")

    req_ev = staged_task.get("required_evidence") or {}
    return {
        "arm": arm,
        "arm_label": arm_cfg["label"],
        "task_id": task_id,
        "stratum": stratum,
        "workspace_dir": str(ws),
        "staged_files": prep["staged_files"],
        "requires_crosscheck": bool(req_ev.get("dual_backend_crosscheck", True)),
        "requires_diagrams": bool(req_ev.get("diagrams_manifest", False)),
        "spec_isolation_passed": bool(iso["passed"]),
    }


def _detect_unsimplified_tokens(
    submission: Mapping[str, Any] | None,
    phys_pillar: Mapping[str, Any],
) -> bool:
    """Return True if any submitted observable contains unsimplified/forbidden tokens."""
    if isinstance(submission, Mapping):
        obs_map = submission.get("observables")
        if isinstance(obs_map, Mapping):
            for entry in obs_map.values():
                if not isinstance(entry, Mapping):
                    continue
                sym = entry.get("symbolic")
                if isinstance(sym, str) and (
                    FORBIDDEN_UNSIMPLIFIED_RE.search(sym)
                    or re.search(r"(?<![A-Za-z0-9_])Hlog(?![A-Za-z0-9_])", sym)
                ):
                    return True
                num = entry.get("numeric")
                if isinstance(num, str) and FORBIDDEN_UNSIMPLIFIED_RE.search(num):
                    return True

    for orep in (phys_pillar.get("observables") or {}).values():
        err = str(orep.get("error") or "")
        if err and _UNSIMPLIFIED_ERROR_RE.search(err):
            return True
    return False


def _detect_missing_engine_or_timeout(
    ws: Path,
    submission: Mapping[str, Any] | None,
    ev_pillar: Mapping[str, Any],
) -> bool:
    """Return True if execution evidence indicates a missing engine, crash, or timeout."""
    for iss in ev_pillar.get("issues") or []:
        if iss.get("kind") == "fatal_error_in_log":
            match = str(iss.get("match") or "")
            if _TIMEOUT_OR_MISSING_ENGINE_RE.search(match):
                return True

    if not isinstance(submission, Mapping):
        return False
    ev = submission.get("evidence")
    if not isinstance(ev, Mapping):
        return False
    runs = ev.get("wolfram_runs")
    if not isinstance(runs, list):
        return False

    for run in runs:
        if not isinstance(run, Mapping):
            continue
        ec = run.get("exit_code")
        if not isinstance(ec, bool) and isinstance(ec, int) and ec in _TIMEOUT_EXIT_CODES:
            return True
        if not isinstance(ec, bool) and ec != 0:
            log_rel = run.get("log_path")
            if isinstance(log_rel, str) and log_rel.strip():
                try:
                    log_p = resolve_contained_path(ws, log_rel)
                    if log_p.is_file():
                        txt = log_p.read_text(encoding="utf-8", errors="ignore")
                        if _TIMEOUT_OR_MISSING_ENGINE_RE.search(txt):
                            return True
                except (PermissionError, OSError):
                    pass
    return False


def _convention_factors(dps: int = 55) -> list[mpmath.mpc]:
    with mpmath.workdps(dps):
        pi = mpmath.pi
        return [
            mpmath.mpc(-1, 0),
            mpmath.mpc(2, 0),
            mpmath.mpc(-2, 0),
            mpmath.mpc(mpmath.mpf(1) / 2, 0),
            mpmath.mpc(mpmath.mpf(-1) / 2, 0),
            mpmath.mpc(4, 0),
            mpmath.mpc(-4, 0),
            mpmath.mpc(mpmath.mpf(1) / 4, 0),
            mpmath.mpc(mpmath.mpf(-1) / 4, 0),
            mpmath.mpc(0, 1),
            mpmath.mpc(0, -1),
            mpmath.mpc(pi, 0),
            mpmath.mpc(-pi, 0),
            mpmath.mpc(1 / pi, 0),
            mpmath.mpc(-1 / pi, 0),
            mpmath.mpc(2 * pi, 0),
            mpmath.mpc(-2 * pi, 0),
            mpmath.mpc(1 / (2 * pi), 0),
            mpmath.mpc(-1 / (2 * pi), 0),
            mpmath.mpc(4 * pi, 0),
            mpmath.mpc(-4 * pi, 0),
            mpmath.mpc(1 / (4 * pi), 0),
            mpmath.mpc(-1 / (4 * pi), 0),
            mpmath.mpc((4 * pi) ** 2, 0),
            mpmath.mpc(-((4 * pi) ** 2), 0),
            mpmath.mpc(1 / ((4 * pi) ** 2), 0),
            mpmath.mpc(-1 / ((4 * pi) ** 2), 0),
            mpmath.mpc((4 * pi) ** 3, 0),
            mpmath.mpc(-((4 * pi) ** 3), 0),
            mpmath.mpc(1 / ((4 * pi) ** 3), 0),
            mpmath.mpc(-1 / ((4 * pi) ** 3), 0),
        ]


def _is_sign_or_measure_mismatch(chk: Mapping[str, Any], *, dps: int = 55) -> bool:
    """Return True if a failed numeric check matches ``ref`` after sign flip, conjugation, or loop-measure factor."""
    try:
        with mpmath.workdps(dps):
            ref = mpmath.mpc(mpmath.mpf(str(chk["reference_re"])), mpmath.mpf(str(chk["reference_im"])))
            sub = mpmath.mpc(mpmath.mpf(str(chk["submitted_re"])), mpmath.mpf(str(chk["submitted_im"])))
            if not (
                mpmath.isfinite(ref.real)
                and mpmath.isfinite(ref.imag)
                and mpmath.isfinite(sub.real)
                and mpmath.isfinite(sub.imag)
            ):
                return False
            scale = max(abs(ref), abs(sub))
            if scale < mpmath.mpf("1e-12"):
                return False
            tol = mpmath.mpf("1e-12")
            # Primary explicit sign-flip check: abs(val + ref)
            if abs(sub + ref) / scale <= tol:
                return True
            # Complex conjugation check when imaginary part is non-negligible (+i0 prescription flip)
            if abs(ref.imag) >= mpmath.mpf("1e-12") and abs(mpmath.conj(sub) - ref) / scale <= tol:
                return True
            # Discrete measure/normalization conventions
            if abs(ref) >= mpmath.mpf("1e-12"):
                for factor in _convention_factors(dps=dps):
                    expected = ref * factor
                    denom = max(abs(expected), abs(sub))
                    if abs(sub - expected) / denom <= tol:
                        return True
    except Exception:
        return False
    return False


def _classify_failure_category(
    ws: Path,
    submission: Mapping[str, Any] | None,
    scorecard: Mapping[str, Any],
    *,
    arm_requires_crosscheck: bool,
    has_unsimplified_tokens: bool,
    dps: int = 55,
) -> str:
    """Classify a graded run into one of the 6 canonical ablation failure categories."""
    if submission is None:
        return "schema_or_evidence"

    pillars = scorecard.get("pillars") or {}
    iso = pillars.get("spec_isolation") or {}
    ev = pillars.get("evidence_integrity") or {}
    phys = pillars.get("physics_accuracy") or {}

    if _detect_missing_engine_or_timeout(ws, submission, ev):
        return "missing_engine_or_timeout"

    if has_unsimplified_tokens:
        return "unsimplified_expression"

    if not phys.get("passed"):
        obs_map = phys.get("observables") or {}
        if not obs_map:
            return "schema_or_evidence"

        n_conv_match = 0
        n_other_wrong = 0
        n_schema_err = 0

        for orep in obs_map.values():
            if orep.get("passed"):
                continue
            checks = orep.get("checks") or []
            failed_checks = [c for c in checks if not c.get("passed")]
            if not failed_checks:
                err = str(orep.get("error") or "")
                if err and _SCHEMA_OBS_ERROR_RE.search(err):
                    n_schema_err += 1
                else:
                    n_other_wrong += 1
                continue
            for chk in failed_checks:
                if _is_sign_or_measure_mismatch(chk, dps=dps):
                    n_conv_match += 1
                else:
                    n_other_wrong += 1

        if n_conv_match > 0 and n_other_wrong == 0 and n_schema_err == 0:
            return "convention_sign_or_measure"
        if n_schema_err > 0 and n_conv_match == 0 and n_other_wrong == 0:
            return "schema_or_evidence"
        return "algebra_or_wrong_value"

    if not iso.get("passed"):
        return "schema_or_evidence"

    ev_issues = ev.get("issues") or []
    if not ev.get("passed"):
        if (
            not arm_requires_crosscheck
            and ev_issues
            and all(iss.get("kind") == "missing_crosscheck_evidence" for iss in ev_issues)
        ):
            return "none"
        return "schema_or_evidence"

    return "none"


def grade_ablation_submission(
    arm: str,
    task_id: str,
    submission_dir: str | Path,
    *,
    model: str = "unknown",
    timing_sec: float | None = None,
    backends: Sequence[str] | None = None,
    record_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    dps: int = 55,
) -> dict[str, Any]:
    """Grade one ablation submission via ``grade_submission`` and atomically record it."""
    config = load_ablation_config(config_path)
    arm_cfg, stratum = _validate_arm_and_task(arm, task_id, config)

    ws = Path(submission_dir).expanduser().resolve()
    scorecard = grade_submission(ws, task_id=task_id, dps=dps)

    sub_file = ws / "submission.json"
    has_submission_json = sub_file.is_file()
    submission: dict[str, Any] | None = None
    if has_submission_json:
        try:
            loaded = json.loads(sub_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                submission = loaded
        except Exception:
            submission = None

    pillars = scorecard.get("pillars") or {}
    iso = pillars.get("spec_isolation") or {}
    ev = pillars.get("evidence_integrity") or {}
    phys = pillars.get("physics_accuracy") or {}

    spec_isolation_passed = bool(iso.get("passed"))
    evidence_integrity_passed = bool(ev.get("passed"))
    physics_accuracy_passed = bool(phys.get("passed"))
    full_3pillar_passed = bool(scorecard.get("passed"))

    ev_issues = ev.get("issues") or []
    non_cc_ev_passed = bool(
        evidence_integrity_passed
        or (
            not arm_cfg["requires_crosscheck"]
            and bool(ev_issues)
            and all(iss.get("kind") == "missing_crosscheck_evidence" for iss in ev_issues)
        )
    )

    obs_map = phys.get("observables") or {}
    obs_passed = int(phys.get("passed_count", 0))
    obs_total = int(phys.get("total_count", len(obs_map)))
    min_digits = float(phys.get("min_matching_digits", 0.0))
    matched_digits_list = [float(o.get("matching_digits", 0.0)) for o in obs_map.values()]
    mean_digits = round(sum(matched_digits_list) / len(matched_digits_list), 2) if matched_digits_list else 0.0

    # Check wolfram_runs exit codes for silent-error detection
    all_runs_exit_zero = False
    if isinstance(submission, Mapping):
        ev_obj = submission.get("evidence")
        runs = ev_obj.get("wolfram_runs") if isinstance(ev_obj, Mapping) else None
        if isinstance(runs, list) and len(runs) > 0:
            all_runs_exit_zero = all(
                isinstance(r, Mapping) and not isinstance(r.get("exit_code"), bool) and r.get("exit_code") == 0
                for r in runs
            )

    has_unsimplified_tokens = _detect_unsimplified_tokens(submission, phys)
    silent_error_detected = bool(
        has_submission_json
        and all_runs_exit_zero
        and ((not physics_accuracy_passed) or has_unsimplified_tokens)
    )

    compute_wall_sec = scorecard.get("total_wall_time_sec")
    compute_wall_val = float(compute_wall_sec) if isinstance(compute_wall_sec, (int, float)) and not isinstance(compute_wall_sec, bool) else None
    e2e_wall_val = float(timing_sec) if timing_sec is not None else None

    failure_category = _classify_failure_category(
        ws,
        submission,
        scorecard,
        arm_requires_crosscheck=bool(arm_cfg["requires_crosscheck"]),
        has_unsimplified_tokens=has_unsimplified_tokens,
        dps=dps,
    )

    norm_backends = [b.strip() for b in (backends or []) if str(b).strip()]
    eff_model = (model or "").strip() or (scorecard.get("agent_model") or "unknown")
    record: dict[str, Any] = {
        "arm": arm,
        "task_id": task_id,
        "stratum": stratum,
        "model": eff_model,
        "backends": norm_backends,
        "spec_isolation_passed": spec_isolation_passed,
        "physics_accuracy_passed": physics_accuracy_passed,
        "full_3pillar_passed": full_3pillar_passed,
        "evidence_integrity_passed": evidence_integrity_passed,
        "non_crosscheck_evidence_passed": non_cc_ev_passed,
        "observables_passed": obs_passed,
        "observables_total": obs_total,
        "min_matched_digits": min_digits,
        "mean_matched_digits": mean_digits,
        "silent_error_detected": silent_error_detected,
        "compute_wall_sec": compute_wall_val,
        "e2e_wall_sec": e2e_wall_val,
        "failure_category": failure_category,
        "evidence_sha256": str(scorecard.get("evidence_sha256") or ""),
        "crosscheck_required_by_arm": bool(arm_cfg["requires_crosscheck"]),
        "source": "graded_submission",
        "graded_utc": scorecard.get("timestamp_utc") or datetime.now(timezone.utc).isoformat(),
    }

    if record_path is not None:
        rp = Path(record_path).expanduser().resolve()
        doc = load_ablation_results(rp, config)
        doc["schema_version"] = SCHEMA_VERSION
        doc["study_id"] = config.get("study_id", doc.get("study_id"))
        doc["updated_utc"] = datetime.now(timezone.utc).isoformat()
        doc["results"][arm][task_id] = record
        _atomic_write_json(rp, doc)

    return record


def _parse_ratio_pair(value: Any) -> tuple[int, int]:
    if isinstance(value, str) and "/" in value:
        parts = value.split("/", 1)
        try:
            return int(parts[0].strip()), int(parts[1].strip())
        except ValueError:
            return 0, 0
    return 0, 0


def import_a2_from_ledger(
    ledger_path: Path,
    record_path: Path,
    *,
    config_path: Path = DEFAULT_CONFIG_PATH,
) -> dict[str, Any]:
    """Import exact Phase 2 records for the 10 pre-registered tasks from ``results_50.json`` into ``results['A2']``."""
    config = load_ablation_config(config_path)
    task_to_stratum = build_task_to_stratum(config)
    ledger = load_ledger(ledger_path)
    ledger_tasks = ledger.get("tasks") or {}

    missing = [tid for tid in task_to_stratum if tid not in ledger_tasks]
    if missing:
        raise ValueError(
            f"Ledger {ledger_path} is missing pre-registered ablation task(s): {missing}"
        )

    rp = Path(record_path).expanduser().resolve()
    doc = load_ablation_results(rp, config)
    now_iso = datetime.now(timezone.utc).isoformat()

    imported: dict[str, dict[str, Any]] = {}
    for tid, stratum in task_to_stratum.items():
        entry = ledger_tasks[tid]
        pillars = entry.get("pillars") or {}
        obs_passed, obs_total = _parse_ratio_pair(pillars.get("physics_accuracy"))
        spec_ok = pillars.get("spec_isolation") == "PASS"
        ev_ok = pillars.get("evidence_integrity") == "PASS"
        phys_ok = obs_total > 0 and obs_passed == obs_total
        full_ok = entry.get("status") == "PASS"

        raw_min = entry.get("min_matched_digits", 0.0)
        min_digits = float(raw_min) if isinstance(raw_min, (int, float)) and not isinstance(raw_min, bool) else 0.0
        raw_mean = entry.get("mean_matched_digits")
        mean_digits = (
            float(raw_mean) if isinstance(raw_mean, (int, float)) and not isinstance(raw_mean, bool) else None
        )

        raw_timing = entry.get("timing_sec")
        e2e_wall = (
            float(raw_timing) if isinstance(raw_timing, (int, float)) and not isinstance(raw_timing, bool) else None
        )
        raw_compute = entry.get("compute_wall_sec")
        compute_wall = (
            float(raw_compute) if isinstance(raw_compute, (int, float)) and not isinstance(raw_compute, bool) else None
        )

        if full_ok:
            failure_cat = "none"
        elif not phys_ok:
            failure_cat = "algebra_or_wrong_value"
        else:
            failure_cat = "schema_or_evidence"

        silent_err = False if phys_ok else bool(entry.get("silent_error_detected", False))

        rec: dict[str, Any] = {
            "arm": "A2",
            "task_id": tid,
            "stratum": stratum,
            "model": str(entry.get("ai_model") or "unknown"),
            "backends": list(entry.get("backends") or []),
            "spec_isolation_passed": spec_ok,
            "physics_accuracy_passed": phys_ok,
            "full_3pillar_passed": full_ok,
            "evidence_integrity_passed": ev_ok,
            "non_crosscheck_evidence_passed": ev_ok,
            "observables_passed": obs_passed,
            "observables_total": obs_total,
            "min_matched_digits": min_digits,
            "mean_matched_digits": mean_digits,
            "silent_error_detected": silent_err,
            "compute_wall_sec": compute_wall,
            "e2e_wall_sec": e2e_wall,
            "failure_category": failure_cat,
            "evidence_sha256": str(entry.get("evidence_sha256") or ""),
            "crosscheck_required_by_arm": True,
            "source": "imported_ledger",
            "graded_utc": entry.get("verified_utc") or now_iso,
        }
        doc["results"]["A2"][tid] = rec
        imported[tid] = rec

    doc["schema_version"] = SCHEMA_VERSION
    doc["study_id"] = config.get("study_id", doc.get("study_id"))
    doc["updated_utc"] = now_iso
    _atomic_write_json(rp, doc)
    return {
        "arm": "A2",
        "imported_count": len(imported),
        "record_path": str(rp),
        "tasks": list(imported.keys()),
    }


def _fmt_rate(num: int, den: int) -> str:
    if den <= 0:
        return "N/A"
    return f"{num}/{den} ({100.0 * num / den:.1f}%)"


def _fmt_num(val: float | None, digits: int = 2) -> str:
    if val is None:
        return "N/A"
    return f"{val:.{digits}f}"


def _compute_speedup_vs_a2(
    arm_entries: Mapping[str, Mapping[str, Any]],
    a2_entries: Mapping[str, Mapping[str, Any]],
    arm: str,
) -> str:
    if arm == "A2":
        a2_vals = [
            float(e["e2e_wall_sec"])
            for e in a2_entries.values()
            if isinstance(e.get("e2e_wall_sec"), (int, float)) and not isinstance(e.get("e2e_wall_sec"), bool)
        ]
        return "1.00x" if a2_vals and sum(a2_vals) > 0 else "N/A"

    common = [
        tid
        for tid in arm_entries
        if tid in a2_entries
        and isinstance(arm_entries[tid].get("e2e_wall_sec"), (int, float))
        and not isinstance(arm_entries[tid].get("e2e_wall_sec"), bool)
        and isinstance(a2_entries[tid].get("e2e_wall_sec"), (int, float))
        and not isinstance(a2_entries[tid].get("e2e_wall_sec"), bool)
    ]
    if not common:
        return "N/A"
    arm_tot = sum(float(arm_entries[t]["e2e_wall_sec"]) for t in common)
    a2_tot = sum(float(a2_entries[t]["e2e_wall_sec"]) for t in common)
    if arm_tot <= 0 or a2_tot <= 0:
        return "N/A"
    ratio = a2_tot / arm_tot
    if len(common) == len(a2_entries) and len(common) == len(arm_entries):
        return f"{ratio:.2f}x"
    return f"{ratio:.2f}x (n={len(common)})"


def _render_microbenchmark_section(micro: Any) -> list[str]:
    lines = ["## Kernel Microbenchmark", ""]
    if isinstance(micro, list) and micro and all(isinstance(r, Mapping) for r in micro):
        cols: list[str] = []
        for row in micro:
            for k in row.keys():
                ks = str(k)
                if ks not in cols:
                    cols.append(ks)
        lines.append("| " + " | ".join(cols) + " |")
        lines.append("| " + " | ".join("---" for _ in cols) + " |")
        for row in micro:
            vals = []
            for c in cols:
                v = row.get(c)
                if isinstance(v, float):
                    vals.append(f"{v:.4g}")
                elif v is None:
                    vals.append("-")
                else:
                    vals.append(str(v))
            lines.append("| " + " | ".join(vals) + " |")
        lines.append("")
        return lines

    if isinstance(micro, Mapping) and micro:
        if all(isinstance(v, Mapping) for v in micro.values()):
            cols = ["kernel"]
            for row in micro.values():
                for k in row.keys():
                    ks = str(k)
                    if ks not in cols:
                        cols.append(ks)
            lines.append("| " + " | ".join(cols) + " |")
            lines.append("| " + " | ".join("---" for _ in cols) + " |")
            for k, row in micro.items():
                vals = [f"`{k}`"]
                for c in cols[1:]:
                    v = row.get(c)
                    if isinstance(v, float):
                        vals.append(f"{v:.4g}")
                    elif v is None:
                        vals.append("-")
                    else:
                        vals.append(str(v))
                lines.append("| " + " | ".join(vals) + " |")
            lines.append("")
            return lines
        lines.append("```json")
        lines.append(json.dumps(micro, indent=2, ensure_ascii=False))
        lines.append("```")
        lines.append("")
        return lines

    lines.append("```json")
    lines.append(json.dumps(micro, indent=2, ensure_ascii=False))
    lines.append("```")
    lines.append("")
    return lines


def render_ablation_summary_markdown(
    results_doc: Mapping[str, Any],
    config: Mapping[str, Any],
) -> str:
    """Render the 4-arm ablation results into publication-grade Markdown."""
    arms_cfg = config["arms"]
    strata = config["strata"]
    results = results_doc.get("results") or {}
    a2_entries = results.get("A2") or {}
    total_prereg = sum(len(tids) for tids in strata.values())

    lines = [
        f"# {config.get('title', 'FeynALL 4-Arm Controlled Ablation Study')}",
        "",
        f"- **Study ID**: `{config.get('study_id', 'feynall_4arm_ablation_v1')}`",
        f"- **Updated (UTC)**: `{results_doc.get('updated_utc') or 'N/A'}`",
        f"- **Pre-Registered Subset**: `{total_prereg}` tasks (`{len(strata)}` strata x `2` tasks)",
        "",
        "## Arm Definitions",
        "",
        "| Arm | Configuration | Cross-Check Required | FeynALL Enabled | Accelerated | Recorded |",
        "|---|---|:---:|:---:|:---:|---:|",
    ]
    for arm in ARM_ORDER:
        ac = arms_cfg[arm]
        n_rec = len(results.get(arm) or {})
        lines.append(
            f"| `{arm}` | {ac['label']} | {'Yes' if ac['requires_crosscheck'] else 'No'} "
            f"| {'Yes' if ac['allows_feynall'] else 'No'} | {'Yes' if ac['uses_accelerated_backends'] else 'No'} "
            f"| `{n_rec}/{total_prereg}` |"
        )

    lines.extend(
        [
            "",
            "## Arm Summary",
            "",
            "| Arm | Recorded | Physics Accuracy | Full 3-Pillar | Silent Error Rate | Avg Digits | Min Digits | Total Compute (s) | Mean Compute (s) | Total E2E (s) | Mean E2E (s) | Speedup vs A2 (E2E) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )

    used_min_fallback_note = False
    for arm in ARM_ORDER:
        arm_entries: Mapping[str, Mapping[str, Any]] = results.get(arm) or {}
        entries = list(arm_entries.values())
        n = len(entries)
        phys_ok = sum(1 for e in entries if e.get("physics_accuracy_passed"))
        full_ok = sum(1 for e in entries if e.get("full_3pillar_passed"))
        silent_n = sum(1 for e in entries if e.get("silent_error_detected"))

        avg_digit_samples: list[float] = []
        for e in entries:
            if isinstance(e.get("mean_matched_digits"), (int, float)) and not isinstance(e.get("mean_matched_digits"), bool):
                avg_digit_samples.append(float(e["mean_matched_digits"]))
            elif isinstance(e.get("min_matched_digits"), (int, float)) and not isinstance(e.get("min_matched_digits"), bool):
                avg_digit_samples.append(float(e["min_matched_digits"]))
                if arm == "A2":
                    used_min_fallback_note = True
        avg_digits = (sum(avg_digit_samples) / len(avg_digit_samples)) if avg_digit_samples else None

        min_digit_samples = [
            float(e["min_matched_digits"])
            for e in entries
            if isinstance(e.get("min_matched_digits"), (int, float)) and not isinstance(e.get("min_matched_digits"), bool)
        ]
        min_digits = min(min_digit_samples) if min_digit_samples else None

        comp_vals = [
            float(e["compute_wall_sec"])
            for e in entries
            if isinstance(e.get("compute_wall_sec"), (int, float)) and not isinstance(e.get("compute_wall_sec"), bool)
        ]
        tot_comp = sum(comp_vals) if comp_vals else None
        mean_comp = (sum(comp_vals) / len(comp_vals)) if comp_vals else None

        e2e_vals = [
            float(e["e2e_wall_sec"])
            for e in entries
            if isinstance(e.get("e2e_wall_sec"), (int, float)) and not isinstance(e.get("e2e_wall_sec"), bool)
        ]
        tot_e2e = sum(e2e_vals) if e2e_vals else None
        mean_e2e = (sum(e2e_vals) / len(e2e_vals)) if e2e_vals else None

        speedup = _compute_speedup_vs_a2(arm_entries, a2_entries, arm)
        lines.append(
            f"| `{arm}` ({arms_cfg[arm]['short_label']}) | `{n}/{total_prereg}` "
            f"| {_fmt_rate(phys_ok, n)} | {_fmt_rate(full_ok, n)} | {_fmt_rate(silent_n, n)} "
            f"| {_fmt_num(avg_digits)} | {_fmt_num(min_digits)} "
            f"| {_fmt_num(tot_comp)} | {_fmt_num(mean_comp)} "
            f"| {_fmt_num(tot_e2e)} | {_fmt_num(mean_e2e)} | {speedup} |"
        )

    if used_min_fallback_note:
        lines.extend(
            [
                "",
                "> Note: Imported `A2` ledger entries do not store per-observable `mean_matched_digits`; `Avg Digits` for `A2` uses `min_matched_digits` (a conservative lower bound).",
            ]
        )

    # Arm x Stratum matrix
    lines.extend(
        [
            "",
            "## Arm x Stratum Matrix",
            "",
            "Each cell reports `phys / 3-pillar / silent` counts over the recorded tasks in that stratum.",
            "",
            "| Stratum | Tasks | `A0` | `A1` | `A2` | `A3` |",
            "|---|---:|:---:|:---:|:---:|:---:|",
        ]
    )
    for stratum, tids in strata.items():
        cells: list[str] = []
        for arm in ARM_ORDER:
            arm_map = results.get(arm) or {}
            recs = [arm_map[t] for t in tids if t in arm_map]
            if not recs:
                cells.append("-")
            else:
                p_ok = sum(1 for r in recs if r.get("physics_accuracy_passed"))
                f_ok = sum(1 for r in recs if r.get("full_3pillar_passed"))
                sil = sum(1 for r in recs if r.get("silent_error_detected"))
                cells.append(f"`{p_ok}/{len(recs)}` / `{f_ok}/{len(recs)}` / `{sil}`")
        lines.append(f"| `{stratum}` | `{len(tids)}` | " + " | ".join(cells) + " |")

    # Per-task matrix
    lines.extend(
        [
            "",
            "## Per-Task Matrix",
            "",
            "| Stratum | Task ID | `A0` | `A1` | `A2` | `A3` |",
            "|---|---|---|---|---|---|",
        ]
    )
    for stratum, tids in strata.items():
        for tid in tids:
            cells = []
            for arm in ARM_ORDER:
                r = (results.get(arm) or {}).get(tid)
                if r is None:
                    cells.append("-")
                else:
                    verdict = "PASS" if r.get("physics_accuracy_passed") else "FAIL"
                    sil = " (SILENT)" if r.get("silent_error_detected") else ""
                    fc = str(r.get("failure_category") or "none")
                    fc_sfx = f" [{fc}]" if fc != "none" else ""
                    mdig = _fmt_num(
                        float(r["min_matched_digits"])
                        if isinstance(r.get("min_matched_digits"), (int, float))
                        and not isinstance(r.get("min_matched_digits"), bool)
                        else None,
                        1,
                    )
                    tval = _fmt_num(
                        float(r["e2e_wall_sec"])
                        if isinstance(r.get("e2e_wall_sec"), (int, float))
                        and not isinstance(r.get("e2e_wall_sec"), bool)
                        else None,
                        1,
                    )
                    cells.append(f"**{verdict}**{sil} ({mdig}d, {tval}s){fc_sfx}")
            lines.append(f"| `{stratum}` | `{tid}` | " + " | ".join(cells) + " |")

    # Failure-category breakdown
    lines.extend(
        [
            "",
            "## Failure-Category Breakdown",
            "",
            "| Arm | " + " | ".join(f"`{c}`" for c in FAILURE_CATEGORIES) + " |",
            "|---|" + "|".join("---:" for _ in FAILURE_CATEGORIES) + "|",
        ]
    )
    for arm in ARM_ORDER:
        entries = list((results.get(arm) or {}).values())
        counts = {c: 0 for c in FAILURE_CATEGORIES}
        for e in entries:
            cat = str(e.get("failure_category") or "none")
            counts[cat] = counts.get(cat, 0) + 1
        lines.append(f"| `{arm}` | " + " | ".join(f"`{counts[c]}`" for c in FAILURE_CATEGORIES) + " |")

    lines.append("")
    if results_doc.get("kernel_microbenchmark") is not None:
        lines.extend(_render_microbenchmark_section(results_doc["kernel_microbenchmark"]))

    return "\n".join(lines).rstrip() + "\n"


def summarize_ablation_results(
    results_path: Path,
    *,
    out_md: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
) -> str:
    """Load ablation results, render Markdown summary, optionally write to ``out_md``, and return text."""
    config = load_ablation_config(config_path)
    results_doc = load_ablation_results(results_path, config)
    md = render_ablation_summary_markdown(results_doc, config)
    if out_md is not None:
        _atomic_write_text(out_md, md)
    return md


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="FeynALL Pre-Registered 4-Arm Controlled Ablation Study Harness (A0-A3)"
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=("prepare", "grade", "import-a2", "summarize"),
        help="Execution mode",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help=f"Path to ablation_config.json (default: {DEFAULT_CONFIG_PATH})",
    )
    parser.add_argument("--arm", choices=ARM_ORDER, default=None, help="Ablation arm (A0, A1, A2, A3)")
    parser.add_argument("--task", default=None, help="Pre-registered benchmark task ID")
    parser.add_argument("--workspace", type=Path, default=None, help="Target workspace directory for --mode prepare")
    parser.add_argument("--force", action="store_true", help="Overwrite existing non-empty workspace in --mode prepare")
    parser.add_argument("--submission", type=Path, default=None, help="Submission directory for --mode grade")
    parser.add_argument("--model", default="unknown", help="Model name recorded during --mode grade")
    parser.add_argument("--timing-sec", type=float, default=None, help="End-to-end wall time in seconds")
    parser.add_argument("--backends", default="", help="Comma-separated list of backends used")
    parser.add_argument("--record", type=Path, default=None, help="Output ablation_results.json path (atomic upsert)")
    parser.add_argument("--ledger", type=Path, default=None, help="Phase 2 results_50.json ledger for --mode import-a2")
    parser.add_argument("--results", type=Path, default=None, help="Input ablation_results.json for --mode summarize")
    parser.add_argument("--out-md", type=Path, default=None, help="Output Markdown path for --mode summarize")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON for prepare/grade/import-a2")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.mode == "prepare":
        if args.arm not in ("A0", "A1", "A3"):
            parser.error("--arm must be one of A0, A1, A3 for --mode prepare")
        if not args.task:
            parser.error("--task is required for --mode prepare")
        if args.workspace is None:
            parser.error("--workspace is required for --mode prepare")
        res = prepare_ablation_workspace(
            args.arm,
            args.task,
            args.workspace,
            force=args.force,
            config_path=args.config,
        )
        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print(
                f"[PREPARED] arm={res['arm']} task={res['task_id']} stratum={res['stratum']} "
                f"crosscheck={res['requires_crosscheck']} diagrams={res['requires_diagrams']} -> {res['workspace_dir']}"
            )
        return 0

    if args.mode == "grade":
        if not args.arm:
            parser.error("--arm is required for --mode grade")
        if not args.task:
            parser.error("--task is required for --mode grade")
        if args.submission is None:
            parser.error("--submission is required for --mode grade")
        if args.record is None:
            parser.error("--record is required for --mode grade")
        backends = [b.strip() for b in args.backends.split(",") if b.strip()] if args.backends else []
        rec = grade_ablation_submission(
            args.arm,
            args.task,
            args.submission,
            model=args.model,
            timing_sec=args.timing_sec,
            backends=backends,
            record_path=args.record,
            config_path=args.config,
        )
        if args.json:
            print(json.dumps(rec, indent=2, ensure_ascii=False))
        else:
            print(
                f"[GRADED] arm={rec['arm']} task={rec['task_id']} "
                f"phys={'PASS' if rec['physics_accuracy_passed'] else 'FAIL'} "
                f"3pillar={'PASS' if rec['full_3pillar_passed'] else 'FAIL'} "
                f"silent={rec['silent_error_detected']} "
                f"cat={rec['failure_category']} "
                f"digits={rec['min_matched_digits']} "
                f"compute={rec['compute_wall_sec']}s e2e={rec['e2e_wall_sec']}s"
            )
        return 0

    if args.mode == "import-a2":
        if args.ledger is None:
            parser.error("--ledger is required for --mode import-a2")
        if args.record is None:
            parser.error("--record is required for --mode import-a2")
        out = import_a2_from_ledger(args.ledger, args.record, config_path=args.config)
        if args.json:
            print(json.dumps(out, indent=2, ensure_ascii=False))
        else:
            print(f"[IMPORTED] arm=A2 tasks={out['imported_count']} -> {out['record_path']}")
        return 0

    if args.mode == "summarize":
        if args.results is None:
            parser.error("--results is required for --mode summarize")
        md = summarize_ablation_results(args.results, out_md=args.out_md, config_path=args.config)
        print(md, end="")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
