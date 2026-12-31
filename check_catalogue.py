"""Rebuild the catalogue, then replay the archived pin values without an HDL simulator."""
from pathlib import Path
import hashlib,gzip,json,sys,tempfile,shutil,contextlib,io
ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/'breadth')]
import wires
if not __debug__:raise ValueError('enable Python assertions')
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def main():
    r=json.loads((ROOT/'evidence/catalogue-receipt.json').read_text())
    assert set(r['capture'].values())=={r['capture']['rtl']}
    assert set(r['capture'])=={'rtl','gate'}
    assert sha(ROOT/'evidence/design.json')==r['design']
    assert sha(ROOT/'physical/gates.v')==json.loads((ROOT/'evidence/design.json').read_text())['netlist']
    with tempfile.TemporaryDirectory() as scratch:
        d=Path(scratch)/'check'
        with contextlib.redirect_stdout(io.StringIO()):
            wires.main(d,'build',[])
        assert sha(d/'stim.txt')==r['stimulus']
        with gzip.open(ROOT/'evidence/catalogue.hex.gz','rb') as f,(d/'out.hex').open('xb') as wf:
            shutil.copyfileobj(f,wf)
        assert sha(d/'out.hex')==r['capture']['rtl']
        with contextlib.redirect_stdout(io.StringIO()):
            wires.main(d,'verify',[])
        assert (d/'report.json').read_bytes()==(ROOT/'evidence/catalogue.json').read_bytes()
        j=json.loads((d/'report.json').read_text())
        trials=[s for im in j['images'] for s in im['trials']]
        print(len(set(t['name'] for t in trials)),'examples,',len(trials),'trials,',format(j['clocks'],','),'clocks')
        print(len(set(t['name'] for t in trials if t['receiver'] is not None)),'paired programs')
        print(sum(t['negative']=='rejected' for t in trials),'damaged traces rejected')
        print('Checked captures:',', '.join(r['capture']))
if __name__=='__main__':main()
