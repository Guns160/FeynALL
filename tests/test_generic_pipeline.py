"""Unit tests for universal schema-driven Stage 3-6 pipeline contracts & templates (Issue #10)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from feynall_mcp import server

REPO_ROOT = Path(__file__).resolve().parent.parent
SPECS_DIR = REPO_ROOT / "plugins" / "feynall" / "skills" / "feynall-run" / "specs"


@pytest.mark.parametrize(
    "spec_name",
    ["phi4_selfenergy.json", "mass.json", "higgs.json", "vector.json", "magnetic.json"],
)
def test_all_declarative_process_specs_validate(spec_name: str) -> None:
    spec_path = SPECS_DIR / spec_name
    assert spec_path.is_file(), f"Missing declarative spec: {spec_path}"
    res = server.spec_validate(schema_type="process_pipeline", path=str(spec_path))
    assert res["valid"] is True, f"{spec_name} invalid: {res['errors']}"
    assert res["warnings"] == []
    summary = res["normalized_summary"]
    assert summary["process_id"] == spec_path.stem
    assert summary["stage3"]["auto_complete_isps"] is True
    assert summary["masters_policy"]["require_dual_backend"] is True


def test_feyncalc_auto_script_generation_without_hardcoded_propagators(tmp_path: Path) -> None:
    spec_src = SPECS_DIR / "phi4_selfenergy.json"
    staged = tmp_path / "process_pipeline.json"
    staged.write_text(spec_src.read_text(encoding="utf-8"), encoding="utf-8")
    amp = tmp_path / "amp_1.m"
    amp.write_text("FeynAmpList[Process -> {}][FeynAmp[GraphID[Topology == 1], Integral[k1], 1]]", encoding="utf-8")

    gen = server.generate_script(
        stage="feyncalc_auto",
        workspace_dir=str(tmp_path),
        spec_path=str(staged),
        options={
            "amp_files": [str(amp)],
            "loops": ["k1", "k2"],
            "loop_order": 2,
            "family_prefix": "phi4L2",
            "output_subdir": "03_amplitude/L2",
        },
    )
    script_path = Path(gen["entry_script_path"])
    assert script_path.is_file()
    code = script_path.read_text(encoding="utf-8")
    assert "FCLoopFindTopologies" in code
    assert "FCLoopFindTopologyMappings" in code
    assert "MatrixRank[Append[mat, row]]" in code
    assert '"auto_discovered" -> True' in code
    assert '"isp_completions" -> ispCompletions' in code


def test_blade_template_emits_ibp_reduction_spec_and_license_guard(tmp_path: Path) -> None:
    fam_spec = tmp_path / "fam.json"
    fam_spec.write_text(
        json.dumps(
            {
                "diagram_label": "phi4_L2",
                "auto_discovered": True,
                "families": [
                    {
                        "family_id": "phi4L2",
                        "loops": ["k1", "k2"],
                        "external_momenta": ["p"],
                        "kinematics_wl": ["p^2 -> -1"],
                        "propagators_wl": [
                            "k1^2 - 1",
                            "k2^2 - 1",
                            "(k1 + k2 - p)^2 - 1",
                            "(k1 - p)^2",
                            "(k2 - p)^2",
                        ],
                        "isps": [4, 5],
                        "amplitude_terms": [
                            {"indices": [2, 1, 0, 0, 0], "coeff_wl": "lam^2/4"},
                            {"indices": [1, 1, 1, 0, 0], "coeff_wl": "lam^2/6"},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    gen = server.generate_script(
        stage="ibp_blade",
        workspace_dir=str(tmp_path),
        spec_path=str(fam_spec),
        options={"threads": 4},
    )
    code = Path(gen["entry_script_path"]).read_text(encoding="utf-8")
    assert "$MaxLicenseProcesses <= 2" in code
    assert '"reduction_complete" -> True' in code
    assert '"reduced_amplitude" -> redTerms' in code


def test_amplitude_family_conservation_cardinality_and_process_result_schema(tmp_path: Path) -> None:
    # 1-loop 3-point process with 3 external momenta and 1 conservation rule -> E_indep = 2 -> N = 1 + 2 = 3
    amp_fam = tmp_path / "amplitude_family.json"
    amp_fam.write_text(
        json.dumps(
            {
                "diagram_label": "tri_1l",
                "auto_discovered": True,
                "isp_completions": {"tri": []},
                "topology_mappings": [],
                "families": [
                    {
                        "family_id": "tri",
                        "loops": ["k1"],
                        "external_momenta": ["p1", "p2", "p3"],
                        "conservation": ["p3 -> -p1 - p2"],
                        "kinematics_wl": ["p1^2 -> 0", "p2^2 -> 0", "p1*p2 -> s/2"],
                        "propagators_wl": ["k1^2 - 1", "(k1 + p1)^2 - 1", "(k1 + p1 + p2)^2 - 1"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    res = server.spec_validate(schema_type="amplitude_family", path=str(amp_fam), workspace_dir=str(tmp_path))
    assert res["valid"] is True
    assert res["warnings"] == []

    # ProcessResultSpec validation
    proc_res = tmp_path / "process_result.json"
    proc_res.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "process_id": "phi4_selfenergy",
                "pipeline_mode": "schema_driven",
                "loop_orders": [1, 2],
                "families_discovered": ["phi4L1", "phi4L2"],
                "master_integrals_verified": {"phi4L1": {"min_matching_digits": 25.0}},
                "assembled_observables": {"phi4L1": {"assembled_amplitude_wl": "1/eps"}},
                "checks": {"dual_backend": True},
                "jobs": [],
            }
        ),
        encoding="utf-8",
    )
    pres = server.spec_validate(schema_type="process_result", path=str(proc_res), workspace_dir=str(tmp_path))
    assert pres["valid"] is True
