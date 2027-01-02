# SPDX-License-Identifier: Apache-2.0
"""Receive previously recorded instrument traffic through two lanes."""
from pathlib import Path
from decimal import Decimal
import argparse
import gzip
import json
import re
import shutil
import sys
import tempfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT))
from fixture import Bench, asm, host, receive
from examples.extensions import run


def excerpt(row):
    # Round edges to the nearest microsecond, without accumulating drift.
    elapsed=0
    out=[]
    for value,n in row['runs']:
        elapsed+=n
        end=(elapsed*1000000+row['hz']//2)//row['hz']
        out.extend([value]*(end-len(out)))
    if row['file'].startswith('am230x/'):
        first=out.index(1)
        return out[first-60:]
    return out


def cases():
    items=json.loads((HERE/'windows.json').read_bytes())
    assert len(items)==44 and len({r['file'] for r in items})==44
    return [[r for r in items if 'runs' in r and r['file'].startswith(name+'/')]
            for name in ('caliper','am230x')]


def schedule(folder):
    b=Bench(60)
    b.boot(asm.assemble((HERE/'readers.asm').read_text()))
    cal,sensor=cases()
    assert len(cal)==14 and len(sensor)==27
    order=[]
    for n,record in enumerate(sensor):
        group=[('B',5,record)]
        if n<len(cal):
            group.append(('A',3,cal[n]))
        for lane,count,_ in group:
            for _ in range(count):
                b.cmd(host.transaction(lane,tx=0))
        start=b.tick(6200)+40
        for lane,count,row in group:
            values=excerpt(row)
            assert len(values)<6100
            for k,x in enumerate(values):
                if lane=='A':
                    b.overlay(start+k,1,ui_mask=24,ui=x<<3)
                else:
                    b.overlay(start+k,1,ui_mask=32,ui=x<<5)
            order.append((row['file'],count))
            for _ in range(count+1):
                b.cmd(host.transaction(lane,pop=True))
    b.tick(12,enable=False,rst_n=False)
    b.save(folder)
    return order


def interpret(name,values,oracle):
    if len(values)==3:
        data=int(''.join(f'{v:08b}' for v in values)[::-1],2)
        unit='in' if data&0x800000 else 'mm'
        measurement=Decimal(data&65535)/(2000 if unit=='in' else 100)
        if data&0x100000:
            measurement=-measurement
        def same(s):
            return s.endswith(unit) and measurement==Decimal(s[:-2])
        label=Path(name).stem[7:]
        assert same(label) and same(oracle), (name,values,measurement,oracle)
    else:
        assert sum(values[:4])%256==values[4], (name,values)
        if oracle!='incomplete':
            assert bytes(values).hex()==oracle, (name,values,oracle)


def check(folder,trace,order):
    run.headers(folder,trace)
    pops=iter(r for r in receive(folder,trace) if not r['tx_granted'])
    ref=json.loads((HERE/'sigrok.json').read_bytes())
    compared=0
    for name,n in order:
        replies=[next(pops) for _ in range(n)]
        assert all(r['rx_granted'] and not r['error'] for r in replies), (name,replies)
        assert not next(pops)['rx_granted']
        values=[r['byte'] for r in replies]
        interpret(name,values,ref[name])
        compared+=ref[name]!='incomplete'
        values[0]^=1
        try:
            interpret(name,values,ref[name])
        except AssertionError:
            pass
        else:
            raise AssertionError('missed altered byte '+name)
    assert next(pops,None) is None and compared==40
    raw=trace.read_bytes()
    assert all(int(x,16)&0xfeffff==0xf20000 for x in raw.splitlines())
    print(len(raw)//7,'clocks, 14 caliper labels, 27 checksums,',compared,'external matches, 41 altered results rejected')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--kit',type=Path)
    p.add_argument('--out',type=Path)
    a=p.parse_args()
    if bool(a.kit)!=bool(a.out):
        p.error('use --out and --kit together')
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        if a.out:
            folder=a.out.resolve()
            folder.mkdir()
        order=schedule(folder)
        saved=HERE/'pins.hex.gz'
        if a.out:
            kit=a.kit.resolve(strict=True)
            binary=Path(shutil.which('iverilog')).resolve().parent
            run.verify(kit,run.PROFILE['models'])
            bench=folder/'slow.sv'
            source=(ROOT/'test/pins.sv').read_text()
            assert source.count('speed?90:60')==2
            bench.write_text(source.replace('speed?90:60','1'))
            trace=run.simulate('rtl',folder,kit,binary,folder/'stim.txt',bench)
            check(folder,trace,order)
            gates=run.simulate('gate',folder,kit,binary,folder/'stim.txt',bench)
            assert gates.read_bytes()==trace.read_bytes()
            print('Gate pins identical')
            assert trace.read_bytes()==gzip.decompress(saved.read_bytes())
        else:
            trace=folder/'out.hex'
            trace.write_bytes(gzip.decompress(saved.read_bytes()))
            check(folder,trace,order)

if __name__=='__main__':
    main()
