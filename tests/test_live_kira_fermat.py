"""Opt-in reduction with the installed AMFlow.cpp, Kira and Fermat executables."""

import json
import os
import time
from pathlib import Path

import pytest

from feynall_mcp import server
from feynall_mcp.schemas import MasterIntegralsNumericSpec
from feynall_mcp.verifier import compare_numeric_files

pytestmark = pytest.mark.skipif(
    os.getenv("FEYNALL_LIVE_KIRA_FERMAT") != "1", reason="requires amflow_cli, Kira and Fermat",
)


@pytest.fixture
def worker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("FEYNALL_PLUGIN_ROOT", str(Path(__file__).resolve().parents[1] / "plugins/feynall"))
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    if os.getenv("FEYNALL_TEST_AMFLOW_CLI"):
        monkeypatch.setenv("FEYNALL_AMFLOW_CLI", os.environ["FEYNALL_TEST_AMFLOW_CLI"])
    ws = tmp_path / "staged calculation"
    ws.mkdir()
    return ws


def _check_reduction(
    ws: Path, name: str, loops: list[str], propagators: list[str],
    expected: dict[tuple[int, ...], dict[str, str]],
) -> None:
    family = ws / f"{name}.json"
    family.write_text(json.dumps({
        "family_id": name, "loops": loops, "external_momenta": ["p"],
        "kinematics_wl": ["CenterDot[p, p] -> s"], "mass_dimensions": {"s": 2},
        "propagators_wl": propagators, "feynman_prescriptions": [1] * len(loops),
        "cut_vector": [0] * len(propagators),
    }))
    targets = [{"id": f"M{i}", "indices": list(indices)} for i, indices in enumerate(expected, 1)]
    generated = server.generate_script("amflow_cpp", str(ws), str(family), {
        "numeric_point": {"s": "-1"}, "integrals": targets, "precision_digits": 25,
        "target_max_eps_order": 2, "threads": 1,
    })
    job = server.submit_job(
        str(ws), "amflow_cpp", generated["entry_script_path"], profile="local",
        resources={"stage_inputs": True, "threads": 1, "timeout_sec": 180},
    )
    jid = job["job_id"]
    deadline = time.monotonic() + 200
    while time.monotonic() < deadline:
        status = server.job_status(str(ws), jid, wait_seconds=10)
        if status["state"] not in {"RUNNING", "QUEUED"}:
            break
    else:
        server.job_cancel(str(ws), jid)
        pytest.fail(f"Native reduction timed out for {jid}")
    assert status["state"] == "SUCCEEDED", server.job_logs(str(ws), jid, stream="stderr")
    fetched = server.job_fetch_outputs(str(ws), jid)
    assert fetched["checksums_ok"]
    dest = Path(fetched["dest_dir"])

    # Inspect this job's IBP output. The first target is the master for each family.
    request = json.loads((dest / f"amflow_cpp_request_{name}.json").read_text())
    blackbox = request["amf_options"]["blackbox"]
    assert blackbox["kira_executable"] and blackbox["fermat_executable"]
    tables = list(dest.rglob(f"reduce/target_reduce/results/{name}/kira_target.m"))
    assert len(tables) == 1
    log = (tables[0].parents[2] / "kira.log").read_text()
    assert blackbox["fermat_executable"] in log and "unreduced integrals: 0" in log
    rules = "".join(tables[0].read_text().split())
    master, *raised = [f"{name}[{','.join(map(str, indices))}]" for indices in expected]
    assert master in rules
    for integral in raised:
        assert integral + "->" in rules

    analytic = ws / "analytic.json"
    analytic.write_text(json.dumps({"kin_point": {"s": "-1"}, "integrals": [
        {**target, "family_id": name, "eps_coefficients_mpmath_expr": series}
        for target, series in zip(targets, expected.values(), strict=True)
    ]}))
    numeric = dest / "master_integrals_numeric.json"
    result = MasterIntegralsNumericSpec.model_validate_json(numeric.read_bytes())
    assert result.tool == "amflow-cpp" and len(result.integrals) == len(expected)
    check = compare_numeric_files(analytic, numeric, target_digits=25)
    assert check["passed"], check


def test_live_amflow_cpp_bubble(worker: Path) -> None:
    # At p^2 = -1 the ratios are 1 - 2 eps and -eps (1 - 2 eps).
    _check_reduction(worker, "bubble", ["l"], ["l^2", "(l - p)^2"], {
        (1, 1): {"-1": "1", "0": "2", "1": "4 - pi**2/12", "2": "8 - pi**2/6 - 7*zeta(3)/3"},
        (2, 1): {"-1": "1", "0": "0", "1": "-pi**2/12", "2": "-7*zeta(3)/3"},
        (3, 1): {"0": "-1", "1": "0", "2": "pi**2/12"},
    })


def test_live_amflow_cpp_sunrise(worker: Path) -> None:
    # With A = a+b+c the normalized massless integral at p^2 = -1 is
    # (-1)^A exp(2 gamma_E eps) Gamma(A-d) / Gamma(3d/2-A)
    # times the product of Gamma(d/2-i)/Gamma(i) for i in (a,b,c).
    # Raising the first power introduces a second pole via 1/(d-4).
    props = ["l1^2", "l2^2", "(l1 + l2 - p)^2", "(l1 + p)^2", "(l2 + p)^2"]
    _check_reduction(worker, "sunrise", ["l1", "l2"], props, {
        (1, 1, 1, 0, 0): {
            "-1": "1/4", "0": "13/8", "1": "115/16 - pi**2/24",
            "2": "865/32 - 13*pi**2/48 - 8*zeta(3)/3",
        },
        (2, 1, 1, 0, 0): {
            "-2": "-1/2", "-1": "-3/2", "0": "-9/2 + pi**2/12",
            "1": "-27/2 + pi**2/4 + 16*zeta(3)/3",
            "2": "-81/2 + 3*pi**2/4 + 16*zeta(3) + 19*pi**4/240",
        },
    })
