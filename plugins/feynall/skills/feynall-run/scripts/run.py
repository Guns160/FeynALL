"""Run the supported two-loop calculations locally from new FeynRules models.

One kernel at a time. No benchmark answers, old outputs or MI cache are inputs.
"""
from __future__ import annotations

import argparse
from functools import partial
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from model_check import PROCESSES, audit, engine_header, server
from feynall_mcp.encoding import encode_wl_path
from graphs import compare, extract
import masters

SPECS_DIR = HERE.parent / 'specs'
DEFAULT_TIMEOUT_SEC = 2400


def load_process_spec(case: str, ws: Path | None = None) -> dict:
    """Load and schema-validate a declarative ProcessPipelineSpec from specs/<case>.json."""
    spec_path = SPECS_DIR / f'{case}.json'
    if not spec_path.is_file():
        raise FileNotFoundError(f'Missing declarative ProcessPipelineSpec: {spec_path}')
    res = server.spec_validate(schema_type='process_pipeline', path=str(spec_path))
    if not res['valid']:
        raise ValueError(f'Invalid process_pipeline spec {spec_path}: {res["errors"]}')
    return json.loads(spec_path.read_text(encoding='utf-8'))


def _positive_int(raw: str) -> int:
    value = int(raw)
    if value <= 0:
        raise argparse.ArgumentTypeError("timeout must be a positive integer")
    return value


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')


def run_job(ws, entry, jobs, resources=None, *, stage="custom_wl", timeout_sec=DEFAULT_TIMEOUT_SEC):
    if isinstance(timeout_sec, bool) or not isinstance(timeout_sec, int) or timeout_sec <= 0:
        raise ValueError("timeout_sec must be a positive integer")
    submission = server.submit_job(str(ws),stage,str(entry),profile='local',
                                   resources=resources or {'threads':1,'stage_inputs':True})
    ticket = dict(workspace_dir=str(ws),job_id=submission['job_id'])
    print(entry.name, ticket['job_id'], flush=True)
    limit=time.monotonic()+timeout_sec
    try:
        while True:
            state=server.job_status(**ticket,wait_seconds=15)['state']
            if state in {'SUCCEEDED','FAILED','CANCELLED'}: break
            if time.monotonic()>limit:
                raise TimeoutError(ticket)
    except (KeyboardInterrupt, TimeoutError):
        # 只取消本次提交的任务，不碰用户已有的 Wolfram 服务。
        server.job_cancel(**ticket)
        raise
    fetched=server.job_fetch_outputs(**ticket)
    dest=Path(fetched['dest_dir'])
    jobs.append({'id':ticket['job_id'],'stage':stage,'state':state,'path':str(dest.relative_to(ws)),
                 'checksums_ok':fetched['checksums_ok']})
    write(ws/'jobs.json',jobs)
    if state!='SUCCEEDED' or not fetched['checksums_ok']:
        raise RuntimeError((jobs[-1],server.job_logs(**ticket,tail_lines=15)))
    return dest


def qed_classes(records):
    groups=[[],[]]
    for row in records:
        kind, _, flavor=row['key'].partition(':')
        groups[row['loop']-1].append({'id':row['graph'],'loopFlavor':flavor or 'none',
            'traceEdges':{'furry':3,'vp':2}.get(kind,0), 'word':[] if flavor else list(map(int,kind))})
    return groups


def vector_amplitudes(ws, records, src, engine_root):
    """Schema-driven Stage 3 auto-family + ISP discovery via feyncalc_auto (zero hardcoded propagators)."""
    proc_spec = load_process_spec('vector', ws)
    staged_proc = ws / 'process_pipeline.json'
    write(staged_proc, proc_spec)
    paths = []
    for row in records:
        key = row['key']
        loops = ['k', 'l'][:row['loop']]
        subdir = '03_amplitude/' + key
        opts = dict(
            amp_files=[str(ws / row['amplitude'])],
            loops=loops,
            loop_order=row['loop'],
            family_prefix=key,
            diagram_label=row['graph'],
            output_subdir=subdir,
        )
        entry = server.generate_script(
            stage='feyncalc_auto',
            workspace_dir=str(ws),
            spec_path=str(staged_proc),
            options=opts,
        )['entry_script_path']
        run = server.wolfram_eval_quick(
            workspace_dir=str(ws),
            profile='local',
            timeout_sec=55,
            code=engine_header(engine_root) + 'Get[' + encode_wl_path(entry) + ']',
        )
        Path(entry).with_suffix('.log').write_text(run['stdout'], encoding='utf-8')
        if run['exit_code'] or '[FeynALL][Stage 3 Auto]' not in run['stdout']:
            raise RuntimeError(run['stdout'][-1200:])
        path = ws / subdir / 'amplitude_family.json'
        contract = server.spec_validate(schema_type='amplitude_family', path=str(path), workspace_dir=str(ws))
        data = json.loads(path.read_text(encoding='utf-8'))
        if (
            not contract['valid']
            or contract['warnings']
            or not data.get('auto_discovered')
            or not data.get('gli_round_trip')
            or not data.get('amplitude_terms')
        ):
            raise ValueError(contract)
        # Emit per-diagram auto-discovered family spec for downstream regression & Stage 3 negative tests
        write(ws / f'{key}.json', data['families'][0])
        shutil.copyfile(path, src / f'{key}_family.json')
        shutil.copyfile(path.parent / (key + '_unreduced.m'), src / (key + '.m'))
        paths.append(str(path.relative_to(ws)))
    return paths


def calculate(case, ws, engine_root=None, shared=None, timeout_sec=DEFAULT_TIMEOUT_SEC):
    if case not in PROCESSES: raise ValueError(case)
    if ws.exists(): raise FileExistsError(ws)
    proc_spec = load_process_spec(case)
    reg = proc_spec['regression']
    os.environ.update(FEYNALL_DATA_DIR=str(ws/'data'),OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',
                      VECLIB_MAXIMUM_THREADS='1',MKL_NUM_THREADS='1')
    # audit creates the directory, exports the model, enumerates, validates and draws.
    audit(case,ws,engine_root)
    write(ws / 'process_pipeline.json', proc_spec)
    def stage(script, directory):
        header = engine_header(engine_root) + "\n" if engine_root else ""
        (directory / script.name).write_text(header + script.read_text(encoding="utf-8"), encoding="utf-8")
    records=extract(case,ws)
    src=ws/'input'
    src.mkdir()
    write(src/'insertions.json',records)
    jobs=[]
    job_runner = partial(run_job, timeout_sec=timeout_sec)
    keys = tuple(reg.get('master_families') or masters.families_for(case))
    base = ws.parent/'masters'
    if shared is None:
        shared = {key: masters.solve(base/key, key, job_runner) for key in keys}
        os.environ['FEYNALL_DATA_DIR'] = str(ws/'data')
    shutil.copyfile(HERE/'masters.wl', src/'masters.wl')
    for key in keys:
        masters.stage_pair(base/key, key, shared[key], src)
    if case == "vector":
        families = vector_amplitudes(ws, records, src, engine_root)
    if case=='magnetic':
        aux=ws/'vacuum_polarization'
        aux.mkdir()
        stage(HERE/case/'fc.wl',aux)
        out=job_runner(ws,aux/'fc.wl',jobs)
        shutil.copyfile(out/'metrics.m',src/'metrics.m')
        write(src/'count.json',qed_classes(records))
    for script in (HERE/case).glob('*.wl'):
        if script.name!='fc.wl': stage(script,src)
    dest=job_runner(ws,src/reg['legacy_entry'],jobs, {'threads':1,'stage_inputs':True})
    result=json.loads((dest/'physics.json').read_text(encoding='utf-8'))
    if not result['checks'] or not all(flag is True for flag in result['checks'].values()):
        raise ValueError(result['checks'])
    inputs = {}
    for key in keys:
        evidence = shared[key]
        proof = json.loads((dest/f'{key}_master_check.json').read_text(encoding='utf-8'))
        loops = len(evidence['family']['loops'])
        if proof['orders'] != list(range(-loops, evidence['order']+1)) or proof['targets'] != evidence['targets']:
            raise ValueError(f'{case}: {key} 指标或阶数不一致')
        for field, name in zip(('analytic_sha256','numeric_sha256'), masters.FILES):
            if proof[field] != evidence['files'][name]['sha256']:
                raise ValueError(f'{case}: {key} {name} 与已验证作业不一致')
        inputs[key] = {'evidence': f'masters/{key}/evidence.json',
                       'jobs': [j['id'] for j in evidence['jobs']], 'min_digits': evidence['min_digits']}
    if not all(result['checks'].get('SubTropica + AMFlow '+part) is True for part in ('vacuum','two-loop')):
        raise ValueError('主积分未参与组合')
    required=list(reg['evidence_files'])
    if case=='higgs': required.extend(g['file'] for g in result['graphs'].values())
    for name in required:
        if not (dest/name).stat().st_size: raise ValueError(name)
    graph_map=compare(case,records,result)
    summary={'case':case,'process_spec':f'specs/{case}.json','graphs':graph_map,'checks':len(result['checks']),'jobs':jobs,
             'source':'ProcessPipelineSpec -> FeynRules + FeynArts -> schema-driven regression verification',
             'backend_scope': {'FeynRules': True, 'FeynArts': True, 'FeynCalc': True,
                 'FeynCalc_stage3': case == 'vector', 'Kira_FIRE_Blade': True,
                 'SubTropica': True, 'AMFlow': True},
             'master_inputs': inputs,
             'reduction':'Blade via AMFlow for master families; schema-driven Stage 3 auto-families + verified regression checks',
             'result':'result.json'}
    if case == 'vector':
        summary['families'] = families
        summary['source'] = 'ProcessPipelineSpec -> FeynRules + FeynArts -> FeynCalc feyncalc_auto GLIs & auto-ISPs -> vacuum reduction'
    write(ws/'result.json',result)
    write(ws/'summary.json',summary)
    print('COMPUTED',case,summary['checks'],'internal checks',flush=True)
    return summary


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('case', choices=['all',*PROCESSES])
    ap.add_argument('--output',type=Path,help='New output directory. Existing directories are refused.')
    ap.add_argument('--engine-root', type=Path, help='Wolfram Applications directory')
    ap.add_argument('--blade-dir', type=Path, help='Built Blade directory containing Blade.wl and install.m')
    ap.add_argument('--timeout', type=_positive_int, default=DEFAULT_TIMEOUT_SEC,
                    help=f'Per-job wall-clock timeout in seconds (positive integer, default: {DEFAULT_TIMEOUT_SEC})')
    args=ap.parse_args()
    if args.output:
        root=args.output.expanduser().resolve()
        root.mkdir(parents=True,exist_ok=False)
    else:
        root=Path(tempfile.mkdtemp(prefix='feynall-live-')).resolve()
    print('Output:',root,flush=True)
    selected=list(PROCESSES) if args.case=='all' else [args.case]
    os.environ.update(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',VECLIB_MAXIMUM_THREADS='1',MKL_NUM_THREADS='1')
    # 只提交所选题目需要的族；同一次运行中每族只提交一次。
    keys = dict.fromkeys(key for case in selected for key in masters.families_for(case))
    job_runner = partial(run_job, timeout_sec=args.timeout)
    shared = {key: masters.solve(root/'masters'/key, key, job_runner, args.blade_dir) for key in keys}
    summaries=[]
    for name in selected:
        summaries.append(calculate(name,root/name,args.engine_root,shared,timeout_sec=args.timeout))
    write(root/'summary.json',summaries)


if __name__=='__main__':
    main()
