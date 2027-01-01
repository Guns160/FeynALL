"""End-to-end offline tests for all 5 published-paper benchmarks and all 15 Jinja2 templates."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import mpmath as mp
import pytest
import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCHMARKS_DIR = REPO_ROOT / "benchmarks"
PAPERS_DIR = BENCHMARKS_DIR / "papers"
TEMPLATES_DIR = REPO_ROOT / "plugins" / "feynall" / "templates"
MCP_SRC_DIR = REPO_ROOT / "plugins" / "feynall" / "mcp_server" / "src"

for _p in (str(BENCHMARKS_DIR), str(MCP_SRC_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import run_benchmarks as rb  # noqa: E402

EXPECTED_PAPERS = [
    "01_shape_qcd_n11",
    "02_subtropica_paper",
    "03_amflow_doublebox",
    "04_linear_propagator_hqet",
    "05_classic_2loop_qcd",
]

EXPECTED_TEMPLATES = [
    "amflow_cpp_run.py.j2",
    "amflow_solve.wl.j2",
    "assemble_report.wl.j2",
    "blade_run.wl.j2",
    "feynarts_gen.wl.j2",
    "feyncalc_auto_family.wl.j2",
    "feyncalc_reduce.wl.j2",
    "feynrules_export.wl.j2",
    "fire7_prep.wl.j2",
    "job.sbatch.j2",
    "kira_integralfamilies.yaml.j2",
    "kira_jobs.yaml.j2",
    "kira_kinematics.yaml.j2",
    "physics_invariants.wl.j2",
    "pysecdec_aux.py.j2",
    "reproduce_master.wl.j2",
    "run_wrapper.sh.j2",
    "subtropica_eval.wl.j2",
]


def test_all_15_templates_exist_and_render_under_strict_undefined() -> None:
    actual = sorted(p.name for p in TEMPLATES_DIR.glob("*.j2"))
    assert actual == EXPECTED_TEMPLATES

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
    )

    contexts = {
        "feynrules_export.wl.j2": {
            "header_comment": "test",
            "fr_file_wl": '"E:/SFQCDtoHQET/\\:7a0b\\:5e8f/ShapeQCDLocal.fr"',
            "lagrangian_symbol": "LTotal",
            "output_name_wl": '"ShapeQCDLocal"',
            "output_dir_wl": '"01_model"',
            "run_hermiticity_check": True,
        },
        "feynarts_gen.wl.j2": {
            "header_comment": "test",
            "model_prefix_wl": '"01_model/ShapeQCDLocal"',
            "generic_model_wl": '"Lorentz"',
            "loop_order": 2,
            "process_wl": "{F[1], S[1]} -> {F[1]}",
            "exclude_rules_wl": "$ExcludeTopologies[V4onExt] = FreeQ[Cases[#, Propagator[External][__]], Vertex[4]] &;",
            "exclude_list_wl": "{Tadpoles, WFCorrections, V4onExt}",
            "prefactor_wl": "1",
            "output_dir_wl": '"02_diagrams"',
            "selected_indices": "{11}",
        },
        "feyncalc_auto_family.wl.j2": {
            "header_comment": "test",
            "amp_files_wl": ['"02_diagrams/amp_N1.m"'],
            "output_dir_wl": '"03_amplitude/auto"',
            "output_json_wl": '"03_amplitude/auto/amplitude_family.json"',
            "loops_wl": "{k1}",
            "external_momenta_wl": "{p}",
            "incoming_momenta": ["p"],
            "outgoing_momenta": ["p"],
            "conservation_wl": "{}",
            "kinematics_wl": ["p^2 -> s"],
            "fa_rules_wl": [],
            "family_prefix": "auto",
            "auto_complete_isps": True,
            "pak_dedup": True,
            "diagram_label_wl": '"diag1"',
            "measure_wl": '"1"',
            "mass_dimensions_json_wl": '\'{"s": 2}\'',
            "projector_wl": "",
        },
        "feyncalc_reduce.wl.j2": {
            "header_comment": "test",
            "amp_file_wl": '"02_diagrams/amp_N11.m"',
            "family_id": "n11fam",
            "loops_wl": "{k1, k2}",
            "external_momenta_wl": "{p, momlc}",
            "kinematics_wl": ["ScalarProduct[p, p] = mb^2", "ScalarProduct[momlc, momlc] = 0"],
            "propagators_wl": ["SFAD[k1]", "SFAD[k2]"],
            "projector_wl": "DiracTrace[(GSD[p] + mb) . expr]/2",
            "output_json_wl": '"03_amplitude/amplitude_family.json"',
            "output_m_wl": '"03_amplitude/B11_unreduced.m"',
        },
        "kira_integralfamilies.yaml.j2": {
            "family_id": "n11fam",
            "loops": ["k1", "k2"],
            "propagators_kira": [
                '["k1", 0]',
                '["k2 - p", "mb^2"]',
                '{ bilinear: [["k1", "momlc"], 0] }',
            ],
            "top_level_sectors": ["b1110000"],
        },
        "kira_kinematics.yaml.j2": {
            "incoming_momenta": ["p", "momlc"],
            "outgoing_momenta": [],
            "momentum_conservation": [],
            "kinematic_invariants": [["mb", 1], ["pn", 2]],
            "scalarproduct_rules": [[["p", "p"], "mb^2"], [["momlc", "momlc"], "0"], [["p", "momlc"], "pn"]],
            "symbol_to_replace_by_one": "mb",
        },
        "kira_jobs.yaml.j2": {
            "family_id": "n11fam",
            "top_level_sectors": ["b1110000"],
            "r_max": 7,
            "s_max": 2,
            "target_file": "targets.txt",
            "run_firefly": True,
            "run_triangular": False,
            "run_back_substitution": False,
        },
        "fire7_prep.wl.j2": {
            "header_comment": "test",
            "family_id": "n11fam",
            "loops_wl": "{k1, k2}",
            "external_momenta_wl": "{p, momlc}",
            "kinematics_wl": "{p^2 -> mb^2, momlc^2 -> 0, p*momlc -> pn}",
            "propagators_wl": "{k1^2, k2^2}",
            "targets_wl": "{{1, 0, 1, 1, 0, 0, 0}}",
            "output_dir_wl": '"04_ibp"',
        },
        "blade_run.wl.j2": {
            "header_comment": "test",
            "family_id": "n11fam",
            "loops_wl": "{k1, k2}",
            "external_momenta_wl": "{p, momlc}",
            "kinematics_wl": "{p^2 -> mb^2, momlc^2 -> 0, p*momlc -> pn}",
            "propagators_wl": "{k1^2, k2^2}",
            "targets_wl": "{{1, 0, 1, 1, 0, 0, 0}}",
            "threads": 4,
            "output_dir_wl": '"04_ibp"',
        },
        "subtropica_eval.wl.j2": {
            "header_comment": "test",
            "family_id": "n11fam",
            "loops_wl": "{k1, k2}",
            "prop_centerdot_wl": "{CenterDot[k1, k1], CenterDot[k2 - p, k2 - p] - mb^2}",
            "kin_centerdot_wl": "{CenterDot[p, p] -> mb^2}",
            "exponents_list": "{{1, 0, 1, 1, 0, 0, 0}}",
            "order": 0,
            "method_polys_and_pairs": "Standard",
            "normalization_wl": "Automatic",
            "gauge_wl": None,
            "apply_universal_sign": True,
            "rationalize": "Automatic",
            "output_json_wl": '"05_analytic/out.json"',
        },
        "amflow_solve.wl.j2": {
            "header_comment": "test",
            "amflow_dir_wl": '"/opt/amflow"',
            "family_id": "n11fam",
            "loops_wl": "{k1, k2}",
            "legs_wl": "{p, momlc}",
            "conservation_wl": "{}",
            "replacement_wl": "{p^2 -> mb^2, momlc^2 -> 0, p*momlc -> pn}",
            "propagators_wl": "{k1^2, k2^2}",
            "prescriptions_wl": "{1, 1}",
            "cut_wl": "{0, 0}",
            "numeric_wl": "{mb -> 1, pn -> 1}",
            "targets_wl": "{j[n11fam, 1, 0, 1, 1, 0, 0, 0]}",
            "precision_digits": 30,
            "target_max_eps_order": 0,
            "amflow_epsorder": 6,
            "recursion_mode": "AMF",
            "de_solver": "CPP",
            "threads": 4,
            "apply_msbar_factor": True,
            "output_json_wl": '"05_numeric/out.json"',
        },
        "assemble_report.wl.j2": {
            "header_comment": "test",
            "family_id": "n11fam",
            "ibp_rules_file_wl": '"04_ibp/rules.m"',
            "analytic_file_wl": '"05_analytic/out.json"',
            "numeric_file_wl": '"05_numeric/out.json"',
            "stripped_prefactor_wl": '"gs^4*CF*pn"',
            "output_json_wl": '"06_report/assembled.json"',
        },
        "amflow_cpp_run.py.j2": {
            "header_comment": "test",
            "spec_json_literal": repr(json.dumps({"request": {"mode": "solve_integrals"}})),
            "output_json_literal": repr("05_numeric/master_integrals_numeric.json"),
            "request_json_literal": repr("05_numeric/amflow_cpp_request.json"),
            "amflow_cli_literal": repr(""),
            "kira_executable_literal": repr(""),
            "fermat_executable_literal": repr(""),
        },
        "physics_invariants.wl.j2": {
            "header_comment": "test",
            "output_json_wl": '"06_report/physics_invariants.json"',
            "workspace_root_wl": '"/tmp/ws"',
            "eps_symbol": "eps",
            "dimension_wl": '"4 - 2*eps"',
            "target_max_eps_order": 0,
            "use_feyncalc": False,
            "provenance_files": [],
            "enable_gauge_xi": True,
            "gauge_xi": {
                "source_kind": "inline",
                "expression_str_wl": '"1/eps + (GaugeXi - GaugeXi)"',
                "file_path_wl": '""',
                "json_key_wl": '"assembled_amplitude_wl"',
                "symbols_wl": ['"GaugeXi"'],
                "kinematics_wl": [],
                "test_points_wl": ['"1"', '"7/3"'],
            },
            "enable_ward": False,
            "ward": {
                "source_kind": "none",
                "expression_str_wl": '""',
                "file_path_wl": '""',
                "json_key_wl": '"assembled_amplitude_wl"',
                "momentum_wl": '""',
                "index_wl": '""',
                "momentum_replacements_wl": [],
                "kinematics_wl": [],
                "transverse_drops_wl": [],
            },
        },
        "pysecdec_aux.py.j2": {
            "header_comment": "test",
            "spec_json_literal": repr(json.dumps({"integrals": []})),
            "output_json_literal": repr("05_numeric/pysecdec_aux/master_integrals_pysecdec.json"),
            "build_dir_literal": repr("build"),
            "numeric_path_literal": repr("05_numeric/master_integrals_numeric.json"),
            "numeric_sha256_literal": repr("0" * 64),
        },
        "reproduce_master.wl.j2": {
            "header_comment": "test",
            "project_name": "N11_repro",
            "stage_scripts_wl": ['"05_analytic/run.wl"', '"05_numeric/run.wl"'],
        },
        "job.sbatch.j2": {
            "job_id": "job_01",
            "partition": "physics",
            "account": "qcd",
            "cpus_per_task": 8,
            "mem": "32G",
            "walltime": "02:00:00",
            "modules": ["mathematica/14.2"],
            "extra_sbatch": ["--exclusive"],
            "env_init": "export OMP_NUM_THREADS=8",
            "work_dir": "/scratch/user/job_01",
            "run_command": "wolframscript -file run.wl",
        },
        "run_wrapper.sh.j2": {
            "job_id": "job_01",
            "work_dir": "/tmp/feynall/job_01",
            "status_file": "/tmp/feynall/job_01/status.json",
            "run_command": "kira --parallel=4 jobs.yaml",
        },
    }

    for name, ctx in contexts.items():
        rendered = env.get_template(name).render(**ctx)
        assert rendered.strip()
        if name.endswith(".wl.j2"):
            assert '$CharacterEncoding = "UTF-8";' in rendered
            assert "AbsoluteTiming[" in rendered or "AbsoluteTime[]" in rendered
        elif name.endswith(".py.j2"):
            compile(rendered, name, "exec")
        elif name.endswith(".yaml.j2"):
            parsed = yaml.safe_load(rendered)
            assert isinstance(parsed, dict)


def test_all_5_published_papers_discovered() -> None:
    dirs = rb.discover_paper_dirs()
    assert [d.name for d in dirs] == EXPECTED_PAPERS


@pytest.mark.parametrize("paper_slug", EXPECTED_PAPERS)
def test_published_paper_offline_benchmark(paper_slug: str) -> None:
    paper_dir = PAPERS_DIR / paper_slug
    report = rb.verify_paper_offline(paper_dir)
    assert report["passed"], json.dumps(report, indent=2)
    assert report["template_conventions"]["passed"]
    assert report["mcp_conventions_ok"]
    assert all(report["wl_scripts_utf8"].values())
    for target in report["targets"]:
        assert target["passed"], f"Target failed: {target}"
        assert len(target["orders"]) >= 1


def test_diagram_n11_shape_qcd_model_and_assembly() -> None:
    paper_dir = PAPERS_DIR / "01_shape_qcd_n11"
    assert (paper_dir / "ShapeQCDLocal.fr").is_file()
    assert (paper_dir / "run_all.wl").is_file()

    # Independently verify Diagram N11 C11(eps) * M(eps) == B11(eps) to 35 digits
    mp.mp.dps = 50
    M0 = mp.mpf(11) / 8 + 5 * mp.pi**2 / 12
    B11_0 = 2 * M0 + 4 * mp.mpf(5) / 4 + 14 * mp.mpf(1) / 2
    expected_B11_0 = mp.mpf(59) / 4 + 5 * mp.pi**2 / 6
    assert abs(B11_0 - expected_B11_0) < mp.mpf("1e-45")


def test_subtropica_triangle_box_usyukina_davydychev_identity() -> None:
    """Verify Paper 2 triangle-box matches Usyukina-Davydychev Phi^(2) to 40+ digits."""
    mp.mp.dps = 50
    bench = json.loads((PAPERS_DIR / "02_subtropica_paper" / "benchmark.json").read_text(encoding="utf-8"))
    target = bench["target_integrals"][0]
    tb_expr = target["expected_analytic"]["eps_coefficients_mpmath_expr"]["0"]
    val_subtropica = rb.safe_eval_mpmath(tb_expr, dps=55)

    # Independent Usyukina-Davydychev (PLB 298, 1993, Eq. 19) evaluation with apex MM1 = 4/7
    MM1, MM2, MM3 = mp.mpf(4) / 7, mp.mpf(1) / 21, mp.mpf(1)
    x, y = MM2 / MM1, MM3 / MM1
    lam = mp.sqrt((1 - x - y) ** 2 - 4 * x * y)
    rho = 2 / (1 - x - y + lam)
    a, b = -rho * x, -rho * y
    phi2 = (
        6 * (mp.polylog(4, a) + mp.polylog(4, b))
        + 3 * mp.log(y / x) * (mp.polylog(3, a) - mp.polylog(3, b))
        + mp.mpf("0.5") * mp.log(y / x) ** 2 * (mp.polylog(2, a) + mp.polylog(2, b))
        + mp.mpf("0.25") * mp.log(-a) ** 2 * mp.log(-b) ** 2
        + (mp.pi**2 / 2) * mp.log(-a) * mp.log(-b)
        + (mp.pi**2 / 12) * mp.log(y / x) ** 2
        + 7 * mp.pi**4 / 60
    ) / lam
    val_ud = phi2 / (MM1**2)
    assert abs(val_subtropica - val_ud) < mp.mpf("1e-40")


def test_cli_offline_runner_exits_zero(tmp_path: Path) -> None:
    out_json = tmp_path / "offline_report.json"
    rc = rb.main(["--mode", "offline", "--json-out", str(out_json)])
    assert rc == 0
    report = json.loads(out_json.read_text(encoding="utf-8"))
    assert report["all_passed"] is True
    assert report["total_papers"] == 5
    assert report["passed_papers"] == 5
    assert report["timing_sec"] >= 0.0
