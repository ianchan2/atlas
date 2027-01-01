"""Generate inputs from firmware, simulate the frozen wrapper or review stored traces."""
import argparse,gzip,hashlib,json,os,shutil,subprocess as sp,sys,tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
PROFILE=json.loads((HERE/'profile.json').read_bytes())
if not __debug__:raise SystemExit('Assertions required')
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def verify(folder,files):
    for k,v in files.items():
        if sha(folder/k)!=v:raise ValueError(f'wrong input {k}')
def invoke(folder,*args):
    return sp.check_output([sys.executable,'-IB',folder/'case.py',*args],cwd=ROOT)
def headers(stim,view):
    # Session.receive consumes the last 15 bits. Check the leading zeroes
    # directly on UO0 for ordinary frames, even if phase and byte still match.
    calls=stim/'calls.json'
    if not calls.exists():return
    stream=view.read_bytes()
    for c in json.loads(calls.read_bytes())['calls']:
        if c['op']!='frame':continue
        for i in range(3):
            t=c['first']+4*i
            if int(stream[7*t:7*t+6],16)&(1<<16):
                raise ValueError(f'nonzero host prefix at tick {t}')
def simulate(name,d,kit,binary,stim,bench=ROOT/'test/pins.sv'):
    k=d/name;k.mkdir()
    shutil.copyfile(stim,k/'stim.txt')
    mem=[kit/n for n in PROFILE['models'] if 'sg13cmos5l_sram/' in n]
    other=[kit/n for n in PROFILE['models'] if kit/n not in mem]
    argv=[binary/'iverilog','-g2012','-DFUNCTIONAL','-s','cold','-o','sim']
    if name=='rtl':
        argv.extend(mem+[ROOT/n for n in PROFILE['files'] if n.startswith('src/')])
    else:
        (k/'opts').write_text('+timescale+1ns/1ps\n')
        argv.extend(['-DGL_TEST','-DSIM','-f','opts',*mem,*other,ROOT/'physical/gates.v'])
    argv.append(bench)
    env=dict(os.environ,TMPDIR=str(k))
    if (binary.parent/'lib').exists():env['OSS_CAD_HOME']=str(binary.parent)
    for step,cmd in [('compile',argv),('run',[binary/'vvp','-N','./sim'])]:
        with (k/(step+'.log')).open('xb') as log:
            sp.run(cmd,cwd=k,env=env,stdout=log,stderr=sp.STDOUT,check=True)
    assert sha(k/'stim.txt')==sha(stim)
    return k/'out.hex'
def run(a,out):
    verify(ROOT,PROFILE['files'])
    folder=HERE/a.case
    bench=folder/'pins.sv' if a.case=='usb_enum' else ROOT/'test/pins.sv'
    stim=out/'input'
    invoke(folder,'make',stim)
    data=stim/'stim.txt'
    ticks=sum(int(row.split()[0]) for row in data.read_text().splitlines())
    inputs={f.name:sha(f) for f in sorted(stim.iterdir()) if f.is_file()}
    if 'calls.json' in inputs:assert json.loads((stim/'calls.json').read_bytes())['clocks']==ticks
    record=dict(case=a.case,freeze=PROFILE['freeze'],netlist=PROFILE['files']['physical/gates.v'],
                harness=sha(bench),clocks=ticks,inputs=inputs,capture={})
    if a.model=='saved':
        bundle=folder/'capture'
        expected=json.loads((bundle/'receipt.json').read_bytes())
        assert expected['capture']['gate']==expected['capture']['rtl']
        view=out/'out.hex'
        view.write_bytes(gzip.decompress((bundle/'pins.hex.gz').read_bytes()))
        modes=['gate']
    else:
        if not a.kit:raise ValueError('Specify --kit pointing at IHP libs.ref')
        kit=a.kit.resolve(strict=True)
        verify(kit,PROFILE['models'])
        binary=a.bin.resolve(strict=True) if a.bin else Path(shutil.which('iverilog')).parent
        modes=['rtl','gate'] if a.model=='both' else [a.model]
    for name in modes:
        if a.model!='saved':view=simulate(name,out,kit,binary,data,bench)
        assert view.stat().st_size==ticks*7
        digest=sha(view)
        record['capture'][name]=digest
        print(a.case,a.model if a.model=='saved' else name,ticks,digest,flush=True)
        if a.model=='saved':
            record['capture']['rtl']=digest
            assert digest==expected['capture']['gate']
        assert len(set(record['capture'].values()))==1
        headers(stim,view)
        check=invoke(folder,'check',stim,view)
        assert check.strip()
        (out/(name+'.txt')).write_bytes(check)
        if name==modes[0]:
            record['decision']=hashlib.sha256(check).hexdigest()
            sys.stdout.buffer.write(check);sys.stdout.flush()
        else:assert check==(out/(modes[0]+'.txt')).read_bytes()
        verify(stim,inputs)
    if a.model=='saved':
        assert record==expected and check==(bundle/'decision.txt').read_bytes()
    else:
        verify(kit,PROFILE['models'])
    verify(ROOT,PROFILE['files'])
    (out/'receipt.json').write_text(json.dumps(record,indent=2)+'\n')
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('case',choices=sorted(f.parent.name for f in HERE.glob('*/case.py')))
    p.add_argument('--model',choices=['saved','rtl','both'],default='saved')
    p.add_argument('--out',type=Path,help='A new directory')
    p.add_argument('--kit',type=Path,help='IHP libs.ref directory')
    p.add_argument('--bin',type=Path,help='Icarus bin directory')
    a=p.parse_args()
    if a.out:
        out=a.out.resolve();out.mkdir(parents=True);run(a,out)
    elif a.model=='saved':
        with tempfile.TemporaryDirectory() as tmp:run(a,Path(tmp))
    else:p.error('Simulation needs --out')
if __name__=='__main__':main()
