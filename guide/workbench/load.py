# SPDX-License-Identifier: Apache-2.0
"""Assemble an editor export and check the byte results and pin timing at the full wrapper."""
import argparse
from pathlib import Path
import json
import sys
import shutil

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from fixture import Bench, asm, host, receive
from examples import pin_lab
from examples.extensions import run


def trial(source, out, kit=None):
    text=source.read_text()
    tag='# Atlas editor '
    if not text.startswith(tag):
        raise ValueError('Choose an assembly file saved by Interactive → Editor')
    test=json.loads(text.splitlines()[0][len(tag):])
    count=len(test['tx'])
    states=test['pins']
    assert 1<=count<=8 and 1<=len(states)<=4096 and len(test['rx'])==count
    assert test['high'] in [0,1] and 1<=test['at']<=2048
    image=asm.assemble(text)
    out.mkdir()
    (out/'boot.bin').write_bytes(image)
    b=Bench(60)
    b.boot(image)
    for value in test['tx']:
        push=b.cmd(host.transaction('A',tx=value))
    launch=push+1
    b.tick(4150)
    for v in test['rx']:
        b.cmd(host.transaction('A',pop=True),byte=v)
    b.cmd(host.transaction('A',pop=True))
    b.overlay(13,launch+test['at']-2-13,ui_mask=8)
    if not test['high']:
        b.overlay(13,len(b)-13,ui_mask=16)
    b.tick(12,enable=False,rst_n=False)
    b.save(out)
    binary=Path(shutil.which('iverilog')).resolve().parent
    if kit:
        kit=kit.resolve()
        run.verify(kit,run.PROFILE['models'])
    trace=pin_lab.simulate(out,binary,kit)
    run.headers(out,trace)
    frames=receive(out,trace)
    assert not frames[-1]['rx_granted']
    if kit:
        other=run.simulate('gate',out,kit,binary,out/'stim.txt')
        assert trace.read_bytes()==other.read_bytes()
    samples=[int(x,16) for x in trace.read_bytes().splitlines()]
    assert len(samples)==len(b)
    for tick,w in enumerate(samples):
        idx=tick-launch
        pred=states[idx] if 0<=idx<len(states) else 1
        # Dedicated UO1–3, UIO0 enable and driven data. Released data is ignored.
        actual=(w>>17&7)|((w>>8)&1)<<3|(w&(w>>8)&1)<<4
        if actual!=pred:
            raise ValueError(f'lane A pins at job tick {idx}, expected {pred}, read {actual}')
    print('Matched',len(states),'job clocks and',bytes(test['rx']).hex(' '),'through the wrapper')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--kit',type=Path)
    args=parser.parse_args()
    trial(args.source,args.out.resolve(),args.kit)
