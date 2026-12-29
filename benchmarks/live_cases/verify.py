"""仅验收已经完成的四题输出。此脚本和对照值不放进插件包。"""
from __future__ import annotations

import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(root):
    counts = {'mass': (1, 8), 'vector': (1, 3), 'higgs': (2, 12), 'magnetic': (1, 12)}
    rows = read(root/'summary.json')
    require(len(rows) == len(counts) and {r['case'] for r in rows} == set(counts), '题目不完整')
    outputs = {}
    for row in rows:
        case = row['case']
        ws = root/case
        records = read(ws/'input/insertions.json')
        require(read(ws/'summary.json') == row, case+' 汇总不一致')
        require(read(ws/'01_model/feynrules_summary.json')['hermiticity'] == 'passed', case+' 厄米性')
        for loop, expected in enumerate(counts[case], 1):
            subset = [r for r in records if r['loop'] == loop]
            manifest = read(ws/f'L{loop}/diagrams_manifest.json')
            labels = {g['label'] for g in manifest['selected_diagrams']}
            require(len(subset) == expected == len(labels) == manifest['total_diagrams'] and
                    labels == {r['graph'] for r in subset}, f'{case} L{loop} 图清单')
            for r in subset:
                require(sha256((ws/r['amplitude']).read_bytes()).hexdigest() == r['sha256'], r['amplitude'])
        jobs = read(ws/'jobs.json')
        require(jobs == row['jobs'] and len(jobs) == (2 if case == 'magnetic' else 1) and
                all(j['state'] == 'SUCCEEDED' and j['checksums_ok'] is True for j in jobs), case+' 作业')
        result = read(ws/'result.json')
        require(result == read(ws/jobs[-1]['path']/'physics.json'), case+' 内核结果不一致')
        checks = result['checks']
        require(len(checks) == row['checks'] > 0 and all(v is True for v in checks.values()), case+' 检查失败')
        outputs[case] = result
        print(case, len(records), '张图，', len(checks), '项检查')

    mass = outputs['mass']['result']['points']
    expected = {(3, 1): '-11.208184412305751', (3, 2): '-19.315416366503519',
                (4, 1): '-10.166817501134120', (4, 2): '-17.613292153621416'}
    require(len(mass) == 4 and {(p['nl'], p['mu/M']) for p in mass} == set(expected), '质量点')
    for point in mass:
        u = point['mu/M']
        c1 = {1: '-1.333333333333333', 2: '-2.719627694453224'}[u]
        c2 = expected[point['nl'], u]
        for name, target in [('c1', c1), ('c2', c2)]:
            require(abs(Decimal(point[name])-Decimal(target)) < Decimal('1e-15'), '质量 '+name)
    form = outputs['higgs']['formFactors']
    require(form['LO'] == '1 + (7*tau)/30 + (2*tau^2)/21' and
            form['coefficientOfAlphaSOverPi'] == '-1 + (122*tau)/135 + (8864*tau^2)/14175', '双光子系数')
    mag = outputs['magnetic']
    require(abs(Decimal(mag['same_flavor_decimal']) - Decimal('-0.3284789655791937845821728169649')) < Decimal('1e-29'), '同味磁矩')
    vp = {'2/5':'0.059654142995874507521', '1':'0.015687421859102682611', '5/2':'0.0031713023072637853279'}
    require(len(mag['points']) == len(vp) and {r['x'] for r in mag['points']} == set(vp), '磁矩点')
    for point in mag['points']:
        require(abs(Decimal(point['VP_Euclidean'])-Decimal(vp[point['x']])) < Decimal('1e-21'), '真空极化')
    vector = outputs['vector']
    require(vector['C1'] == '16/15 + (3104*as)/1215 + (32*as*ll)/15', '矢量流系数')
    require(sum(k.startswith('FeynCalc GLI vs Wick') for k in vector['checks']) == 4, '矢量流逐图核对')
    for key in ('xy', 'xgyg', 'xygg', 'xggy'):
        family = read(root/'vector/03_amplitude'/key/'amplitude_family.json')
        require(family['gli_round_trip'] and family['family_id'] == key and
                family['n_gli_terms'] == len(family['families'][0]['amplitude_terms']) > 0, key+' GLI')
    print('全部通过：模型、图、作业、回收结果、矢量流 GLI 与固定物理回归值。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    verify(parser.parse_args().output)
