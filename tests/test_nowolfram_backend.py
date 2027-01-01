"""Tests for the optional Wolfram-free Stage 5 backend (amflow-cpp / Kira / Blade CLI).

All tests run hermetically with zero Mathematica and zero network access.
"""

from __future__ import annotations

import io
import json
import os
import platform
import py_compile
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
from dataclasses import asdict
from pathlib import Path

import mpmath
import pytest

from feynall_mcp.nowolfram import (
    AMFLOW_CPP_TEMPLATE_CONTEXT_KEYS,
    AMFLOW_CPP_TEMPLATE_NAME,
    NoWolframUnsupportedError,
    apply_msbar_factor_to_series,
    build_amflow_cpp_request,
    build_amflow_cpp_spec,
    build_amflow_cpp_template_context,
    clean_amflow_cpp_expr,
    convert_amflow_cpp_output,
    resolve_amflow_cpp_cli,
    resolve_blade_cli,
)
from feynall_mcp.runners.slurm import SlurmRunner
from feynall_mcp.runners.ssh import build_remote_tool_command, prepare_stage_inputs
from feynall_mcp.runners.wsl2 import _build_wsl_tool_cmd
from feynall_mcp.schemas import MasterIntegralsNumericSpec
from feynall_mcp.templates import render_template
from feynall_mcp.verifier import compare_numeric_files

REPO_ROOT = Path(__file__).resolve().parent.parent
SETUP_SH = REPO_ROOT / "scripts" / "setup_deps.sh"

BUBBLE_FAMILY = {
    "family_id": "bub1l",
    "loops": ["Global`l"],
    "external_momenta": ["Global`p"],
    "conservation": [],
    "kinematics_wl": ["CenterDot[p, p] -> psq"],
    "propagators_wl": ["Global`l^2 + I*0", "CenterDot[l - p, l - p] + I*0"],
    "feynman_prescriptions": [1],
    "cut_vector": [0, 0],
}

BOX_FAMILY = {
    "family_id": "box1l",
    "loops": ["l1"],
    "external_momenta": ["p1", "p2", "p3", "p4"],
    "conservation": ["p4 -> -p1 - p2 - p3"],
    "kinematics_wl": [
        "p1^2 -> 0",
        "p2^2 -> 0",
        "p3^2 -> 0",
        "p4^2 -> 0",
        "(p1 + p2)^2 -> s",
        "(p2 + p3)^2 -> t",
    ],
    "propagators_wl": [
        "l1^2",
        "(l1 - p1)^2",
        "(l1 - p1 - p2)^2",
        "(l1 + p4)^2",
    ],
    "feynman_prescriptions": [1],
    "cut_vector": [0, 0, 0, 0],
}


@pytest.fixture(autouse=True)
def isolate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "feynall_data"))
    monkeypatch.setenv("FEYNALL_PLUGIN_ROOT", str(REPO_ROOT / "plugins" / "feynall"))
    for var in ("FEYNALL_AMFLOW_CLI", "FEYNALL_BLADE_CLI", "FEYNALL_BLADE_DIR", "FEYNALL_ENGINES_ROOT", "FEYNALL_ENGINES_DIR", "FEYNALL_KIRA_EXECUTABLE", "FERMATPATH"):
        monkeypatch.delenv(var, raising=False)


def _bare_massless_bubble_series(max_order: int = 4, dps: int = 80) -> dict[int, tuple[mpmath.mpf, mpmath.mpf]]:
    """Compute exact bare 1-loop massless bubble at -p^2 = 1:
    I_bare(eps) = Gamma(1 + eps) * Gamma(1 - eps)^2 / (eps * Gamma(2 - 2*eps)).
    """
    with mpmath.workdps(dps):
        # Expand f(eps) = eps * I_bare(eps) = Gamma(1 + eps) * Gamma(1 - eps)^2 / Gamma(2 - 2*eps)
        # via Taylor series at eps = 0, then shift powers by -1.
        def f(e: mpmath.mpf) -> mpmath.mpf:
            return mpmath.gamma(1 + e) * (mpmath.gamma(1 - e) ** 2) / mpmath.gamma(2 - 2 * e)

        taylor_coeffs = mpmath.taylor(f, mpmath.mpf(0), max_order + 1)
        return {n - 1: (taylor_coeffs[n], mpmath.mpf(0)) for n in range(len(taylor_coeffs))}


def _bare_bubble_amflow_cli_output(max_order: int = 4, dps: int = 80) -> dict:
    series = _bare_massless_bubble_series(max_order=max_order, dps=dps)
    with mpmath.workdps(dps):
        coeff_entries = [
            {
                "order": k,
                "value": {
                    "re": mpmath.nstr(re_v, 55),
                    "im": "0",
                },
            }
            for k, (re_v, _im_v) in sorted(series.items())
        ]
    return {
        "mode": "solve_integrals",
        "result": [
            {
                "integral": {"family": "bub1l", "indices": [1, 1]},
                "leading_order": -1,
                "coefficients": coeff_entries,
            }
        ],
        "options": {"d0": 4, "working_pre": 120, "chop_pre": 20, "silent_mode": True},
    }


# ---------------------------------------------------------------------------
# 1. Binary resolution tests
# ---------------------------------------------------------------------------


def test_resolve_amflow_cpp_and_blade_cli_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_home = tmp_path / "home"
    data_dir = fake_home / ".feynall"
    local_bin = fake_home / ".local" / "bin"
    path_bin = tmp_path / "pathbin"
    for d in (data_dir / "engines" / "amflow-cpp" / "bin", data_dir / "engines" / "blade-cli" / "bin", local_bin, path_bin):
        d.mkdir(parents=True)

    monkeypatch.setattr(Path, "home", staticmethod(lambda: fake_home))
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(data_dir))
    monkeypatch.setenv("PATH", str(path_bin))

    # Nothing installed -> None
    assert resolve_amflow_cpp_cli() is None
    assert resolve_blade_cli() is None

    # PATH fallback
    p_amf = path_bin / "amflow_cli"
    p_amf.write_text("#!/bin/sh\nexit 0\n")
    p_amf.chmod(0o755)
    p_blade = path_bin / "fflowcli"
    p_blade.write_text("#!/bin/sh\nexit 0\n")
    p_blade.chmod(0o755)
    assert resolve_amflow_cpp_cli() == str(p_amf)
    assert resolve_blade_cli() == str(p_blade)

    # ~/.local/bin beats PATH
    loc_amf = local_bin / "amflow_cli"
    loc_amf.write_text("#!/bin/sh\nexit 0\n")
    loc_amf.chmod(0o755)
    assert resolve_amflow_cpp_cli() == str(loc_amf)

    # ~/.feynall/engines/... beats ~/.local/bin
    eng_amf = data_dir / "engines" / "amflow-cpp" / "bin" / "amflow_cli"
    eng_amf.write_text("#!/bin/sh\nexit 0\n")
    eng_amf.chmod(0o755)
    eng_blade = data_dir / "engines" / "blade-cli" / "bin" / "fflowcli"
    eng_blade.write_text("#!/bin/sh\nexit 0\n")
    eng_blade.chmod(0o755)
    assert resolve_amflow_cpp_cli() == str(eng_amf)
    assert resolve_blade_cli() == str(eng_blade)

    # Env vars beat ~/.feynall/engines/...
    env_amf = str(tmp_path / "env_amflow_cli")
    env_blade = str(tmp_path / "env_fflowcli")
    monkeypatch.setenv("FEYNALL_AMFLOW_CLI", env_amf)
    monkeypatch.setenv("FEYNALL_BLADE_CLI", env_blade)
    assert resolve_amflow_cpp_cli() == env_amf
    assert resolve_blade_cli() == env_blade

    # profile_tools beats env vars
    assert resolve_amflow_cpp_cli({"amflow_cli": "/opt/amflow/amflow_cli"}) == "/opt/amflow/amflow_cli"
    assert resolve_blade_cli({"blade_cli": "/opt/blade/fflowcli"}) == "/opt/blade/fflowcli"
    assert resolve_blade_cli({"fflowcli": "/opt/ff/fflowcli"}) == "/opt/ff/fflowcli"


# ---------------------------------------------------------------------------
# 2. Request building & validation tests
# ---------------------------------------------------------------------------


def test_build_amflow_cpp_request_single_scale_bubble() -> None:
    req = build_amflow_cpp_request(
        BUBBLE_FAMILY,
        [[1, 1]],
        {"psq": -1},
        d0=4,
        goal_digits=25,
        target_max_eps_order=2,
        work_dir="./work_bub",
        threads=4,
        kira_executable="/usr/local/bin/kira",
        fermat_executable="/usr/local/bin/fer64",
    )
    assert req["mode"] == "solve_integrals"
    assert req["options"] == {"d0": 4, "working_pre": 100, "chop_pre": 20, "silent_mode": True}
    assert req["goal_digits"] == 25
    assert req["eps_order"] == 2 + 2 * 1  # target_max_eps_order + 2 * L
    assert req["work_dir"] == "./work_bub"

    fam = req["family"]
    assert fam["name"] == "bub1l"
    assert fam["loops"] == ["l"]
    assert fam["legs"] == ["p"]
    assert fam["conservation"] == {}
    assert fam["replacement"] == {"p^2": "psq"}
    assert fam["propagators"] == ["l^2", "(l - p)^2"]
    assert fam["cut"] == [0, 0]
    # The native FamilyConfig checks prescription per loop and cut per propagator.
    assert fam["prescription"] == [1]
    assert len(fam["prescription"]) == len(fam["loops"])

    assert req["integrals"] == [{"indices": [1, 1]}]
    bb = req["amf_options"]["blackbox"]
    assert bb == {
        "numeric_values": {"psq": "-1"},
        "n_thread": 4,
        "kira_executable": "/usr/local/bin/kira",
        "fermat_executable": "/usr/local/bin/fer64",
    }


def test_build_amflow_cpp_request_multiscale_4pt_box_with_conservation() -> None:
    spec = build_amflow_cpp_spec(
        BOX_FAMILY,
        [{"id": "M_box", "indices": [1, 1, 1, 1]}, {"id": "M_bub_s", "indices": [1, 0, 1, 0]}],
        {"s": "5", "t": "-7/3"},
        goal_digits=30,
        target_max_eps_order=1,
        threads=8,
    )
    req = spec["request"]
    assert spec["integral_ids"] == ["M_box", "M_bub_s"]
    assert spec["loop_order"] == 1
    assert spec["target_max_eps_order"] == 1
    assert spec["msbar_factor_applied"] is True
    assert spec["kin_point"] == {"s": "5", "t": "-7/3"}

    assert req["eps_order"] == 1 + 2 * 1
    assert req["family"]["conservation"] == {"p4": "-p1 - p2 - p3"}
    assert req["family"]["replacement"] == {
        "p1^2": "0",
        "p2^2": "0",
        "p3^2": "0",
        "p4^2": "0",
        "(p1 + p2)^2": "s",
        "(p2 + p3)^2": "t",
    }
    assert req["family"]["cut"] == [0, 0, 0, 0]
    assert req["family"]["prescription"] == [1]
    assert req["integrals"] == [{"indices": [1, 1, 1, 1]}, {"indices": [1, 0, 1, 0]}]
    assert req["amf_options"]["blackbox"]["numeric_values"] == {"s": "5", "t": "-7/3"}


def test_build_amflow_cpp_request_two_loop_eps_order_and_expr_cleaning() -> None:
    two_loop_sunrise = {
        "family_id": "sunrise2l",
        "loops": ["k[1]", "k[2]"],
        "external_momenta": ["p"],
        "kinematics_wl": ["CenterDot[p, p] -> s"],
        "propagators_wl": [
            "Global`k[1]^2 - msq + I*0",
            "Global`k[2]^2 - msq + I*0",
            "(Global`k[1] + Global`k[2] - p)^2 - msq",
        ],
        "feynman_prescriptions": [1, 1],
    }
    req = build_amflow_cpp_request(
        two_loop_sunrise,
        [[1, 1, 1]],
        {"s": 5.0, "msq": 1},
        target_max_eps_order=0,
    )
    assert req["eps_order"] == 0 + 2 * 2  # L = 2 -> eps_order = 4
    assert req["family"]["loops"] == ["k_1", "k_2"]
    assert req["family"]["propagators"] == ["k_1^2 - msq", "k_2^2 - msq", "(k_1 + k_2 - p)^2 - msq"]
    assert req["family"]["prescription"] == [1, 1]
    assert req["amf_options"]["blackbox"]["numeric_values"] == {"s": "5", "msq": "1"}
    assert clean_amflow_cpp_expr("CenterDot[p1, p2]") == "p1*p2"
    assert clean_amflow_cpp_expr("k1 . k1 - m**2") == "k1*k1 - m^2"


def test_build_amflow_cpp_request_rejects_linear_cuts_prescriptions_and_complex() -> None:
    with pytest.raises(NoWolframUnsupportedError, match="explicit -I"):
        clean_amflow_cpp_expr("l^2 - msq - I*0")
    # Linear / HQET propagator rejected via detect_linear_propagators
    hqet_family = {
        "family_id": "hqet1l",
        "loops": ["k1"],
        "external_momenta": ["v"],
        "kinematics_wl": ["v^2 -> 1"],
        "propagators_wl": ["k1^2 - m^2", "2*k1*v + w"],
    }
    with pytest.raises(NoWolframUnsupportedError, match="Linear/eikonal/HQET"):
        build_amflow_cpp_request(hqet_family, [[1, 1]], {"m": "1", "w": "-1"})

    # Linear propagator declared via propagator_types also rejected
    with pytest.raises(NoWolframUnsupportedError, match="Linear/eikonal/HQET"):
        build_amflow_cpp_request(
            {**BUBBLE_FAMILY, "propagator_types": ["quadratic", "linear"]},
            [[1, 1]],
            {"psq": -1},
        )

    # Cut propagators rejected
    with pytest.raises(NoWolframUnsupportedError, match="Cut propagators"):
        build_amflow_cpp_request(
            {**BUBBLE_FAMILY, "cut_vector": [1, 0]},
            [[1, 1]],
            {"psq": -1},
        )

    # Non-+1 Feynman prescriptions rejected
    for bad_presc in ([-1], [0]):
        with pytest.raises(NoWolframUnsupportedError, match="Non-\\+1 Feynman prescriptions"):
            build_amflow_cpp_request(
                {**BUBBLE_FAMILY, "feynman_prescriptions": bad_presc},
                [[1, 1]],
                {"psq": -1},
            )

    # Complex numeric kinematics rejected across dict, complex, and string forms
    for bad_val in ({"re": "5", "im": "1"}, {"re": 5, "im": 0}, 5 + 1j, "5 + I", "1 - 2*I", "3*i", "1+0j"):
        with pytest.raises(NoWolframUnsupportedError, match="Complex numeric kinematic"):
            build_amflow_cpp_request(BUBBLE_FAMILY, [[1, 1]], {"psq": bad_val})

    # Non-finite / boolean numeric values rejected
    for bad_scalar in (True, float("nan"), float("inf"), "nan"):
        with pytest.raises(ValueError):
            build_amflow_cpp_request(BUBBLE_FAMILY, [[1, 1]], {"psq": bad_scalar})

    # Complex propagator expression rejected
    with pytest.raises(NoWolframUnsupportedError, match="Complex expression"):
        build_amflow_cpp_request(
            {**BUBBLE_FAMILY, "propagators_wl": ["l^2 - m^2 + I*gamma", "(l - p)^2"]},
            [[1, 1]],
            {"psq": -1, "m": 1, "gamma": "1/10"},
        )


# ---------------------------------------------------------------------------
# 3. MS-bar series conversion & verifier.compare_numeric_files (>30 digits, zero WL!)
# ---------------------------------------------------------------------------


def test_apply_msbar_factor_and_compare_numeric_exact_bubble_35_digits(tmp_path: Path) -> None:
    bare_series = _bare_massless_bubble_series(max_order=4, dps=80)

    # Sanity check: bare series genuinely contains EulerGamma at O(eps^0): 2 - EulerGamma
    with mpmath.workdps(60):
        assert abs(bare_series[0][0] - (2 - mpmath.euler)) < mpmath.mpf("1e-50")

    msbar = apply_msbar_factor_to_series(bare_series, loop_order=1, max_order=3, dps=60)
    assert list(msbar.keys()) == [-1, 0, 1, 2, 3]

    with mpmath.workdps(60):
        expected = {
            -1: mpmath.mpf(1),
            0: mpmath.mpf(2),
            1: 4 - (mpmath.pi ** 2) / 12,
            2: 8 - (mpmath.pi ** 2) / 6 - mpmath.mpf(7) / 3 * mpmath.zeta(3),
            3: 16 - (mpmath.pi ** 2) / 3 - mpmath.mpf(14) / 3 * mpmath.zeta(3) - mpmath.mpf(47) * (mpmath.pi ** 4) / 1440,
        }
        for order, exp_val in expected.items():
            re_v, im_v = msbar[order]
            assert abs(re_v - exp_val) < mpmath.mpf("1e-38"), f"Mismatch at eps^{order}"
            assert abs(im_v) < mpmath.mpf("1e-50")

    # Convert realistic amflow_cli output JSON -> canonical master_integrals_numeric.json
    raw_out = _bare_bubble_amflow_cli_output(max_order=4, dps=80)
    numeric_doc = convert_amflow_cpp_output(
        raw_out,
        family_id="bub1l",
        integral_ids=["M1"],
        kin_point={"psq": "-1"},
        loop_order=1,
        target_max_eps_order=3,
        apply_msbar_factor=True,
        goal_digits=35,
        expected_indices=[[1, 1]],
    )

    assert numeric_doc["stage"] == "amflow_numeric"
    assert numeric_doc["backend"] == "amflow_cpp"
    assert numeric_doc["wolfram_free"] is True
    assert numeric_doc["msbar_factor_applied"] is True
    assert numeric_doc["target_max_eps_order"] == 3
    # Must satisfy FeynALL's Pydantic MasterIntegralsNumericSpec
    validated = MasterIntegralsNumericSpec.model_validate(numeric_doc)
    assert validated.integrals[0].id == "M1"

    # Direct compatibility with verifier.compare_numeric_files -> PASS to >30 digits with ZERO Mathematica!
    ws = tmp_path / "ws_bubble"
    (ws / "05_analytic").mkdir(parents=True)
    (ws / "05_numeric").mkdir(parents=True)
    analytic_path = ws / "05_analytic" / "master_integrals_analytic.json"
    numeric_path = ws / "05_numeric" / "master_integrals_numeric.json"
    analytic_path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "family_id": "bub1l",
                "integrals": [
                    {
                        "id": "M1",
                        "family_id": "bub1l",
                        "indices": [1, 1],
                        "eps_coefficients_mpmath_expr": {
                            "-1": "1",
                            "0": "2",
                            "1": "4 - pi**2 / 12",
                            "2": "8 - pi**2 / 6 - 7 * zeta(3) / 3",
                            "3": "16 - pi**2 / 3 - 14 * zeta(3) / 3 - 47 * pi**4 / 1440",
                        },
                    }
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    numeric_path.write_text(json.dumps(numeric_doc, indent=2), encoding="utf-8")

    report = compare_numeric_files(
        analytic_path,
        numeric_path,
        kin_point={"psq": "-1"},
        target_digits=30,
        workspace_dir=ws,
    )
    assert report["passed"] is True, json.dumps(report, indent=2)
    assert report["integrals"][0]["min_matching_digits"] >= 35.0


def test_convert_amflow_cpp_output_validation_and_bare_mode() -> None:
    raw_out = _bare_bubble_amflow_cli_output(max_order=2, dps=60)

    # Bare mode (apply_msbar_factor=False) preserves unshifted bare coefficients
    bare_doc = convert_amflow_cpp_output(
        raw_out,
        family_id="bub1l",
        kin_point={"psq": "-1"},
        loop_order=1,
        target_max_eps_order=1,
        apply_msbar_factor=False,
        goal_digits=30,
    )
    assert bare_doc["msbar_factor_applied"] is False
    with mpmath.workdps(50):
        c0 = mpmath.mpf(bare_doc["integrals"][0]["eps_coefficients"]["0"]["re"])
        assert abs(c0 - (2 - mpmath.euler)) < mpmath.mpf("1e-30")

    # Wrong mode
    with pytest.raises(ValueError, match="mode"):
        convert_amflow_cpp_output(
            {**raw_out, "mode": "bad_mode"},
            family_id="bub1l",
            kin_point={"psq": "-1"},
            loop_order=1,
            target_max_eps_order=1,
        )

    # Mismatched indices
    with pytest.raises(ValueError, match="indices mismatch"):
        convert_amflow_cpp_output(
            raw_out,
            family_id="bub1l",
            kin_point={"psq": "-1"},
            loop_order=1,
            target_max_eps_order=1,
            expected_indices=[[2, 1]],
        )

    # Insufficient eps coverage
    with pytest.raises(ValueError, match="Insufficient amflow_cli eps coverage"):
        convert_amflow_cpp_output(
            raw_out,
            family_id="bub1l",
            kin_point={"psq": "-1"},
            loop_order=1,
            target_max_eps_order=5,
        )


# ---------------------------------------------------------------------------
# 4. Template StrictUndefined rendering, py_compile, and mock amflow_cli E2E
# ---------------------------------------------------------------------------


def test_amflow_cpp_template_render_compile_and_mock_e2e(tmp_path: Path) -> None:
    ws = tmp_path / "ws_e2e"
    out_dir = ws / "05_numeric"
    ana_dir = ws / "05_analytic"
    out_dir.mkdir(parents=True)
    ana_dir.mkdir(parents=True)

    # Create mock amflow_cli executable that validates request.json and emits bare 1-loop bubble JSON
    mock_cli = tmp_path / "mock_amflow_cli"
    payload_json = json.dumps(_bare_bubble_amflow_cli_output(max_order=4, dps=80))
    mock_cli.write_text(
        f"""#!{sys.executable}
import json, sys
req_path = sys.argv[1]
with open(req_path, "r", encoding="utf-8") as fh:
    req = json.load(fh)
assert req["mode"] == "solve_integrals"
assert req["family"]["name"] == "bub1l"
assert req["family"]["prescription"] == [1]
assert req["family"]["cut"] == [0, 0]
assert req["eps_order"] == 5
assert req["integrals"] == [{{"indices": [1, 1]}}]
print("[amflow-cpp info] solving 1 integral...")
print({payload_json!r})
""",
        encoding="utf-8",
    )
    mock_cli.chmod(0o755)

    spec = build_amflow_cpp_spec(
        BUBBLE_FAMILY,
        [{"id": "M1", "indices": [1, 1]}],
        {"psq": -1},
        d0=4,
        goal_digits=35,
        target_max_eps_order=3,
        work_dir="./amflow_cpp_work",
        threads=2,
        apply_msbar_factor=True,
    )
    output_json = out_dir / "master_integrals_numeric.json"
    ctx = build_amflow_cpp_template_context(
        spec,
        output_json_path=output_json,
        request_json_path="amflow_cpp_request.json",
        amflow_cli=str(mock_cli),
    )
    assert set(ctx.keys()) == set(AMFLOW_CPP_TEMPLATE_CONTEXT_KEYS)

    # Renders under StrictUndefined cleanly
    rendered = render_template(AMFLOW_CPP_TEMPLATE_NAME, ctx)
    import ast as _ast

    tree = _ast.parse(rendered)
    imported_roots: set[str] = set()
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Import):
            for alias in node.names:
                imported_roots.add(alias.name.split(".")[0])
        elif isinstance(node, _ast.ImportFrom) and node.module:
            imported_roots.add(node.module.split(".")[0])
    assert "feynall_mcp" not in imported_roots  # standalone driver for remote SSH/Slurm clusters
    assert imported_roots <= (set(sys.stdlib_module_names) | {"mpmath"})

    driver_py = out_dir / "run_amflow_cpp_bub1l.py"
    driver_py.write_text(rendered, encoding="utf-8")
    py_compile.compile(str(driver_py), doraise=True)

    # 1. --check validates request JSON & binary without solving
    chk = subprocess.run([sys.executable, str(driver_py), "--check"], capture_output=True, text=True, check=False)
    assert chk.returncode == 0, chk.stdout + chk.stderr
    assert "--check OK" in chk.stdout
    assert (out_dir / "amflow_cpp_request.json").is_file()
    assert not output_json.exists()

    # 2. Full run invokes mock amflow_cli, applies exp(L*EulerGamma*eps), writes canonical JSON
    run = subprocess.run([sys.executable, str(driver_py)], capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
    assert output_json.is_file()

    emitted = json.loads(output_json.read_text(encoding="utf-8"))
    assert emitted["stage"] == "amflow_numeric"
    assert emitted["backend"] == "amflow_cpp"
    assert emitted["wolfram_free"] is True
    assert emitted["msbar_factor_applied"] is True
    MasterIntegralsNumericSpec.model_validate(emitted)

    # 3. Feed emitted JSON directly into compare_numeric_files -> PASS to >30 digits!
    analytic_path = ana_dir / "master_integrals_analytic.json"
    analytic_path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "family_id": "bub1l",
                "integrals": [
                    {
                        "id": "M1",
                        "family_id": "bub1l",
                        "indices": [1, 1],
                        "eps_coefficients_mpmath_expr": {
                            "-1": "1",
                            "0": "2",
                            "1": "4 - pi**2 / 12",
                            "2": "8 - pi**2 / 6 - 7 * zeta(3) / 3",
                            "3": "16 - pi**2 / 3 - 14 * zeta(3) / 3 - 47 * pi**4 / 1440",
                        },
                    }
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    rep = compare_numeric_files(analytic_path, output_json, kin_point={"psq": "-1"}, target_digits=30, workspace_dir=ws)
    assert rep["passed"] is True, json.dumps(rep, indent=2)
    assert rep["integrals"][0]["min_matching_digits"] >= 35.0

    # 4. Also verify direct compatibility with compare_amflow_pysecdec & export_calculation_report
    from feynall_mcp.pysecdec_aux import compare_amflow_pysecdec
    from feynall_mcp.verifier import export_calculation_report

    psd_mock = {
        "stage": "pysecdec_aux",
        "integrals": [
            {
                "id": "M1",
                "indices": [1, 1],
                "reason": "nolr",
                "status": "ok",
                "eps_coefficients": {
                    k: {**v, "re_err": "1e-6", "im_err": "1e-6"}
                    for k, v in emitted["integrals"][0]["eps_coefficients"].items()
                },
            }
        ],
    }
    assert compare_amflow_pysecdec(emitted, psd_mock)["verdict"] == "consistent"
    exported = export_calculation_report(ws, formats=("markdown",))
    assert exported["verification_status"] == "PASS"

    # 5. Missing binary fails cleanly on --check
    bad = subprocess.run(
        [sys.executable, str(driver_py), "--check", "--amflow-cli", str(tmp_path / "does_not_exist")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad.returncode != 0
    assert "missing or non-executable" in bad.stderr


def test_apply_msbar_factor_two_loop_cancellation_and_coverage_guard() -> None:
    """Verify exp(2*EulerGamma*eps) cancels exp(-2*EulerGamma*eps) to >40 digits and guards truncation."""
    with mpmath.workdps(70):
        c = -2 * mpmath.euler
        # Bare series = (1/eps^2) * exp(-2 * EulerGamma * eps)
        bare: dict[int, tuple[mpmath.mpf, mpmath.mpf]] = {}
        term = mpmath.mpf(1)
        for n in range(6):
            if n > 0:
                term = term * c / n
            bare[n - 2] = (term, mpmath.mpf(0))

        converted = apply_msbar_factor_to_series(bare, loop_order=2, max_order=2, dps=60)
        assert list(converted.keys()) == [-2, -1, 0, 1, 2]
        assert abs(converted[-2][0] - 1) < mpmath.mpf("1e-50")
        for k in (-1, 0, 1, 2):
            assert abs(converted[k][0]) < mpmath.mpf("1e-45")
            assert abs(converted[k][1]) < mpmath.mpf("1e-50")

    with pytest.raises(ValueError, match="only covers up to"):
        apply_msbar_factor_to_series({-1: (mpmath.mpf(1), mpmath.mpf(0))}, loop_order=1, max_order=1)


# ---------------------------------------------------------------------------
# 5. Runner dispatch tests (SSH, Slurm, WSL2)
# ---------------------------------------------------------------------------


def test_ssh_slurm_wsl2_amflow_cpp_dispatch(tmp_path: Path) -> None:
    default = "FEYNALL_AMFLOW_CPP_STAGING=remote python3 run_amflow_cpp.py"
    assert build_remote_tool_command("amflow_cpp", "run_amflow_cpp.py", {}, {}) == default
    assert _build_wsl_tool_cmd("amflow_cpp", "run_amflow_cpp.py", {}, {}) == default

    prof = {
        "tools": {
            "python": "/opt/feynall/bin/python3",
            "amflow_cli": "/opt/engines/amflow_cli",
            "kira": "/opt/bin/kira",
            "fermat": "/opt/bin/fer64",
        }
    }
    ssh_cmd = build_remote_tool_command("amflow_cpp", "run_amflow_cpp.py", prof, {})
    wsl_cmd = _build_wsl_tool_cmd("amflow_cpp", "run_amflow_cpp.py", prof, {})
    expected = (
        "FEYNALL_AMFLOW_CPP_STAGING=remote "
        "FEYNALL_AMFLOW_CLI=/opt/engines/amflow_cli "
        "FEYNALL_KIRA_EXECUTABLE=/opt/bin/kira "
        "FERMATPATH=/opt/bin/fer64 "
        "/opt/feynall/bin/python3 run_amflow_cpp.py"
    )
    assert ssh_cmd == expected
    assert wsl_cmd == expected

    # Existing Wolfram AMFlow dispatch remains intact
    assert build_remote_tool_command("amflow", "run_amflow.wl", {}, {}) == "wolframscript -file run_amflow.wl"
    assert _build_wsl_tool_cmd("amflow", "run_amflow.wl", {}, {}) == "wolframscript -file run_amflow.wl"

    # Slurm dry-run inherits SSH amflow_cpp command dispatch
    entry = tmp_path / "run_amflow_cpp.py"
    entry.write_text("print('ok')\n")
    slurm = SlurmRunner(
        {
            "type": "slurm",
            "host": "cluster.example.org",
            "scratch_root": "/scratch/feynall",
            "tools": {"python": "/opt/py/bin/python3", "amflow_cli": "/opt/amflow/bin/amflow_cli"},
            "slurm": {"partition": "compute", "cpus_per_task": 4, "mem": "16G", "time": "01:00:00"},
        }
    )
    sub = slurm.submit(
        job_id="job_nowl_1",
        stage="amflow_cpp",
        entry_path=entry,
        workspace_dir=tmp_path,
        stage_input_dir=tmp_path,
        dry_run=True,
    )
    assert sub.state == "DRY_RUN"
    assert "FEYNALL_AMFLOW_CPP_STAGING=remote" in sub.command_preview
    assert "FEYNALL_AMFLOW_CLI=/opt/amflow/bin/amflow_cli /opt/py/bin/python3 run_amflow_cpp.py" in sub.command_preview


@pytest.mark.skipif(os.name == "nt", reason="Uses a POSIX mock CLI and simulated Linux workers")
@pytest.mark.parametrize("worker", ["local", "ssh", "wsl2"])
def test_staged_cpp_job_refreshes_collected_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, worker: str,
) -> None:
    from feynall_mcp.runners.local import LocalRunner
    from feynall_mcp.templates import generate_stage_scripts

    ws = tmp_path / ("计算" if worker == "local" else "host")
    ws.mkdir()
    spec = ws / "family.json"
    spec.write_text(json.dumps(BUBBLE_FAMILY))
    # The generator has a different installation than the execution host.
    generator_cli = tmp_path / "generator-only" / "amflow_cli"
    monkeypatch.setenv("FEYNALL_AMFLOW_CLI", str(generator_cli))
    opts = {"numeric_point": {"psq": "-1"}, "precision_digits": 35, "target_max_eps_order": 3,
            "kira_executable": "relative tools/kira"}
    output = Path("master_integrals_numeric.json")
    request = Path("amflow_cpp_request_bub1l.json")
    target = tmp_path / "worker workspace"
    if worker == "wsl2":
        output = Path("results/custom.json")
        request = Path("requests/custom.json")
        opts.update(target_workspace_root=str(target), request_filename=str(request),
                    output_json_path=str(target / "05_numeric" / output))
    elif worker == "ssh":
        opts["work_dir"] = str(ws / "host scratch")
    generated = generate_stage_scripts(stage="amflow_cpp", workspace_dir=ws, spec_path=spec, options=opts)
    entry = Path(generated["entry_script_path"])
    assert str(generator_cli) not in entry.read_text()
    monkeypatch.delenv("FEYNALL_AMFLOW_CLI")
    monkeypatch.delenv("FEYNALL_STRICT_TRUSTED_PATHS", raising=False)
    engines = tmp_path / "worker engines"
    monkeypatch.setenv("FEYNALL_ENGINES_ROOT", str(engines))
    cli = engines / "amflow-cpp/bin/amflow_cli"
    cli.parent.mkdir(parents=True)
    payload = json.dumps(_bare_bubble_amflow_cli_output(max_order=4, dps=45))
    cli.write_text(
        f"#!{sys.executable}\nimport json, sys\nfrom pathlib import Path\n"
        "req = Path(sys.argv[1])\nassert req.parent == Path(json.loads(req.read_text())['work_dir'])\n"
        f"print({payload!r})\n"
    )
    cli.chmod(0o755)
    helper = entry.parent / opts["kira_executable"]
    helper.parent.mkdir()
    helper.write_text("#!/bin/sh\nexit 1\n")
    helper.chmod(0o755)
    # Simulate a previous result, fetched output tree and stale logs.
    old = entry.parent / output
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text('{"prior_run":true}')
    for path in ("outputs/old-job/master_integrals_numeric.json", "logs/old.log"):
        prior = entry.parent / path
        prior.parent.mkdir(parents=True, exist_ok=True)
        prior.write_text("prior run")

    if worker == "local":
        runner = LocalRunner({"type": "local", "ascii_scratch_root": str(tmp_path / "scratch")})
        submission = runner.submit(
            job_id="cpp_stage", stage="amflow_cpp", entry_path=entry, workspace_dir=ws,
            stage_input_dir=entry.parent, resources={"timeout_sec": 20},
        )
        job = {**asdict(submission), "stage": "amflow_cpp"}
        deadline = time.monotonic() + 25
        while (status := runner.poll_status(job)).state in ("RUNNING", "QUEUED") and time.monotonic() < deadline:
            time.sleep(0.05)
        assert status.state == "SUCCEEDED", status
        work = Path(submission.staged_dir) / "work"
        collected = tmp_path / "fetched"
        assert runner.fetch_outputs(job, collected).checksums_ok
        assert old.read_bytes() == (collected / output).read_bytes()
    else:
        work = tmp_path / "remote" / "job" / "work"
        _, archive = prepare_stage_inputs("job", entry, entry.parent, {})
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tf:
            assert set(tf.getnames()) == {entry.name, opts["kira_executable"]}
            tf.extractall(work, filter="data")
        builder = build_remote_tool_command if worker == "ssh" else _build_wsl_tool_cmd
        command = builder("amflow_cpp", entry.name, {"tools": {"python": sys.executable}}, {})
        result = subprocess.run(["env", *shlex.split(command)], cwd=work, text=True, capture_output=True, timeout=20)
        assert result.returncode == 0, result.stderr
        collected = work  # SSH, Slurm and WSL tar only work/ when fetching outputs.
        assert json.loads(old.read_text()) == {"prior_run": True}
        if worker == "wsl2":
            for path in (output, request):
                assert (target / "05_numeric" / path).read_bytes() == (collected / path).read_bytes()
        else:
            assert not (ws / "host scratch").exists()
            # A failed resubmission cannot return an earlier successful result.
            failed = tmp_path / "remote" / "retry" / "work"
            _, retry = prepare_stage_inputs("retry", entry, entry.parent, {})
            with tarfile.open(fileobj=io.BytesIO(retry), mode="r:gz") as tf:
                tf.extractall(failed, filter="data")
            result = subprocess.run(
                ["env", *shlex.split(command)], cwd=failed, capture_output=True, timeout=20,
                env={**os.environ, "FEYNALL_AMFLOW_CLI": str(tmp_path / "unavailable")},
            )
            assert result.returncode != 0 and not list(failed.rglob(output.name))
            assert not list(failed.rglob("*.log"))

    assert not (work / "logs").exists() and not (work / "outputs").exists()
    assert (work / opts["kira_executable"]).read_bytes() == helper.read_bytes()
    assert json.loads((collected / output).read_text())["backend"] == "amflow_cpp"
    assert Path(json.loads((collected / request).read_text())["work_dir"]).parent.parent == work


def test_cpp_target_workspace_normalizes_and_protects_paths(tmp_path: Path) -> None:
    from feynall_mcp.templates import generate_stage_scripts

    source = tmp_path / "f.json"
    source.write_text(json.dumps(BUBBLE_FAMILY))

    def generate(**opts):
        return generate_stage_scripts(
            stage="amflow_cpp", workspace_dir=tmp_path, spec_path=source,
            options={"numeric_point": {"psq": "-1"}, "target_workspace_root": "/worker/ws", **opts},
        )

    for dest in ("/worker/ws/f.json", "/worker/ws/stage/../f.json", "../f.json",
                 "run_amflow_cpp_bub1l.py", "amflow_cpp_request_bub1l.json", "/worker/elsewhere/out.json"):
        with pytest.raises(ValueError, match="output"):
            generate(output_json_path=dest)
    assert generate(output_json_path="extra/../new.json")["output_json_path"] == "/worker/ws/05_numeric/new.json"
    generated = generate(target_workspace_root=str(tmp_path / "target"), amflow_cli=sys.executable)
    for flag in ("--request-out", "--output"):
        result = subprocess.run(
            [sys.executable, generated["entry_script_path"], "--check", flag, str(source)],
            capture_output=True, text=True, timeout=20,
        )
        assert result.returncode != 0 and "paths must differ" in result.stderr
    assert json.loads(source.read_text()) == BUBBLE_FAMILY


def test_cpp_staging_disambiguates_names_and_limits_tool_files(tmp_path: Path) -> None:
    from feynall_mcp.templates import generate_stage_scripts

    source = tmp_path / "family.json"
    source.write_text(json.dumps(BUBBLE_FAMILY))
    generated = generate_stage_scripts(
        stage="amflow_cpp", workspace_dir=tmp_path, spec_path=source,
        options={"numeric_point": {"psq": "-1"}, "amflow_cli": sys.executable,
                 "request_filename": "download.json", "output_json_path": "06_report/download.json"},
    )
    entry = Path(generated["entry_script_path"])
    worker = tmp_path / "worker"
    worker.mkdir()
    driver = worker / entry.name
    shutil.copy2(entry, driver)
    result = subprocess.run(
        [sys.executable, str(driver), "--check"], capture_output=True, text=True, timeout=20,
        env={**os.environ, "FEYNALL_AMFLOW_CPP_STAGING": "remote"},
    )
    assert result.returncode == 0, result.stderr
    assert (worker / "download.json").is_file()
    with pytest.raises(ValueError, match="inside the staged driver"):
        prepare_stage_inputs("job", entry, entry.parent, {"kira": "../sibling"})
    if os.name != "nt":
        (entry.parent / "helper").symlink_to(sys.executable)
        with pytest.raises(ValueError, match="outside the staged driver"):
            prepare_stage_inputs("job", entry, entry.parent, {"kira": "./helper"})
    # Handwritten drivers can still depend on adjacent data files.
    driver.write_text("print('custom')\n")
    _, archive = prepare_stage_inputs("job", driver, worker, {})
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tf:
        assert "download.json" in tf.getnames()


def test_cpp_private_work_directory_and_driver_overrides(tmp_path: Path) -> None:
    from feynall_mcp.templates import generate_stage_scripts

    source = tmp_path / "input.json"
    source.write_text(json.dumps(BUBBLE_FAMILY))
    opts = {"numeric_point": {"psq": "-1"}, "amflow_cli": sys.executable}
    kwargs = {"stage": "amflow_cpp", "workspace_dir": tmp_path, "spec_path": source}
    with pytest.raises(ValueError, match="work_dir"):
        generate_stage_scripts(**kwargs, options={**opts, "work_dir": "~/scratch"})
    generated = generate_stage_scripts(**kwargs, options={**opts, "work_dir": "scratch"})
    driver = Path(generated["entry_script_path"])
    original = driver.read_bytes()

    def check(*args):
        return subprocess.run([sys.executable, str(driver), "--check", *args], capture_output=True, text=True, timeout=20)

    for args in (("--output", driver), ("--request-out", driver), ("--request-out", source),
                 ("--output", "a.json", "--request-out", "./a.json")):
        rejected = check(*args)
        assert rejected.returncode != 0 and "paths must differ" in rejected.stderr
    assert driver.read_bytes() == original and json.loads(source.read_text()) == BUBBLE_FAMILY
    directories = set()
    for name in ("first.json", "second.json"):
        checked = check("--request-out", name)
        assert checked.returncode == 0, checked.stderr
        directory = Path(json.loads((driver.parent / name).read_text())["work_dir"])
        assert directory.is_dir() and directory.parent == driver.parent / "scratch"
        directories.add(directory)
    assert len(directories) == 2


# ---------------------------------------------------------------------------
# 6. setup_deps.sh syntax, opt-in dry-run, and hermetic build test
# ---------------------------------------------------------------------------


def test_setup_deps_nowolfram_syntax_and_strict_opt_in_dry_run() -> None:
    syn = subprocess.run(["bash", "-n", str(SETUP_SH)], capture_output=True, text=True, check=False)
    assert syn.returncode == 0, f"bash -n failed: {syn.stderr}"

    # Opt-in --with-nowolfram --dry-run prints amflow_cli, fflowcli, and Kira + Fermat requirement
    res = subprocess.run(
        ["bash", str(SETUP_SH), "--profile", "minimal", "--with-nowolfram", "--dry-run"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "amflow-cpp (amflow_cli)" in res.stdout
    assert "blade-cli (fflowcli)" in res.stdout
    assert "Kira" in res.stdout and "Fermat" in res.stdout
    if "amflow-cpp (amflow_cli): found at" in res.stdout:
        assert "would clone https://github.com/chang18/amflow-cpp" not in res.stdout
    else:
        assert "-DAMFLOW_BUILD_DRIVER=ON" in res.stdout

    # Strictly opt-in: default profiles (minimal/full) must NOT include nowolfram without flag
    for profile in ("minimal", "full"):
        plain = subprocess.run(
            ["bash", str(SETUP_SH), "--profile", profile, "--dry-run"],
            capture_output=True,
            text=True,
            check=True,
        )
        assert "amflow-cpp (amflow_cli)" not in plain.stdout
        assert "blade-cli (fflowcli)" not in plain.stdout


def test_setup_deps_nowolfram_hermetic_build_install(tmp_path: Path) -> None:
    if platform.system() != "Linux":
        pytest.skip("Hermetic POSIX sandbox test runs on Linux hosts")

    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    for tool in (
        "bash", "sh", "cat", "cp", "cut", "dirname", "basename", "env", "grep",
        "ln", "mkdir", "mktemp", "mv", "rm", "sed", "tr", "chmod", "touch", "head", "tail",
        "true", "false", "id", "nproc", "find", "sort", "test", "[", "awk", "uname",
    ):
        found = shutil.which(tool)
        if found:
            os.symlink(found, fakebin / tool)

    fake_home = tmp_path / "home"
    fake_home.mkdir()
    engines_dir = tmp_path / "engines"
    src_dir = tmp_path / "src"
    git_log = tmp_path / "git.log"
    cmake_log = tmp_path / "cmake.log"

    def _mk(name: str, body: str) -> None:
        p = fakebin / name
        p.write_text(body, encoding="utf-8")
        p.chmod(0o755)

    _mk("uv", "#!/usr/bin/env bash\nexit 0\n")
    _mk("g++", "#!/usr/bin/env bash\nexit 0\n")
    _mk(
        "git",
        f"""#!/usr/bin/env bash
printf "%s\\n" "$*" >> "{git_log}"
if [[ "$1" == "clone" ]]; then
  dst="${{@: -1}}"
  mkdir -p "${{dst}}/.git"
  exit 0
fi
exit 0
""",
    )
    _mk(
        "cmake",
        f"""#!/usr/bin/env bash
printf "%s\\n" "$*" >> "{cmake_log}"
if [[ "$1" == "--build" ]]; then
  mkdir -p "$2"
  printf "#!/usr/bin/env bash\\nexit 0\\n" > "$2/amflow_cli"
  chmod +x "$2/amflow_cli"
elif [[ "$1" == "--install" ]]; then
  mkdir -p "$2/stage/bin"
  cp "$2/amflow_cli" "$2/stage/bin/amflow_cli"
fi
exit 0
""",
    )

    env = {
        "HOME": str(fake_home),
        "PATH": str(fakebin),
        "FEYNALL_ENGINES_DIR": str(engines_dir),
        "FEYNALL_SRC_DIR": str(src_dir),
        "FEYNALL_AMFLOW_CPP_REPO": "https://example.invalid/custom/amflow-cpp.git",
    }
    res = subprocess.run(
        ["bash", str(SETUP_SH), "--profile", "minimal", "--with-nowolfram", "--yes"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    installed_bin = engines_dir / "amflow-cpp" / "bin" / "amflow_cli"
    assert installed_bin.is_file() and os.access(installed_bin, os.X_OK)
    assert (fake_home / ".feynall" / "bin" / "amflow_cli").is_symlink()
    assert f"[OK  ] amflow-cpp ({installed_bin}" in res.stdout
    assert "[SKIP] amflow-cpp runtime requires Kira" in res.stdout
    assert "https://example.invalid/custom/amflow-cpp.git" in git_log.read_text(encoding="utf-8")
    assert "-DAMFLOW_BUILD_DRIVER=ON" in cmake_log.read_text(encoding="utf-8")
    assert "-DAMFLOW_BUILD_TESTS=OFF" in cmake_log.read_text(encoding="utf-8")

    # A second installation must not delete an unrelated non-git directory.
    other = tmp_path / "unmanaged" / "amflow-cpp"
    other.mkdir(parents=True)
    marker = other / "keep.txt"
    marker.write_text("user files", encoding="utf-8")
    clean_home = tmp_path / "other_home"
    clean_home.mkdir()
    second = subprocess.run(
        res.args, env={**env, "HOME": str(clean_home), "FEYNALL_SRC_DIR": str(other.parent),
                       "FEYNALL_ENGINES_DIR": str(tmp_path / "other_engines")},
        capture_output=True, text=True, check=False,
    )
    assert "Refusing to replace" in second.stderr
    assert marker.read_text(encoding="utf-8") == "user files"


def test_generate_script_stage_amflow_cpp_and_doctor_probes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from feynall_mcp import doctor, server

    ws = tmp_path / "ws_nowl_gen"
    (ws / "03_amplitude").mkdir(parents=True)
    spec_file = ws / "03_amplitude" / "family.json"
    spec_file.write_text(
        json.dumps(
            {
                "family_id": "bub1l",
                "loops": ["k1"],
                "external_momenta": ["p"],
                "kinematics_wl": ["p^2 -> psq"],
                "mass_dimensions": {"psq": 2},
                "propagators_wl": ["k1^2", "(k1 - p)^2"],
                "feynman_prescriptions": [1],
                "cut_vector": [0, 0],
            }
        ),
        encoding="utf-8",
    )

    fake_cli = tmp_path / "bin" / "amflow_cli"
    fake_blade = tmp_path / "bin" / "fflowcli"
    fake_cli.parent.mkdir(parents=True)
    fake_cli.write_text(
        f"#!{sys.executable}\nimport json, sys\n"
        "assert json.load(open(sys.argv[1]))['mode'] == 'amflow'\n"
        "print(json.dumps({'mode':'amflow', 'result':[{'re':'42.0', 'im':'0'}]}))\n",
        encoding="utf-8",
    )
    fake_blade.write_text("#!/usr/bin/env bash\necho 'nprimes 2048'\necho 'prime 0 9223372036854775783'\nexit 0\n", encoding="utf-8")
    fake_cli.chmod(0o755)
    fake_blade.chmod(0o755)

    gen = server.generate_script(
        stage="amflow_cpp",
        workspace_dir=str(ws),
        spec_path=str(spec_file),
        options={
            "numeric_point": {"psq": "-1"},
            "precision_digits": 30,
            "target_max_eps_order": 2,
            "amflow_cli": str(fake_cli),
        },
    )
    assert gen["stage"] == "amflow_cpp"
    assert gen["wolfram_free"] is True
    assert gen["eps_order"] == 4
    driver_path = Path(gen["entry_script_path"])
    req_path = Path(gen["request_json_path"])
    assert driver_path.is_file() and req_path.is_file()
    chk = subprocess.run([sys.executable, str(driver_path), "--check"], capture_output=True, text=True, check=False)
    assert chk.returncode == 0, chk.stdout + chk.stderr

    # Doctor quick (zero subprocesses) & verify (--help probe)
    monkeypatch.setenv("FEYNALL_AMFLOW_CLI", str(fake_cli))
    monkeypatch.setenv("FEYNALL_BLADE_CLI", str(fake_blade))
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    calls: list[list[str]] = []
    real_run = doctor.subprocess.run

    def spy(argv, *a, **kw):
        calls.append(list(argv) if isinstance(argv, (list, tuple)) else [str(argv)])
        return real_run(argv, *a, **kw)

    monkeypatch.setattr(doctor.subprocess, "run", spy)
    q = doctor._probe_nowolfram_tools("quick")
    assert calls == []
    assert q["amflow_cli"]["status"] == "ok" and q["amflow_cli"]["optional"] is True
    assert q["blade_cli"]["status"] == "ok" and q["blade_cli"]["optional"] is True

    v = doctor._probe_nowolfram_tools("verify")
    assert v["amflow_cli"]["functional_probe"]["verified"] is True
    assert v["blade_cli"]["functional_probe"]["verified"] is True



def test_native_arb_round_trip_and_uncertain_result_does_not_verify(tmp_path: Path) -> None:
    # Representative arb_get_str output from amflow_cli, including a zero-centred ball.
    raw = {
        "mode": "solve_integrals", "options": {"d0": "4"},
        "result": [{
            "integral": {"family": "bubble", "indices": [1, 1]}, "leading_order": -1,
            "coefficients": [
                {"order": -1, "value": {"re": "[1.00000000000000000000000000000 +/- 3e-35]", "im": "0"}},
                {"order": 0, "value": {"re": "[1.42278433509846713939348790992 +/- 2.41e-30]",
                                       "im": "[+/- 2.0e-21]"}},
            ],
        }],
    }
    kwargs = dict(family_id="bubble", kin_point={"s": "-1"}, loop_order=1, target_max_eps_order=0)
    out = convert_amflow_cpp_output(raw, **kwargs)
    assert out["requested_precision_digits"] == 30
    assert 19 <= out["precision_digits"] <= 21
    n = tmp_path / "numeric.json"
    a = tmp_path / "analytic.json"
    n.write_text(json.dumps(out))
    a.write_text(json.dumps({"integrals": [{
        "id": "M1", "family_id": "bubble", "indices": [1, 1],
        "eps_coefficients_mpmath_expr": {"-1": "1", "0": "2"},
    }]}))
    assert compare_numeric_files(a, n, target_digits=18)["passed"]
    assert not compare_numeric_files(a, n, target_digits=24)["passed"]
    out["integrals"][0]["eps_absolute_uncertainty"].pop("0")
    n.write_text(json.dumps(out))
    assert not compare_numeric_files(a, n, target_digits=18)["passed"]
    raw["result"][0]["coefficients"][1]["value"]["im"] = "[0 +/- -1]"
    with pytest.raises(ValueError, match="interval"):
        convert_amflow_cpp_output(raw, **kwargs)


@pytest.mark.parametrize("change", ["gap", "leading", "family", "dimension", "indices"])
def test_native_output_requires_consistent_metadata_and_all_coefficients(change: str) -> None:
    raw = {
        "mode": "solve_integrals", "options": {"d0": 4},
        "result": [{
            "integral": {"family": "bubble", "indices": [1, 1]},
            "leading_order": -1,
            "coefficients": [{"order": i, "value": {"re": "1", "im": "0"}} for i in range(-1, 2)],
        }],
    }
    row = raw["result"][0]
    if change == "gap":
        row["coefficients"].pop(1)
    elif change == "leading":
        row["leading_order"] = -2
    elif change == "family":
        row["integral"].pop("family")
    elif change == "dimension":
        raw["options"]["d0"] = "2"
    else:
        row["integral"]["indices"] = [True, 1]
    with pytest.raises(ValueError):
        convert_amflow_cpp_output(
            raw, family_id="bubble", kin_point={"s": "-1"}, loop_order=1,
            target_max_eps_order=1, expected_indices=[[1, 1]],
        )


def test_cpp_generation_preserves_target_ids_rejects_missing_values_and_unsafe_work(tmp_path: Path) -> None:
    from feynall_mcp.templates import generate_stage_scripts

    source = tmp_path / "spec.json"
    source.write_text(json.dumps({**BUBBLE_FAMILY, "mass_dimensions": {"psq": 2}}))
    options = {"numeric_point": {"psq": "-0.125"}, "integrals": [{"id": "my_master", "indices": [1, 1]}]}

    def generate(opts):
        return generate_stage_scripts(stage="amflow_cpp", workspace_dir=tmp_path, spec_path=source, options=opts)

    files = generate(options)
    assert "my_master" in Path(files["entry_script_path"]).read_text()
    req = json.loads(Path(files["request_json_path"]).read_text())
    assert req["amf_options"]["blackbox"]["numeric_values"] == {"psq": "-1/8"}
    for extra in ({"integrals": [{"family_id": "other", "indices": [1, 1]}]}, {"numeric_point": {}},
                  {"goal_digits": 12.5}, {"working_pre": 100.5}, {"threads": True},
                  {"apply_msbar_factor": "false"}, {"work_dir": "../../outside"},
                  {"output_filename": "collision", "request_filename": "collision"}):
        with pytest.raises((ValueError, PermissionError)):
            generate({**options, **extra})


@pytest.mark.parametrize("variable", ["FEYNALL_KIRA_EXECUTABLE", "FERMATPATH"])
def test_local_cpp_profile_and_strict_secondary_executables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variable: str,
) -> None:
    from feynall_mcp.runners.local import auto_extras_env, build_stage_command_argv

    tools = {"amflow_cli": "/opt/cli", "kira": "/opt/kira", "fermat": "/opt/fer64", "python": "/opt/python"}
    assert auto_extras_env(tools, "", stage="amflow_cpp") == {
        "FEYNALL_AMFLOW_CLI": "/opt/cli", "FEYNALL_KIRA_EXECUTABLE": "/opt/kira", "FERMATPATH": "/opt/fer64",
    }
    assert build_stage_command_argv("amflow_cpp", Path("run.py"), {"tools": tools}) == ["/opt/python", "run.py"]
    untrusted = tmp_path / "local_command"
    if variable == "FERMATPATH" and os.name != "nt":
        # A workspace link is untrusted even if it points to a trusted binary.
        untrusted.symlink_to(sys.executable)
    else:
        untrusted.write_text("#!/bin/sh\nexit 0\n")
        untrusted.chmod(0o755)
    script = tmp_path / "run.py"
    ctx = build_amflow_cpp_template_context(
        build_amflow_cpp_spec(BUBBLE_FAMILY, [[1, 1]], {"psq": "-1"}),
        output_json_path=tmp_path / "n.json", amflow_cli=sys.executable,
    )
    script.write_text(render_template(AMFLOW_CPP_TEMPLATE_NAME, ctx))
    monkeypatch.setenv("FEYNALL_STRICT_TRUSTED_PATHS", "1")
    monkeypatch.setenv("FEYNALL_JOB_WORKSPACE", str(tmp_path))
    monkeypatch.setenv(variable, str(untrusted))
    proc = subprocess.run([sys.executable, str(script), "--check"], text=True, capture_output=True)
    assert proc.returncode != 0 and "untrusted executable" in proc.stderr


@pytest.mark.skipif(os.name == "nt", reason="uses Unix worker symlinks")
@pytest.mark.parametrize("source", ["environment", "configured", "discovery"])
def test_cpp_resolves_fermat_chain_on_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str,
) -> None:
    """Fermat 6.5 looks for BACKWARD beside the first symlink target."""
    from feynall_mcp.templates import generate_stage_scripts

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("FEYNALL_STRICT_TRUSTED_PATHS", raising=False)
    family = tmp_path / "bubble.json"
    family.write_text(json.dumps(BUBBLE_FAMILY))
    link = tmp_path / (".feynall" if source == "discovery" else source) / "bin/fer64"
    options = {
        "numeric_point": {"psq": "-1"}, "amflow_cli": sys.executable,
        "kira_executable": sys.executable,
    }
    if source == "configured":
        options["fermat_executable"] = str(link)
    script = generate_stage_scripts(
        stage="amflow_cpp", workspace_dir=tmp_path, spec_path=family, options=options,
    )

    # Only the worker can see the installation. Follow both a relative and an absolute link.
    actual = tmp_path / "Fermat installation/fer64"
    actual.parent.mkdir()
    actual.write_text("#!/bin/sh\nexit 1\n")
    actual.chmod(0o755)
    link.parent.mkdir(parents=True)
    (link.parent.parent / "fer64").symlink_to(actual)
    link.symlink_to("../fer64")
    if source == "environment":
        monkeypatch.setenv("FERMATPATH", str(link))
    proc = subprocess.run(
        [sys.executable, script["entry_script_path"], "--check"],
        cwd=tmp_path, capture_output=True, text=True, timeout=15,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    request = json.loads(Path(script["request_json_path"]).read_text())
    assert request["amf_options"]["blackbox"]["fermat_executable"] == str(actual.resolve())
    assert not Path(script["output_json_path"]).exists()


@pytest.mark.skipif(not os.getenv("FEYNALL_TEST_AMFLOW_CLI"), reason="requires native amflow_cli")
def test_live_amflow_cpp_bubble_with_analytic_ibp_tables(tmp_path: Path) -> None:
    """Exercise the real C++ CLI and ODE, fitting and normalization, with analytic IBP fixtures."""
    from feynall_mcp.doctor import _probe_amflow_cli
    from feynall_mcp.templates import generate_stage_scripts

    cli = os.environ["FEYNALL_TEST_AMFLOW_CLI"]
    assert _probe_amflow_cli(cli)[0]
    fixture = tmp_path / "analytic_ibp"
    fixture.write_text(f"#!{sys.executable}\n" + (REPO_ROOT / "tests" / "support" / "bubble_ibp.py").read_text())
    fixture.chmod(0o755)
    source = tmp_path / "bubble.json"
    source.write_text(json.dumps({**BUBBLE_FAMILY, "family_id": "bubble"}))
    result = generate_stage_scripts(
        stage="amflow_cpp", workspace_dir=tmp_path, spec_path=source,
        options={"amflow_cli": cli, "kira_executable": str(fixture), "numeric_point": {"psq": "-1"},
                 "precision_digits": 25, "target_max_eps_order": 2, "threads": 1},
    )
    proc = subprocess.run(
        [sys.executable, result["entry_script_path"]], cwd=tmp_path,
        capture_output=True, text=True, check=False, timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    analytic = tmp_path / "analytic.json"
    analytic.write_text(json.dumps({"integrals": [{
        "id": "M1", "family_id": "bubble", "indices": [1, 1],
        "eps_coefficients_mpmath_expr": {
            "-1": "1", "0": "2", "1": "4 - pi**2 / 12", "2": "8 - pi**2 / 6 - 7*zeta(3)/3",
        },
    }]}))
    check = compare_numeric_files(analytic, result["output_json_path"], target_digits=24)
    assert check["passed"], check


@pytest.mark.parametrize(("system", "machine", "folder"), [("Darwin", "arm64", "apple-silicon"), ("Linux", "x86_64", "linux")])
def test_blade_cli_in_platform_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, system, machine, folder) -> None:
    from feynall_mcp import doctor

    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(platform, "system", lambda: system)
    monkeypatch.setattr(platform, "machine", lambda: machine)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    exe = tmp_path / ".feynall" / "engines" / "blade" / folder / "blade" / "bin" / "fflowcli"
    exe.parent.mkdir(parents=True)
    exe.write_text('#!/bin/sh\n[ "$*" = "primes 0" ] || exit 1\necho "prime 0 9223372036854775783"\n')
    exe.chmod(0o755)
    assert resolve_blade_cli() == str(exe)
    assert doctor._probe_nowolfram_tools("verify")["blade_cli"]["functional_probe"]["verified"]
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    assert resolve_blade_cli() is None
