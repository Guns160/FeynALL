"""Benchmark 04: reference data are used only after the local job finishes."""

import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import mpmath as mp
import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/feynall'
PAPER = ROOT / 'benchmarks/papers/04_linear_propagator_hqet'
SCRIPT = PAPER / 'run_subtropica.wl'
VERIFY_J9 = PAPER / 'verify_j9.py'
SUBTROPICA_INIT = PLUGIN / 'engines/subtropica/Kernel/init.m'
sys.path.insert(0, str(ROOT / 'benchmarks'))
sys.path.insert(0, str(PLUGIN / 'mcp_server/src'))
from run_benchmarks import safe_eval_mpmath  # noqa: E402


def _load_verify_j9():
    spec = importlib.util.spec_from_file_location('verify_j9_test_mod', str(VERIFY_J9))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _find_wolframscript() -> str | None:
    for candidate in (
        os.environ.get('FEYNALL_WOLFRAMSCRIPT'),
        shutil.which('wolframscript'),
        str(Path.home() / '.local/bin/wolframscript'),
    ):
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def test_hqet_solver_independent_of_reference():
    source = SCRIPT.read_text(encoding='utf-8')
    assert 'benchmark.json' not in source and 'expected_' not in source
    assert 'PowerExpand[' not in source
    assert 'STSymanzik[' in source and 'STExpandIntegral[' in source
    assert 'NIntegrate[' in source and 'Series[' in source


def _synthetic_j9_pair(sym_m1: str = 'Hlog[1, {2, -1}] + Zeta[3]', num_m1_re: str = '31.110798372869326404695145858643'):
    msbar = {
        '-4': {'re': '-0.25', 'im': '0'},
        '-3': {'re': '0.69314718055994530941723212145818', 'im': '0'},
        '-2': {'re': '-7.3696352854763526984393131907393', 'im': '0'},
        '-1': {'re': '31.110798372869326404695145858643', 'im': '0'},
    }
    num_msbar = dict(msbar)
    num_msbar['-1'] = {'re': num_m1_re, 'im': '0'}
    analytic = {
        'benchmark_id': '04_linear_propagator_hqet',
        'companion_hqet_2loop': {
            'status': 'subtracted',
            'fixed_point_status': 'computed_unverified',
            'target_order': -1,
            'lowest_face_order': -4,
            'face_count': 16,
            'face_dimensions': [1] + [2] * 4 + [3] * 6 + [4] * 4 + [5],
            'leading_quadrature_max_error': 0.0,
            'leading_at_y1': '-0.25',
            'fixed_point': {
                'a12': '1/2',
                'y': '1',
                'indices': [1, 1, 1, 1, 1, 1, -1, 0, 0],
                'master': 'J9',
                'eps_coefficients_symbolic': {
                    '-4': '-1/4',
                    '-3': '0',
                    '-2': '(-5*Pi^2)/8 - Log[2]^2/2',
                    '-1': sym_m1,
                },
                'msbar_coefficients': msbar,
            },
        },
    }
    numeric = {
        'stage': 'amflow_numeric',
        'family_id': 'softad2l',
        'loop_order': 2,
        'D0': 4,
        'ibp_reducer': 'Blade',
        'recursion_mode': 'AMF',
        'precision_digits': 30,
        'amflow_epsorder_used': 5,
        'target_max_eps_order': -1,
        'msbar_factor_applied': True,
        'integrals': [
            {
                'indices': [1, 1, 1, 1, 1, 1, -1, 0, 0],
                'leading_order': -4,
                'max_eps_order': -1,
                'msbar_factor_applied': True,
                'eps_coefficients': num_msbar,
            }
        ],
    }
    return analytic, numeric


def test_verify_j9_accepts_clean_and_rejects_delta_or_periods():
    vj = _load_verify_j9()

    # Clean 4-pole match passes
    analytic, numeric = _synthetic_j9_pair()
    report = vj.compare(analytic, numeric)
    assert report['target_verified'] is True
    assert set(report['orders']) == {'-4', '-3', '-2', '-1'}
    assert all(row['passed'] and row['matched_digits'] >= 20.0 for row in report['orders'].values())

    # Precision below 20 digits fails cleanly (never silently passes)
    a_low, n_low = _synthetic_j9_pair(num_m1_re='31.110798372869326499999999999999')
    low_report = vj.compare(a_low, n_low)
    assert low_report['target_verified'] is False
    assert low_report['orders']['-1']['passed'] is False

    # Every unsimplified delta, unevaluated period, or invalid Hlog MUST be rejected
    bad_exprs = [
        'I*Pi*delta[x2] + Zeta[3]',
        'HyperIntica`delta[x6] + 1',
        'ZeroOnePeriod[{0, 4/3}]',
        'ZeroInfPeriod[{1, -1}]',
        'ZeroOnePeriodReduced[{0, -3}]',
        'TryReduceZeroOnePeriod[{0, 4/3}]',
        'Inactive[ZeroInfPeriod][{1, -1}]',
        'Mpl[{2}, {-1}]',
        'mzv[1, 3]',
        'NOLR',
        'HyperInt[x]',
        'Hlog[Infinity, {0, -1}]',
        'Hlog[1, {1/2, -1}]',
        'Hlog[1, {1, -1}]',
        'Hlog[1, {-1, 0}]',
        'Hlog[1, {0, x}]',
        'Hlog[1, {}]',
        'Hlog',
        '$Failed',
    ]
    for bad in bad_exprs:
        a_bad, n_bad = _synthetic_j9_pair(sym_m1=bad)
        with pytest.raises(ValueError):
            vj.compare(a_bad, n_bad)


def test_verify_j9_locate_reduction_evidence_and_benchmark_record(tmp_path):
    vj = _load_verify_j9()

    # 1. Missing folder raises ValueError
    empty = tmp_path / 'empty'
    empty.mkdir()
    with pytest.raises(ValueError):
        vj._locate_j9_reduction_evidence(empty)

    # 2. AMFlow 2.0 BlackBoxAMFlowLinear final 0/reduction artifact is accepted
    amf2 = tmp_path / 'amf2'
    red = amf2 / 'cache/softad2l_amflow/0/reduction'
    red.parent.mkdir(parents=True)
    red.write_text('{{j[softad2l, 1, 1, 1, 1, 1, 1, 0, 0, -1]}, {j[softad2l, 1, 1, 1, 1, 1, 1, -1, 0, 0] -> {1}}}\n',
                   encoding='utf-8')
    assert vj._locate_j9_reduction_evidence(amf2) == red

    # 3. Legacy 0/results/table artifact is also accepted
    legacy = tmp_path / 'legacy'
    tbl = legacy / 'cache/softad2l_amflow/0/results/table'
    tbl.parent.mkdir(parents=True)
    tbl.write_text('{j[softad2l, 1, 1, 1, 1, 1, 1, -1, 0, 0] -> j[softad2l, 1, 1, 1, 1, 1, 1, -1, 0, 0]}\n',
                   encoding='utf-8')
    assert vj._locate_j9_reduction_evidence(legacy) == tbl

    # 4. Reduction file lacking J9 rule is rejected
    wrong = tmp_path / 'wrong'
    wred = wrong / 'cache/softad2l_amflow/0/reduction'
    wred.parent.mkdir(parents=True)
    wred.write_text('{{}, {j[softad2l, 1, 1, 0, 0, 0, 0, 0, 0, 0] -> {1}}}\n', encoding='utf-8')
    with pytest.raises(ValueError):
        vj._locate_j9_reduction_evidence(wrong)

    # 5. benchmark.json J9 verification evidence is internally consistent (>= 20 digits across all 4 poles)
    bench = json.loads((PAPER / 'benchmark.json').read_text(encoding='utf-8'))
    comp = bench['physics']['companion_hqet_2loop']
    assert comp['target_verified'] is True
    assert comp['verification_scope'] == 'fixed_point_poles_only'
    ev = comp['verification_evidence']
    assert ev['measure'] == 'MSbar' and ev['target_digits'] >= 20
    assert set(ev['orders']) == {'-4', '-3', '-2', '-1'}
    with mp.workdps(60):
        for order, row in ev['orders'].items():
            assert row['passed'] is True
            x = mp.mpc(row['analytic_msbar']['re'], row['analytic_msbar']['im'])
            y = mp.mpc(row['numeric_msbar']['re'], row['numeric_msbar']['im'])
            err = abs(x - y) / max(1, abs(x), abs(y))
            assert err < mp.mpf(10) ** -20, order
            assert row['matched_digits'] >= 20.0, order


def check_gauge_link(data):
    bench = json.loads((PAPER / 'benchmark.json').read_text(encoding='utf-8'))
    target = bench['target_integrals'][0]
    assert data['benchmark_id'] == bench['id'] and data['target'] == target['id']
    assert data['msbar_factor_applied'] is False
    assert 0 <= data['quadrature_abs_error'] < 1e-34
    coeffs = data['eps_coefficients']
    published = target['expected_numeric']
    symbolic = target['expected_analytic']['eps_coefficients_mpmath_expr']
    assert set(coeffs) == set(symbolic) == set(published['eps_coefficients'])
    with mp.workdps(65):
        for k, pair in coeffs.items():
            actual = mp.mpc(pair['re'], pair['im'])
            ref = published['eps_coefficients'][k]
            numeric = mp.mpc(ref['re'], ref['im'])
            analytic = safe_eval_mpmath(symbolic[k], dps=65)
            assert abs(actual - analytic) < mp.mpf('1e-48'), k
            err = abs(actual - numeric) / max(abs(numeric), 1)
            assert err < mp.mpf(10) ** -published['precision_digits'], k
            print(k, 'published error:', mp.nstr(err, 6), 'analytic:', mp.nstr(abs(actual - analytic), 6))


@pytest.mark.skipif(os.getenv('FEYNALL_LIVE_HEP') != '1', reason='requires local Wolfram and polymake')
def test_hqet_rejection_logic_live(tmp_path):
    ws = _find_wolframscript()
    assert ws, 'wolframscript not found'
    source = SCRIPT.read_text(encoding='utf-8')
    wl_string_line = next(line for line in source.splitlines() if line.startswith('wlString['))
    re_start = source.index('realPeriodWordQ[w_] :=')
    re_end = source.index('\nfixedPointPoles[')
    helpers_def = source[re_start:re_end]

    val_ok = '0.6796935276221742029783097556542575988946614206065561+9.9378834718898888994495905527296932452055338960859028E-78*I'
    val_bad_im = '0.6796935276221742029783097556542575988946614206065561+1.0000000000000000000000000000000000000000000000000000E-10*I'

    mock_tiny_im = tmp_path / 'mock_ginsh_tiny_im.sh'
    mock_tiny_im.write_text(f'#!/bin/sh\nprintf "%s\\n" "{val_ok}"\nexit 0\n', encoding='utf-8')
    mock_tiny_im.chmod(mock_tiny_im.stat().st_mode | stat.S_IXUSR)

    mock_big_im = tmp_path / 'mock_ginsh_big_im.sh'
    mock_big_im.write_text(f'#!/bin/sh\nprintf "%s\\n" "{val_bad_im}"\nexit 0\n', encoding='utf-8')
    mock_big_im.chmod(mock_big_im.stat().st_mode | stat.S_IXUSR)

    work_dir = tmp_path / 'work'
    work_dir.mkdir()
    init_escaped = str(SUBTROPICA_INIT).replace('\\', '\\\\').replace('"', '\\"')
    harness = tmp_path / 'test_hqet_rejection.wl'
    harness.write_text(
        f'''
Block[{{Global`$STSubkernelMode = True}}, Get["{init_escaped}"]];
{wl_string_line}
{helpers_def}
e = SubTropica`eps;
work = {json.dumps(str(work_dir))};

(* 1. Exact symbolic delta[x2] and delta[x6] coefficients vanish identically under reduceEndpoint *)
d2 = I*Pi*Hlog[1, {{-1, 2}}] - I*Pi*Hlog[1, {{0, -3}}] + I*Pi*Hlog[1, {{0, 4/3}}] +
     I*Pi*Hlog[1, {{2, -1}}] + (I/2)*Pi*Log[4/3]^2 + I*Pi*Log[2]^2 - I*Pi*Log[4/3]*Log[4] + I*Pi*mzv[2];
d6 = (-I/3)*Pi^3 + 2*I*Pi*mzv[2];
Print["D2_ZERO=", TrueQ[reduceEndpoint[d2] === 0]];
Print["D6_ZERO=", TrueQ[reduceEndpoint[d6] === 0]];

(* These four weight-three periods survive the bundled HyperIntica reduction of J9. *)
words = {{{{-2, 0, 1}}, {{-1/2, 0, 1}}, {{0, -2, 1}}, {{0, -1/2, 1}}}};
periods = HyperIntica`TryReduceZeroOnePeriod /@ words;
exact = HyperIntica`Hlog[1, #] & /@ words;
Print["PERIODS_OK=", (reduceEndpoint /@ periods) === exact &&
  reduceEndpoint[Total[periods]/2 - Total[exact]/2] === 0 && validFixedPointValuesQ[exact, e]];
unsafe = HyperIntica`TryReduceZeroOnePeriod /@ {{{{}}, {{1, -2}}, {{-2, 0}}, {{0, 1/2, 1}}, {{0, x, 1}}, {{0, -2., 1}}}};
unsafe = Join[unsafe, {{Global`TryReduceZeroOnePeriod[{{0, -2, 1}}], HyperIntica`delta[x2] + First[periods]}}];
Print["UNSAFE_REJECTED=", AllTrue[unsafe, !validFixedPointValuesQ[{{reduceEndpoint[#]}}, e] &]];

(* 2. Clean convergent real-path values accepted; unsimplified delta/periods/invalid Hlog rejected *)
Print["CLEAN_OK=", validFixedPointValuesQ[{{-1/4, 0, -5*Pi^2/8 - Log[2]^2/2, Hlog[1, {{2, -1}}] + Zeta[3]}}, e]];
badCases = {{
  HyperIntica`delta[x2],
  Global`delta[x6],
  HyperIntica`ZeroOnePeriod[unevalWord],
  Inactive[HyperIntica`ZeroOnePeriod][{{0, 4/3}}],
  HyperIntica`ZeroInfPeriod[{{1, -1}}],
  HyperIntica`TryReduceZeroOnePeriod[{{0, -3}}],
  HyperIntica`Mpl[{{2}}, {{-1}}],
  HyperIntica`mzv[1, 3],
  Inactive[HyperIntica`ZeroInfPeriod][{{1, -1}}],
  Hlog[Infinity, {{0, -1}}],
  Hlog[1, {{1/2}}],
  Hlog[1, {{1, -1}}],
  Hlog[1, {{-1, 0}}],
  Hlog[1, {{0, x}}],
  Hlog,
  NOLR,
  HyperInt[1]
}};
failedBad = Select[badCases, validFixedPointValuesQ[{{-1/4, 0, 0, #}}, e] &];
If[failedBad =!= {{}}, Print["UNREJECTED=", InputForm[failedBad]]];
Print["ALL_BAD_REJECTED=", failedBad === {{}}];

(* 3. GiNaC sub-1e-45 imaginary round-off accepted; non-negligible imaginary part rejected *)
vals = {{-1/4, 0, 0, Hlog[1, {{-1, 0, -1/3}}]}};
SubTropica`$GinshCommand = {json.dumps(str(mock_tiny_im))};
resTiny = fixedPointNumbers[vals, e];
Print["TINY_IM_OK=", AssociationQ[resTiny] && resTiny["-1"]["im"] === "0"];
SubTropica`$GinshCommand = {json.dumps(str(mock_big_im))};
resBig = fixedPointNumbers[vals, e];
Print["BIG_IM_REJECTED=", resBig === $Failed];
''',
        encoding='utf-8',
    )
    proc = subprocess.run(
        [ws, '-file', str(harness)],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    assert proc.returncode == 0, f'stderr={proc.stderr}\nstdout={proc.stdout}'
    for marker in ('D2_ZERO=True', 'D6_ZERO=True', 'PERIODS_OK=True', 'UNSAFE_REJECTED=True',
                   'CLEAN_OK=True', 'ALL_BAD_REJECTED=True',
                   'TINY_IM_OK=True', 'BIG_IM_REJECTED=True'):
        assert marker in proc.stdout, proc.stdout
    assert list(work_dir.glob('j9-*.ginsh')) == []


@pytest.mark.skipif(os.getenv('FEYNALL_LIVE_HEP') != '1', reason='requires local Wolfram and polymake')
def test_hqet_live(tmp_path, monkeypatch):
    monkeypatch.setenv('FEYNALL_PLUGIN_ROOT', str(PLUGIN))
    monkeypatch.setenv('FEYNALL_DATA_DIR', str(tmp_path / 'data'))
    monkeypatch.setenv('OMP_NUM_THREADS', '1')
    from feynall_mcp import server

    kernel = Path('/Applications/Mathematica.app/Contents/MacOS/MathKernel')
    if kernel.is_file():
        (tmp_path / '.feynall.json').write_text(json.dumps({'profiles': {'local': {
            'type': 'local', 'wolframscript': str(kernel), 'max_threads': 1,
        }}}))
    entry = tmp_path / 'input' / SCRIPT.name
    entry.parent.mkdir()
    shutil.copyfile(SCRIPT, entry)  # neither benchmark.json nor any prior output is staged
    ws = str(tmp_path)
    job = server.submit_job(ws, 'subtropica', str(entry), profile='local',
                            resources={'stage_inputs': True, 'threads': 1})
    jid = job['job_id']
    deadline = time.monotonic() + 280
    while time.monotonic() < deadline:
        state = server.job_status(ws, jid, wait_seconds=6)['state']
        if state not in {'QUEUED', 'RUNNING'}:
            break
    else:
        server.job_cancel(ws, jid)
        pytest.fail('HQET job exceeded its time limit')
    fetched = server.job_fetch_outputs(ws, jid)
    directory = Path(fetched['dest_dir'])
    print('Fetched:', directory, state)
    assert fetched['checksums_ok']
    output = directory / 'out_subtropica.json'
    assert output.is_file(), server.job_logs(ws, jid)
    data = json.loads(output.read_text(encoding='utf-8'))
    check_gauge_link(data)
    assert state == 'SUCCEEDED', server.job_logs(ws, jid)
    companion = data['companion_hqet_2loop']
    assert companion['status'] == 'subtracted'
    assert companion['target_verified'] is False  # standalone solver has no external reference supplied
    assert companion['fixed_point_status'] == 'computed_unverified'
    assert companion['lowest_face_order'] == -4 and companion['target_order'] == -1
    assert companion['face_count'] == len(companion['face_dimensions']) == 16
    assert sorted(companion['face_dimensions']) == [1] + [2]*4 + [3]*6 + [4]*4 + [5]
    assert companion['leading_quadrature_max_error'] < 1e-25
    assert mp.mpf(companion['leading_at_y1']) == mp.mpf('-0.25')
    fp = companion['fixed_point']
    assert fp['master'] == 'J9' and fp['indices'] == [1, 1, 1, 1, 1, 1, -1, 0, 0]
    assert fp['a12'] == '1/2' and fp['y'] == '1'
    vj = _load_verify_j9()
    vj._validate_symbolic_coefficients(fp['eps_coefficients_symbolic'])
    assert fp['eps_coefficients_symbolic']['-4'] == '-1/4'
    assert fp['eps_coefficients_symbolic']['-3'] == '0'
    assert fp['eps_coefficients_symbolic']['-2'] == '(-5*Pi^2)/8 - Log[2]^2/2'
    assert (directory / 'hqet_subtractions.wl').stat().st_size > 0
