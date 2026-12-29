"""Independent FeynRules -> FeynArts audit of the four perturbative sectors.

Run with the plugin environment. Only generated files from a fresh workspace
are consumed. Neither reference coefficients nor past job results are input.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

PLUGIN = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLUGIN / 'mcp_server/src'))
os.environ['FEYNALL_PLUGIN_ROOT'] = str(PLUGIN)
from feynall_mcp import server
from feynall_mcp.encoding import encode_wl_path


PROCESSES = {
    'mass': (['F[1]'], ['F[1]'], []),
    'vector': (['V[2]'], ['V[2]'], ['V[2]']),
    'higgs': (['S[1]'], ['V[2]', 'V[2]'], ['V[2]', 'S[1]']),
    'magnetic': (['F[1]', 'V[1]'], ['F[1]'], []),
}


def lagrangian(case):
    # One representative light line, to be multiplied by n_l. No light loop can
    # enter the vector or Higgs amplitudes in the selected coupling order.
    qed = case == 'magnetic'
    params = ['el'] if qed else ['gs']
    classes, terms = [], []
    if qed:
        header = ''
        classes.append('V[1] == {ClassName->ph,SelfConjugate->True,Mass->0,Width->0,PropagatorType->Sine}')
        terms.append('-del[ph[nu],mu] del[ph[nu],mu]/2')
    else:
        header = '''M$GaugeGroups={SU3C=={Abelian->False,GaugeBoson->gl,CouplingConstant->gs,StructureConstant->ff,Representations->{TT,Colour}}};
IndexRange[Index[Colour]]=NoUnfold[Range[3]];
IndexRange[Index[Gluon]]=NoUnfold[Range[8]];
IndexStyle[Colour,i]; IndexStyle[Gluon,a];'''
        classes += ['V[1] == {ClassName->gl,SelfConjugate->True,Indices->{Index[Gluon]},Mass->0,Width->0,PropagatorType->Cycles}',
                    'U[1] == {ClassName->gh,SelfConjugate->False,Ghost->gl,Indices->{Index[Gluon]},Mass->0,Width->0,QuantumNumbers->{GhostNumber->1}}']
        terms += ['-FS[gl,mu,nu,a] FS[gl,mu,nu,a]/4','-del[gl[mu,a],mu] del[gl[nu,a],nu]/2','del[ghbar[a],mu].DC[gh[a],mu]']
    for idx, (field, mass) in enumerate([('qq','mh'),('jj','mj' if qed else '0')],1):
        colour = '' if qed else 'Indices->{Index[Colour]},'
        m = '0' if mass=='0' else '{'+mass+','+str(idx)+'}'
        classes.append(f'F[{idx}]=={{ClassName->{field},SelfConjugate->False,{colour}Mass->{m},Width->0,PropagatorType->Straight}}')
        terms.append(f'I {field}bar.Ga[mu].'+('del' if qed else 'DC')+f'[{field},mu]')
        if mass!='0':
            terms.append(f'-{mass} {field}bar.{field}')
        if qed:
            terms.append(f'-el ph[mu] {field}bar.Ga[mu].{field}')
    if case in ('higgs','vector'):
        classes.append('V[2]=={ClassName->src,SelfConjugate->True,Mass->0,Width->0,PropagatorType->Sine}')
        if case=='higgs':
            params += ['el','vev']
            classes.append('S[1]=={ClassName->hh,SelfConjugate->True,Mass->{mHiggs,0.5},Width->0,PropagatorType->ScalarDash}')
            terms += ['-del[src[nu],mu] del[src[nu],mu]/2','del[hh,mu] del[hh,mu]/2-mHiggs^2 hh^2/2',
                      '-(2 el/3) src[mu] qqbar.Ga[mu].qq','-mh hh qqbar.qq/vev']
        else:
            terms.append('src[mu] qqbar.Ga[mu].qq')
    parameters = [f'{name}=={{ParameterType->External,ComplexParameter->False,Value->1,BlockName->PAR,OrderBlock->{i}}}' for i,name in enumerate(params,1)]
    return '\n'.join(['M$ModelName="LiveModel";',header,'M$Parameters={'+', '.join(parameters)+'};',
                    'M$ClassesDescription={'+',\n'.join(classes)+'};','LTotal:=(' + ')+('.join(terms)+');'])


def engine_header(root):
    if root is None:
        return 'FR$Parallel=False;$FeynRulesPath=FileNameJoin[{$UserBaseDirectory,"Applications","FeynRules"}];'
    root = root.expanduser().resolve(strict=True)
    for package in ('FeynRules', 'FeynArts', 'FeynCalc'):
        if not (root / package).is_dir():
            raise FileNotFoundError(root / package)
    return ('FR$Parallel=False;PrependTo[$Path,' + encode_wl_path(root) + '];'
            '$FeynRulesPath=' + encode_wl_path(root / 'FeynRules') + ';')


def audit(case, ws, engine_root=None):
    header = engine_header(engine_root)
    ws.mkdir(parents=True)
    print(case,ws,flush=True)
    incoming,outgoing,exclude=PROCESSES[case]
    fr=ws/'LiveModel.fr'
    fr.write_text(lagrangian(case))
    prefix=ws/'01_model/LiveModel/LiveModel'
    spec=ws/'model.json'
    spec.write_text(json.dumps(dict(model_name='LiveModel',lagrangian_symbol='LTotal',source_fr=str(fr),
        feynarts_model_prefix=str(prefix),generic_model=str(prefix),process=dict(incoming=incoming,outgoing=outgoing))))
    def validate(kind,path):
        result=server.spec_validate(schema_type=kind,path=str(path),workspace_dir=str(ws))
        if not result['valid']:
            raise ValueError(result)
    validate('model_spec',spec)
    def execute(stage,**opts):
        entry=server.generate_script(stage=stage,workspace_dir=str(ws),spec_path=str(spec),options=opts)['entry_script_path']
        run=server.wolfram_eval_quick(workspace_dir=str(ws),profile='local',timeout_sec=55,
            code=header+'Get['+encode_wl_path(entry)+']')
        Path(entry).with_suffix('.log').write_text(run['stdout']+'\n'+'\n'.join(run['messages']))
        if run['exit_code'] or '$Aborted' in run['stdout'] or '[FeynALL]' not in run['stdout']:
            raise RuntimeError(run['stdout'][-1200:])
    execute('feynrules')
    summary=json.loads((ws/'01_model/feynrules_summary.json').read_text())
    if summary['hermiticity']!='passed' or summary['feynarts_model_prefix']!=str(prefix):
        raise ValueError(summary)
    for loops in (1,2):
        output='L'+str(loops)
        execute('feynarts',loop_order=loops,exclude_list_wl=['Reducible','Tadpoles'],exclude_particles_wl=exclude,output_subdir=output)
        path=ws/output/'diagrams_manifest.json'
        validate('diagrams_manifest',path)
        diagrams=json.loads(path.read_text())['selected_diagrams']
        print(loops,len(diagrams),[r['internal_fields'] for r in diagrams],flush=True)
        if not diagrams or any('FeynAmp[GraphID[' not in Path(row['amp_file']).read_text() for row in diagrams):
            raise ValueError('Missing amplitudes')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('cases',nargs='*',default=list(PROCESSES))
    ap.add_argument('--output',type=Path)
    ap.add_argument('--engine-root', type=Path)
    args=ap.parse_args()
    out=args.output.expanduser().resolve() if args.output else Path(tempfile.mkdtemp(prefix='fa-models-')).resolve()
    os.environ['FEYNALL_DATA_DIR']=str(out/'data')
    for case in args.cases:
        if case not in PROCESSES: raise ValueError(case)
        audit(case,out/case,args.engine_root)
