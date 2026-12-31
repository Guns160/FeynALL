"""四题共用的主积分族。每次运行只算一次，禁止旧作业或参考答案作为输入。"""
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil

from model_check import PLUGIN, server

DIGITS = 20
FILES = ('master_integrals_analytic.json', 'master_integrals_numeric.json')
# 完整标量积基、目标指标与所需最高阶。质量及外态动量都用重粒子质量作单位。
FAMILIES = {
    'faMass': (dict(loops=['l1'], propagators_wl=['l1^2-1']), [[1], [2]], 3),
    'faVac': (dict(loops=['k','l'], propagators_wl=['k^2-1','l^2-1','(k-l)^2']), [[1,1,1]], 0),
    'faOS': (dict(loops=['k','l'], external_momenta=['p'], kinematics_wl=['p^2 -> 1'],
                  propagators_wl=['k^2','l^2','(k+p)^2-1','(l+p)^2-1','(k+l+p)^2-1']),
             [[1,1,0,0,1], [0,0,1,1,1]], 2),
}


def families_for(case):
    return ('faMass', 'faOS' if case in ('mass','magnetic') else 'faVac')


def _blade_candidates(home=None, system=None, machine=None):
    root = (Path(home) if home is not None else Path.home()) / '.feynall' / 'engines' / 'blade'
    sys_name = (system if system is not None else platform.system()).lower()
    arch = (machine if machine is not None else platform.machine()).lower()
    candidates = []
    if sys_name == 'darwin' and arch in ('arm64', 'aarch64'):
        candidates.extend([root / 'apple-silicon' / 'blade', root / 'apple-silicon'])
    elif sys_name == 'linux':
        candidates.extend([root / 'linux' / 'blade', root / 'linux'])
    candidates.append(root)
    return candidates


def _is_valid_blade_dir(path):
    return all((Path(path) / name).is_file() for name in ('Blade.wl', 'install.m'))


def resolve_blade_dir(blade_dir=None, *, home=None, system=None, machine=None):
    if blade_dir is not None and str(blade_dir).strip():
        return Path(blade_dir).expanduser().resolve()
    env_blade = (os.getenv('FEYNALL_BLADE_DIR') or '').strip()
    if env_blade:
        return Path(env_blade).expanduser().resolve()
    candidates = _blade_candidates(home=home, system=system, machine=machine)
    for candidate in candidates:
        resolved = candidate.expanduser().resolve()
        if _is_valid_blade_dir(resolved):
            return resolved
    return candidates[0].expanduser().resolve()


def dump(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')


def validate(ws, path, schema):
    result = server.spec_validate(schema_type=schema, path=str(path), workspace_dir=str(ws))
    if not result['valid'] or result['warnings']:
        raise ValueError(result)
    return json.loads(path.read_text(encoding='utf-8'))


def verify_pair(ws, key, analytic, numeric):
    family, targets, order = FAMILIES[key]
    loops = len(family['loops'])
    a, n = (validate(ws, path, path.stem) for path in (analytic, numeric))
    if (a['stage'] != 'subtropica_analytic' or a['normalization_wl'] != 'Automatic'
            or a['apply_universal_sign'] is not True or a['order'] != order or a['D0'] != 4
            or [i['sign_factor_applied'] for i in a['integrals']] != [(-1)**sum(t) for t in targets]
            or n['stage'] != 'amflow_numeric' or n['D0'] != 4 or n['loop_order'] != loops
            or n['ibp_reducer'] != 'Blade' or n['msbar_factor_applied'] is not True
            or n['recursion_mode'] != 'AMF' or n['precision_digits'] < DIGITS
            or n['amflow_epsorder_used'] < order + 2*loops + 2 or n['target_max_eps_order'] != order):
        raise ValueError('主积分测度、求解器或展开阶数不一致')
    for obj in (a, n):
        if obj['family_id'] != key or [i['indices'] for i in obj['integrals']] != targets:
            raise ValueError('主积分族或指标错误')
        if [i['id'] for i in obj['integrals']] != [f'M{j+1}' for j in range(len(targets))]:
            raise ValueError('后端主积分编号不一致')
    for item in n['integrals']:
        if item['msbar_factor_applied'] is not True or item['max_eps_order'] != order:
            raise ValueError('数值主积分的测度或展开阶数错误')
        for power in range(-loops,order+1):
            pair = item['eps_coefficients'].get(str(power))
            if not isinstance(pair, dict) or not {'re','im'} <= pair.keys():
                raise ValueError(f'数值主积分缺少阶次或复数分量：{power}')
    for i in a['integrals']:
        if i.get('eps_coefficients_mpmath_expr') or set(i['eps_coefficients_symbolic']) != set(map(str, range(-loops, order+1))):
            raise ValueError('解析系数不完整或存在另一套比较输入')
    report = server.compare_numeric(str(analytic), str(numeric), target_digits=DIGITS, workspace_dir=str(ws))
    if not report['passed']:
        raise ValueError(report['integrals'])
    return report


def solve(ws, key, run_job, blade_dir=None, *, run_pair=None):
    ws.mkdir(parents=True)
    os.environ.setdefault('FEYNALL_ENGINES_ROOT', str(Path.home() / '.feynall' / 'engines'))
    os.environ['FEYNALL_DATA_DIR'] = str(ws/'data')
    blade = resolve_blade_dir(blade_dir)
    if not _is_valid_blade_dir(blade):
        raise FileNotFoundError(f'需要已编译的 Blade 和 FiniteFlow，请指定 --blade-dir：{blade}')
    base, targets, order = FAMILIES[key]
    family = dict(base, family_id=key, feynman_prescriptions=[1]*len(base['loops']),
                  cut_vector=[0]*len(base['propagators_wl']))
    spec = ws/'family.json'
    dump(spec, {'diagram_label':key, 'families':[family]})
    validate(ws, spec, 'amplitude_family')
    pak = server.pak_canonicalize(str(spec), targets, str(ws))
    hashes = [i['pak_integral_hash'] for i in pak['unique_representatives']]
    cache = server.mi_cache_lookup('lookup', pak_hashes=hashes, min_eps_order=order)
    if len(hashes) != len(targets) or pak['scaleless_count'] or cache['hit_count']:
        raise ValueError('需要独立的新工作区及非无标度目标')
    conversions = {name:server.convert_conventions(str(spec), 'feyncalc', name, targets, str(ws), order)
                   for name in ('subtropica', 'amflow')}
    dump(ws/'preflight.json', {'pak':pak, 'cache':cache, 'conventions':conversions})
    jobs, outputs, requests = [], [], []
    for stage, name, settings in (
        ('subtropica', FILES[0], dict(order=order)),
        ('amflow', FILES[1], dict(target_max_eps_order=order, precision_digits=25, threads=1,
                                blade_dir=str(blade))),
    ):
        # 相对输出写入本次隔离作业，不能只校验日志和脚本的校验和。
        opts = dict(settings, integrals=targets, output_json_path='./'+name)
        entry = Path(server.generate_script(stage, str(ws), str(spec), opts)['entry_script_path'])
        requests.append((stage, entry, {'threads': 1, 'stage_inputs': True}))
    if run_pair is None:
        destinations = (run_job(ws, entry, jobs, stage=stage) for stage, entry, _ in requests)
    else:
        destinations = run_pair(ws, requests, jobs)
    for (stage, _, _), name, dest in zip(requests, FILES, destinations, strict=True):
        if not (dest/name).is_file():
            raise RuntimeError(f'{stage} 未回收 {name}')
        outputs.append(dest/name)
    table = outputs[1].parent/f'cache/{key}_amflow/0/results/table'
    if not table.is_file() or f'j[{key},' not in table.read_text():
        raise RuntimeError('未回收到真实 Blade 约化表')
    report = verify_pair(ws, key, *outputs)
    evidence = {'family':family, 'targets':targets, 'order':order, 'jobs':jobs,
                'blade_table':str(table.relative_to(ws)), 'blade_sha256':sha256(table.read_bytes()).hexdigest(),
                'verification':'06_report/verification_report.json',
                'min_digits':min(i['min_matching_digits'] for i in report['integrals']),
                'files':{p.name: {'path':str(p.relative_to(ws)), 'sha256':sha256(p.read_bytes()).hexdigest()}
                         for p in outputs}}
    dump(ws/'evidence.json', evidence)
    print('VERIFIED', key, 'SubTropica / AMFlow + Blade:', evidence['min_digits'], 'digits', flush=True)
    return evidence


def stage_pair(ws, key, evidence, directory):
    for name, item in evidence['files'].items():
        staged = directory/(key+'_'+name)
        shutil.copyfile(ws/item['path'], staged)
        if sha256(staged.read_bytes()).hexdigest() != item['sha256']:
            raise ValueError('求积结果在交接时发生变化：'+name)
