"""Verify or stage Atlas physical inputs without invoking EDA tools. Python 3.10+."""
from pathlib import Path
import argparse
import hashlib
import json
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from packet import payload

if not __debug__:
    sys.exit('Do not disable Python assertions')

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def same(actual,want,name):
    if actual!=want:raise ValueError('Input changed: '+str(name))

def verify_files(root,values):
    for k,h in values.items():
        if k.startswith('/') or '..' in Path(k).parts:raise ValueError(k)
        same(sha(root/k),h,k)

def declaration(model):
    start,sep,_=model.partition(b'// ---- Simulation-only check: A_DLY must be tied high')
    if not sep:raise ValueError('Missing SRAM declaration boundary')
    return start+b'endmodule\n`endcelldefine\n'

def stage(lock,packet,review,pdk,support):
    pinned={k:payload(packet,k,v) for k,v in lock['packet'].items()}
    verify_files(pdk,lock['pdk_checks'])
    expected=lock['inputs']
    verify_files(review,{s:expected[s] for s in lock['sources']})
    inputs={k:(review/k).read_bytes() for k in lock['sources']}
    inputs.update({k:pinned[k] for k in lock['packet'] if k in expected})
    d=lock['tt_def']
    inputs[d]=(support/d.removeprefix('tt/')).read_bytes()
    for k,model in lock['headers'].items():
        inputs[k]=declaration((pdk/model).read_bytes())
    pins={k:hashlib.sha256(data).hexdigest() for k,data in sorted(inputs.items())}
    same(set(pins),set(expected),'file set')
    for k,v in pins.items():same(v,expected[k],k)
    raw=(json.dumps(pins,indent=2)+'\n').encode()
    same(hashlib.sha256(raw).hexdigest(),lock['input_id'],'input manifest')
    inputs['inputs.json']=raw
    return inputs

def verify_eco(lock,odb,sdc):
    same(sha(odb),lock['eco']['original_odb'],'original database')
    same(sha(sdc),lock['eco']['original_sdc'],'original constraints')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('packet',type=Path)
    p.add_argument('review',type=Path)
    p.add_argument('pdk',type=Path,help='ihp-sg13cmos5l directory')
    p.add_argument('support',type=Path,help='Tiny Tapeout support checkout')
    p.add_argument('--stage',type=Path,help='Create a new input directory under this audit folder')
    p.add_argument('--eco',nargs=2,type=Path,metavar=('ODB','SDC'),help='Check prior routed database and constraints')
    p.add_argument('--changed',type=Path,help='Check the four post-edit files in a run containing changed/')
    a=p.parse_args()
    lock=json.loads((a.packet/'lock.json').read_bytes())
    inputs=stage(lock,a.packet,a.review,a.pdk,a.support)
    if a.eco:verify_eco(lock,*a.eco)
    if a.changed:
        if not a.eco:p.error('--changed requires --eco')
        verify_files(a.changed,lock['eco']['changed'])
    if a.stage:
        if a.stage.resolve().parent!=HERE:p.error('Use a new child of this audit folder')
        a.stage.mkdir(mode=0o700)
        for f,d in inputs.items():
            (a.stage/f).parent.mkdir(exist_ok=True,parents=True)
            with (a.stage/f).open('xb') as out:out.write(d)
        verify_files(a.stage,lock['inputs'])
        same(sha(a.stage/'inputs.json'),lock['input_id'],'staged manifest')
    print('Exact inputs',len(lock['inputs']),lock['input_id'])
    print('PDK files',len(lock['pdk_checks']),'packet files',len(lock['packet']))
    print('Prior ODB + SDC checked',bool(a.eco),'post-edit views checked',bool(a.changed))
    print('Input identity only. No tools run and no qualification implied.')

if __name__=='__main__':main()
