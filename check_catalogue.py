"""Rebuild the catalogue, then replay the archived pin values without an HDL simulator."""
from pathlib import Path
import hashlib,gzip,json,sys,tempfile,shutil,contextlib,io
ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/'breadth'),str(ROOT/'guide')]
from pin_table import reconstruct
import wires
if not __debug__:raise ValueError('enable Python assertions')
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packets', action='store_true', help='verify the later packet experiments separately')
    extra=parser.parse_args().packets
    base='packets' if extra else 'catalogue'
    files=sorted((ROOT/'examples/packets').glob('*.py')) if extra else []
    if extra and not files:raise ValueError('missing packet examples')
    r=json.loads((ROOT/'evidence'/(base+'-receipt.json')).read_text())
    assert r['test']==base
    assert set(r['capture'].values())=={r['capture']['rtl']}
    assert set(r['capture'])=={'rtl','gate'}
    assert sha(ROOT/'evidence/design.json')==r['design']
    assert sha(ROOT/'physical/gates.v')==json.loads((ROOT/'evidence/design.json').read_text())['netlist']
    with tempfile.TemporaryDirectory() as scratch:
        d=Path(scratch)/'check'
        with contextlib.redirect_stdout(io.StringIO()):
            wires.main(d,'build',files)
        assert sha(d/'stim.txt')==r['stimulus']
        with gzip.open(ROOT/'evidence'/(base+'.hex.gz'),'rb') as f,(d/'out.hex').open('xb') as wf:
            shutil.copyfileobj(f,wf)
        assert sha(d/'out.hex')==r['capture']['rtl']
        with contextlib.redirect_stdout(io.StringIO()):
            wires.main(d,'verify',files)
        assert (d/'report.json').read_bytes()==(ROOT/'evidence'/(base+'.json')).read_bytes()
        j=json.loads((d/'report.json').read_text())
        pictures = ROOT/'evidence'/('packet-waves.json' if extra else 'waves.json')
        assert reconstruct(d, files) == json.loads(pictures.read_bytes()), 'plotted levels disagree with the capture'
        trials=[s for im in j['images'] for s in im['trials']]
        print(len(set(t['name'] for t in trials)),'examples,',len(trials),'trials,',format(j['clocks'],','),'clocks')
        print(len(set(t['name'] for t in trials if t['receiver'] is not None)),'paired programs')
        print(sum(t['negative']=='rejected' for t in trials),'damaged traces rejected')
        print('Checked captures:',', '.join(r['capture']))
if __name__=='__main__':main()
