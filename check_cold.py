"""Regenerate the cold load and two rejected commands from the gate netlist's digest."""
from pathlib import Path
import sys,gzip,hashlib,json
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'test'))
import cold
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def main():
    if not __debug__:raise ValueError('Use Python without -O')
    ev=ROOT/'evidence'
    record=json.loads((ev/'cold.json').read_bytes())
    recipe=json.loads((ev/'design.json').read_bytes())
    assert record['test']=='cold' and record['design']==sha(ev/'design.json')
    assert recipe['netlist']==sha(ROOT/'physical/gates.v')
    run=cold.Cold().build(recipe['netlist'])
    assert record['stimulus']==hashlib.sha256(run.packed()).hexdigest()
    for i,src in enumerate(run.programs):
        assert src==(ROOT/'examples'/('cold-'+str(i)+'.asm')).read_text()
    trace=gzip.decompress((ev/'cold.hex.gz').read_bytes())
    digest=hashlib.sha256(trace).hexdigest()
    assert record['capture']=={'rtl':digest,'gate':digest}
    run.check([int(s,16) for s in trace.splitlines()])
    print('Recovered the two responses, two denied closes and five deliberate errors.')
if __name__=='__main__':main()
