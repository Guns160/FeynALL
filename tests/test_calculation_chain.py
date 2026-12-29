"""验证的是实际结果和交接，不把进程退出码当作物理验证。"""
import json
import os
import platform
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from feynall_mcp import server
from feynall_mcp.accel.pak_canon import MICacheStore, canonicalize_family_integrals
from feynall_mcp.accel.parallel_orchestrator import plan_master_integral_execution

PLUGIN = Path(__file__).resolve().parents[1] / 'plugins' / 'feynall'
FAMILY = dict(family_id='tad', loops=['k'], propagators_wl=['k^2-1'], external_momenta=[])


def _is_valid_blade_dir(path: Path) -> bool:
    return all((path / name).is_file() for name in ('Blade.wl', 'install.m'))


def _has_compiled_blade() -> bool:
    env_blade = (os.getenv('FEYNALL_BLADE_DIR') or '').strip()
    if env_blade:
        return _is_valid_blade_dir(Path(env_blade).expanduser().resolve())
    root = Path.home() / '.feynall' / 'engines' / 'blade'
    sys_name = platform.system().lower()
    arch = platform.machine().lower()
    candidates: list[Path] = []
    if sys_name == 'darwin' and arch in ('arm64', 'aarch64'):
        candidates.extend([root / 'apple-silicon' / 'blade', root / 'apple-silicon'])
    elif sys_name == 'linux':
        candidates.extend([root / 'linux' / 'blade', root / 'linux'])
    candidates.append(root)
    return any(_is_valid_blade_dir(c.expanduser().resolve()) for c in candidates)


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setenv('FEYNALL_DATA_DIR', str(tmp_path / 'data'))
    monkeypatch.setenv('FEYNALL_PLUGIN_ROOT', str(PLUGIN))


def test_doctor_first_import():
    subprocess.run([sys.executable, '-c', 'import feynall_mcp.doctor'], check=True,
                   env={**os.environ,'PYTHONPATH':str(PLUGIN/'mcp_server/src')})


def test_master_cache_atomic_snapshot(tmp_path):
    cache = MICacheStore()
    key = canonicalize_family_integrals(FAMILY, [[1]])['canonical_integrals'][0]['pak_integral_hash']
    base = dict(pak_integral_hash=key, indices=[1], family_id='tad')
    # 模拟旧表存在但 payload 已无法信任的情形，不覆盖旧表。
    with sqlite3.connect(cache.db_path) as conn:
        conn.execute('CREATE TABLE master_integrals (pak_integral_hash TEXT, eps_order INT, analytic_wl TEXT)')
        conn.execute('INSERT INTO master_integrals VALUES (?,4,?)',(key,'1+1/eps'))
    assert not MICacheStore().lookup([key])
    def plan():
        return plan_master_integral_execution(families=[FAMILY], integrals_by_family={'tad':[[1]]}, min_eps_order=4)
    def put(**kw):
        return server.mi_cache_lookup('store',entry={**base, **kw})['stored']
    def get():
        return server.mi_cache_lookup('lookup',pak_hashes=[key],min_eps_order=4)['mi_cache_hits']
    assert put(eps_order=0,analytic_wl='1+1/eps',verified_digits=38,numeric_points=[{'mb':1}])
    assert get()=={} and plan()['amflow_to_compute']==1
    assert put(eps_order=4,analytic_wl='1/eps + Zeta[3]')
    assert not get() and cache.lookup([key])[key]['eps_order']==0
    with pytest.raises(ValueError):
        put(eps_order=4, analytic_wl='STIntegrate[eps]')
    assert put(eps_order=4,analytic_wl='a+b eps^4',source='high',provenance_sha256='A')
    assert not put(eps_order=0,analytic_wl='1+1/eps',verified_digits=50,source='low',provenance_sha256='B')
    assert not put(eps_order=6,analytic_wl='eps^6',conventions_key='other')
    rec=get()[key]
    assert (rec['eps_order'],rec['analytic_wl'],rec['verified_digits'],rec['numeric_points'])==(4,'a+b eps^4',None,None)
    assert rec['source']=='high' and rec['provenance_sha256']=='A'
    assert plan()['amflow_to_compute']==1 and plan()['subtropica_to_compute']==0
    assert plan()['cache_hits_count']==1 and not cache.lookup([key],min_eps_order=5)
    with pytest.raises(ValueError):
        put(eps_order=10)
    assert put(eps_order=5,numeric_points=[{'mb':2}])
    assert get()[key]['analytic_wl'] is None and plan()['subtropica_to_compute']==1


def test_unknown_library_order_cannot_skip(monkeypatch):
    from feynall_mcp.accel.pak_canon import SubTropicaLibraryIndex
    monkeypatch.setattr(SubTropicaLibraryIndex,'lookup_cni',lambda *args,**kwargs:dict(
        has_results=True,max_eps_order=None,early_route_to_amflow=False))
    res=plan_master_integral_execution(families=[FAMILY],integrals_by_family={'tad':[[1]]},
        cni_hints={'tad:[1]':'X'},lib_index=SubTropicaLibraryIndex(),min_eps_order=4)
    assert res['cache_hits_count']==0 and res['amflow_to_compute']==res['subtropica_to_compute']==1
    assert server.mi_cache_lookup('lookup',cni_keys=['X'],min_eps_order=4)['hit_count']==0


@pytest.mark.skipif(os.getenv('FEYNALL_LIVE_HEP')!='1',reason='需本机真实 FeynRules 和 FeynArts')
def test_real_model_to_amplitude(tmp_path):
    fr = tmp_path/'LoopScalar.fr'
    fr.write_text('''M$ModelName="LoopScalar";
M$ClassesDescription={S[1]=={ClassName->ph,SelfConjugate->True,Mass->{mp,1},Width->0,PDG->9000001,PropagatorLabel->"s",PropagatorType->ScalarDash,PropagatorArrow->None}};
M$Parameters={lam=={ParameterType->External,Value->1,ComplexParameter->False,BlockName->SCALAR,OrderBlock->1}};
LTotal:=del[ph,mu] del[ph,mu]/2-mp^2 ph^2/2-lam ph^4/24;
''')
    spec=tmp_path/'model.json'
    prefix=tmp_path/'01_model/LoopScalar/LoopScalar'
    spec.write_text(json.dumps(dict(model_name='LoopScalar',source_fr=str(fr),lagrangian_symbol='LTotal',
        process=dict(incoming=['S[1]','S[1]'],outgoing=['S[1]','S[1]']))))
    for stage in ['feynrules','feynarts']:
        entry=server.generate_script(stage=stage,workspace_dir=str(tmp_path),spec_path=str(spec),
                options={'loop_order':1,'exclude_list_wl':['Reducible']})['entry_script_path']
        response=server.wolfram_eval_quick(workspace_dir=str(tmp_path),profile='local',timeout_sec=55,
            code='FR$Parallel=False;$FeynRulesPath=FileNameJoin[{$UserBaseDirectory,"Applications","FeynRules"}];Get["'+entry+'"]')
        print(response['stdout'][-1350:])
        assert response['exit_code']==0, response
        if stage=='feynrules':
            assert all(prefix.with_suffix(ext).is_file() for ext in ('.mod','.gen','.pars'))
            assert json.loads((tmp_path/'01_model/feynrules_summary.json').read_text())['hermiticity']=='passed'
    path=tmp_path/'02_diagrams/diagrams_manifest.json'
    data=json.loads(path.read_text())
    assert data['total_diagrams']==3
    assert server.spec_validate(schema_type='diagrams_manifest',path=str(path),workspace_dir=str(tmp_path))['valid']
    assert len(data['selected_diagrams'])==3
    for entry in data['selected_diagrams']:
        a=Path(entry['amp_file']).read_text()
        assert 'FeynAmpList[' in a and 'FeynAmp[GraphID[' in a and '$Failed' not in a


def test_amflow_dimension_and_order(tmp_path):
    (tmp_path/'project.json').write_text(json.dumps({'conventions': {'dimension':'6 - 2*eps'}}))
    spec = tmp_path/'family.json'
    spec.write_text(json.dumps(dict(FAMILY, target_max_eps_order=2)))
    def generate(**options):
        entry = server.generate_script(stage='amflow', workspace_dir=str(tmp_path),
            spec_path=str(spec),options=options)['entry_script_path']
        return Path(entry).read_text()
    text = generate()
    assert 'SetAMFOptions["D0" -> 6]' in text and 'targetMaxOrd    = 2;' in text
    assert 'SetAMFOptions["D0" -> 2]' in generate(dimension='2-2 eps')
    with pytest.raises(ValueError,match='dimension'):
        generate(dimension='4-eps')


@pytest.mark.skipif(os.getenv('FEYNALL_LIVE_HEP')!='1',reason='需本机真实 FeynRules/FeynArts/FeynCalc 工具链')
def test_live_feyncalc_stage3_gli_and_invalid_amp(tmp_path, monkeypatch):
    scripts_dir = PLUGIN / 'skills/feynall-run/scripts'
    monkeypatch.syspath_prepend(str(scripts_dir))
    import graphs
    import model_check
    import run as live_run

    ws = tmp_path / 'vector_stage3'
    model_check.audit('vector', ws)
    records = graphs.extract('vector', ws)
    src = ws / 'input'
    src.mkdir()
    families = live_run.vector_amplitudes(ws, records, src, None)
    assert len(families) == 4
    for rel_path in families:
        family = json.loads((ws / rel_path).read_text(encoding='utf-8'))
        assert family['gli_round_trip'] is True and family['n_gli_terms'] > 0
        assert family['families'][0]['amplitude_terms'] == family['amplitude_terms']
        assert all('FCFAConvert' not in term['coeff_wl'] for term in family['amplitude_terms'])

    # Verify invalid FeynAmpList ($Failed) fails cleanly without emitting amplitude_family.json
    spec = ws / 'xy.json'
    bad = ws / 'bad.m'
    bad.write_text('FeynAmpList[Process -> {}][ $Failed ]', encoding='utf-8')
    entry = server.generate_script(
        stage='feyncalc',
        workspace_dir=str(ws),
        spec_path=str(spec),
        options={'amp_file': str(bad), 'output_subdir': 'invalid'},
    )['entry_script_path']
    response = server.wolfram_eval_quick(
        workspace_dir=str(ws),
        profile='local',
        timeout_sec=50,
        script_path=entry,
    )
    assert response['exit_code'] != 0 and 'Invalid FeynAmpList' in response['stdout']
    assert not (ws / 'invalid/amplitude_family.json').exists()


@pytest.mark.skipif(os.getenv('FEYNALL_LIVE_HEP')!='1',reason='需本机真实 HEP 工具链')
def test_vector_two_loop_gli(tmp_path):
    if not _has_compiled_blade():
        pytest.skip(
            'run.py vector runs masters.solve which requires compiled Blade '
            '(Blade.wl and install.m; set FEYNALL_BLADE_DIR or install under ~/.feynall/engines/blade)'
        )
    out = tmp_path/'fresh'
    runner = PLUGIN/'skills/feynall-run/scripts/run.py'
    subprocess.run([sys.executable, '-IB', str(runner), 'vector', '--output', str(out)], check=True, timeout=420)
    ws = out/'vector'
    summary = json.loads((ws/'summary.json').read_text())
    assert len(summary['families']) == 4
    for name in summary['families']:
        family = json.loads((ws/name).read_text())
        assert family['gli_round_trip'] and family['n_gli_terms'] > 0
        assert family['families'][0]['amplitude_terms'] == family['amplitude_terms']
        assert all('FCFAConvert' not in term['coeff_wl'] for term in family['amplitude_terms'])
    result = json.loads((ws/'result.json').read_text())
    assert sum(k.startswith('FeynCalc GLI vs Wick') and v for k,v in result['checks'].items()) == 4
    assert all(job['checksums_ok'] for job in summary['jobs'])
    spec = ws/'xy.json'
    bad = ws/'bad.m'
    bad.write_text('FeynAmpList[Process -> {}][ $Failed ]')
    entry = server.generate_script(stage='feyncalc', workspace_dir=str(ws), spec_path=str(spec),
        options={'amp_file':str(bad),'output_subdir':'invalid'})['entry_script_path']
    response = server.wolfram_eval_quick(workspace_dir=str(ws), profile='local', timeout_sec=50,
        script_path=entry)
    assert response['exit_code'] != 0 and 'Invalid FeynAmpList' in response['stdout']
    assert not (ws/'invalid/amplitude_family.json').exists()
