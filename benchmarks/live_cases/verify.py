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


FAMILIES = {
    'faMass': ([[1], [2]], 1, 3),
    'faVac': ([[1, 1, 1]], 2, 0),
    'faOS': ([[1, 1, 0, 0, 1], [0, 0, 1, 1, 1]], 2, 2),
}


def verify_masters(root, key):
    targets, loops, order = FAMILIES[key]
    base = root/'masters'/key
    info = read(base/'evidence.json')
    jobs = read(base/'jobs.json')
    require(jobs == info['jobs'] and [j['stage'] for j in jobs] == ['subtropica','amflow'] and
            all(j['state']=='SUCCEEDED' and j['checksums_ok'] is True for j in jobs), '双后端作业')
    report = read(base/info['verification'])
    require(info['targets'] == targets and info['order'] == order and info['family']['family_id'] == key, key+' 契约')
    require(report['passed'] is True and report['target_digits'] >= 20 and
            len(report['integrals']) == len(targets) and info['min_digits'] >= 20, '双后端精度')
    table = base/info['blade_table']
    rules = ''.join(table.read_text().split())
    require(sha256(table.read_bytes()).hexdigest() == info['blade_sha256'] and
            f'j[{key},' in rules and '->' in rules, 'Blade 约化表')
    if key == 'faMass':
        require('j[faMass,2]->(1-eps)*j[faMass,1]' in rules, 'Blade 约化关系')
    for job, kind in zip(jobs, ('analytic', 'numeric')):
        name = f'master_integrals_{kind}.json'
        item = info['files'][name]
        path = base/job['path']/name
        require(path == base/item['path'] and path.parent.name == job['id'] and
                sha256(path.read_bytes()).hexdigest() == item['sha256'] == report['provenance'][kind+'_sha256'], name)
        result = read(path)
        require(result['family_id']==key and result['D0']==4 and
                [r['indices'] for r in result['integrals']]==targets, key+' 积分族')
        if kind == 'numeric':
            require(result['ibp_reducer']=='Blade' and result['msbar_factor_applied'] is True and
                    result['recursion_mode']=='AMF' and result['loop_order']==loops and
                    result['target_max_eps_order']==order and result['amflow_epsorder_used']>=order+2*loops+2,
                    'AMFlow 约定')
        else:
            require(result['normalization_wl']=='Automatic' and result['order']==order and
                    [i['sign_factor_applied'] for i in result['integrals']]==[(-1)**sum(t) for t in targets], '解析约定')
    for item in report['integrals']:
        require(item['passed'] and [o['eps_power'] for o in item['orders'] if o['passed'] and o['eps_power']>=-loops]
                == list(range(-loops,order+1)), '缺少逐阶比较')
    return info


def verify(root):
    counts = {'mass': (1, 8), 'vector': (1, 3), 'higgs': (2, 12), 'magnetic': (1, 12)}
    rows = read(root/'summary.json')
    require(len(rows) == len(counts) and {r['case'] for r in rows} == set(counts), '题目不完整')
    shared = {key:verify_masters(root, key) for key in FAMILIES}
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
        families = {'faMass', 'faOS' if case in ('mass','magnetic') else 'faVac'}
        require(set(row['master_inputs']) == families and
                all(row['backend_scope'][k] is True for k in ('SubTropica','AMFlow','Kira_FIRE_Blade')), case+' 双后端')
        dest = ws/jobs[-1]['path']
        for key in families:
            targets, loops, order = FAMILIES[key]
            item = row['master_inputs'][key]
            require(item['jobs']==[j['id'] for j in shared[key]['jobs']] and
                    item['min_digits']==shared[key]['min_digits'] and
                    item['evidence']==f'masters/{key}/evidence.json', case+' 主积分来源')
            proof = read(dest/f'{key}_master_check.json')
            require(proof['orders']==list(range(-loops,order+1)) and proof['targets']==targets, case+' 主积分覆盖')
            for kind in ('analytic','numeric'):
                name = f'master_integrals_{kind}.json'
                digest = shared[key]['files'][name]['sha256']
                require(proof[kind+'_sha256']==digest and all(sha256((d/(key+'_'+name)).read_bytes()).hexdigest()==digest
                        for d in (ws/'input',dest)), case+' 后端数据不一致')
        checks = result['checks']
        require(all(checks.get('SubTropica + AMFlow '+part) is True for part in ('vacuum','two-loop')), case+' 组合检查')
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
    print('全部通过：模型、图、Blade 约化、双后端系数、交接哈希、矢量流 GLI 与固定物理回归值。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    verify(parser.parse_args().output)
