"""Replay the published Atlas pin trace. Standard library only."""
import argparse
import contextlib
import gzip
import hashlib
import io
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'examples')]
import atlas_asm
import peers

def need(ok,description):
    if not ok: raise ValueError(description)

def load():
    receipt=json.loads((ROOT/'evidence/peer.json').read_text())
    for f,h in receipt['files'].items():
        need(hashlib.sha256((ROOT/f).read_bytes()).hexdigest()==h,'changed file '+f)
    trial=peers.Run().build()
    raw=gzip.decompress((ROOT/'evidence/peer.hex.gz').read_bytes())
    need(hashlib.sha256(raw).hexdigest()==receipt['gate_sha256'],'capture digest')
    need(hashlib.sha256(trial.packed()).hexdigest()==receipt['stimulus_sha256'],'input mismatch')
    need(receipt['gate_sha256']==receipt['rtl_sha256'],'different gate and RTL traces')
    for name,invert in [('before',False),('after',True)]:
        firmware=(ROOT/'examples'/(name+'.asm')).read_text()
        need(atlas_asm.assemble(firmware)==atlas_asm.assemble(peers.source(invert)),name+' image')
    samples=[int(l,16) for l in raw.splitlines()]
    need(len(samples)==len(trial.inputs)==receipt['clocks'],'sample count')
    return trial,samples

def replay(show_all=False):
    trial,samples=load()
    info=io.StringIO()
    with contextlib.redirect_stdout(info):
        trial.check(samples)
    if show_all:print(info.getvalue(),end='')
    checks=info.getvalue().count('rejected in-memory mutation')
    need(checks==5,'expected five rejected mutations')
    q,r=(trial.windows[k] for k in ('quiet','replacement'))
    same=sum(not ((samples[q+i]^samples[r+i])&peers.PINS) for i in range(peers.SPAN))
    need(same==peers.SPAN,'peer mismatch')
    actual=[]
    for start,_ in trial.jobs:
        # A low is actively driven. The external pull-up supplies a high.
        value=sum((1-((samples[start+6+4*i]>>13)&1))<<(7-i) for i in range(8))
        actual.append(value)
    need(actual==[0x96,0x69],'bad F result')
    print(f"Loaded two images. Checked {len(samples):,} sampled clocks.")
    print(f"F returned 0x{actual[0]:02X} before the change and 0x{actual[1]:02X} after it.")
    print(f"A-E matched the control for {same:,} clocks, including {peers.TRANSFER:,} during the update.")
    print(f"Rejected {checks} deliberate errors.")

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--details',action='store_true',help='show receipt tests and fault locations')
    args=parser.parse_args()
    replay(args.details)
