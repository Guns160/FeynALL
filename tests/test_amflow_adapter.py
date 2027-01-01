"""AMFlow adapter contract; live checks require an explicit opt-in and real Blade."""

from decimal import Decimal
import json
import os
from pathlib import Path
import time

import pytest

from feynall_mcp import server


PLUGIN = Path(__file__).resolve().parents[1] / "plugins/feynall"


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("FEYNALL_PLUGIN_ROOT", str(PLUGIN))
    monkeypatch.setenv("FEYNALL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("OMP_NUM_THREADS", "1")


def generate(ws, gauge=False, **options):
    spec = ws / "family.json"
    spec.write_text(json.dumps({
        "family_id": "gaugelink1l" if gauge else "faMass",
        "loops": ["l1"], "external_momenta": ["n"] if gauge else [],
        "kinematics_wl": ["n^2 -> -1"] if gauge else [],
        "propagators_wl": ["l1^2", "l1*n + 1"] if gauge else ["l1^2-1"],
    }))
    result = server.generate_script("amflow", str(ws), str(spec), {
        "amflow_dir": str(PLUGIN / "engines/amflow"),
        "integrals": [[1, 1]] if gauge else [[1], [2]],
        "apply_msbar_factor": not gauge, "target_max_eps_order": 2,
        "precision_digits": 20, "threads": 1, **options,
    })
    return Path(result["entry_script_path"])


@pytest.mark.parametrize("name", ["bub1l_m0", "bub1l-m0", "bub1l.m0", "12", "I", "feynallFamily1", "targets", "sol", "bladeDir"])
def test_public_id_has_one_unambiguous_engine_symbol(tmp_path, name):
    import re

    from feynall_mcp.conventions import translate_family_to_amflow, translate_family_to_blade
    from feynall_mcp.encoding import wl_family_symbol

    family = {"family_id": name, "loops": ["k"], "external_momenta": ["p"],
              "kinematics_wl": ["p^2 -> s"], "propagators_wl": ["k^2", "(k+p)^2"]}
    source = tmp_path / "family.json"
    source.write_text(json.dumps(family))
    symbol = wl_family_symbol(name)
    assert re.fullmatch(r"[a-z][A-Za-z0-9]*", symbol)
    assert symbol != name and symbol != wl_family_symbol(symbol)
    for stage, translator in (("amflow", translate_family_to_amflow), ("ibp_blade", translate_family_to_blade)):
        options = {"integrals": [[1, 1]], "numeric_point": {"s": -1}}
        entry = server.generate_script(stage, str(tmp_path), str(source), options)
        path = Path(entry["entry_script_path"])
        text = path.read_text()
        assert name in path.name and f'"family_id" -> "{name}"' in text
        translated = translator(family, [[1, 1]])["target_expressions"]
        assert translated["family_id"] == name and translated["family_wl"] == symbol
        if stage == "amflow":
            assert f'AMFlowInfo["Family"]       = {symbol};' in text
            assert f"j[{symbol}, 1, 1]" in text
            assert translated["targets_wl"] == f"{{j[{symbol}, 1, 1]}}"
        else:
            assert f"BL[{symbol}, #]" in text and f"BLFamilyInf[{symbol}]" in text
            assert translated["targets_wl"] == [f"BL[{symbol}, {{1, 1}}]"]


def test_blade_explicit_path_and_guard(tmp_path):
    script = generate(tmp_path, gauge=True, blade_dir="/opt/计算/Blade").read_text()
    assert 'reducer = "Blade"' in script
    assert r'bladeDir = "/opt/\:8ba1\:7b97/Blade"' in script
    assert script.index('"AMFlow.m"') < script.index('Blade`$BladePath =') < script.index('SetReductionOptions[')
    assert script.index('{"Blade.wl", "install.m"}') < script.index('SolveIntegrals[')
    assert '"ibp_reducer" -> AMFlow`Private`$IBPReducer' in script
    assert '"DESolver" -> "MMA"' in script and '"RecursionMode" -> "AMF"' in script
    assert 'safeEpsOrder    = Max[6,' in script and 'applyMsbar      = False' in script
    assert '"SkipReduction" -> True' not in script


def test_worker_environment_is_not_baked_in(tmp_path, monkeypatch):
    monkeypatch.setenv("FEYNALL_BLADE_DIR", "/host/optional-blade")
    script = generate(tmp_path).read_text()
    assert '/host/optional-blade' not in script
    assert 'Environment["FEYNALL_BLADE_DIR"]' in script
    assert 'reducer === "" && StringQ[bladeDir]' in script
    assert 'Missing FiniteFlow+LiteRed dependencies' in script
    assert 'applyMsbar      = True' in script
    assert 'targets         = {j[faMass, 1], j[faMass, 2]}' in script
    explicit = generate(tmp_path, ibp_reducer="FiniteFlow+LiteRed").read_text()
    assert 'reducer = "FiniteFlow+LiteRed"' in explicit


def test_all_amflow_script_workers_skip_user_init():
    engine = PLUGIN / "engines/amflow"
    scripts = {}
    for source in engine.rglob("*.m"):
        calls = [line for line in source.read_text().splitlines() if '"-script"' in line]
        if calls:
            scripts[source.relative_to(engine).as_posix()] = calls
        for call in calls:
            assert '"-noinit", "-noprompt", "-script"' in call, (source, call)
    assert "AMFlow.m" in scripts
    for reducer in ("Blade", "Kira", "FIRE+LiteRed", "FiniteFlow+LiteRed"):
        assert f"ibp_interface/{reducer}/interface.m" in scripts


@pytest.mark.parametrize("options", [
    {"ibp_reducer": "../Blade"}, {"ibp_reducer": "Kira", "blade_dir": "/wrong"},
    {"de_solver": "unknown"},
])
def test_invalid_backend_fails_before_launch(tmp_path, options):
    with pytest.raises(ValueError):
        generate(tmp_path, **options)


# Independent Wolfram SeriesCoefficient references at orders -1, 0, 1, 2.
# Unit mass: Exp[EulerGamma eps] {-Gamma[eps-1], Gamma[eps]}.
# Gauge link: 4^(1-eps) Exp[I Pi eps] Gamma[1-eps] Gamma[2 eps-1] (bare).
REFERENCES = {
    (1,): [("1", "0"), ("1", "0"), ("1.82246703342411321823620758", "0"),
           ("1.42178139903758178976962820", "0")],
    (2,): [("1", "0"), ("0", "0"), ("0.82246703342411321823620758", "0"),
           ("-0.40068563438653142846657939", "0")],
    (1, 1): [("-2", "0"), ("-0.07297994795715304111804733", "-6.28318530717958647692528677"),
             ("-2.35639745135273075511246228", "-0.22927326836155743262154888"),
             ("0.19031305777139810676504270", "-28.07369204230733125267110996")],
}


def check_numeric(directory, gauge):
    data = json.loads((directory / "master_integrals_numeric.json").read_text())
    assert data["ibp_reducer"] == "Blade" and data["de_solver"] == "MMA"
    assert data["recursion_mode"] == "AMF" and data["msbar_factor_applied"] is (not gauge)
    assert data["amflow_epsorder_used"] >= 6 and data["precision_digits"] == 20
    assert [row["indices"] for row in data["integrals"]] == ([[1, 1]] if gauge else [[1], [2]])
    for row in data["integrals"]:
        assert row["leading_order"] == -1 and row["max_eps_order"] == 2
        for k, parts in enumerate(REFERENCES[tuple(row["indices"])], start=-1):
            for component, expected in zip(("re", "im"), parts):
                value = Decimal(row["eps_coefficients"][str(k)][component])
                assert value.is_finite() and abs(value - Decimal(expected)) < Decimal("1e-18")
    if gauge:
        assert any((directory / "cache").rglob("diffeqsetup/results/diffeq"))
    else:
        table = directory / "cache/faMass_amflow/0/results/table"
        assert "j[faMass,2]->(1-eps)*j[faMass,1]" in "".join(table.read_text().split())


@pytest.mark.skipif(os.getenv("FEYNALL_LIVE_AMFLOW") != "1", reason="requires real local Wolfram and Blade")
def test_live_doctor_blade_bubble(tmp_path):
    report = server.env_doctor(mode="verify", profile="local", workspace_dir=str(tmp_path), verify_blade=True)
    blade = report["tools"]["blade"]
    assert Path(blade["path"]).resolve() == Path(os.environ["FEYNALL_BLADE_DIR"]).resolve()
    assert blade["status"] == "ok" and blade["functional_probe"]["verified"], blade
    assert not any("no IBP reducer" in warning for warning in report["warnings"])


@pytest.mark.skipif(os.getenv("FEYNALL_LIVE_AMFLOW") != "1", reason="requires real local Wolfram and Blade")
@pytest.mark.parametrize("gauge", [False, True], ids=["mass", "gauge-link"])
def test_live_local_blade(tmp_path, gauge):
    blade = Path(os.environ["FEYNALL_BLADE_DIR"]).resolve()
    assert (blade / "install.m").is_file() and (blade / "Blade.wl").is_file()
    kernel = Path("/Applications/Mathematica.app/Contents/MacOS/MathKernel")
    if kernel.is_file():
        (tmp_path / ".feynall.json").write_text(json.dumps({"profiles": {"local": {
            "type": "local", "wolframscript": str(kernel), "max_threads": 1,
        }}}))
    entry = generate(tmp_path, gauge, **({} if gauge else {"blade_dir": str(blade)}))
    ws = str(tmp_path)
    job = server.submit_job(ws, "amflow", str(entry), profile="local", resources={"threads": 1})
    jid = job["job_id"]
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        status = server.job_status(ws, jid, wait_seconds=8)
        if status["state"] not in {"RUNNING", "QUEUED"}:
            break
    else:
        server.job_cancel(ws, jid)
        pytest.fail(f"AMFlow timed out: {jid}")
    fetched = server.job_fetch_outputs(ws, jid)
    assert status["state"] == "SUCCEEDED", server.job_logs(ws, jid)
    assert fetched["checksums_ok"]
    check_numeric(entry.parent, gauge)
