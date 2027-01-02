# SPDX-License-Identifier: Apache-2.0
"""Route one lane through another to absorb a full update without losing events."""
from pathlib import Path
from array import array
import argparse
import gzip
import sys
import shutil
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'test')]
from load_prefix import load_headers
from fixture import Bench, asm, host, receive
from examples.extensions import run
from examples import pin_lab


def schedule(folder):
    original = ROOT/'examples/extensions/recovery'
    src = (original/'boot.asm').read_text()
    src = src.replace('.lane C\nHALT', '.lane C\nX_PAYLOAD\nRX_X\nHALT')
    img = asm.assemble(src)
    bank = host.extract_bank('F', img, asm.assemble(src[:src.index('.lane F')]+(original/'new-F.asm').read_text()))
    bench = Bench(90)
    runs = []
    for route, count in ((False,20),(True,20),(True,24),(True,25)):
        boot = bench.boot(img)
        if route:
            bench.cmd(host.route('C','A'))
        else:
            bench.tick(96)
        bench.cmd(host.debug('F','pause'))
        bench.cmd(host.service('A',1))
        bench.cmd(host.service('B',5))
        start = len(bench)
        bench.replace('F',bank)
        assert len(bench)-start==32928
        spacing = 1601 if count==20 else 1301
        inputs = [start+300+j*spacing for j in range(count)]
        for tick in inputs:
            bench.overlay(tick,24,ui_mask=0x28)
        bench.cmd(host.service('A',8))
        bench.cmd(host.service('B',8))
        keep = count if route else 17
        # Eight completed results and eight queued jobs in C, then eight
        # completed results in A. The 25th A pulse must wait for a drain.
        drains = []
        for tick in inputs[:keep]:
            stamp = (tick+1-boot)&255
            drains.append(bench.cmd(host.transaction('C' if route else 'A',pop=True),byte=stamp))
        bench.cmd(host.transaction('C' if route else 'A',pop=True))
        bench.cmd(host.diagnostic('F'))
        bench.cmd(host.transaction('F'),snapshot=0x35)
        bench.cmd(host.retire('F'))
        bench.cmd(host.debug('F','resume'))
        bench.cmd(host.transaction('F',0x96))
        bench.cmd(host.transaction('F',pop=True),byte=0x69)
        runs.append((start,route,inputs,drains))
    bench.tick(12,enable=False,rst_n=False)
    bench.save(folder)
    return runs, len(bench)


def match(data, expected):
    if data != expected:
        raise ValueError('unexpected pin or drive enable')


def check(folder, trace, experiment):
    runs, size = experiment
    load_headers(folder, trace)
    replies = receive(folder, trace)
    data = array('I', (int(x, 16) & 0xfeffff for x in trace.read_bytes().splitlines()))
    expected = array('I', [0xf20000]) * size
    for start, route, inputs, drains in runs:
        missing = next(r for r in replies if r['tick'] == drains[-1]+96)
        assert not missing['rx_granted']
        for bit in (2, 16):
            limit = len(inputs) if bit == 16 else 24 if route else 8
            times = [t+6 for t in inputs[:limit]]
            if bit == 2:
                ontime = len(times)
                # Full A result queue. Each drain unblocks another job.
                # The routed path needs two extra clocks to free space.
                lag = 5 if route else 3
                times += [d+lag for d in drains[:len(drains)-ontime]]
                print('A → C' if route else 'A only', len(inputs), 'events,',
                      ontime, 'on time,', len(drains), 'returned')
            for t in times:
                for clock in range(t, t+9):
                    expected[clock] ^= bit << 16
    match(data, expected)
    first = runs[0][2][0]+6
    late = runs[-1][3][0]+5
    for ticks, mask in ((range(first, first+9), 2 << 16),
                        ((late, late+9), 2 << 16),
                        ((late,), 1 << 8)):
        altered = data[:]
        for t in ticks:
            altered[t] ^= mask
        try:
            match(altered, expected)
        except ValueError:
            continue
        raise AssertionError('damaged control passed')
    print(size, 'clocks, 3 controls')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--kit',type=Path)
    p.add_argument('--out',type=Path)
    a=p.parse_args()
    if a.kit and not a.out:
        p.error('use --out with --kit')
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        if a.out:
            folder=a.out.resolve()
            folder.mkdir()
        runs=schedule(folder)
        saved=HERE/'pins.hex.gz'
        if a.out:
            binary=Path(shutil.which('iverilog')).resolve().parent
            if a.kit:
                run.verify(a.kit.resolve(),run.PROFILE['models'])
            trace=pin_lab.simulate(folder,binary,a.kit)
            check(folder,trace,runs)
            if a.kit:
                gate=run.simulate('gate',folder,a.kit.resolve(),binary,folder/'stim.txt')
                assert gate.read_bytes()==trace.read_bytes()
                print('Gate pins identical')
            assert trace.read_bytes()==gzip.decompress(saved.read_bytes())
        else:
            trace=folder/'out.hex'
            trace.write_bytes(gzip.decompress(saved.read_bytes()))
            check(folder,trace,runs)

if __name__=='__main__':
    main()
