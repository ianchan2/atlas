# SPDX-License-Identifier: Apache-2.0
"""Six clocks from six start pulses. Check all 23 non-serial output bits."""
from array import array
from pathlib import Path
from random import Random
import argparse
import gzip
import hashlib
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from rates import build
from fixture import Bench, host, receive
from examples.extensions import run
from examples import pin_lab

SEED = 0xb1336328ce288e84
LINES = [1 << bit for bit in (17,20,22,23,21,13)]


def schedule(folder, seed):
    rng = Random(seed)
    source, (image, _) = build()
    (folder/'boot.asm').write_text(source)
    b = Bench(60)
    b.boot(image)
    events = []
    rates = list(range(24, 113, 8))
    rng.shuffle(rates)
    # Six distinct rates in each round. Each lane visits all twelve.
    for n in range(38):
        for lane in 'ABCDEF':
            b.cmd(host.transaction(lane, tx=0))
        anchor = len(b) + 1500 + rng.randrange(64)
        b.tick(2900)
        for i,lane in enumerate('ABCDEF'):
            w = rates[(i+n)%12]
            valid = n < 36
            v = [0,255,rng.randrange(256)][n//12] if valid else 0
            skew = rng.randint(-3,3)
            t = anchor-12*w
            def low(start, count):
                if i < 4:
                    b.overlay(start, count, ui_mask=1 << (3,5,7,6)[i])
                else:
                    b.overlay(start, count, pad_mask=1 << (1,3)[i-4])
            low(t, w+skew if valid else (16 if n==36 else 120))
            if valid:
                cells = [2*w+k*w+rng.randint(-3,3) for k in range(9)]
                for k in range(8):
                    if not v & (1 << (k if i%2 else 7-k)):
                        low(t+cells[k],cells[k+1]-cells[k])
                events.append((i,t,w,v))
            b.cmd(host.transaction(lane,pop=True),byte=v)
        for lane in 'ABCDEF':
            b.cmd(host.transaction(lane,pop=True))
    b.tick(12,enable=False,rst_n=False)
    b.save(folder)
    return events, len(b)


def expected(events, size):
    gold = array('I',[0xf20000])*size
    for i, start, period, data in events:
        reply = data ^ (53,82,111,140,169,198)[i]
        bits = f'{reply:08b}'
        if i%2 == 0:
            bits = bits[::-1]
        for k, bit in enumerate('0'+bits):
            if bit=='0':
                a = start+(12+k)*period
                for t in range(a,a+period):
                    gold[t] ^= LINES[i]
    return gold


def check(samples, gold):
    if len(samples)!=len(gold):
        raise ValueError('length')
    for tick,(sample, ref) in enumerate(zip(samples,gold)):
        if sample&0xfeffff != ref:
            raise ValueError(f'tick {tick}: {sample&0xfeffff:06x} vs {ref:06x}')


def verify(folder, trace, experiment):
    events,size = experiment
    run.headers(folder,trace)
    reads = receive(folder,trace)
    assert len(reads)==38*18
    assert all(not r['rx_granted'] for j,r in enumerate(reads) if j%18>=12)
    raw = trace.read_bytes()
    data = array('I',(int(x,16) for x in raw.splitlines()))
    gold = expected(events,size)
    check(data,gold)
    # Mutate every reply line independently on the common start.
    t = events[0][1]+12*events[0][2]
    for mask in LINES:
        data[t] ^= mask
        try:
            check(data,gold)
        except ValueError as exc:
            assert f'tick {t}:' in str(exc)
        else:
            raise AssertionError('missed response')
        data[t] ^= mask
    for i in range(6):
        assert {w for j,_,w,_ in events if j==i}==set(range(24,113,8))
    print(f'{size} clocks, {len(events)} replies, 12 refusals, 6 trace controls')
    print('first simultaneous start', t, 'sha256', hashlib.sha256(raw).hexdigest())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--rtl',action='store_true')
    mode.add_argument('--kit',type=Path)
    p.add_argument('--out',type=Path)
    p.add_argument('--seed',type=lambda s:int(s,0),default=SEED)
    a=p.parse_args()
    if bool(a.out)!=bool(a.rtl or a.kit) or (not a.out and a.seed!=SEED):
        p.error('provide --out and one of --rtl or --kit DIR for a fresh seed or simulation')
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        if a.out:
            folder=a.out.resolve()
            folder.mkdir()
        trial=schedule(folder,a.seed)
        saved=HERE/'pins.hex.gz'
        if a.out:
            binary=Path(shutil.which('iverilog')).resolve().parent
            if a.kit:
                run.verify(a.kit.resolve(),run.PROFILE['models'])
            trace=pin_lab.simulate(folder,binary,a.kit)
            verify(folder,trace,trial)
            if a.kit:
                gates=run.simulate('gate',folder,a.kit.resolve(),binary,folder/'stim.txt')
                assert gates.read_bytes()==trace.read_bytes()
                print('Gate pins identical')
            if a.seed==SEED:
                assert gzip.decompress(saved.read_bytes())==trace.read_bytes()
        else:
            trace=folder/'out.hex'
            trace.write_bytes(gzip.decompress(saved.read_bytes()))
            verify(folder,trace,trial)

if __name__=='__main__':
    main()
