# SPDX-License-Identifier: Apache-2.0
"""Replay Delta strobe on F under five active UARTs. Run from the checkout root."""
import argparse,csv,gzip,tempfile
import sys,json,hashlib
from pathlib import Path
from itertools import groupby
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path[:0]=[str(ROOT),str(HERE)]
import extract,uart
from predict import predictions
if not __debug__:raise SystemExit("Assertions required")
LOCK=json.loads((HERE/"receipt.json").read_bytes())
from fixture import Bench,join,host,receive
from examples.extensions import run

PINS={'A':(1,0,3125),'B':(4,4,3000),'C':(6,6,2500),'D':(7,2,3750),'E':(5,1,2400)}
DATA=dict(zip(PINS,[b'\x55\x00\xa3',b'\x81\x17\xc6',b'\x20\xec\x37',b'\xff\x9a\x02',b'\x31\x76\x99']))
def serial(k):
    tx,pad,period=PINS[k]
    return f'''.lane {k}
PAYLOAD
PIN UIO{pad} LOW 1
PIN UO{tx} LOW 1
DELAY {period-1}
bits_{k}:
SEND UO{tx} LSB 1
DELAY {period-3}
LOOP 8 bits_{k}
DELAY 1
PIN UO{tx} HIGH 1
DELAY {period-1}
PIN UIO{pad} HIGH 2
HALT
'''
def build(live,early=False):
    loads={k:serial(k) for k in PINS}
    _,(cold,_)=join(loads)
    _,(new,r)=join({**loads,'F':(HERE/'F.asm').read_text()})
    bank=host.extract_bank('F',cold,new)
    assert len(bank)==512 and new==cold[:-512]+bank
    assert hashlib.sha256(bank).hexdigest() ==LOCK['firmware_bank']
    b=Bench(60)
    b.boot(cold)
    steps={}
    for j in range(3):
        for k,packet in DATA.items():
            ack=b.cmd(host.transaction(k,tx=packet[j]),snapshot=0x800)
            if not j:steps[k]=ack+5
    b.cmd(host.debug('F','pause'))
    low=len(b)
    if live:b.replace('F',bank)
    else:b.tick(32928)
    high=len(b)
    assert high-low==32928
    b.cmd(host.debug('F','resume'))
    c0=len(b)+82
    for i,(c,t,w,s,l) in enumerate(extract.inputs(c0)):
        if len(b)<c-82:b.tick(c-82-len(b))
        assert b.cmd(host.transaction('F',tx=l),snapshot=0x800)==c+3
        if early:
            close=t+w+690
            b.tick(close-82-len(b))
            assert b.cmd(host.transaction('F',pop=True))==close+3
        b.tick(c+1490-82-len(b))
        assert b.cmd(host.transaction('F',pop=True),**(dict(snapshot=0x800) if early else {} if live else dict(byte=0)))==c+1493
    b.tick(max(steps[k]+3*(10*p+7) for k,(_,_,p) in PINS.items())-len(b)+32)
    for k in DATA:
        for _ in range(3):b.cmd(host.transaction(k,pop=True),byte=0)
    b.tick(12,enable=False,rst_n=False)
    for x in extract.peer(c0):
        b.overlay(x,1,pad_mask=8)
    info=dict(samples=len(b),first=steps,begin=low,end=high,c0=c0)
    return b,info
def check(folder,view,live,b,m,early=False):
    src=folder/'stim.txt'
    assert [(int(n),int(v,16)) for n,v in map(bytes.split,src.read_bytes().splitlines())]==[(sum(1 for _ in g),v) for v,g in groupby(b.stim)]
    assert json.loads((folder/'calls.json').read_bytes())==dict(calls=b.calls,clocks=len(b))
    run.headers(folder,view)
    receive(folder,view)
    cap=bytes.fromhex(view.read_text())
    ui=bytes(v>>8&255 for v in b.stim)
    ext=bytes(v&255 for v in b.stim)
    assert len(cap)==3*len(b)
    if early:
        deadline(ui,cap,m['c0'])
    elif live:
        # Three rounds of five pushes, pause, replacement, resume.
        phase=(3*len(DATA)+3)&1
        args=(ui,ext,cap,m['c0'])
        m['observed']=extract.check(*args,phase=phase)
        m['controls']=extract.negatives(*args,phase=phase)
    else:assert not any(v&0x28 for v in cap[1::3])
    m['uart']=uart.check(cap,DATA,m['first'])
    assert all(p['gaps']==[7,7] for p in m['uart'].values())
    end=m['c0']+19*1700+1490+4
    assert not any(v&0x28 for v in cap[1:3*(m['c0']-82):3]+cap[3*end+1::3])
    return m
def deadline(ui,cap,c0):
    # POP closes at r+690. The ACK is sampled at r+693. Decode its granted byte directly.
    # At the original drain time the same POP must now find the queue empty.
    for (c,t,w,_,label),row in zip(extract.inputs(c0),predictions(),strict=True):
        i,_,rise,_,expected=row[:5]
        assert rise+c0==t+w
        assert extract._host(ui,cap,c,i&1,True)==label
        assert extract._host(ui,cap,t+w+690,1-(i&1),False)==expected
        p=c+1490
        word=0
        for x in range(p-75,p-6,4):word=2*word+(cap[3*(x+3)]&1)
        assert word>>14==i&1 and word&0x1fff==0x800 and word.bit_count()%2==0
        assert cap[3*(p+3)]&1

def paired(a,b):
    x,y=map(lambda p:bytes.fromhex(p.read_text()),(a,b))
    assert len(x)==len(y)
    for j,mask in enumerate((0xfe,0xd7,0xd7)):
        for i,(u,v) in enumerate(zip(x[j::3],y[j::3])):
            if (u^v)&mask:raise ValueError(('unrelated pin',i,j,u,v))
    assert sum(bool((u^v)&32) for u,v in zip(x[1::3],y[1::3]))==1120
    return len(x)//3

def trial(work,kit,binary):
    run.verify(ROOT,run.PROFILE['files'])
    run.verify(HERE,LOCK['trial'])
    assert run.sha(ROOT/'physical/gates.v')==LOCK['netlist']
    assert run.sha(ROOT/'test/pins.sv')==LOCK['bench']
    assert run.sha(ROOT/'examples/extensions/profile.json')==LOCK['profile']
    if kit:run.verify(kit,run.PROFILE['models'])
    vectors=(HERE/'vectors.csv').read_text().splitlines()
    assert list(extract.inputs(0))==[tuple(map(int,row)) for row in list(csv.reader(vectors))[1:]]
    predicted=list(predictions())
    assert list(csv.reader((HERE/'predictions.csv').read_text().splitlines()))[1:]==[
        list(map(str,row)) for row in predicted]
    views=[]
    sessions=[]
    for name in ('live','old','probe'):
        early=name=='probe'
        live=name!='old'
        b,m=build(live,early)
        sessions.append(b.stim)
        d=work/name
        d.mkdir()
        b.save(d)
        run.verify(d,LOCK[name]['inputs'])
        trace=d/'out.hex'
        trace.write_bytes(gzip.decompress((HERE/(name+'.hex.gz')).read_bytes()))
        assert run.sha(trace)==LOCK[name]['capture']['gate']==LOCK[name]['capture']['rtl']
        if kit:
            for mode in ('rtl','gate'):
                path=run.simulate(mode,d,kit,binary,d/'stim.txt')
                assert path.read_bytes()==trace.read_bytes()
                print(name,mode,'fresh match')
        result=check(d,trace,live,b,m,early)
        if live and not early:
            w=result['observed']
            assert w['jobs']==[row[:5] for row in predicted]
            print('F:',w['emit'],'on-wire replies,',w['repeat'],'repeats,',w['reject'],'rejected widths,',
                  w['sink_ticks'],'sink ticks,',len(result['controls']),'faults detected')
            assert len(result['controls'])==6
        views.append(trace)
        print(name, {k:v['hex'] for k,v in result['uart'].items()})
    a,b,probe=sessions
    assert all(not ((x^y)&~0x700) for x,y in zip(a,probe,strict=True))
    x,y=map(lambda p:bytes.fromhex(p.read_text()),(views[0],views[2]))
    for i in range(len(x)):assert not ((x[i]^y[i]) & (0xfe if i%3==0 else 0xff)),i
    print('Probe schedule: 20 host results acknowledged by rise + 693 and 20 empty follow-ups, all 23 nonserial bits unchanged')
    assert len(a)==len(b)==311491 and m['end']-m['begin']==32928
    assert all(x==y or m['begin']<=i<m['end'] and not ((x^y)&~0x700)
               for i,(x,y) in enumerate(zip(a,b)))
    print('19 peer bits match for',paired(*views[:2]),'clocks including the complete update')
    # An enable glitch while transmitting changes no UART data bit.
    raw=bytearray.fromhex(views[0].read_text())
    raw[3*m['begin']+1]^=1
    try:uart.check(raw,DATA,m['first'])
    except ValueError as err:
        assert str(m['begin']) in str(err)
        print('Peer mutation rejected:',err)
    else:raise AssertionError('missed enable glitch')


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--kit',type=Path)
    cli.add_argument('--bin',type=Path)
    cli.add_argument('--out',type=Path)
    a=cli.parse_args()
    if not (a.kit or a.bin or a.out):
        with tempfile.TemporaryDirectory() as tmp:trial(Path(tmp),None,None)
    elif a.kit and a.bin and a.out:
        out=a.out.resolve()
        if out.is_relative_to(ROOT):cli.error('choose a fresh directory outside the project')
        out.mkdir()
        trial(out,a.kit.resolve(strict=True),a.bin.resolve(strict=True))
    else:cli.error('fresh simulations require --kit, --bin and --out')
