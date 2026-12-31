"""Read the wire captures for the peripheral exercises."""
from pathlib import Path
import argparse,gzip,hashlib,json,sys,tempfile,subprocess
root=Path(__file__).resolve().parent
if not __debug__:raise SystemExit('Use Python without -O')
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def run(*a):subprocess.run([sys.executable,'-IB',*map(str,a)],check=True)
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case',nargs='?',choices=['uart','spi','i2c','spi_modes','i2c_rates'])
    parser.add_argument('--kit',type=Path,help='Rerun both simulations with this libs.ref')
    parser.add_argument('--bin',type=Path,help='Icarus binary directory')
    a=parser.parse_args()
    d=root/'evidence'
    design=json.loads((d/'design.json').read_text())
    records=json.loads((d/'io.json').read_text())
    assert set(records)=={'i2c','spi','uart','i2c_rates','spi_modes'}
    assert sha(root/'physical/gates.v')==design['netlist']
    for name,row in records.items():
        if a.case and name!=a.case:continue
        script=root/'examples'/name/'case.py'
        assert row['netlist']==design['netlist']
        assert row['models']['rtl']==row['models']['gate']
        with tempfile.TemporaryDirectory() as tmp:
            scratch=Path(tmp)
            work=scratch/'stim'
            run(script,'make',work)
            assert sha(work/'stim.txt')==row['stim']
            if a.kit:
                run(root/'simulate.py','suite',scratch/'sim','--case','io-'+name,
                    '--kit',a.kit,*(['--bin',a.bin] if a.bin else []))
                obs=scratch/'sim/gate/out.hex'
            else:
                obs=scratch/'out.hex'
                obs.write_bytes(gzip.decompress((d/(name+'.hex.gz')).read_bytes()))
            assert sha(obs)==row['models']['rtl'] and obs.stat().st_size==7*row['clocks']
            run(script,'check',work,obs)
            print(name+' passed, '+format(row['clocks'],',')+' clocks',flush=True)
if __name__=='__main__':main()
