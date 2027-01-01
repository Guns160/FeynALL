"""覆盖计算、验证和导出之间的边界；不连接集群或启动真实求解器。"""

from fractions import Fraction
import hashlib
import json
from pathlib import Path
import platform
import shutil
import stat
import subprocess

import pytest

from feynall_mcp import server
from feynall_mcp.accel.pak_canon import (
    MICacheStore,
    _parse_linear_momentum,
    _wl_laurent_order,
    canonicalize_family_integrals,
    parse_scalar_expr,
)
from feynall_mcp.accel.polymake_daemon import (
    validate_polymake_geometry_output,
    PolymakeWorkerPool,
    TropicalFanCache,
    _find_polymake_bin,
    manage_daemon,
    normalize_polymake_script_for_cache,
)
from feynall_mcp.conventions import choose_amflow_recursion_mode, detect_kinematic_region
from feynall_mcp.doctor import _valid_kira_tadpoles, run_doctor
from feynall_mcp.runners.local import LocalRunner
from feynall_mcp.templates import generate_stage_scripts
from feynall_mcp.verifier import compare_numeric_files, export_calculation_report


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FEYNALL_PLUGIN_ROOT", str(Path(__file__).resolve().parents[1] / "plugins/feynall"))


def test_no_simulation_or_shared_cache(tmp_path, monkeypatch):
    monkeypatch.setattr("feynall_mcp.accel.polymake_daemon.which_augmented", lambda name: None)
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


def test_coverage_null_metadata_and_amflow_leading_zero_poles(tmp_path):
    a, n = inputs(tmp_path)
    # 1. Explicit None metadata fields must not crash with TypeError.
    a.write_text(json.dumps({
        "leading_order": None,
        "order": None,
        "max_eps_order": None,
        "requested_max_eps_order": None,
        "target_max_eps_order": None,
        "integrals": [{**MASTER, "leading_order": None, "order": None, "eps_coefficients_symbolic": {"-2": "1", "-1": "0", "0": "2"}}],
    }))
    n.write_text(json.dumps({
        "leading_order": None,
        "order": None,
        "integrals": [{**MASTER, "eps_coefficients": {"-2": {"re": "1"}, "-1": {"re": "0"}, "0": {"re": "2"}}}],
    }))
    assert compare_numeric_files(a, n, target_digits=25)["passed"]

    # 2. AMFlow spurious leading zero poles (-4, -3 with ~1e-35 noise) below SubTropica leading pole (-2) must PASS.
    n.write_text(json.dumps({
        "integrals": [{
            **MASTER,
            "eps_coefficients": {
                "-4": {"re": "1e-35", "im": "-1e-36"},
                "-3": {"re": "-2e-35", "im": "0"},
                "-2": {"re": "1"},
                "-1": {"re": "0"},
                "0": {"re": "2"},
            },
        }],
    }))
    assert compare_numeric_files(a, n, target_digits=25)["passed"]

    # 3. Non-zero extra leading numeric pole must still FAIL.
    n.write_text(json.dumps({
        "integrals": [{
            **MASTER,
            "eps_coefficients": {
                "-3": {"re": "1e-5", "im": "0"},
                "-2": {"re": "1"},
                "-1": {"re": "0"},
                "0": {"re": "2"},
            },
        }],
    }))
    assert not compare_numeric_files(a, n, target_digits=25)["passed"]

    # 4. Missing trailing/interior orders must still FAIL even if numeric is ~0.
    n.write_text(json.dumps({
        "integrals": [{
            **MASTER,
            "eps_coefficients": {
                "-2": {"re": "1"},
                "-1": {"re": "0"},
                "0": {"re": "2"},
                "1": {"re": "1e-35"},
            },
        }],
    }))
    assert not compare_numeric_files(a, n, target_digits=25)["passed"]


def test_compare_infers_project_binding_and_handles_malformed_assembly(tmp_path):
    a, n = inputs(tmp_path)
    (tmp_path / "project.json").write_text(json.dumps({
        "project_name": "infer_test",
        "kin_point": {"s": -1},
        "target_max_eps_order": 0,
    }))
    verif_out = tmp_path / "06_report/verification_report.json"
    # Call without workspace_dir; project.json binding must still be inferred from 05_analytic / 06_report.
    res = compare_numeric_files(a, n, output_report_path=verif_out)
    assert res["passed"]
    exported = export_calculation_report(tmp_path, formats=["markdown"])
    assert exported["verification_status"] == "PASS"
    assert exported["invalidation_reasons"] == []
    assert "`PASS`" in Path(exported["output_files"][0]).read_text()

    # Malformed assembled_summary.json matching all 3 input hashes but missing assembled_amplitude_tex must not raise KeyError.
    ibp_path = tmp_path / "04_ibp/ibp_reduction.json"
    ibp_path.parent.mkdir(exist_ok=True)
    ibp_path.write_text(json.dumps({"family_id": "f", "master_integrals": [MASTER]}))
    digests = {
        "analytic_sha256": hashlib.sha256(a.read_bytes()).hexdigest(),
        "numeric_sha256": hashlib.sha256(n.read_bytes()).hexdigest(),
        "ibp_sha256": hashlib.sha256(ibp_path.read_bytes()).hexdigest(),
    }
    (tmp_path / "06_report/assembled_summary.json").write_text(json.dumps({"input_sha256": digests}))
    bad_export = export_calculation_report(tmp_path, formats=["markdown"])
    md_text = Path(bad_export["output_files"][0]).read_text()
    assert bad_export["verification_status"] == "PENDING/CHECK"
    assert bad_export["invalidation_reasons"]
    assert "Invalidation Note" in md_text
    assert "`PASS`" not in md_text


def test_wl_template_fixes_render_clean_ascii(tmp_path):
    spec = tmp_path / "project.json"
    spec.write_text(json.dumps({
        "project_name": "tpl_check",
        "model_name": "DemoSM",
        "feynarts_model_prefix": "SM",
        "family_id": "fam1",
        "loops": ["k1"],
        "external_momenta": ["p1"],
        "kinematics_wl": ["p1^2 -> s"],
        "propagators_wl": ["k1^2 - m^2", "(k1 + p1)^2 - m^2"],
    }))

    asm_path = Path(generate_stage_scripts(stage="assemble", workspace_dir=tmp_path, spec_path=spec)["entry_script_path"])
    asm_src = asm_path.read_text(encoding="utf-8")
    assert asm_src.isascii()
    for token in (
        '"Hlog"', '"PolyGamma"', '"HarmonicNumber"', '"List"', '"G"', '"mzv"',
        '"SubTropica`"', '"HyperIntica`"', "safeHeadQ",
        'StringReplace[s, ("e" | "E") -> "`" <> ToString[p] <> "*^"]',
        'Lookup[masters[id], "family_id", ibp["family_id"]]',
        "result[[5]]/result[[6]] <= target",
    ):
        assert token in asm_src

    fc_path = Path(generate_stage_scripts(stage="feyncalc", workspace_dir=tmp_path, spec_path=spec)["entry_script_path"])
    fc_src = fc_path.read_text(encoding="utf-8")
    assert fc_src.isascii()
    assert "!FreeQ[expr /. _GLI -> 1, Alternatives @@ loops]" in fc_src
    assert "ApartFF[FCLoopFromGLI[expr, families], loops]" in fc_src
    assert "expr = Collect2[expr, _GLI];" in fc_src

    fa_path = Path(
        generate_stage_scripts(
            stage="feynarts",
            workspace_dir=tmp_path,
            spec_path=spec,
            options={"process_wl": "F[1] -> F[1]"},
        )["entry_script_path"]
    )
    fa_src = fa_path.read_text(encoding="utf-8")
    assert fa_src.isascii()
    assert "process = F[1] -> F[1];" in fa_src
    assert "MatchQ[process, _ -> _]" in fa_src
    assert "Length[Flatten[{First[process]}]] -> Length[Flatten[{Last[process]}]]" in fa_src
    assert "_TopologyList[___]" not in fa_src

    fr_path = Path(generate_stage_scripts(stage="feynrules", workspace_dir=tmp_path, spec_path=spec)["entry_script_path"])
    fr_src = fr_path.read_text(encoding="utf-8")
    assert fr_src.isascii()
    assert "[FeynALL][ERROR] FeynRules` package not found on $Path." in fr_src


def test_polymake_geometry_output_gate():
    assert validate_polymake_geometry_output('{"0 1 0","1 0 0","{0 1}",""}')
    assert not validate_polymake_geometry_output("VERTICES\n1\nFACETS\n1\nMAXIMAL_CONES\n1")
    assert not validate_polymake_geometry_output('{"facets","vertices","cones"}')
    assert not validate_polymake_geometry_output('{"facets","","cones","affine"}')
    assert not validate_polymake_geometry_output('{"facets","vertices","cones","affine"}')


def test_polymake_cache_rejects_invalid_geometry_and_reruns(tmp_path):
    script = tmp_path / "geometry.pl"
    output = tmp_path / "geometry.out"
    script.write_text(
        'use application "polytope"; use application "fan";\n'
        'declare $fn = normal_fan($p); declare $fs = $p-> FACETS; declare $v = $p->VERTICES;\n'
        'declare $c = $fn->MAXIMAL_CONES; declare $a = $p->AFFINE_HULL;\n'
        f'open(FH, \">\", "{output}"); print FH "{{\\"bad\\",\\"bad\\",\\"bad\\",\\"bad\\"}}"; close(FH);\n',
        encoding="ascii",
    )
    pool = PolymakeWorkerPool(backend="perl_mock", workers=1, cache_db=tmp_path / "cache.sqlite", runtime_dir=tmp_path / "run")
    key, _ = normalize_polymake_script_for_cache(script.read_text())
    pool.cache.put(key, '{"bad","bad","bad","bad"}', 0)
    try:
        result = pool.eval_script(script)
        assert result["cache_hit"] is False
        assert pool.stats_counters["worker_runs"] == 1
    finally:
        pool.close()


def test_doctor_quick_does_not_claim_polymake_verified(monkeypatch, tmp_path):
    monkeypatch.setattr("feynall_mcp.doctor.which_augmented", lambda name, search_path=None: "/tmp/polymake" if name == "polymake" else None)
    monkeypatch.setattr("feynall_mcp.doctor.discover_wolfram_candidates", lambda **kw: [])
    report = run_doctor(mode="quick", workspace_dir=tmp_path)
    assert report["tools"]["polymake"]["functional_probe"]["verified"] is False
    assert report["tools"]["polymake"]["functional_probe"]["status"] == "not_run"


def test_local_profile_polymake_path_reaches_environment(tmp_path, monkeypatch):
    captured = {}
    real_popen = subprocess.Popen

    def fake_popen(argv, **kwargs):
        assert argv[1] == "-I"
        cfg = json.loads(Path(argv[3]).read_text(encoding="utf-8"))
        captured["env"] = cfg["env"]
        return type("P", (), {"pid": 1})()

    monkeypatch.setattr("feynall_mcp.runners.local.subprocess.Popen", fake_popen)
    runner = LocalRunner({"type": "local", "tools": {"polymake": "/custom/polymake"}})
    entry = tmp_path / "script.py"
    entry.write_text("pass")
    runner.submit(job_id="envtest", stage="custom", entry_path=entry, workspace_dir=tmp_path, stage_input_dir=tmp_path)
    assert captured["env"]["FEYNALL_POLYMAKE_PATH"] == "/custom/polymake"


def test_polymake_discovery_uses_augmented_path(tmp_path, monkeypatch):
    fake_bin = tmp_path / ".local" / "bin" / "polymake"
    fake_bin.parent.mkdir(parents=True)
    fake_bin.write_text("#!/bin/sh\necho polymake\n", encoding="utf-8")
    fake_bin.chmod(fake_bin.stat().st_mode | stat.S_IXUSR)
    empty_path = tmp_path / "empty_path"
    empty_path.mkdir()

    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setenv("PATH", str(empty_path))

    found = _find_polymake_bin()
    assert found is not None and Path(found).resolve() == fake_bin.resolve()
    pool = PolymakeWorkerPool(workers=1, cache_db=tmp_path / "c.sqlite", runtime_dir=tmp_path / "run")
    assert Path(pool.polymake_bin).resolve() == fake_bin.resolve()
    st = manage_daemon("status", runtime_dir=tmp_path / "run")
    assert st["polymake_installed"] is True


def test_pak_linear_momentum_chained_division():
    vec = _parse_linear_momentum("1/2/3*k1 + p", {"k1", "p"})
    assert vec == {"k1": Fraction(1, 6), "p": Fraction(1, 1)}
    fam_a = dict(loops=["k"], external_momenta=["p"], kinematics_wl=["p^2 -> s"], propagators_wl=["k^2", "(1/2/3*k + p)^2"])
    fam_b = dict(loops=["k"], external_momenta=["p"], kinematics_wl=["p^2 -> s"], propagators_wl=["k^2", "(1/6*k + p)^2"])
    hash_a = canonicalize_family_integrals(fam_a, [(1, 1)])["unique_representatives"][0]["pak_integral_hash"]
    hash_b = canonicalize_family_integrals(fam_b, [(1, 1)])["unique_representatives"][0]["pak_integral_hash"]
    assert hash_a == hash_b


def test_bundled_subtropica_binary_and_polymake_guards():
    st_wl = (Path(__file__).resolve().parents[1] / "plugins/feynall/engines/subtropica/SubTropica.wl").read_text(encoding="utf-8")
    assert 'BinaryRead[path, 4]' not in st_wl
    assert 'BinaryReadList[path, "Byte", 4]' in st_wl
    assert "{202, 254, 186, 190}" in st_wl
    assert "Take[bytes, 2] === {77, 90}" in st_wl
    assert "FindExecutable[" not in st_wl
    assert '"/usr/local/bin"' in st_wl and '"/usr/bin"' in st_wl
    assert 'stDefaultBinary[{"polymake"}]' in st_wl
    assert 'RegularExpression["VERTICES\\\\s+[-+]?\\\\d+"]' in st_wl
    assert 'RegularExpression["MAXIMAL_CONES\\\\s+\\\\{\\\\s*\\\\d+"]' in st_wl


def test_amflow_default_solver_follows_binary_availability_and_allows_zero_top_order(tmp_path, monkeypatch):
    # Start without any external solver, including a real setup_deps.sh installation.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("FEYNALL_ENGINES_DIR", raising=False)
    monkeypatch.delenv("FEYNALL_ENGINES_ROOT", raising=False)
    spec = tmp_path / "family.json"
    spec.write_text(json.dumps({
        "family_id": "tad1",
        "loops": ["k1"],
        "external_momenta": [],
        "kinematics_wl": [],
        "propagators_wl": ["k1^2 - m^2"],
        "mass_dimensions": {"m": 1},
        "target_max_eps_order": 2,
    }))
    # Bundled source-only AMFlow has no desolver binary -> default must be MMA.
    default_wl = Path(generate_stage_scripts(stage="amflow", workspace_dir=tmp_path, spec_path=spec)["entry_script_path"]).read_text()
    assert 'SetAMFOptions["DESolver" -> "MMA"]' in default_wl
    assert "Exponent[paddedExpr,Global`eps] < targetMaxOrd" not in default_wl
    assert "evaluated to exact 0 (scaleless/vanishing)." in default_wl

    # When a local compiled desolver binary exists, default auto-selects CPP.
    local_amf = tmp_path / "amflow_cpp"
    (local_amf / "diffeq_solver").mkdir(parents=True)
    (local_amf / "AMFlow.m").write_text("(* mock *)\n")
    (local_amf / "diffeq_solver" / "desolver").write_text("#!/bin/sh\n")
    cpp_auto_wl = Path(
        generate_stage_scripts(stage="amflow", workspace_dir=tmp_path, spec_path=spec, options={"amflow_dir": str(local_amf)})["entry_script_path"]
    ).read_text()
    assert 'SetAMFOptions["DESolver" -> "CPP"]' in cpp_auto_wl

    # Explicit de_solver override is always honored.
    explicit_wl = Path(
        generate_stage_scripts(stage="amflow", workspace_dir=tmp_path, spec_path=spec, options={"de_solver": "C++"})["entry_script_path"]
    ).read_text()
    assert 'SetAMFOptions["DESolver" -> "CPP"]' in explicit_wl


def test_subtropica_template_preserves_warm_daemon_unless_pinned(tmp_path):
    spec = tmp_path / "family.json"
    spec.write_text(json.dumps({
        "family_id": "tad1",
        "loops": ["k1"],
        "external_momenta": [],
        "kinematics_wl": [],
        "propagators_wl": ["k1^2 - m^2"],
    }))
    unpinned = Path(generate_stage_scripts(stage="subtropica", workspace_dir=tmp_path, spec_path=spec)["entry_script_path"]).read_text()
    assert 'Environment["FEYNALL_POLYMAKE_CLIENT"]' in unpinned
    assert "SubTropica`Private`$STPolymakeDaemonCmd =" not in unpinned

    pinned = Path(
        generate_stage_scripts(
            stage="subtropica",
            workspace_dir=tmp_path,
            spec_path=spec,
            options={"polymake_path": "/custom/polymake"},
        )["entry_script_path"]
    ).read_text()
    assert 'SubTropica`Private`$STPolymakeDaemonCmd = requestedPolymake;' in pinned
    assert 'requestedPolymake = "/custom/polymake";' in pinned


def test_feyncalc_template_registers_scalar_products_and_handles_zero_and_fallback(tmp_path):
    spec = tmp_path / "family.json"
    spec.write_text(json.dumps({
        "family_id": "fam1",
        "loops": ["k1"],
        "external_momenta": ["p1"],
        "kinematics_wl": ["p1^2 -> s"],
        "propagators_wl": ["k1^2 - m^2", "(k1 + p1)^2 - m^2"],
    }))
    fc_src = Path(generate_stage_scripts(stage="feyncalc", workspace_dir=tmp_path, spec_path=spec)["entry_script_path"]).read_text()
    assert fc_src.isascii()
    assert "ScalarProduct[r[[1, 1]], r[[1, 1]]] = r[[2]]" in fc_src
    assert "If[TrueQ[Together[scalar] === 0]," in fc_src
    assert "If[!exactOk," in fc_src
    assert "FCLoopFindTopologies[ApartFF[ToSFAD[scalar], loops], loops]" in fc_src
    assert '"gli_round_trip" -> gliRoundTrip' in fc_src


def test_mi_cache_accepts_subtropica_symbols_and_rational_polymake_matrices(tmp_path):
    assert _wl_laurent_order("1/eps + Hlog[x, {0, 1}]") == 0
    assert _wl_laurent_order("1/eps + SubTropica`mzv[3]*eps") == 1
    assert _wl_laurent_order("1/eps + HarmonicNumber[2]*eps^2") == 2
    assert _wl_laurent_order("1/eps + HyperIntica`G[{0, 1}, x]*eps^3") == 3
    assert _wl_laurent_order("STIntegrate[eps]") is None

    cache = MICacheStore(tmp_path / "mi.sqlite")
    fam = dict(family_id="tad", loops=["k"], external_momenta=[], propagators_wl=["k^2 - 1"])
    h = canonicalize_family_integrals(fam, [[1]])["canonical_integrals"][0]["pak_integral_hash"]
    # Explicit zero-padded analytic_mpmath must not be truncated by bare 1/eps analytic_wl.
    res = cache.store({
        "pak_integral_hash": h,
        "indices": [1],
        "family_id": "tad",
        "eps_order": 1,
        "analytic_wl": "1/eps",
        "analytic_mpmath": {"-1": "1", "0": "0", "1": "0"},
    })
    assert res["stored"] is True
    assert cache.lookup([h], min_eps_order=1)[h]["eps_order"] == 1

    # Rational entries in polymake FACETS/VERTICES/AFFINE_HULL are valid; non-integer cone indices are not.
    assert validate_polymake_geometry_output('{"0 1/2 -3/4","1 0 1/3","{0 1}","-1/2 1 0"}')
    assert not validate_polymake_geometry_output('{"0 1 0","1 0 0","{0 1/2}",""}')


def test_export_plugin_verifies_subtropica_bundle_and_blocks_data_or_binaries(tmp_path):
    import importlib.util

    exporter_path = Path(__file__).resolve().parents[1] / "scripts/export_plugin.py"
    spec = importlib.util.spec_from_file_location("feynall_export_plugin", exporter_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)

    artifacts = mod.export_target("claude", tmp_path / "dist", make_zip=False)
    assert mod.verify_target("claude", artifacts) == []

    # Injecting CC BY-NC-SA library-bundled data or a compiled .dylib must fail verification.
    st_root = artifacts["plugin_dir"] / "engines" / "subtropica"
    (st_root / "library-bundled").mkdir()
    (st_root / "library-bundled" / "entry.m").write_text("(* cc *)\n")
    (st_root / "libhyperflint.dylib").write_bytes(b"\xcf\xfa\xed\xfe")
    errs = mod.verify_target("claude", artifacts)
    assert any("library-bundled" in e for e in errs)
    assert any("Engine binary must not be exported" in e for e in errs)


