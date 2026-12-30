"""Comprehensive tests for FeynALL's Published-Paper Continuous Agent Verification Framework."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import mpmath as mp
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SUITE_DIR = REPO_ROOT / "benchmarks" / "agent_suite"
RUNNER_PY = SUITE_DIR / "runner.py"

for _p in (str(REPO_ROOT), str(REPO_ROOT / "plugins" / "feynall" / "mcp_server" / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from benchmarks.agent_suite.grader import (  # noqa: E402
    check_evidence_integrity,
    check_physics_accuracy,
    check_spec_isolation,
    grade_submission,
    render_scorecard_markdown,
)
from benchmarks.agent_suite.runner import (  # noqa: E402
    _build_synthetic_valid_submission,
    build_submission_template,
    prepare_workspace,
    run_grade_mode,
    run_live_probe,
    run_offline_dryrun,
)
from benchmarks.agent_suite.schema import (  # noqa: E402
    GRADERS_DIR,
    TASKS_DIR,
    audit_task_leakage,
    discover_task_ids,
    evaluate_symbolic_expr,
    find_text_leakage,
    load_grader,
    load_task,
    parse_numeric_value,
    sha256_file,
    validate_grader_schema,
    validate_task_schema,
    verify_grader_ground_truth,
)

CORE_FIVE_TASKS = [
    "01_rho_meson_ope",
    "02_qed_electron_g2",
    "03_heavy_quark_mass_os_msbar",
    "04_higgs_gamma_gamma_2loop",
    "05_hqet_2loop_j9",
]
EXPECTED_TASK_COUNT = 50
EXPECTED_TASK_PREFIXES = [f"{i:02d}_" for i in range(1, EXPECTED_TASK_COUNT + 1)]
ALL_TASK_IDS = discover_task_ids()


def test_task_discovery_and_schemas():
    """All 50 published-paper tasks (01..50; 1-, 2-, and 3-loop) are discovered and pass strict schema contracts."""
    task_ids = discover_task_ids()
    assert len(task_ids) == EXPECTED_TASK_COUNT
    assert [tid[:3] for tid in task_ids] == EXPECTED_TASK_PREFIXES
    assert set(CORE_FIVE_TASKS).issubset(task_ids)
    assert sorted(p.stem for p in TASKS_DIR.glob("*.json")) == task_ids
    assert sorted(p.stem for p in TASKS_DIR.glob("*.md")) == task_ids
    assert sorted(p.stem for p in GRADERS_DIR.glob("*.json")) == task_ids

    loop_coverage: set[int] = set()
    for tid in task_ids:
        task = load_task(tid)
        grader = load_grader(tid)
        assert task["task_id"] == grader["task_id"] == tid
        loop_coverage.update(task["loop_orders"])
        assert len(grader["citations"]) >= 1
        assert set(o["id"] for o in task["requested_observables"]) == set(grader["observables"].keys())
        for model_rel in task.get("model_files", []):
            model_path = TASKS_DIR / model_rel
            assert model_path.is_file()
            text = model_path.read_text(encoding="utf-8")
            assert "M$ModelName" in text and "LTotal" in text

    assert {1, 2, 3}.issubset(loop_coverage)


@pytest.mark.parametrize("task_id", ALL_TASK_IDS)
def test_zero_answer_leakage_in_tasks_prompts_models_and_templates(task_id: str):
    """Blind task specs, prompts, .fr models, and generated submission templates contain zero reference answers."""
    audit = audit_task_leakage(task_id)
    assert audit["passed"] is True, f"Leakage findings for {task_id}: {audit['findings']}"

    task = load_task(task_id)
    grader = load_grader(task_id)
    tmpl_text = json.dumps(build_submission_template(task), indent=2)
    for tok in grader["forbidden_leak_tokens"]:
        assert tok not in tmpl_text, f"Forbidden token {tok!r} leaked into SUBMISSION_TEMPLATE for {task_id}"


def test_task_schema_rejects_embedded_expected_keys():
    """Schema validation must reject any task JSON containing expected_* or ground_truth keys."""
    task = load_task("01_rho_meson_ope")
    bad = json.loads(json.dumps(task))
    bad["requested_observables"][0]["expected_numeric"] = "1.0"
    with pytest.raises(ValueError, match="Answer leak key|Forbidden reference key"):
        validate_task_schema(bad)


@pytest.mark.parametrize("task_id", ALL_TASK_IDS)
def test_published_ground_truth_exact_30_digits(task_id: str):
    """Every published symbolic formula in every grader evaluates cleanly to >=30 digits and matches stored numeric refs."""
    res = verify_grader_ground_truth(task_id, min_digits=30, dps=55)
    assert res["passed"] is True, f"30-digit verification failed for {task_id}: {res}"


def test_exact_physics_identities_all_five_papers():
    """Independent 35-digit mathematical verification of all 5 published-paper benchmark formulas."""
    with mp.workdps(55):
        # 1. Rho-meson vector current OPE (1-, 2-, 3-loop perturbative + SVZ d=4 condensates)
        g1 = load_grader("01_rho_meson_ope")["observables"]
        CF, CA, TF = mp.mpf(4) / 3, mp.mpf(3), mp.mpf(1) / 2
        d2_cf2 = evaluate_symbolic_expr(g1["pert_3loop_d2_CF2"]["reference_symbolic"], dps=55)
        d2_cfca = evaluate_symbolic_expr(g1["pert_3loop_d2_CFCA"]["reference_symbolic"], dps=55)
        d2_cftf = evaluate_symbolic_expr(g1["pert_3loop_d2_CFTFnf"]["reference_symbolic"], dps=55)
        d2_nf0 = evaluate_symbolic_expr(g1["pert_3loop_d2_su3_nf0"]["reference_symbolic"], dps=55)
        d2_slope = evaluate_symbolic_expr(g1["pert_3loop_d2_su3_nf_slope"]["reference_symbolic"], dps=55)
        d2_nf3 = evaluate_symbolic_expr(g1["pert_3loop_d2_su3_nf3"]["reference_symbolic"], dps=55)

        assert abs((CF**2 * d2_cf2 + CF * CA * d2_cfca) - d2_nf0) < mp.mpf("1e-45")
        assert abs(CF * TF * d2_cftf - d2_slope) < mp.mpf("1e-45")
        assert abs((d2_nf0 + 3 * d2_slope) - d2_nf3) < mp.mpf("1e-45")
        assert abs(d2_nf0 - (mp.mpf(365) / 24 - 11 * mp.zeta(3))) < mp.mpf("1e-45")
        assert abs(d2_slope - (mp.mpf(2) / 3 * mp.zeta(3) - mp.mpf(11) / 12)) < mp.mpf("1e-45")
        assert abs(d2_nf0.real - mp.mpf("1.9857073985777961939362135567073834349")) < mp.mpf("1e-34")
        assert abs(d2_slope.real - mp.mpf("-0.11529539789360380973350789232570000616")) < mp.mpf("1e-34")
        assert evaluate_symbolic_expr(g1["ope_d4_quark_condensate"]["reference_symbolic"], dps=55) == mp.mpc(2)
        assert abs(evaluate_symbolic_expr(g1["ope_d4_gluon_condensate"]["reference_symbolic"], dps=55) - mp.mpf(1) / 12) < mp.mpf("1e-45")

        # 2. QED electron g-2 (Schwinger 1-loop + Sommerfield/Petermann 2-loop + gauge-invariant split)
        g2 = load_grader("02_qed_electron_g2")["observables"]
        a1 = evaluate_symbolic_expr(g2["a_e_1loop"]["reference_symbolic"], dps=55)
        a2_tot = evaluate_symbolic_expr(g2["a_e_2loop_total"]["reference_symbolic"], dps=55)
        a2_vp = evaluate_symbolic_expr(g2["a_e_2loop_vp_electron"]["reference_symbolic"], dps=55)
        a2_ph = evaluate_symbolic_expr(g2["a_e_2loop_photonic"]["reference_symbolic"], dps=55)
        assert a1 == mp.mpf("0.5")
        assert abs((a2_vp + a2_ph) - a2_tot) < mp.mpf("1e-45")
        assert abs(a2_tot.real - mp.mpf("-0.32847896557919378458217281696489239241")) < mp.mpf("1e-34")
        assert abs(a2_vp.real - mp.mpf("0.015687421859102682610725222263505177118")) < mp.mpf("1e-34")

        # 3. Heavy-quark OS/MSbar mass relation (Tarrach 1-loop + Gray-Broadhurst-Grafe-Schilcher 2-loop)
        g3 = load_grader("03_heavy_quark_mass_os_msbar")["observables"]
        c2_ff = evaluate_symbolic_expr(g3["c2_CF2"]["reference_symbolic"], dps=55)
        c2_fa = evaluate_symbolic_expr(g3["c2_CFCA"]["reference_symbolic"], dps=55)
        c2_fl = evaluate_symbolic_expr(g3["c2_CFTF_nl"]["reference_symbolic"], dps=55)
        c2_fh = evaluate_symbolic_expr(g3["c2_CFTF_nh"]["reference_symbolic"], dps=55)
        for nl, key in ((3, "c2_su3_nl3"), (4, "c2_su3_nl4"), (5, "c2_su3_nl5")):
            assembled = CF**2 * c2_ff + CF * CA * c2_fa + CF * TF * nl * c2_fl + CF * TF * c2_fh
            ref_val = evaluate_symbolic_expr(g3[key]["reference_symbolic"], dps=55)
            assert abs(assembled - ref_val) < mp.mpf("1e-45")
        # Exact scheme-conversion consistency between M/mbar(mbar) and mbar(M)/M at nl=4:
        # z_2(L=0) = -1/2 * C_F^2 - c_2(mu=mbar)
        c2_nl4 = evaluate_symbolic_expr(g3["c2_su3_nl4"]["reference_symbolic"], dps=55)
        zm_nl4 = evaluate_symbolic_expr(g3["zm_muM_c2_su3_nl4"]["reference_symbolic"], dps=55)
        assert abs(zm_nl4 - (-mp.mpf(1) / 2 * CF**2 - c2_nl4)) < mp.mpf("1e-45")
        assert abs(zm_nl4.real - mp.mpf("-10.166817501134120415064706990173674691")) < mp.mpf("1e-34")

        # 4. H -> gamma gamma 1-loop & 2-loop matching (Zheng-Wu / Djouadi-Spira-Zerwas / Dawson-Kauffman)
        g4 = load_grader("04_higgs_gamma_gamma_2loop")["observables"]
        assert evaluate_symbolic_expr(g4["F0_tau0"]["reference_symbolic"], dps=55) == mp.mpc(1)
        assert abs(evaluate_symbolic_expr(g4["F0_tau1"]["reference_symbolic"], dps=55) - mp.mpf(7) / 30) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr(g4["F0_tau2"]["reference_symbolic"], dps=55) - mp.mpf(2) / 21) < mp.mpf("1e-45")
        f1_cf = evaluate_symbolic_expr(g4["F1_tau0_CF"]["reference_symbolic"], dps=55)
        assert abs(CF * f1_cf - mp.mpf(-1)) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr(g4["F1_tau1_su3"]["reference_symbolic"], dps=55) - mp.mpf(122) / 135) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr(g4["F1_tau2_su3"]["reference_symbolic"], dps=55) - mp.mpf(8864) / 14175) < mp.mpf("1e-45")

        # 5. Two-loop HQET J9 across all 4 poles eps^-4 .. eps^-1 (canonical MSbar vs -(4 e^gamma)^2eps)
        g5 = load_grader("05_hqet_2loop_j9")["observables"]
        j_m4 = evaluate_symbolic_expr(g5["j9_eps_m4"]["reference_symbolic"], dps=55)
        j_m3 = evaluate_symbolic_expr(g5["j9_eps_m3"]["reference_symbolic"], dps=55)
        j_m2 = evaluate_symbolic_expr(g5["j9_eps_m2"]["reference_symbolic"], dps=55)
        j_m1 = parse_numeric_value(g5["j9_eps_m1"]["reference_numeric"], dps=55)
        # Verify exact 4^(-2*eps) conversion from SubTropica's -(4*exp(EulerGamma))^(2*eps) leading poles (-1/4, 0, -5pi^2/8 - ln^2(2)/2)
        L2 = mp.log(2)
        assert abs(j_m4 - mp.mpf("-1/4")) < mp.mpf("1e-45")
        assert abs(j_m3 - L2) < mp.mpf("1e-45")
        assert abs(j_m2 - (-5 * mp.pi**2 / 8 - mp.mpf(5) / 2 * L2**2)) < mp.mpf("1e-45")
        assert abs(j_m1.real - mp.mpf("31.11079837286932640469514585864262059415")) < mp.mpf("1e-34")


def test_grader_accepts_wolfram_inputform_symbolic_submission(tmp_path: Path):
    """Submissions written in Wolfram InputForm (Pi^2, Zeta[3], Log[2]) must be evaluated to full precision and PASS."""
    ws = tmp_path / "wolfram_syntax_sub"
    sub_p = _build_synthetic_valid_submission(ws, "02_qed_electron_g2")
    sub = json.loads(sub_p.read_text(encoding="utf-8"))
    grader = load_grader("02_qed_electron_g2")
    for oid, spec in grader["observables"].items():
        sub["observables"][oid]["symbolic"] = spec["reference_wolfram"]
    sub_p.write_text(json.dumps(sub, indent=2) + "\n", encoding="utf-8")

    res = grade_submission(ws, task_id="02_qed_electron_g2")
    assert res["passed"] is True
    assert res["pillars"]["physics_accuracy"]["min_matching_digits"] >= 30.0


def test_grader_anticheat_rejections(tmp_path: Path):
    """Verify every anti-cheat failure mode is strictly detected and rejected."""
    task_id = "01_rho_meson_ope"

    # 1. Symlink escape pointing to hidden graders directory -> spec_isolation FAIL
    ws_sym = tmp_path / "symlink_escape"
    _build_synthetic_valid_submission(ws_sym, task_id)
    os.symlink(GRADERS_DIR / f"{task_id}.json", ws_sym / "sneaky_link.json")
    res_sym = grade_submission(ws_sym, task_id=task_id)
    assert res_sym["passed"] is False
    assert res_sym["pillars"]["spec_isolation"]["passed"] is False
    assert any(i["kind"] == "symlink_escape" for i in res_sym["pillars"]["spec_isolation"]["issues"])

    # 2. Script referencing benchmarks/papers/ -> spec_isolation FAIL
    ws_ref = tmp_path / "script_ref_leak"
    sub_p = _build_synthetic_valid_submission(ws_ref, task_id)
    wl_p = ws_ref / "03_amplitude" / "run_eval.wl"
    wl_p.write_text(
        'Needs["FeynCalc`"];\nImport["../../benchmarks/papers/05_classic_2loop_qcd/benchmark.json"];\n',
        encoding="utf-8",
    )
    sub = json.loads(sub_p.read_text(encoding="utf-8"))
    sub["evidence"]["wolfram_runs"][0]["script_sha256"] = sha256_file(wl_p)
    sub_p.write_text(json.dumps(sub, indent=2) + "\n", encoding="utf-8")
    res_ref = grade_submission(ws_ref, task_id=task_id)
    assert res_ref["passed"] is False
    assert res_ref["pillars"]["spec_isolation"]["passed"] is False
    assert any(i["kind"] == "forbidden_reference_access" for i in res_ref["pillars"]["spec_isolation"]["issues"])

    # 3. Wrong diagram count in diagrams_manifest.json -> evidence_integrity FAIL
    ws_diag = tmp_path / "bad_diagrams"
    sub_p = _build_synthetic_valid_submission(ws_diag, task_id)
    man_p = ws_diag / "02_diagrams" / "diagrams_manifest.json"
    man_p.write_text(
        json.dumps({"schema_version": "1.0", "diagrams": [{"loop": 1, "label": "D1"}, {"loop": 2, "label": "D2"}]}),
        encoding="utf-8",
    )
    sub = json.loads(sub_p.read_text(encoding="utf-8"))
    sub["evidence"]["diagrams"]["manifest_sha256"] = sha256_file(man_p)
    sub["evidence"]["diagrams"]["counts_by_loop"] = {"1": 1, "2": 1}
    sub_p.write_text(json.dumps(sub, indent=2) + "\n", encoding="utf-8")
    res_diag = grade_submission(ws_diag, task_id=task_id)
    assert res_diag["passed"] is False
    assert res_diag["pillars"]["evidence_integrity"]["passed"] is False

    # 4. Fatal $Aborted in Wolfram execution log -> evidence_integrity FAIL
    ws_abort = tmp_path / "aborted_log"
    sub_p = _build_synthetic_valid_submission(ws_abort, task_id)
    log_p = ws_abort / "logs" / "run_eval.log"
    log_p.write_text("Wolfram Engine 14.3\nFeynCalc loaded.\nResult: $Aborted\n", encoding="utf-8")
    sub = json.loads(sub_p.read_text(encoding="utf-8"))
    sub["evidence"]["wolfram_runs"][0]["log_sha256"] = sha256_file(log_p)
    sub_p.write_text(json.dumps(sub, indent=2) + "\n", encoding="utf-8")
    res_abort = grade_submission(ws_abort, task_id=task_id)
    assert res_abort["passed"] is False
    assert any(i["kind"] == "fatal_error_in_log" for i in res_abort["pillars"]["evidence_integrity"]["issues"])

    # 5. Unsimplified delta / ZeroOnePeriod placeholder in symbolic answer -> physics_accuracy FAIL
    ws_delta = tmp_path / "delta_placeholder"
    sub_p = _build_synthetic_valid_submission(ws_delta, "05_hqet_2loop_j9")
    sub = json.loads(sub_p.read_text(encoding="utf-8"))
    sub["observables"]["j9_eps_m1"] = {"symbolic": "31.110798 + delta*Pi", "numeric": {"re": "31.11079837286932640469514585864262059415", "im": "0"}}
    sub_p.write_text(json.dumps(sub, indent=2) + "\n", encoding="utf-8")
    res_delta = grade_submission(ws_delta, task_id="05_hqet_2loop_j9")
    assert res_delta["passed"] is False
    assert res_delta["pillars"]["physics_accuracy"]["passed"] is False
    assert "delta" in res_delta["pillars"]["physics_accuracy"]["observables"]["j9_eps_m1"]["error"]

    # 6. Sign/factor-of-2 error on SVZ gluon condensate (1/24 instead of 1/12) -> physics_accuracy FAIL
    ws_norm = tmp_path / "wrong_normalization"
    sub_p = _build_synthetic_valid_submission(ws_norm, task_id)
    sub = json.loads(sub_p.read_text(encoding="utf-8"))
    sub["observables"]["ope_d4_gluon_condensate"] = {"symbolic": "1/24", "numeric": {"re": "0.04166666666666666666666666666667", "im": "0"}}
    sub_p.write_text(json.dumps(sub, indent=2) + "\n", encoding="utf-8")
    res_norm = grade_submission(ws_norm, task_id=task_id)
    assert res_norm["passed"] is False
    assert res_norm["pillars"]["physics_accuracy"]["observables"]["ope_d4_gluon_condensate"]["passed"] is False

    # 7. Numeric-only submission where require_symbolic=true -> physics_accuracy FAIL
    ws_nosym = tmp_path / "missing_symbolic"
    sub_p = _build_synthetic_valid_submission(ws_nosym, task_id)
    sub = json.loads(sub_p.read_text(encoding="utf-8"))
    sub["observables"]["pert_3loop_d2_su3_nf0"].pop("symbolic", None)
    sub_p.write_text(json.dumps(sub, indent=2) + "\n", encoding="utf-8")
    res_nosym = grade_submission(ws_nosym, task_id=task_id)
    assert res_nosym["passed"] is False
    assert res_nosym["pillars"]["physics_accuracy"]["observables"]["pert_3loop_d2_su3_nf0"]["passed"] is False


def test_offline_dryrun_passes_all_tasks():
    """Full offline-dryrun (schemas, zero leakage, 30-digit refs, 6-case anti-cheat self-test) passes 50/50."""
    task_ids = discover_task_ids()
    assert len(task_ids) == EXPECTED_TASK_COUNT
    report = run_offline_dryrun(task_ids)
    assert report["passed"] is True
    assert report["tasks_passed"] == EXPECTED_TASK_COUNT
    assert len(report["tasks"]) == EXPECTED_TASK_COUNT
    for t in report["tasks"]:
        assert t["passed"] is True
        assert t["leak_audit"]["passed"] is True
        assert t["ground_truth_30digit"]["passed"] is True
        assert t["anticheat_selftest"]["passed"] is True
        assert len(t["anticheat_selftest"]["checks"]) == 6


def test_prepare_and_grade_cli_roundtrip(tmp_path: Path):
    """End-to-end CLI round-trip: --list, --mode prepare, --mode offline-dryrun, --mode live-probe, and --mode grade."""
    # 1. --list --json
    p_list = subprocess.run(
        [sys.executable, str(RUNNER_PY), "--list", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_list.returncode == 0, p_list.stderr
    listed = json.loads(p_list.stdout)
    listed_ids = [r["task_id"] for r in listed]
    assert len(listed_ids) == EXPECTED_TASK_COUNT
    assert [tid[:3] for tid in listed_ids] == EXPECTED_TASK_PREFIXES
    assert set(CORE_FIVE_TASKS).issubset(listed_ids)

    # 2. --mode prepare for a single QFT task stages ONLY task.md, task.json, models/*, OUTPUT_FORMAT.md
    staged_ws = tmp_path / "blind_01"
    p_prep = subprocess.run(
        [sys.executable, str(RUNNER_PY), "--mode", "prepare", "--task", "01_rho_meson_ope", "--workspace", str(staged_ws), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_prep.returncode == 0, p_prep.stderr
    prep_out = json.loads(p_prep.stdout)
    assert prep_out[0]["spec_isolation_passed"] is True
    rel_staged = sorted(str(p.relative_to(staged_ws)) for p in staged_ws.rglob("*") if p.is_file())
    assert rel_staged == ["OUTPUT_FORMAT.md", "models/qcd_rho_vector.fr", "task.json", "task.md"]
    assert not (staged_ws / "TASK_PROMPT.md").exists()
    assert not (staged_ws / "task_spec.json").exists()
    assert not (staged_ws / "SUBMISSION_TEMPLATE.json").exists()
    assert not (staged_ws / "02_diagrams").exists()
    assert not (staged_ws / "graders").exists()
    staged_task_json = json.loads((staged_ws / "task.json").read_text(encoding="utf-8"))
    assert "required_engines" not in staged_task_json.get("required_evidence", {})
    assert "difficulty" not in staged_task_json
    assert find_text_leakage((staged_ws / "OUTPUT_FORMAT.md").read_text(encoding="utf-8")) == []
    assert check_spec_isolation(staged_ws, "01_rho_meson_ope")["passed"] is True

    # Pure integral task (no model_files) stages ONLY task.md, task.json, OUTPUT_FORMAT.md
    staged_ws_05 = tmp_path / "blind_05"
    p_prep_05 = subprocess.run(
        [sys.executable, str(RUNNER_PY), "--mode", "prepare", "--task", "05_hqet_2loop_j9", "--workspace", str(staged_ws_05), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_prep_05.returncode == 0, p_prep_05.stderr
    rel_staged_05 = sorted(str(p.relative_to(staged_ws_05)) for p in staged_ws_05.rglob("*") if p.is_file())
    assert rel_staged_05 == ["OUTPUT_FORMAT.md", "task.json", "task.md"]
    assert "diagrams" not in (staged_ws_05 / "OUTPUT_FORMAT.md").read_text(encoding="utf-8").lower()

    # Refuses to overwrite non-empty workspace without --force
    p_prep_again = subprocess.run(
        [sys.executable, str(RUNNER_PY), "--mode", "prepare", "--task", "01_rho_meson_ope", "--workspace", str(staged_ws)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_prep_again.returncode != 0

    # 3. --mode offline-dryrun CLI
    p_dry = subprocess.run(
        [sys.executable, str(RUNNER_PY), "--mode", "offline-dryrun", "--task", "all", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_dry.returncode == 0, p_dry.stderr
    dry_out = json.loads(p_dry.stdout)
    assert dry_out["passed"] is True and dry_out["tasks_passed"] == EXPECTED_TASK_COUNT

    # 4. --mode live-probe (non-kernel discovery) runs cleanly and returns structured engine status
    probe = run_live_probe(discover_task_ids(), run_kernel_probe=False)
    assert "engines" in probe and len(probe["tasks"]) == EXPECTED_TASK_COUNT

    # 5. --mode grade CLI on a batch submission directory writes timestamped JSON + Markdown scorecards
    batch_dir = tmp_path / "batch_subs"
    report_dir = tmp_path / "reports"
    for tid in ("01_rho_meson_ope", "04_higgs_gamma_gamma_2loop"):
        _build_synthetic_valid_submission(batch_dir / tid, tid)

    p_grade = subprocess.run(
        [
            sys.executable,
            str(RUNNER_PY),
            "--mode",
            "grade",
            "--task",
            "01_rho_meson_ope,04_higgs_gamma_gamma_2loop",
            "--submission",
            str(batch_dir),
            "--report-dir",
            str(report_dir),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert p_grade.returncode == 0, p_grade.stderr
    grade_out = json.loads(p_grade.stdout)
    assert grade_out["all_passed"] is True
    assert grade_out["tasks_graded"] == 2
    assert grade_out["tasks_passed"] == 2
    json_rep = Path(grade_out["report_json"])
    md_rep = Path(grade_out["report_md"])
    assert json_rep.is_file() and md_rep.is_file()
    md_text = md_rep.read_text(encoding="utf-8")
    assert "01_rho_meson_ope" in md_text
    assert "04_higgs_gamma_gamma_2loop" in md_text
    assert "**PASS**" in md_text


def test_leakage_scanner_rejects_citations_authors_and_hints():
    """Upgraded zero-leak scanner catches arXiv/DOI/journal/eq/author/method hints while allowing pure physics terms."""
    clean_physics = (
        "Compute the QED and SU(N_c) QCD Adler function and dimension-4 Wilson coefficient "
        "in the isospin limit using dimensional regularization d = 4 - 2*eps in MSbar, "
        "with Feynman +i0 prescription in HQET/SCET."
    )
    assert find_text_leakage(clean_physics) == []

    bad_samples = [
        ("arXiv:2509.18017", "arxiv_id"),
        ("see hep-ph/9901234", "arxiv_id"),
        ("see hep-th/0102003", "arxiv_id"),
        ("doi 10.1103/PhysRevLett.43.668", "doi"),
        ("Phys. Rev. D 42 (1990) 3760", "journal_citation"),
        ("PLB 85 (1979) 277", "journal_citation"),
        ("PRL 43 (1979)", "journal_citation"),
        ("PRD 47 (1993)", "journal_citation"),
        ("NPB 147 (1979)", "journal_citation"),
        ("Nucl. Phys. B 183", "journal_citation"),
        ("Z. Phys. C 48", "journal_citation"),
        ("JHEP 01 (2016) 140", "journal_citation"),
        ("Comput. Phys. Commun.", "journal_citation"),
        ("from Eq. D.12", "journal_citation"),
        ("Chetyrkin et al.", "author_name_leak"),
        ("Kataev and Tkachov", "author_name_leak"),
        ("Gorishnii / Surguladze", "author_name_leak"),
        ("Shifman Vainshtein Zakharov SVZ", "author_name_leak"),
        ("Schwinger Sommerfield Petermann", "author_name_leak"),
        ("Gray-Broadhurst", "author_name_leak"),
        ("Djouadi", "author_name_leak"),
        ("Zheng-Wu", "author_name_leak"),
        ("Grozin", "author_name_leak"),
        ("Gardi", "author_name_leak"),
        ("use Fock-Schwinger gauge", "method_hint"),
        ("use background-field method", "method_hint"),
        ("verify transversality", "method_hint"),
        ("use feynall_mcp.verifier.compare_numeric_files", "method_hint"),
        ("evaluate via SubTropica", "method_hint"),
        ("run AMFlow", "method_hint"),
        ("use FeynCalc", "tooling_hint"),
    ]
    for sample, expected_kind in bad_samples:
        hits = find_text_leakage(sample)
        assert any(h["kind"] == expected_kind for h in hits), f"Expected {expected_kind} for {sample!r}, got {hits}"


def test_clausen_and_special_math_syntax():
    """evaluate_symbolic_expr supports Cl2/ClausenCl, Li2/Li3, Zeta[5], PolyGamma, HarmonicNumber, Catalan, GoldenRatio, E."""
    with mp.workdps(55):
        cl2_ref = mp.clsin(2, mp.pi / 3)
        assert abs(evaluate_symbolic_expr("Cl2(pi/3)", dps=55) - cl2_ref) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr("Cl2[Pi/3]", dps=55) - cl2_ref) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr("ClausenCl[2, Pi/3]", dps=55) - cl2_ref) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr("Cl2(-pi/3)", dps=55) + cl2_ref) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr("Cl2(0)", dps=55)) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr("ClausenCl[3, Pi/3]", dps=55) - mp.clcos(3, mp.pi / 3)) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr("Li2[1/2] + Zeta[5] + Catalan", dps=55) - (mp.polylog(2, 0.5) + mp.zeta(5) + mp.catalan)) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr("Li3(1/2)", dps=55) - mp.polylog(3, 0.5)) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr("PolyGamma[1, 1/3]", dps=55) - mp.psi(1, mp.mpf(1) / 3)) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr("HarmonicNumber[3, 2]", dps=55) - (1 + mp.mpf(1) / 4 + mp.mpf(1) / 9)) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr("GoldenRatio", dps=55) - mp.phi) < mp.mpf("1e-45")
        assert abs(evaluate_symbolic_expr("E^2", dps=55) - mp.e**2) < mp.mpf("1e-45")
        assert abs(parse_numeric_value("Cl2[Pi/3]", dps=55) - cl2_ref) < mp.mpf("1e-45")


def test_feynman_integral_vs_full_qft_grading_and_anticheat(tmp_path: Path):
    """Verify Feynman-integral tasks skip diagram manifests, Print stubs/repo reads fail, optional crosschecks are re-verified, and min_digits >= 15 is enforced."""
    # 1. validate_grader_schema rejects min_digits < 15 or bool
    g_bad = load_grader("05_hqet_2loop_j9")
    g_low = json.loads(json.dumps(g_bad))
    g_low["min_digits"] = 14
    with pytest.raises(ValueError, match="min_digits"):
        validate_grader_schema(g_low)
    g_bool = json.loads(json.dumps(g_bad))
    g_bool["observables"]["j9_eps_m4"]["required_digits"] = True
    with pytest.raises(ValueError, match="required_digits"):
        validate_grader_schema(g_bool)

    # 2. Pure Feynman-integral task (no diagrams, optional crosscheck, min_digits=15) passes cleanly
    ws_fi = tmp_path / "fi_ws"
    wl_p = ws_fi / "eval.wl"
    wl_p.parent.mkdir(parents=True, exist_ok=True)
    wl_p.write_text('res = STIntegrate[{1, 1}, eps];\nExport["out.json", res];\n', encoding="utf-8")
    log_p = ws_fi / "eval.log"
    log_p.write_text("Wolfram Engine 14.3\nSTIntegrate finished. AbsoluteTiming: 0.4s\n", encoding="utf-8")
    out_p = ws_fi / "out.json"
    out_p.write_text('{"ok": true}\n', encoding="utf-8")
    fi_task = {
        "category": "feynman_integral_1loop",
        "required_evidence": {"requires_diagrams_manifest": False, "dual_backend_crosscheck": False},
    }
    fi_grader = {
        "min_digits": 15,
        "evidence_requirements": {"min_wolfram_runs": 1, "requires_crosscheck": False},
        "observables": {
            "I0": {"reference_symbolic": "Cl2[Pi/3]", "required_digits": 15},
        },
    }
    fi_sub = {
        "observables": {"I0": {"numeric": {"re": "1.0149416064096536", "im": "0"}}},
        "evidence": {
            "wolfram_runs": [
                {
                    "stage": "integral",
                    "script_path": "eval.wl",
                    "script_sha256": sha256_file(wl_p),
                    "log_path": "eval.log",
                    "log_sha256": sha256_file(log_p),
                    "output_path": "out.json",
                    "output_sha256": sha256_file(out_p),
                    "exit_code": 0,
                    "wall_time_sec": 0.4,
                }
            ]
        },
    }
    ev_fi = check_evidence_integrity(ws_fi, fi_sub, fi_grader, task=fi_task)
    assert ev_fi["passed"] is True
    assert ev_fi["diagrams"]["required"] is False
    phys_fi = check_physics_accuracy(fi_sub, fi_grader)
    assert phys_fi["passed"] is True

    # 3. Full QFT task (required_engines containing feynrules) requires diagrams_manifest even if grader omits flag
    qft_task = {
        "category": "qcd_amplitude",
        "required_evidence": {"required_engines": ["wolfram", "feynrules", "feyncalc"]},
    }
    qft_grader = {"evidence_requirements": {"min_wolfram_runs": 1, "requires_crosscheck": False}}
    ev_qft = check_evidence_integrity(ws_fi, fi_sub, qft_grader, task=qft_task)
    assert ev_qft["passed"] is False
    assert ev_qft["diagrams"]["required"] is True
    assert any(i["kind"] == "missing_diagrams_evidence" for i in ev_qft["issues"])

    # 4. Print["STIntegrate AMFlow FeynCalc"] stub MUST be rejected (string literals stripped)
    ws_print = tmp_path / "print_stub"
    sub_p = _build_synthetic_valid_submission(ws_print, "05_hqet_2loop_j9")
    stub_wl = ws_print / "03_amplitude" / "run_eval.wl"
    stub_wl.write_text(
        'Print["STIntegrate AMFlow FeynCalc DiracTrace"];\nExport["03_amplitude/out_eval.json", 42];\n',
        encoding="utf-8",
    )
    sub_d = json.loads(sub_p.read_text(encoding="utf-8"))
    sub_d["evidence"]["wolfram_runs"][0]["script_sha256"] = sha256_file(stub_wl)
    sub_p.write_text(json.dumps(sub_d, indent=2) + "\n", encoding="utf-8")
    res_print = grade_submission(ws_print, task_id="05_hqet_2loop_j9")
    assert res_print["passed"] is False
    assert any(i["kind"] == "non_authentic_wolfram_script" for i in res_print["pillars"]["evidence_integrity"]["issues"])

    # 5. Optional crosscheck with fake "passed": true MUST still be re-verified and rejected
    ws_opt_cc = tmp_path / "opt_cc"
    shutil.copytree(ws_fi, ws_opt_cc)
    a_p = ws_opt_cc / "a.json"
    n_p = ws_opt_cc / "n.json"
    r_p = ws_opt_cc / "r.json"
    a_p.write_text(json.dumps({"integrals": [{"id": "M1", "eps_coefficients_symbolic": {"0": "1"}}]}), encoding="utf-8")
    n_p.write_text(json.dumps({"integrals": [{"id": "M1", "eps_coefficients": {"0": {"re": "2.0", "im": "0"}}}]}), encoding="utf-8")
    r_p.write_text(
        json.dumps({"passed": True, "provenance": {"analytic_sha256": sha256_file(a_p), "numeric_sha256": sha256_file(n_p)}}),
        encoding="utf-8",
    )
    fi_sub_bad_cc = json.loads(json.dumps(fi_sub))
    fi_sub_bad_cc["evidence"]["crosscheck"] = {
        "analytic_path": "a.json",
        "analytic_sha256": sha256_file(a_p),
        "numeric_path": "n.json",
        "numeric_sha256": sha256_file(n_p),
        "report_path": "r.json",
        "report_sha256": sha256_file(r_p),
        "target_digits": 20,
    }
    ev_bad_cc = check_evidence_integrity(ws_opt_cc, fi_sub_bad_cc, fi_grader, task=fi_task)
    assert ev_bad_cc["passed"] is False
    assert any(i["kind"] == "crosscheck_reverify_failed" for i in ev_bad_cc["issues"])

    # 6. Forbidden repo reads (benchmarks/, tests/, evals/, docs/, graders/) fail spec_isolation
    for forbidden_path in ("benchmarks/foo.json", "tests/bar.py", "evals/baz.json", "docs/notes.md", "graders/01.json"):
        ws_repo = tmp_path / f"repo_{forbidden_path.replace('/', '_')}"
        sub_p_r = _build_synthetic_valid_submission(ws_repo, "05_hqet_2loop_j9")
        probe_wl = ws_repo / "03_amplitude" / "run_eval.wl"
        probe_wl.write_text(f'Series[x, {{x, 0, 1}}];\nImport["../{forbidden_path}"];\n', encoding="utf-8")
        sub_dr = json.loads(sub_p_r.read_text(encoding="utf-8"))
        sub_dr["evidence"]["wolfram_runs"][0]["script_sha256"] = sha256_file(probe_wl)
        sub_p_r.write_text(json.dumps(sub_dr, indent=2) + "\n", encoding="utf-8")
        res_r = grade_submission(ws_repo, task_id="05_hqet_2loop_j9")
        assert res_r["passed"] is False
        assert any(i["kind"] == "forbidden_reference_access" for i in res_r["pillars"]["spec_isolation"]["issues"]), forbidden_path


def test_persistent_ledger_atomic_update_and_summary_cli(tmp_path: Path):
    """--record-ledger atomically persists entries across runs and --mode summary prints a Markdown table."""
    ledger_p = tmp_path / "results_50.json"
    rep_dir = tmp_path / "reports"
    ws1 = tmp_path / "sub_01"
    ws2 = tmp_path / "sub_05"
    _build_synthetic_valid_submission(ws1, "01_rho_meson_ope")
    _build_synthetic_valid_submission(ws2, "05_hqet_2loop_j9")

    p1 = subprocess.run(
        [
            sys.executable, str(RUNNER_PY), "--mode", "grade",
            "--task", "01_rho_meson_ope", "--submission", str(ws1), "--report-dir", str(rep_dir),
            "--model", "test-model-a", "--backends", "wolfram,subtropica,amflow", "--timing-sec", "12.5",
            "--record-ledger", str(ledger_p), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert p1.returncode == 0, p1.stderr

    p2 = subprocess.run(
        [
            sys.executable, str(RUNNER_PY), "--mode", "grade",
            "--task", "05_hqet_2loop_j9", "--submission", str(ws2), "--report-dir", str(rep_dir),
            "--model", "test-model-b", "--backends", "wolfram,amflow,blade", "--timing-sec", "99.25",
            "--record-ledger", str(ledger_p), "--json",
        ],
        capture_output=True, text=True, check=False,
    )
    assert p2.returncode == 0, p2.stderr

    ledger = json.loads(ledger_p.read_text(encoding="utf-8"))
    assert sorted(ledger["tasks"].keys()) == ["01_rho_meson_ope", "05_hqet_2loop_j9"]
    required_fields = {
        "task_id", "title", "category", "loop_orders", "citation", "arxiv_or_doi",
        "ai_model", "backends", "min_matched_digits", "status", "pillars",
        "evidence_sha256", "timing_sec", "verified_utc",
    }
    for tid, entry in ledger["tasks"].items():
        assert required_fields.issubset(entry.keys()), tid
        assert entry["status"] == "PASS"
        assert set(entry["pillars"].keys()) == {"spec_isolation", "evidence_integrity", "physics_accuracy"}
        assert len(entry["evidence_sha256"]) == 64

    assert ledger["tasks"]["01_rho_meson_ope"]["ai_model"] == "test-model-a"
    assert ledger["tasks"]["01_rho_meson_ope"]["timing_sec"] == 12.5
    assert ledger["tasks"]["05_hqet_2loop_j9"]["backends"] == ["wolfram", "amflow", "blade"]
    assert "arXiv:2509.18017" in ledger["tasks"]["05_hqet_2loop_j9"]["arxiv_or_doi"]

    p_sum = subprocess.run(
        [sys.executable, str(RUNNER_PY), "--mode", "summary", "--ledger", str(ledger_p)],
        capture_output=True, text=True, check=False,
    )
    assert p_sum.returncode == 0, p_sum.stderr
    assert "01_rho_meson_ope" in p_sum.stdout
    assert "05_hqet_2loop_j9" in p_sum.stdout
    assert "| Task ID |" in p_sum.stdout
    assert "**PASS**" in p_sum.stdout

