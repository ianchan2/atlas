# SPDX-License-Identifier: Apache-2.0
"""Draw independent register protocols. Score the pins before looking at the queue."""
from pathlib import Path
import argparse
import gzip
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path[:0]=[str(HERE),str(ROOT)]
from fixture import Bench, host, join, receive
from examples.extensions import run
from language import lane_source

LANES='ABCDEF'
TOP='tt_um_ianchan2_proto'
SEED='ATLAS-DRAW-01'
N=192


def draw(seed, group, i, field):
    material=json.dumps([seed,group,i,field],separators=(',',':')).encode()
    return hashlib.sha256(material).digest()


def profile(seed, group, i):
    a,b,c,d,e,f,g,h,k=draw(seed,group,i,'format')[:9]
    return dict(T=32+8*(a%9),S=24+8*(b%6),check=c,salt=d,input=e%3,
                output=f%2,lsb_in=g%2,lsb_out=h%2,gap=k%64)


def request(b,i,t,p,value,check,noise):
    def low(start,n):
        if i<4:
            b.overlay(start,n,ui_mask=(8,32,128,64)[i])
        else:
            b.overlay(start,n,pad_mask=(2,8)[i-4])
    width=p['T']
    low(t,width)
    at=t+2*width
    for j in range(16):
        octet=value if j<8 else check
        shift=j%8 if p['lsb_in'] else 7-j%8
        bit=(octet>>shift)&1
        edge=noise[j]%5-2
        if p['input']==0:
            if not bit:
                low(at,width)
        elif p['input']==1:
            low(at,(1 if bit else 3)*width//4+edge)
        else:
            pivot=width//2+edge
            if bit:
                low(at,pivot)
            else:
                low(at+pivot,width-pivot)
        at+=width


def reference(gold,i,t,p,value):
    st=t+20*p['T']+p['gap']
    period=p['S']
    bits=f"{value:08b}"
    if p['lsb_out']:
        bits=bits[::-1]
    wire=(2,16,64,128,32,32)[i]
    for k,symbol in enumerate('0'+bits):
        n=period if symbol=='0' else 0
        if k and p['output']:
            n=(3 if symbol=='0' else 1)*period//4
        for tick in range(st+k*period,st+k*period+n):
            gold[3*tick+int(i==5)]^=wire
    return st


def schedule(folder,seed,group):
    profiles=[profile(seed,group,i) for i in range(6)]
    src,(image,_)=join({name:lane_source(i,dict(profiles[i])) for i,name in enumerate(LANES)})
    (folder/'boot.asm').write_text(src)
    b=Bench(60)
    b.boot(image)
    edges=[]
    state=[0]*6
    finishes=[]
    for round_id in range(8):
        pushes=[b.cmd(host.transaction(name,tx=0)) for name in LANES]
        base=b.tick(4300)
        for i,p in enumerate(profiles):
            noise=draw(seed,group,i,round_id)
            start=base+32+int.from_bytes(noise[16:18],'little')%1350
            assert 32<=start-pushes[i]<=2048
            x=[noise[18],0,255,state[i],noise[18],noise[18],noise[18],noise[18]][round_id]
            corrupt=round_id in (1,5)
            check=x^p['check']^(1<<(noise[19]%8) if corrupt else 0)
            request(b,i,start,p,x,check,noise)
            r=start+20*p['T']+p['gap']
            finishes.append((r-6 if corrupt else r+9*p['S']+1,i))
            if not corrupt:
                edges.append((i,start,p,x^state[i]^p['salt']))
                state[i]=x
            b.cmd(host.transaction(i,pop=True),byte=state[i])
        for i in range(6):
            b.cmd(host.transaction(i,pop=True))
    b.tick(12,enable=False,rst_n=False)
    b.save(folder)
    gold=bytearray(b'\xf2\0\0')*len(b)
    starts=[reference(gold,*row) for row in edges]
    return gold, starts, profiles, finishes


def check(folder,raw,trial,controls=False):
    gold,starts,profiles,_=trial
    assert len(raw)==len(gold)
    actual=bytearray(raw)
    actual[::3]=actual[::3].translate(bytes(x&254 for x in range(256)))
    if actual!=gold:
        k=next(k for k,(x,y) in enumerate(zip(actual,gold)) if x!=y)
        raise ValueError(f'pin mismatch clock {k//3} byte {k%3}: {actual[k]:02x} expected {gold[k]:02x}')
    trace=folder/'read.hex'
    trace.write_text(''.join(raw[j:j+3].hex()+'\n' for j in range(0,len(raw),3)))
    run.headers(folder,trace)
    replies=receive(folder,trace)
    assert len(replies)==144 and not any(r['rx_granted'] for i,r in enumerate(replies) if i%18>=12)
    if controls:
        for i in range(6):
            broken=bytearray(raw)
            broken[3*starts[i]+(i==5)]^=(2,16,64,128,32,32)[i]
            try:
                check(folder,broken,trial)
            except ValueError:
                pass
            else:
                raise AssertionError('missed lost start')
    return hashlib.sha256(raw).hexdigest()


def build(work):
    dest=work/'obj'
    subprocess.run(['verilator','--cc','--exe','--build','-j','2','--top-module','observe','--prefix','V'+TOP,HERE/'observe.sv',
                    '--Mdir',dest,ROOT/'examples/lab_memory.sv',
                    *sorted((ROOT/'src').glob('*.v')),HERE/'wrapper.cpp'],cwd=work,check=True)
    return dest/('V'+TOP)


def compare_terminals(target, observed, group):
    if len(target)!=len(observed):
        raise ValueError('terminal capture length')
    if target!=observed:
        tick=next(t for t,(a,b) in enumerate(zip(target,observed)) if a!=b)
        raise ValueError(f'group {group} terminal mismatch at {tick}: {target[tick]} vs {observed[tick]}')


def batch(seed,n,exe):
    out=[]
    for k in range(n):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            trial=schedule(folder,seed,k)
            with (folder/'stim.txt').open('rb') as stim:
                measured=subprocess.check_output([exe],stdin=stim)
            observed=measured[3::4]
            target=bytearray(len(observed))
            for t,i in trial[3]:
                target[t]|=1<<i
            compare_terminals(target,observed,k)
            if k==0:
                t,i=trial[3][0]
                for shift in (-1,1):
                    changed=bytearray(observed)
                    changed[t]^=1<<i
                    changed[t+shift]|=1<<i
                    try:
                        compare_terminals(target,changed,k)
                    except ValueError as e:
                        assert f'mismatch at {min(t,t+shift)}:' in str(e)
                    else:
                        raise AssertionError('shifted terminal passed')
            raw=bytearray(measured)
            del raw[3::4]
            out.append(check(folder,raw,trial,k==0))
    return ''.join(line+'\n' for line in out)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--kit',type=Path)
    mode.add_argument('--batch',action='store_true')
    p.add_argument('--out',type=Path)
    p.add_argument('--seed',default=SEED)
    p.add_argument('--groups',type=int,default=N)
    a=p.parse_args()
    if bool(a.kit)!=bool(a.out) or a.groups<1 or (not a.batch and (a.seed!=SEED or a.groups!=N)):
        p.error('use --kit with --out, or --batch with optional --seed and --groups')
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        if a.batch:
            report=batch(a.seed,a.groups,build(folder))
            if a.seed==SEED and a.groups==N:
                assert report==(HERE/'traces.txt').read_text()
            print(a.groups*6,'profiles,',a.groups*48,'requests')
            return
        if a.out:
            folder=a.out.resolve()
            folder.mkdir()
        trial=schedule(folder,SEED,0)
        raw=gzip.decompress((HERE/'pins.bin.gz').read_bytes())
        if a.kit:
            binary=Path(shutil.which('iverilog')).resolve().parent
            kit=a.kit.resolve(strict=True)
            run.verify(kit,run.PROFILE['models'])
            for model in ('rtl','gate'):
                log=run.simulate(model,folder,kit,binary,folder/'stim.txt')
                assert bytes.fromhex(log.read_text())==raw,model
        assert check(folder,raw,trial,True)==(HERE/'traces.txt').read_text().splitlines()[0]
        print(len(raw)//3,'clocks, 36 replies, 12 invalid checks, 6 lost starts detected')


if __name__=='__main__':
    main()
