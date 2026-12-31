#!/usr/bin/env python3
"""Firmware compiler, independent instruction cost model and edge sweeps. No HDL runtime."""
from pathlib import Path
from hashlib import sha256
from struct import unpack
from bisect import bisect_right
from collections import Counter
import sys, json
if not __debug__:raise SystemExit('assertions required')
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parent/'tools')]
import atlas_asm as asm
import endpoint as ep

def compile_receiver(period=24):
    """Compile a nominal full-symbol period divisible by four, plus a four-edge recorder."""
    if type(period) is not int or period%4 or not 24<=period<=128:raise ValueError('period must be 24..128 in steps of four')
    sample=3*period//4
    timeout=(period//4+8+63)//64
    stamp=['STAMP','X_TLO','RX_X','NEXT','X_THI','RX_X','NEXT']
    lines=['.lane A 5','PIN UO2 HIGH 1','CAP UI3 LOW UI3 EDGE 8']+stamp+[
        'symbol:',f'DELAY {sample-8}','TAKE UI3 MSB 1','J1 falling',
        f'WAIT UI3 HIGH {timeout}','STAMP','JMP mark','falling:',
        f'WAIT UI3 LOW {timeout}','STAMP','DELAY 2','mark:',
        'PIN UO3 HIGH 1','PIN UO3 LOW 1','LOOP 8 symbol','NEXT',
        'X_TLO','RX_X','NEXT','X_THI','RX_X',f'DELAY {sample-13}',
        'TEST UI3 HIGH 1','HALT','','.lane B 8','PIN UO4 LOW 1']
    for polarity in ('HIGH','LOW')*2:
        lines.extend([f'CAP UI5 {polarity} UI5 EDGE 16']+stamp)
    lines[-1]='HALT'
    for lane in 'CDEF':lines.extend(['',f'.lane {lane} 1','HALT'])
    source='\n'.join(lines)+'\n'
    image,listing=asm.compile_source(source)
    assert asm.assemble(asm.disassemble(image))==image
    return source,image,listing

def receive(words,levels,idle):
    """Advance by issuing a word or locating its first eligible matching transition."""
    at=[t for t,b in levels];line=[idle]+[b for t,b in levels]
    pc=rx=x=stamp=repeats=0; t=2; staged=[]; pulses=[]; count=5 if idle else 8
    sample=lambda t:line[bisect_right(at,t)]
    for step in range(200):
        w=words[pc];op=w>>12;arg=w&255;flag=(w>>8)&1
        pc+=1
        if op==0:
            assert len(staged)==count-1
            return staged+[rx],pulses,t,0
        if op==1:
            if w==0x1500:pulses.append(t)
        elif op==3:
            rx=(rx*2+sample(t))&255
        elif op==4:
            if sample(t)!=flag:return [2],pulses,t,1
        elif op in (5,15):
            end=t+64*(1+(arg if op==5 else arg&15))
            edge=op==15 and bool(w&16)
            while t<end and (sample(t)!=flag or (edge and sample(t-1)==flag)):t+=1
            if t>=end:return [1],pulses,end,1
            if op==15:rx=(rx*2+sample(t))&255
        elif op==6:
            t+=w&4095
        elif op==8:
            repeats+=1
            if repeats<1+((w>>8)&15):pc=arg;t+=1
        elif op==11:
            if flag or rx&1:pc=arg;t+=1
        elif w==0xc720:stamp=t-1
        elif w==0xc721:x=stamp&255
        elif w==0xc722:x=stamp>>8
        elif w==0xc013:rx=x
        elif w==0xc001:staged.append(rx);rx=0
        else:raise AssertionError(hex(w))
        t+=1
    raise AssertionError('nonterminating path')

def sweep(words):
    # Transmitter rates and displacement are independent of payload.
    table={}; first=None
    for twice in (46,47,48,49,50):
        c=Counter();unique=set()
        for phase in range(1,16,2):
            for jitter in ([0],[16,-16],[-16,16],[16,0,-16,0],[-16,0,16,0]):
                j=(jitter*18)[:18]
                for value in range(256):
                    levels,t=ep.schedule(value,twice,phase,j,offset=85)
                    unique.add(tuple(m for m,bit in levels))
                    result=receive(words,levels,1)
                    expect=(ep.little(t[0])+[value]+ep.little(t[-1]),[m+4 for m in t[1:]],t[-1]+19,0)
                    assert result==expect,(levels,result,expect)
                    # Simple reference samples at a fixed cadence after the same sync.
                    fixed=0
                    ticks=[a for a,b in levels]
                    for i in range(8):
                        fixed=2*fixed+levels[bisect_right(ticks,t[0]+18+24*i)-1][1]
                    c['received']+=1
                    c['fixed_payload_errors']+=int(fixed!=value)
                    if fixed!=value and first is None:first=dict(tx=value,period=twice/2,phase=phase,pattern=jitter,fixed=fixed)
        c['distinct_quantized_schedules']=len(unique)
        table[str(twice/2)]=dict(c)
    assert first is not None
    return table,first

def main():
    source,image,_=compile_receiver()
    assert image==ep.image()
    assert asm.assemble((HERE.parent/'examples/receiver.asm').read_text())==image
    a=unpack('>256H',image[6:518])
    totals,first=sweep(a)
    levels,t=ep.schedule(7,40,5,[0]*18)
    answer=receive(a,levels,1)
    assert answer[0][2]==6 and answer[3]==0
    assert sum(v['received'] for v in totals.values())==51200
    assert sum(v['fixed_payload_errors'] for v in totals.values())==16576
    print(json.dumps(dict(sweep=totals,first_fixed_miss=first,
        outside=dict(tx=7,rx=answer[0][2],period=20,phase_sixteenths=5,edges=levels)),indent=2))

if __name__=='__main__':main()
