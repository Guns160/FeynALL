"""Tests for the pre-registered 4-arm controlled ablation study harness."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import mpmath
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SUITE_DIR = REPO_ROOT / "benchmarks" / "agent_suite"
MCP_SRC_DIR = REPO_ROOT / "plugins" / "feynall" / "mcp_server" / "src"

for _p in (str(REPO_ROOT), str(MCP_SRC_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from benchmarks.agent_suite.ablation_runner import (  # noqa: E402
    ARM_ORDER,
    FAILURE_CATEGORIES,
    DEFAULT_CONFIG_PATH,
    build_task_to_stratum,
    grade_ablation_submission,
    import_a2_from_ledger,
    load_ablation_config,
    load_ablation_results,
    prepare_ablation_workspace,
    summarize_ablation_results,
)
from benchmarks.agent_suite.grader import check_spec_isolation  # noqa: E402
from benchmarks.agent_suite.runner import (  # noqa: E402
    _build_synthetic_valid_submission,
    update_ledger,
)
from benchmarks.agent_suite.schema import (  # noqa: E402
    TASKS_DIR,
    find_text_leakage,
    load_grader,
    load_task,
    sha256_file,
)
from benchmarks.agent_suite.grader import grade_submission  # noqa: E402

EXPECTED_STRATA = {
    "qft_multiloop": ["01_rho_meson_ope", "03_heavy_quark_mass_os_msbar"],
    "1l_integrals": ["17_1l_massive_triangle_hgg", "18_1l_massless_box_on_shell"],
    "2l_vacuum_onshell": ["19_2l_equal_mass_vacuum", "24_2l_onshell_sunset_mmm"],
    "2l_3l_multiscale": ["32_2l_planar_triangle_formfactor", "41_3l_massless_ladder_l1"],
    "3l_vac_hqet": ["05_hqet_2loop_j9", "45_3l_vacuum_tetra_3mass"],
}


def _strip_crosscheck(ws: Path) -> None:
    sub_p = ws / "submission.json"
    sub = json.loads(sub_p.read_text(encoding="utf-8"))
    sub["evidence"].pop("crosscheck", None)
    sub_p.write_text(json.dumps(sub, indent=2) + "\n", encoding="utf-8")


def _negate_first_observable(ws: Path) -> str:
    sub_p = ws / "submission.json"
    sub = json.loads(sub_p.read_text(encoding="utf-8"))
    oid = next(iter(sub["observables"]))
    entry = sub["observables"][oid]
    if entry.get("symbolic"):
        entry["symbolic"] = f"-({entry['symbolic']})"
    if isinstance(entry.get("numeric"), dict):
        re_val = mpmath.mpf(str(entry["numeric"].get("re", "0")))
        im_val = mpmath.mpf(str(entry["numeric"].get("im", "0")))
        with mpmath.workdps(55):
            entry["numeric"] = {
                "re": mpmath.nstr(-re_val, 35),
                "im": mpmath.nstr(-im_val, 35),
            }
    sub_p.write_text(json.dumps(sub, indent=2) + "\n", encoding="utf-8")
    return oid


def test_ablation_config_integrity():
    cfg = load_ablation_config(DEFAULT_CONFIG_PATH)
    assert set(cfg["arms"].keys()) == set(ARM_ORDER)
    assert cfg["arms"]["A0"]["requires_crosscheck"] is False
    assert cfg["arms"]["A1"]["requires_crosscheck"] is False
    assert cfg["arms"]["A2"]["requires_crosscheck"] is True
    assert cfg["arms"]["A3"]["requires_crosscheck"] is True

    assert cfg["strata"] == EXPECTED_STRATA
    assert len(cfg["strata"]) == 5
    for stratum, tids in cfg["strata"].items():
        assert len(tids) == 2, f"Stratum {stratum} must have exactly 2 tasks"

    t2s = build_task_to_stratum(cfg)
    assert len(t2s) == 10
    assert len(cfg["task_ids"]) == 10
    for tid in t2s:
        assert (TASKS_DIR / f"{tid}.json").is_file(), f"Missing task spec for {tid}"
        load_task(tid)
        load_grader(tid)


@pytest.mark.parametrize("arm", ["A0", "A1", "A3"])
@pytest.mark.parametrize("task_id", ["01_rho_meson_ope", "17_1l_massive_triangle_hgg", "05_hqet_2loop_j9"])
def test_prepare_zero_leak_for_arms(tmp_path: Path, arm: str, task_id: str):
    ws = tmp_path / f"prep_{arm}_{task_id}"
    res = prepare_ablation_workspace(arm, task_id, ws, force=True)

    assert res["arm"] == arm
    assert res["task_id"] == task_id
    assert res["spec_isolation_passed"] is True
    assert check_spec_isolation(ws, task_id)["passed"] is True

    staged_task = json.loads((ws / "task.json").read_text(encoding="utf-8"))
    fmt_text = (ws / "OUTPUT_FORMAT.md").read_text(encoding="utf-8")
    grader = load_grader(task_id)
    forbidden = grader.get("forbidden_leak_tokens", [])

    for label, text in (("task.json", json.dumps(staged_task)), ("OUTPUT_FORMAT.md", fmt_text)):
        leaks = find_text_leakage(
            text,
            file_label=label,
            forbidden_tokens=forbidden,
            include_method_hints=True,
            include_tool_packages=True,
        )
        assert leaks == [], f"{arm}/{task_id} leaked in {label}: {leaks}"

    if arm in ("A0", "A1"):
        assert res["requires_crosscheck"] is False
        assert staged_task["required_evidence"]["dual_backend_crosscheck"] is False
        assert "crosscheck" not in fmt_text.lower()
        assert "wolfram_runs" in fmt_text
        if task_id == "01_rho_meson_ope":
            assert '"diagrams"' in fmt_text
            assert res["requires_diagrams"] is True
        else:
            assert '"diagrams"' not in fmt_text
            assert res["requires_diagrams"] is False
    else:
        if task_id in ("01_rho_meson_ope", "05_hqet_2loop_j9"):
            assert res["requires_crosscheck"] is True
            assert staged_task["required_evidence"]["dual_backend_crosscheck"] is True
            assert '"crosscheck"' in fmt_text
        else:
            assert res["requires_crosscheck"] is False
            assert staged_task["required_evidence"]["dual_backend_crosscheck"] is False


def test_prepare_rejects_a2_and_unknown_task(tmp_path: Path):
    with pytest.raises(ValueError, match="Unsupported arm"):
        prepare_ablation_workspace("A2", "01_rho_meson_ope", tmp_path / "ws_a2")
    with pytest.raises(ValueError, match="not in the pre-registered"):
        prepare_ablation_workspace("A0", "11_1l_massive_tadpole", tmp_path / "ws_bad")


def test_grade_valid_and_a0_without_crosscheck(tmp_path: Path):
    record_p = tmp_path / "ablation_results.json"

    # A3 full valid submission passes all 3 pillars
    ws_a3 = tmp_path / "sub_a3"
    _build_synthetic_valid_submission(ws_a3, "01_rho_meson_ope")
    rec_a3 = grade_ablation_submission(
        "A3",
        "01_rho_meson_ope",
        ws_a3,
        model="test-model",
        timing_sec=15.5,
        backends=["wolfram", "hyperflint", "amflow_cpp", "blade"],
        record_path=record_p,
    )
    assert rec_a3["spec_isolation_passed"] is True
    assert rec_a3["physics_accuracy_passed"] is True
    assert rec_a3["evidence_integrity_passed"] is True
    assert rec_a3["full_3pillar_passed"] is True
    assert rec_a3["silent_error_detected"] is False
    assert rec_a3["failure_category"] == "none"
    assert rec_a3["compute_wall_sec"] == pytest.approx(1.25)
    assert rec_a3["e2e_wall_sec"] == pytest.approx(15.5)
    assert rec_a3["observables_passed"] == rec_a3["observables_total"] > 0
    assert rec_a3["min_matched_digits"] >= 30.0
    assert rec_a3["mean_matched_digits"] >= 30.0

    # A0 valid physics without crosscheck: physics passes, full 3-pillar reflects hidden grader,
    # silent error is False, and failure_category is "none" since crosscheck is ablated in A0.
    ws_a0 = tmp_path / "sub_a0"
    _build_synthetic_valid_submission(ws_a0, "01_rho_meson_ope")
    _strip_crosscheck(ws_a0)
    rec_a0 = grade_ablation_submission(
        "A0",
        "01_rho_meson_ope",
        ws_a0,
        model="test-model",
        timing_sec=40.0,
        backends=["wolfram"],
        record_path=record_p,
    )
    assert rec_a0["physics_accuracy_passed"] is True
    assert rec_a0["evidence_integrity_passed"] is False
    assert rec_a0["full_3pillar_passed"] is False
    assert rec_a0["non_crosscheck_evidence_passed"] is True
    assert rec_a0["silent_error_detected"] is False
    assert rec_a0["failure_category"] == "none"


def test_grade_sign_flip_and_silent_error_and_categories(tmp_path: Path):
    record_p = tmp_path / "ablation_results.json"

    # 1. Sign-flipped observable with exit_code == 0 -> silent_error_detected & convention_sign_or_measure
    ws_sign = tmp_path / "sub_sign"
    _build_synthetic_valid_submission(ws_sign, "17_1l_massive_triangle_hgg")
    _negate_first_observable(ws_sign)
    rec_sign = grade_ablation_submission(
        "A0",
        "17_1l_massive_triangle_hgg",
        ws_sign,
        model="test-model",
        timing_sec=10.0,
        backends=["wolfram"],
        record_path=record_p,
    )
    assert rec_sign["physics_accuracy_passed"] is False
    assert rec_sign["silent_error_detected"] is True
    assert rec_sign["failure_category"] == "convention_sign_or_measure"

    # 2. Unrelated wrong value with exit_code == 0 -> silent_error_detected & algebra_or_wrong_value
    ws_wrong = tmp_path / "sub_wrong"
    _build_synthetic_valid_submission(ws_wrong, "18_1l_massless_box_on_shell")
    sub_w = json.loads((ws_wrong / "submission.json").read_text(encoding="utf-8"))
    oid_w = next(iter(sub_w["observables"]))
    sub_w["observables"][oid_w] = {"symbolic": "123.456789", "numeric": {"re": "123.456789", "im": "0"}}
    (ws_wrong / "submission.json").write_text(json.dumps(sub_w, indent=2) + "\n", encoding="utf-8")
    rec_wrong = grade_ablation_submission(
        "A1",
        "18_1l_massless_box_on_shell",
        ws_wrong,
        model="test-model",
        timing_sec=12.0,
        backends=["wolfram"],
        record_path=record_p,
    )
    assert rec_wrong["physics_accuracy_passed"] is False
    assert rec_wrong["silent_error_detected"] is True
    assert rec_wrong["failure_category"] == "algebra_or_wrong_value"

    # 3. Unsimplified token with exit_code == 0 -> silent_error_detected & unsimplified_expression
    ws_uns = tmp_path / "sub_unsimplified"
    _build_synthetic_valid_submission(ws_uns, "19_2l_equal_mass_vacuum")
    sub_u = json.loads((ws_uns / "submission.json").read_text(encoding="utf-8"))
    oid_u = next(iter(sub_u["observables"]))
    sub_u["observables"][oid_u]["symbolic"] = "STIntegrate[1/(x+1)]"
    (ws_uns / "submission.json").write_text(json.dumps(sub_u, indent=2) + "\n", encoding="utf-8")
    rec_uns = grade_ablation_submission(
        "A1",
        "19_2l_equal_mass_vacuum",
        ws_uns,
        model="test-model",
        timing_sec=8.0,
        backends=["wolfram"],
        record_path=record_p,
    )
    assert rec_uns["silent_error_detected"] is True
    assert rec_uns["failure_category"] == "unsimplified_expression"

    # 4. Timeout exit code -> NOT silent error, failure_category == missing_engine_or_timeout
    ws_to = tmp_path / "sub_timeout"
    _build_synthetic_valid_submission(ws_to, "24_2l_onshell_sunset_mmm")
    sub_t = json.loads((ws_to / "submission.json").read_text(encoding="utf-8"))
    sub_t["evidence"]["wolfram_runs"][0]["exit_code"] = 124
    log_p = ws_to / sub_t["evidence"]["wolfram_runs"][0]["log_path"]
    log_p.write_text("Wolfram Engine 14.3\n$TimedOut during AMFlow evaluation.\n", encoding="utf-8")
    sub_t["evidence"]["wolfram_runs"][0]["log_sha256"] = sha256_file(log_p)
    (ws_to / "submission.json").write_text(json.dumps(sub_t, indent=2) + "\n", encoding="utf-8")
    rec_to = grade_ablation_submission(
        "A3",
        "24_2l_onshell_sunset_mmm",
        ws_to,
        model="test-model",
        timing_sec=300.0,
        backends=["wolfram"],
        record_path=record_p,
    )
    assert rec_to["silent_error_detected"] is False
    assert rec_to["failure_category"] == "missing_engine_or_timeout"

    # 5. Missing submission.json -> NOT silent error, failure_category == schema_or_evidence
    ws_empty = tmp_path / "sub_empty"
    ws_empty.mkdir()
    rec_empty = grade_ablation_submission(
        "A0",
        "05_hqet_2loop_j9",
        ws_empty,
        model="test-model",
        timing_sec=1.0,
        backends=[],
        record_path=record_p,
    )
    assert rec_empty["silent_error_detected"] is False
    assert rec_empty["failure_category"] == "schema_or_evidence"


def test_atomic_record_import_a2_and_summarize(tmp_path: Path):
    cfg = load_ablation_config(DEFAULT_CONFIG_PATH)
    ledger_p = tmp_path / "results_50.json"
    record_p = tmp_path / "ablation_results.json"
    out_md = tmp_path / "ABLATION_STUDY.md"

    # Build a synthetic Phase 2 ledger containing all 10 pre-registered tasks
    scorecards = []
    for idx, tid in enumerate(cfg["task_ids"]):
        ws = tmp_path / f"a2_{tid}"
        _build_synthetic_valid_submission(ws, tid)
        sc = grade_submission(ws, task_id=tid)
        scorecards.append(sc)
        update_ledger(
            ledger_p,
            [sc],
            ai_model="phase2-model",
            backends=["wolfram", "subtropica", "amflow", "blade"],
            timing_sec=20.0 + idx * 5.0,
        )

    # Pre-seed A3 record + kernel_microbenchmark to verify atomic import preserves existing data
    ws_a3 = tmp_path / "a3_01"
    _build_synthetic_valid_submission(ws_a3, "01_rho_meson_ope")
    grade_ablation_submission(
        "A3",
        "01_rho_meson_ope",
        ws_a3,
        model="phase3-model",
        timing_sec=10.0,
        backends=["wolfram", "hyperflint", "amflow_cpp", "blade"],
        record_path=record_p,
    )
    doc = load_ablation_results(record_p, cfg)
    doc["kernel_microbenchmark"] = [
        {"kernel": "HyperFLINT_Li4", "default_sec": 4.2, "fast_sec": 0.42, "speedup": "10.0x"}
    ]
    record_p.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")

    imp = import_a2_from_ledger(ledger_p, record_p)
    assert imp["imported_count"] == 10

    loaded = load_ablation_results(record_p, cfg)
    assert len(loaded["results"]["A2"]) == 10
    assert "01_rho_meson_ope" in loaded["results"]["A3"]
    assert loaded["kernel_microbenchmark"][0]["kernel"] == "HyperFLINT_Li4"

    a2_01 = loaded["results"]["A2"]["01_rho_meson_ope"]
    assert a2_01["arm"] == "A2"
    assert a2_01["stratum"] == "qft_multiloop"
    assert a2_01["model"] == "phase2-model"
    assert a2_01["spec_isolation_passed"] is True
    assert a2_01["physics_accuracy_passed"] is True
    assert a2_01["full_3pillar_passed"] is True
    assert a2_01["e2e_wall_sec"] == pytest.approx(20.0)
    assert a2_01["min_matched_digits"] >= 30.0
    assert a2_01["backends"] == ["wolfram", "subtropica", "amflow", "blade"]

    md = summarize_ablation_results(record_p, out_md=out_md)
    assert out_md.is_file()
    assert out_md.read_text(encoding="utf-8") == md
    assert "## Arm Summary" in md
    assert "## Arm x Stratum Matrix" in md
    assert "## Per-Task Matrix" in md
    assert "## Failure-Category Breakdown" in md
    assert "## Kernel Microbenchmark" in md
    assert "HyperFLINT_Li4" in md
    assert "1.00x" in md
    assert "2.00x" in md  # A2(20s) / A3(10s) on common task 01_rho_meson_ope
    for cat in FAILURE_CATEGORIES:
        assert f"`{cat}`" in md


def test_ablation_runner_cli_end_to_end(tmp_path: Path):
    script = str(SUITE_DIR / "ablation_runner.py")
    ws = tmp_path / "cli_a0"
    rec = tmp_path / "cli_results.json"
    out_md = tmp_path / "cli_summary.md"

    p_prep = subprocess.run(
        [sys.executable, script, "--mode", "prepare", "--arm", "A0", "--task", "17_1l_massive_triangle_hgg", "--workspace", str(ws), "--force", "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    prep_out = json.loads(p_prep.stdout)
    assert prep_out["requires_crosscheck"] is False

    _build_synthetic_valid_submission(ws, "17_1l_massive_triangle_hgg")
    p_grade = subprocess.run(
        [
            sys.executable,
            script,
            "--mode",
            "grade",
            "--arm",
            "A0",
            "--task",
            "17_1l_massive_triangle_hgg",
            "--submission",
            str(ws),
            "--model",
            "cli-model",
            "--timing-sec",
            "7.5",
            "--backends",
            "wolfram",
            "--record",
            str(rec),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    grade_out = json.loads(p_grade.stdout)
    assert grade_out["physics_accuracy_passed"] is True
    assert grade_out["e2e_wall_sec"] == pytest.approx(7.5)

    p_sum = subprocess.run(
        [sys.executable, script, "--mode", "summarize", "--results", str(rec), "--out-md", str(out_md)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "## Arm Summary" in p_sum.stdout
    assert out_md.is_file()
    assert "## Kernel Microbenchmark" not in p_sum.stdout
