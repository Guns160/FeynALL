"""Benchmark 04: reference data are used only after the local job finishes."""

import json
import os
import shutil
import sys
import time
from pathlib import Path

import mpmath as mp
import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'plugins/feynall'
PAPER = ROOT / 'benchmarks/papers/04_linear_propagator_hqet'
SCRIPT = PAPER / 'run_subtropica.wl'
sys.path.insert(0, str(ROOT / 'benchmarks'))
sys.path.insert(0, str(PLUGIN / 'mcp_server/src'))
from run_benchmarks import safe_eval_mpmath  # noqa: E402


def test_hqet_solver_independent_of_reference():
    source = SCRIPT.read_text(encoding='utf-8')
    assert 'benchmark.json' not in source and 'expected_' not in source
    assert 'PowerExpand[' not in source
    assert 'STSymanzik[' in source and 'STExpandIntegral[' in source
    assert 'NIntegrate[' in source and 'Series[' in source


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
    assert companion['target_verified'] is False  # no D.11 reference supplied
    assert companion['lowest_face_order'] == -4 and companion['target_order'] == -1
    assert companion['face_count'] == len(companion['face_dimensions']) == 16
    assert sorted(companion['face_dimensions']) == [1] + [2]*4 + [3]*6 + [4]*4 + [5]
    assert companion['leading_quadrature_max_error'] < 1e-25
    assert mp.mpf(companion['leading_at_y1']) == mp.mpf('-0.25')
    assert (directory / 'hqet_subtractions.wl').stat().st_size > 0
