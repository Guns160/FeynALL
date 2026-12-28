"""覆盖计算、验证和导出之间的边界；不连接集群或启动真实求解器。"""

import json
from pathlib import Path
import shutil
import subprocess

import pytest

from feynall_mcp import server
from feynall_mcp.accel.pak_canon import canonicalize_family_integrals, parse_scalar_expr
from feynall_mcp.accel.polymake_daemon import PolymakeWorkerPool, TropicalFanCache
from feynall_mcp.conventions import choose_amflow_recursion_mode, detect_kinematic_region
from feynall_mcp.doctor import _valid_kira_tadpoles
from feynall_mcp.templates import generate_stage_scripts
from feynall_mcp.verifier import compare_numeric_files, export_calculation_report


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FEYNALL_PLUGIN_ROOT", str(Path(__file__).resolve().parents[1] / "plugins/feynall"))


def test_no_simulation_or_shared_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _: None)
    with pytest.raises(FileNotFoundError):
        PolymakeWorkerPool()
    db = tmp_path / "cache.sqlite"
    TropicalFanCache(db).put("test", "legacy", 0)
    mock = PolymakeWorkerPool(backend="perl_mock", cache_db=db)
    mock.cache.put("test", "mock", 0)
    real = PolymakeWorkerPool(backend="polymake", polymake_bin="unused", cache_db=db)
    assert real.cache.get("test") is None
    assert mock.cache.get("test") == "mock" and TropicalFanCache(db).get("test") == "legacy"


def test_profile_layers(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    server.profile_manage("upsert", "batch", profile_config={"type": "slurm", "host": "test"}, workspace_dir=str(a))
    server.profile_manage("set_routing", stage_routing={"amflow": "batch"}, workspace_dir=str(a))
    server.profile_manage("upsert", "other", profile_config={"type": "local"}, workspace_dir=str(a), scope="global")
    assert server.profile_manage("list", workspace_dir=str(a))["active_routing"]["amflow"] == "batch"
    other = server.profile_manage("list", workspace_dir=str(b))
    assert other["active_routing"]["amflow"] == "local" and "batch" not in other["profiles"]
    assert "other" in other["profiles"]
    for action in ("set_routing", "upsert"):
        with pytest.raises(ValueError, match="workspace_dir"):
            server.profile_manage(action)


def test_exact_kira_rules():
    assert _valid_kira_tadpoles("{tad1[3] -> (d^2-6 d+8)/8 tad1[1], tad1[2] -> (d-2)*tad1[1]/2}")
    for rules in ("tad1[2]->0, tad1[3]->999*tad1[1]", "tad1[2]->(d-2)/2*tad1[1]", "tad1[3]->bad()"):
        assert not _valid_kira_tadpoles("{" + rules + "}")


def test_integral_identity_and_operator_precedence():
    props = ["k^2-m^2", "(k+p)^2"]
    family = dict(loops=["k"], external_momenta=["p"], kinematics_wl=["p^2 -> s"], propagators_wl=props)

    def key(indices=(1, 1), **updates):
        result = canonicalize_family_integrals({**family, **updates}, [indices])
        return result["unique_representatives"][0]["pak_integral_hash"]

    assert key([1, -1]) != key([1, -1], propagators_wl=[props[0], "(k+p)^2-m^2"])
    assert key() == key(cut_vector=[0, 0], feynman_prescriptions=[1])
    assert key() != key(feynman_prescriptions=[-1])
    assert key() != key(cut_vector=[1, 0])
    assert key(cut_vector=[1, 0]) == key(cut_vector=[0, 1], propagators_wl=props[::-1])
    assert parse_scalar_expr("m^2/2") == parse_scalar_expr("m^2 / 2") == parse_scalar_expr("(m^2)/2")
    assert key(kinematics_wl=["p^2 -> m^2/2"]) != key(kinematics_wl=["p^2 -> m"])


def test_only_proven_euclidean_points_use_ft():
    for rules, point in [(["p^2 -> -s"], {"s": -1}), (["p^2 -> 1/2", "q^2 -> -1"], {}),
                         (["p^2 -> -s", "q^2 -> -1"], {})]:
        assert choose_amflow_recursion_mode(detect_kinematic_region(rules, point), False) == "AMF"
    assert detect_kinematic_region(["p^2 -> -1/2"]) == "euclidean"


MASTER = {"id": "M1", "indices": [1], "family_id": "f"}


def inputs(ws, value="1"):
    a = ws / "05_analytic/master_integrals_analytic.json"
    n = ws / "05_numeric/master_integrals_numeric.json"
    for path, field, coeff in [(a, "eps_coefficients_symbolic", value), (n, "eps_coefficients", {"re": value})]:
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"integrals": [{**MASTER, field: {"0": coeff}}]}))
    return a, n


def test_verification_rejects_missing_duplicate_and_conflicting_masters(tmp_path):
    a, n = inputs(tmp_path)
    row = json.loads(n.read_text())["integrals"][0]
    for rows in ([row, row], [dict(row, id="M2")], [dict(row, indices=[2])], [dict(row, family_id="g")], []):
        n.write_text(json.dumps({"integrals": rows}))
        assert not compare_numeric_files(a, n)["passed"]
    n.write_text(json.dumps({"integrals": [dict(row, id="M2", indices=[2])]}))
    first = json.loads(a.read_text())["integrals"][0]
    a.write_text(json.dumps({"integrals": [first, dict(first, id="M2", indices=[2])]}))
    assert not compare_numeric_files(a, n)["passed"]


def test_precision_and_order_coverage_before_conversion(tmp_path):
    a, n = inputs(tmp_path)
    for coeff in ({"-1": "9", "0": "1"}, {"0": "1.00000000000000000001"}, {"0": "x"}):
        a.write_text(json.dumps({"integrals": [{**MASTER, "eps_coefficients_symbolic": coeff}]}))
        report = compare_numeric_files(a, n, target_digits=30, kin_point={"x": "1.00000000000000000001"})
        assert not report["passed"]
    a.write_text(json.dumps({"integrals": [{**MASTER, "eps_coefficients_symbolic": {"0": "1", "1": "EulerGamma"}}]}))
    assert not compare_numeric_files(a, n, measure_ratio="exp(EulerGamma*eps)")["passed"]
    n.write_text(json.dumps({"integrals": [{**MASTER, "eps_coefficients": {"0": {"re": "1"}, "1": {"re": "0"}}}]}))
    assert compare_numeric_files(a, n, measure_ratio="exp(EulerGamma*eps)")["passed"]


def test_export_invalidates_stale_pass(tmp_path):
    a, n = inputs(tmp_path)
    def status():
        output = export_calculation_report(tmp_path, formats=["markdown"])
        return Path(output["output_files"][0]).read_text()
    for path in (a, n, tmp_path / "project.json", tmp_path / "06_report/verification_report.json"):
        assert compare_numeric_files(a, n, workspace_dir=tmp_path)["passed"]
        assert "`PASS`" in status()
        original = path.read_bytes() if path.exists() else b"{}"
        obj = json.loads(original)
        obj["kin_point"] = {"s": 42}
        path.write_text(json.dumps(obj))
        assert "`PASS`" not in status()
        path.write_bytes(original)


def test_assembly_and_export(tmp_path):
    kernel = shutil.which("WolframKernel") or "/Applications/Mathematica.app/Contents/MacOS/WolframKernel"
    if not Path(kernel).is_file():
        pytest.skip("需要本地 WolframKernel")
    a, n = inputs(tmp_path, "3")
    spec = tmp_path / "project.json"
    spec.write_text(json.dumps({"family_id": "f", "stripped_prefactor_wl": "2"}))
    ibp = tmp_path / "04_ibp/ibp_reduction.json"
    ibp.parent.mkdir()
    script = generate_stage_scripts(stage="assemble", workspace_dir=tmp_path, spec_path=spec)["entry_script_path"]
    assert compare_numeric_files(a, n, workspace_dir=tmp_path)["passed"]
    for coeff, expected in [("1", "6"), ("7", "42"), ("1/eps", None)]:
        ibp.write_text(json.dumps({"family_id": "f", "reduction_complete": True, "master_integrals": [MASTER],
                                   "reduced_amplitude": [{"master_id": "M1", "coeff_wl": coeff}]}))
        run = subprocess.run([kernel, "-noinit", "-noprompt", "-script", script], cwd=tmp_path, timeout=20)
        report = export_calculation_report(tmp_path, formats=["latex", "markdown"])
        if expected:
            assert run.returncode == 0
            assert r"\mathcal{A} &= " + expected in report["latex_snippet"]
            assert r"\mathcal{A} = " + expected in Path(report["output_files"][1]).read_text()
        else:
            assert run.returncode != 0 and "PENDING" in report["latex_snippet"]
