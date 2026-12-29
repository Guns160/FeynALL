"""Translate FeynArts class-insertion edges to the ordered vertices used in each solver."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json


def ordered_vertices(case, row):
    incoming = [e for e in row['edges'] if e[0]=='Incoming']
    outgoing = [e for e in row['edges'] if e[0]=='Outgoing']
    internal = [e for e in row['edges'] if e[0] not in ('Incoming','Outgoing')]
    if sorted(e[3] for e in internal) != sorted(row['internal_fields']):
        raise ValueError('Inconsistent edge list')
    first = incoming[0][2]
    successor = {}
    bosons = []
    for _, a, b, f in internal:
        if f.lstrip('-')=='F[1]':
            if f.startswith('-'):
                a,b=b,a
            if a in successor:
                raise ValueError('Ambiguous fermion direction')
            successor[a]=b
        elif f=='V[1]':
            bosons.append((a,b))
    chain = [first]
    while chain[-1] in successor and successor[chain[-1]] not in chain:
        chain.append(successor[chain[-1]])
    if case in ('higgs','vector'):
        if successor.get(chain[-1])!=first or len(chain)!=len(successor):
            raise ValueError('Not one oriented heavy loop')
        ext = {e[1]:e[2] for e in incoming+outgoing}
        labels = 'HPQ' if case=='higgs' else 'xy'
        named = {ext[i]:name for i,name in enumerate(labels,1)}
        for a,b in bosons:
            if a in named or b in named:
                raise ValueError('Inconsistent trivalent vertices')
            named[a]=named[b]='G' if case=='higgs' else 'g'
        return ''.join(named[i] for i in chain)
    if chain[-1]!=outgoing[0][2]:
        raise ValueError('Broken open line')
    if case=='magnetic' and row['fermion_loops']:
        flavor='j' if any('F[2]' in e[3] for e in internal) else 'ell'
        return ('vp:' if incoming[1][2] in chain else 'furry:')+flavor
    if case=='mass':
        if any(a==b for a,b in bosons): return 'scaleless'
        if any('U[' in e[3] for e in internal): return 'ghost'
        if any('F[2]' in e[3] for e in internal): return 'light'
        if row['fermion_loops']: return 'heavy'
        if len(chain)==2: return 'one' if len(bosons)==1 else 'AA'
        if len(chain)==3: return 'Y'
        if len(chain)!=4: raise ValueError('Unexpected heavy self-energy')
    # Canonical labels in order of first occurrence, independent of vertex IDs.
    seen, word = [], []
    for v in chain:
        if case=='magnetic' and v==incoming[1][2]:
            word.append(0)
        else:
            edge, = [pair for pair in bosons if v in pair]
            if edge not in seen: seen.append(edge)
            word.append(seen.index(edge)+1)
    if case=='mass':
        return {(1,2,1,2):'cross',(1,2,2,1):'nested'}[tuple(word)]
    return ''.join(map(str,word))


def extract(case, directory):
    records=[]
    for loops in [1,2]:
        base=Path(directory)/f'L{loops}'
        manifest=json.loads((base/'diagrams_manifest.json').read_text())
        if manifest['total_diagrams']!=len(manifest['selected_diagrams']) or manifest['loop_order']!=loops:
            raise ValueError('All diagrams are required')
        for row in manifest['selected_diagrams']:
            amp=base/Path(row['amp_file']).name
            text=amp.read_text().replace('\\\n','')
            compact=' '.join(text.split())
            label=' '.join(row['label'].split())
            if label not in compact or 'GraphID[Topology' not in compact or 'FeynAmp[GraphID[' not in compact or '$Failed' in text:
                raise ValueError(f'Bad amplitude: {amp}')
            key=ordered_vertices(case,row)
            if row['symmetry_factor']!=('1/2' if key in {'scaleless','AA'} else '1'):
                raise ValueError(f'Unexpected symmetry: {key}')
            records.append(dict(loop=loops,graph=row['label'],key=key,amplitude=str(amp.relative_to(directory)),
                                sha256=sha256(amp.read_bytes()).hexdigest(),symmetry=row['symmetry_factor']))
    return records


def compare(case, records, result):
    native=Counter(r['key'] for r in records)
    if case=='vector':
        solved=Counter(''.join(g['word'].strip('{}').split(', ')) for g in result['graphs'])
    elif case=='higgs':
        solved=Counter(k for k in result['graphs'] if 'M' not in k and not k.startswith('Y'))
    elif case=='mass':
        solved=Counter(result['graphs']['projections'].keys())
        if result['graphs']['excluded_AAAA']=='scaleless': solved['scaleless']+=1
    else:
        solved=Counter(''.join(map(str,g['word'])) for g in result['by_open_graph'])
        one, two = result['FeynArts_1PI']
        solved.update(''.join(map(str, g['word'])) for g in one)
        for g in two:
            if g['traceEdges']:
                solved[{2:'vp:', 3:'furry:'}[g['traceEdges']] + g['loopFlavor']] += 1
    if solved != native:
        raise ValueError(f'{case}: solver missing {native-solved}, extra {solved-native}')
    return dict(native)
