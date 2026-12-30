"""仅显式调用：独立作业核对 D.12 的 J9 固定点，不验证整个连通 web。"""
from __future__ import annotations

import argparse
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sys
import time

import mpmath as mp

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parents[2] / 'plugins/feynall'
INDICES = [1, 1, 1, 1, 1, 1, -1, 0, 0]
ORDERS = ('-4', '-3', '-2', '-1')
POINT = {'a12': '1/2', 'y': '1'}
DIGITS = 20


def _blade_candidates(
    home: Path | None = None,
    system: str | None = None,
    machine: str | None = None,
) -> list[Path]:
    root = (Path(home) if home is not None else Path.home()) / '.feynall' / 'engines' / 'blade'
    sys_name = (system if system is not None else platform.system()).lower()
    arch = (machine if machine is not None else platform.machine()).lower()
    candidates: list[Path] = []
    if sys_name == 'darwin' and arch in ('arm64', 'aarch64'):
        candidates.extend([root / 'apple-silicon' / 'blade', root / 'apple-silicon'])
    elif sys_name == 'linux':
        candidates.extend([root / 'linux' / 'blade', root / 'linux'])
    candidates.append(root)
    return candidates


def _is_valid_blade_dir(path: Path) -> bool:
    return all((Path(path) / f).is_file() for f in ('Blade.wl', 'install.m'))


def resolve_blade_dir(
    blade_dir: Path | str | None = None,
    *,
    home: Path | None = None,
    system: str | None = None,
    machine: str | None = None,
) -> Path:
    if blade_dir is not None and str(blade_dir).strip():
        return Path(blade_dir).expanduser().resolve()
    env_blade = (os.environ.get('FEYNALL_BLADE_DIR') or '').strip()
    if env_blade:
        return Path(env_blade).expanduser().resolve()
    candidates = _blade_candidates(home=home, system=system, machine=machine)
    for candidate in candidates:
        resolved = candidate.expanduser().resolve()
        if _is_valid_blade_dir(resolved):
            return resolved
    return candidates[0].expanduser().resolve()


_FORBIDDEN_SYMBOLIC_RE = re.compile(
    r"(?:\$(?:Failed|Aborted|TimedOut)\b|"
    r"(?<![A-Za-z0-9_])("
    r"delta|HyperInt|NOLR|TryReduceZeroOnePeriod|STIntegrate|"
    r"ZeroOnePeriod|ZeroOnePeriodReduced|ZeroInfPeriod|"
    r"ZeroInfPeriodEval|ZeroInfPeriodAsMpl|ZeroInfPeriodRescale|"
    r"Mpl|mzv|Inactive|Indeterminate|DirectedInfinity|ComplexInfinity|"
    r"Missing|Failure|Integrate|NIntegrate|SeriesCoefficient|SeriesData|"
    r"ConditionalExpression|Null|eps|a12|y"
    r")(?![A-Za-z0-9_]))"
)
_VALID_HLOG_RE = re.compile(r"(?<![A-Za-z0-9_`])(?:[A-Za-z0-9_]+`)?Hlog\[\s*1\s*,\s*\{([^}]*)\}\s*\]")
_RAT_RE = re.compile(r"^[+-]?\d+(?:/[1-9]\d*)?$")


def _validate_symbolic_coefficients(sym_coeffs: dict[str, str]) -> None:
    if set(sym_coeffs) != set(ORDERS):
        raise ValueError('解析符号系数缺少阶次')
    for order in ORDERS:
        expr = sym_coeffs[order]
        if not isinstance(expr, str) or not expr.strip():
            raise ValueError(f'空解析符号系数：{order}')
        bad = _FORBIDDEN_SYMBOLIC_RE.search(expr)
        if bad is not None:
            raise ValueError(f'解析符号系数 {order} 含未消去符号或未求值周期函数：{bad.group(0)}')

        def _check_hlog(match: re.Match[str]) -> str:
            raw_letters = [tok.strip() for tok in match.group(1).split(',') if tok.strip()]
            if not raw_letters:
                raise ValueError(f'解析符号系数 {order} 含空 Hlog 词')
            letters: list[Fraction] = []
            for tok in raw_letters:
                if not _RAT_RE.fullmatch(tok):
                    raise ValueError(f'解析符号系数 {order} 含非有理 Hlog 字母：{tok}')
                val = Fraction(tok)
                if 0 < val < 1:
                    raise ValueError(f'解析符号系数 {order} 含路径内奇异 Hlog 字母：{tok}')
                letters.append(val)
            if letters[0] == 1 or letters[-1] == 0:
                raise ValueError(f'解析符号系数 {order} 含端点发散 Hlog 词：{match.group(0)}')
            return '0'

        stripped = _VALID_HLOG_RE.sub(_check_hlog, expr)
        if re.search(r'(?<![A-Za-z0-9_])Hlog(?![A-Za-z0-9_])', stripped):
            raise ValueError(f'解析符号系数 {order} 含非法或未约化的 Hlog')


def compare(analytic, numeric):
    if analytic.get('benchmark_id') != HERE.name:
        raise ValueError('不是本基准的输出')
    companion = analytic['companion_hqet_2loop']
    point = companion['fixed_point']
    if (companion['status'] != 'subtracted' or companion['fixed_point_status'] != 'computed_unverified'
            or companion['target_order'] != -1 or companion['lowest_face_order'] != -4
            or companion['face_count'] != 16 or sorted(companion['face_dimensions']) != [1]+[2]*4+[3]*6+[4]*4+[5]
            or not 0 <= companion['leading_quadrature_max_error'] < 1e-25
            or point['master'] != 'J9' or point['indices'] != INDICES
            or any(point[k] != v for k, v in POINT.items())
            or set(point['eps_coefficients_symbolic']) != set(ORDERS)):
        raise ValueError('解析积分目标、固定点或减除面不符')
    _validate_symbolic_coefficients(point['eps_coefficients_symbolic'])
    item, = numeric['integrals']
    if (numeric['stage'] != 'amflow_numeric' or numeric['family_id'] != 'softad2l'
            or numeric['loop_order'] != 2 or numeric['D0'] != 4 or numeric['ibp_reducer'] != 'Blade'
            or numeric['recursion_mode'] != 'AMF' or numeric['precision_digits'] < DIGITS + 5
            or numeric['amflow_epsorder_used'] < 5 or numeric['target_max_eps_order'] != -1
            or item['indices'] != INDICES or item['leading_order'] != -4 or item['max_eps_order'] != -1
            or numeric['msbar_factor_applied'] is not True or item['msbar_factor_applied'] is not True):
        raise ValueError('AMFlow 目标、约化器、测度或阶数不符')
    a, b = point['msbar_coefficients'], item['eps_coefficients']
    if set(a) != set(ORDERS) or set(b) != set(ORDERS):
        raise ValueError('必须提供从四重极点到单极点的全部系数')
    errors = {}
    with mp.workdps(60):
        for order in ORDERS:
            x, y = (mp.mpc(c[order]['re'], c[order]['im']) for c in (a, b))
            if not mp.isfinite(x) or not mp.isfinite(y) or (order in ('-4', '-1') and (not x or not y)):
                raise ValueError(f'无效系数：{order}')
            if order == '-4' and abs(x - mp.mpf(companion['leading_at_y1'])) >= mp.mpf('1e-20'):
                raise ValueError('解析数值化与独立领先项不一致')
            # 零系数以绝对误差判定，非零大系数以相对误差判定。
            err = abs(x-y) / max(1, abs(x), abs(y))
            digits = round(float(-mp.log10(err)), 2) if err > 0 else 60.0
            errors[order] = {
                'analytic_msbar': {'re': str(a[order]['re']), 'im': str(a[order]['im'])},
                'numeric_msbar': {'re': str(b[order]['re']), 'im': str(b[order]['im'])},
                'mixed_error': mp.nstr(err, 24),
                'matched_digits': digits,
                'passed': bool(err < mp.mpf(10)**-DIGITS),
            }
    return {'master': 'J9', 'point': POINT, 'indices': INDICES, 'scope': 'fixed_point_poles_only',
            'measure': 'MSbar', 'target_digits': DIGITS, 'orders': errors,
            'target_verified': all(row['passed'] for row in errors.values())}


def _run_job(ws, entry, jobs, server, write, *, stage, timeout_sec=2400, resources=None):
    submission = server.submit_job(
        str(ws), stage, str(entry), profile='local',
        resources=resources or {'threads': 1, 'stage_inputs': True},
    )
    ticket = dict(workspace_dir=str(ws), job_id=submission['job_id'])
    print(entry.name, ticket['job_id'], flush=True)
    limit = time.monotonic() + timeout_sec
    try:
        while True:
            state = server.job_status(**ticket, wait_seconds=15)['state']
            if state in {'SUCCEEDED', 'FAILED', 'CANCELLED'}:
                break
            if time.monotonic() > limit:
                raise TimeoutError(ticket)
    except (KeyboardInterrupt, TimeoutError):
        server.job_cancel(**ticket)
        raise
    fetched = server.job_fetch_outputs(**ticket)
    dest = Path(fetched['dest_dir'])
    jobs.append({
        'id': ticket['job_id'],
        'stage': stage,
        'state': state,
        'path': str(dest.relative_to(ws)),
        'checksums_ok': fetched['checksums_ok'],
    })
    write(ws / 'jobs.json', jobs)
    if state != 'SUCCEEDED' or not fetched['checksums_ok']:
        raise RuntimeError((jobs[-1], server.job_logs(**ticket, tail_lines=15)))
    return dest


def _locate_j9_reduction_evidence(folder: Path) -> Path:
    """Locate the AMFlow/Blade J9 reduction artifact after BlackBoxAMFlowLinear completes."""
    candidates = (
        folder / 'cache/softad2l_amflow/0/reduction',
        folder / 'cache/softad2l_amflow/0/results/table',
    )
    for path in candidates:
        if path.is_file() and 'j[softad2l,1,1,1,1,1,1,-1,0,0]->' in ''.join(path.read_text(encoding='utf-8').split()):
            return path
    raise ValueError('未回收到目标 J9 的 Blade 规则')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='新建工作区；拒绝覆盖')
    parser.add_argument('--blade-dir', type=Path, default=None,
                        help='Built Blade directory containing Blade.wl and install.m')
    parser.add_argument('--threads', type=int, default=1,
                        help='AMFlow/Blade worker threads (default: 1)')
    parser.add_argument('--timeout', type=int, default=2400,
                        help='Per-job wall-clock timeout in seconds (default: 2400)')
    args = parser.parse_args()
    if args.threads < 1:
        parser.error('--threads must be >= 1')
    blade = resolve_blade_dir(args.blade_dir)
    if not _is_valid_blade_dir(blade):
        parser.error(f'需要已编译的 Blade 和 FiniteFlow：{blade}')
    ws = args.output.expanduser().resolve()
    ws.mkdir(parents=True, exist_ok=False)
    os.environ['FEYNALL_DATA_DIR'] = str(ws / 'data')
    os.environ.setdefault('FEYNALL_PLUGIN_ROOT', str(PLUGIN))
    os.environ.setdefault('OMP_NUM_THREADS', '1')
    sys.path.insert(0, str(PLUGIN/'skills/feynall-run/scripts'))
    from run import server, write
    from masters import validate

    # 两个输入目录分开暂存；AMFlow 不读取解析结果，也不读取基准答案。
    family = dict(family_id='softad2l', loops=['k1', 'k2'], external_momenta=['v1', 'v2', 'beta'],
                  propagators_wl=['k1^2', 'k2^2', '(k1+k2)^2', 'v1*k1-1', 'v2*k2-1',
                                  '-beta*(k1+k2)', 'v2*k1', 'beta*k2', 'v1*k2'],
                  kinematics_wl=['v1^2 -> 1', 'v2^2 -> 1', 'v1*beta -> -1', 'v2*beta -> -1',
                                 'beta^2 -> 0', 'v1*v2 -> -(1/(1/2)+1/2)/2'],
                  feynman_prescriptions=[1, 1], cut_vector=[0]*9)
    spec = ws/'family.json'
    write(spec, {'diagram_label': 'J9', 'families': [family]})
    validate(ws, spec, 'amplitude_family')
    opts = dict(integrals=[INDICES], target_max_eps_order=-1, precision_digits=30, threads=args.threads,
                ibp_reducer='Blade', blade_dir=str(blade), amflow_dir=str(PLUGIN/'engines/amflow'),
                apply_msbar_factor=True, de_solver='MMA', output_json_path='./master_integrals_numeric.json')
    num_entry = Path(server.generate_script('amflow', str(ws), str(spec), opts)['entry_script_path'])
    entry = ws/'input/run_subtropica.wl'
    entry.parent.mkdir(exist_ok=True)
    shutil.copyfile(HERE/entry.name, entry)
    (entry.parent/'request_j9_numeric').touch()
    jobs = []
    a = _run_job(ws, entry, jobs, server, write, stage='subtropica',
                 timeout_sec=args.timeout, resources={'threads': 1, 'stage_inputs': True})/'out_subtropica.json'
    analytic = json.loads(a.read_text(encoding='utf-8'))
    if not analytic['companion_hqet_2loop'].get('fixed_point', {}).get('msbar_coefficients'):
        raise ValueError('解析固定点未完成，不启动独立数值作业')
    folder = _run_job(ws, num_entry, jobs, server, write, stage='amflow',
                      timeout_sec=args.timeout, resources={'threads': args.threads, 'stage_inputs': True})
    b = folder/'master_integrals_numeric.json'
    table = _locate_j9_reduction_evidence(folder)
    report = compare(analytic, validate(ws, b, 'master_integrals_numeric'))
    report['jobs'] = jobs
    report['sha256'] = {str(p.relative_to(ws)): sha256(p.read_bytes()).hexdigest()
                        for p in (spec, entry, num_entry, a, b, table)}
    write(ws/'verification_j9.json', report)
    print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
    return 0 if report['target_verified'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
