"""Generate a pin test. Execute using supplied, pinned IHP models and Icarus."""
import argparse
from pathlib import Path
import os,sys,hashlib,json,shutil,subprocess,gzip
ROOT=Path(__file__).resolve().parent
if not __debug__:raise SystemExit('Please enable Python assertions')
sys.path[:0]=[str(ROOT),str(ROOT/'breadth')]

def sha(file):
    h=hashlib.sha256()
    with file.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def check(root,files):
    for name,expected in files.items():
        if sha(root/name)!=expected:raise ValueError('content changed '+str(name))

def execute_batches(vvp,wd,env,jobs):
    from concurrent.futures import ThreadPoolExecutor
    # Every image starts with reset, includes the entire cold load and
    # ends after the last host receipt. Split only at those boundaries.
    offsets=json.loads((wd.parent/'boundaries.json').read_text())
    spans=[]
    byte=tick=0
    first=0
    for j,(pos,end) in enumerate(offsets):
        if end-tick>=975000 or j+1==len(offsets):
            spans.append((first,j+1,byte,pos,end-tick))
            first,byte,tick=j+1,pos,end
    stim=wd/'stim.txt'
    assert byte==stim.stat().st_size
    def one(row):
        lo,hi,first,last,n=row
        d=wd/f'images-{lo:03d}-{hi-1:03d}'
        d.mkdir()
        with stim.open('rb') as f:
            f.seek(first)
            data=f.read(last-first)
            assert data.splitlines()[0].split()[1:]==[b'16',b'0fc'] or data.splitlines()[0].split()[1:]==[b'16',b'2fc']
            (d/'stim.txt').write_bytes(data)
        with (d/'run.log').open('xb') as out:
            subprocess.run([vvp,'-N','../sim'],cwd=d,env=env,stdout=out,stderr=subprocess.STDOUT,check=True)
        f=d/'out.hex'
        if f.stat().st_size!=n*7:raise ValueError('capture length '+d.name)
        return f
    with ThreadPoolExecutor(max_workers=jobs) as pool,(wd/'out.hex').open('xb') as dest:
        for p in pool.map(one,spans):
            with p.open('rb') as src:shutil.copyfileobj(src,dest)
            print(wd.name,p.parent.name,dest.tell()//7,'clocks',flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('test',choices=['peers','catalogue','suite','cold','packets','collection','set4'])
    p.add_argument('out',type=Path)
    p.add_argument('--jobs',choices=range(1,5),type=int,default=1)
    p.add_argument('--lock',type=Path,help='check collection build lock before running either model')
    p.add_argument('--kit',required=True,type=Path,help='IHP libs.ref')
    p.add_argument('--model',choices=['rtl','gate','both'],default='both')
    p.add_argument('--bin',type=Path,help='directory containing iverilog, vvp')
    p.add_argument('--cards',nargs='+',help='case modules under breadth/cards, e.g. usb pulse')
    p.add_argument('--case',choices=list(json.loads((ROOT/'evidence/regression.json').read_text())))
    p.add_argument('--netlist',type=Path,default=ROOT/'physical/gates.v')
    a=p.parse_args()
    sets=('collection','set4')
    if a.lock and a.test not in sets:p.error('--lock belongs to collection or set4')
    if a.cards and a.test!='catalogue':p.error('--cards belongs to catalogue')
    kit=a.kit.resolve(strict=True)
    binary=a.bin.resolve(strict=True) if a.bin else Path(shutil.which('iverilog')).parent
    out=a.out.resolve()
    if out.exists():raise FileExistsError(out)
    manifest=json.loads((ROOT/'evidence/design.json').read_text())
    models=manifest['models']
    ram=[kit/n for n in models if 'sg13cmos5l_sram/' in n]
    cells=[kit/n for n in models if kit/n not in ram]
    rtl=[ROOT/n for n in manifest['sources'] if n.startswith('src/') and n.endswith('.v')]
    assert len(ram)==4 and len(cells)==3 and len(rtl)==8
    for f in [*ram,*cells]:
        if f in ram or a.model!='rtl':
            assert sha(f)==models[str(f.relative_to(kit))],f
    check(ROOT,manifest['sources'])
    net=a.netlist.resolve()
    if a.model!='rtl':assert sha(net)==manifest['netlist']
    reports={}
    files=[]
    if a.test=='suite':
        if not a.case:p.error('supply --case')
        expected=json.loads((ROOT/'evidence/regression.json').read_text())[a.case]
        top='cold'
        test=ROOT/'test/pins.sv'
        out.mkdir(parents=True)
        (out/'stim.txt').write_bytes(gzip.decompress((ROOT/'test'/(a.case+'.txt.gz')).read_bytes()))
        assert sha(out/'stim.txt')==expected['stimulus']
    elif a.test=='cold':
        sys.path.insert(0,str(ROOT/'test'))
        import cold
        top='cold'
        test=ROOT/'test/pins.sv'
        run=cold.Cold().build(manifest['netlist'])
        out.mkdir(parents=True)
        (out/'stim.txt').write_bytes(run.packed())
        for i,text in enumerate(run.programs):
            (out/f'program{i}.asm').write_text(text)
    elif a.test=='peers':
        import replay
        run,expected=replay.load()
        top='cold'
        test=ROOT/'test/pins.sv'
        vector=run.packed()
        out.mkdir(parents=True)
        (out/'stim.txt').write_bytes(vector)
    else:
        import wires
        top='wires'
        test=ROOT/'breadth/wires.sv'
        if a.test in sets:
            import collection
            collection.select(a.test)
            programs=collection.sources()
            files=collection.FILES
        if a.test=='packets':
            files=sorted((ROOT/'examples/packets').glob('*.py'))
            if not files:raise ValueError('missing packet examples')
        if a.cards:
            for name in sorted(a.cards):
                if not name.isidentifier():raise ValueError(name)
                files.append(ROOT/'breadth/cards'/(name+'.py'))
        wires.main(out,'build',files)
    stim=out/'stim.txt'
    summary={'test':a.test,'cards':sorted(a.cards or []),'stimulus':sha(stim),
             'design':sha(ROOT/'evidence/design.json'),'capture':reports}
    if a.test in sets:
        summary['programs']=programs
        check(ROOT,programs)
        if a.lock:collection.check_lock(out,a.lock)
    for kind in (['rtl','gate'] if a.model=='both' else [a.model]):
        wd=out/kind
        wd.mkdir()
        os.link(stim,wd/'stim.txt')
        cmd=[binary/'iverilog','-g2012','-DFUNCTIONAL','-s',top,'-o','sim']
        if kind=='rtl':cmd+=[*ram,*rtl]
        else:
            (wd/'opts').write_text('+timescale+1ns/1ps\n')
            cmd+=['-DGL_TEST','-DSIM','-f','opts',*ram,*cells,net]
        cmd+=[test]
        env=dict(os.environ,TMPDIR=str(wd))
        if (binary.parent/'lib').exists():env['OSS_CAD_HOME']=str(binary.parent)
        for title,argv in [('compile',cmd),('simulate',[binary/'vvp','-N','./sim'])]:
            if title=='simulate' and (a.test in ('catalogue','packets') or
                                      (a.test in sets and a.jobs>1)):
                execute_batches(binary/'vvp',wd,env,a.jobs)
                continue
            with (wd/(title+'.log')).open('xb') as log:
                subprocess.run(argv,stdout=log,stderr=subprocess.STDOUT,cwd=wd,check=True,env=env)
        trace=wd/'out.hex'
        reports[kind]=sha(trace)
        if len(set(reports.values()))!=1:raise ValueError('gate and RTL differ')
        if a.test=='peers':
            assert gzip.decompress((ROOT/'evidence/peer.hex.gz').read_bytes())==trace.read_bytes()
            run.check([int(s,16) for s in trace.read_bytes().splitlines()])
        elif a.test=='cold':
            run.check([int(s,16) for s in trace.read_bytes().splitlines()])
        elif a.test=='suite':
            assert reports[kind]==expected['trace']
            assert trace.stat().st_size==expected['clocks']*7
        elif not (out/'out.hex').exists():
            os.link(trace,out/'out.hex')
            wires.main(out,'verify',files)
        print(kind,trace.stat().st_size//7,'clocks',reports[kind],flush=True)
        (out/(kind+'.json')).write_text(json.dumps(summary,indent=2)+'\n')
    check(ROOT,manifest['sources'])
    if a.model!='rtl':assert sha(net)==manifest['netlist']
    if a.test in sets:
        check(ROOT,programs)
        if a.lock:collection.check_lock(out,a.lock)
    assert sha(stim)==summary['stimulus']
    (out/'receipt.json').write_text(json.dumps(summary,indent=2)+'\n')

if __name__=='__main__':main()
