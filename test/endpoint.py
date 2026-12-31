#!/usr/bin/env python3
"""Independent public-pin make/check for tests/pins.sv. Standard library only."""
from binascii import crc_hqx
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from struct import pack
import sys

def need(ok, reason):
    if not ok:raise ValueError(reason)

def image(r4=False):
    # Direct encoding. The sweep cross-checks against the sealed assembler.
    cap=[0xc720,0xc721,0xc013,0xc001,0xc722,0xc013,0xc001]
    a=[0x1300,0xf017]+cap+[0x6009,0x3000,0xb00f,0x5100,0xc720,0xb112,
        0x5000,0xc720,0x6001,0x1500,0x1400,0x8709,0xc001,
        0xc721,0xc013,0xc001,0xc722,0xc013,0x6004,0x4100,0]
    b=[0x1000]+([0xf11f]+cap+[0xf01f]+cap)*2
    b[-1]=0
    words=[0x6ad7 if r4 else 0x6ad8,0x5811,0x1100]
    for bank in [a,b,[0],[0],[0],[0]]:
        words+=bank+[0xffff]*(256-len(bank))
    return pack('>1539H',*words)

def little(v):return [v&255,v>>8]

def schedule(byte,twice,phase,jitter,offset=20,stuck=False):
    """Sender transitions and center ticks, in the receiver's synchronized time.
    Each jitter entry offsets an absolute half-symbol edge in sixteenths of a clock.
    The sync transition falls. Payload is MSB first, high then low means one.
    """
    need(len(jitter)==18 and 0<=phase<16,'schedule')
    ticks=[offset+(phase+4*twice*i+jitter[i]+15)//16 for i in range(18)]
    need(all(a<b for a,b in zip(ticks,ticks[1:])), 'nonpositive half period')
    states=[0]
    for i in reversed(range(8)):
        bit=byte>>i&1
        states.extend([bit,1-bit])
    states.append(int(not stuck))
    return list(zip(ticks,states)),ticks[::2]

# Timing references are specified by the external sender. They never inspect DUT state.
def cases():
    for n,(value,twice,phase,shape) in enumerate([
            (0x00,46,1,0),(0xff,50,15,1),(0x55,47,5,2),
            (0xaa,49,11,3),(0xa7,46,9,4),(0xd3,50,3,0)]):
        jitter=[[16,-16,0,-16],[-16,16,0,16],[16,0,-16,0],
                [-16,0,16,0],[0,16,-16,16]][shape]
        data,centers=schedule(value,twice,phase,(jitter*5)[:18],offset=270 if n==4 else 32)
        yield (f'A{n}',0,data,centers,centers[-1]+19,little(centers[0])+[value]+little(centers[-1]),0)
    edges=[18,26,254,262]
    yield ('B8',1,list(zip(edges,[1,0,1,0])),[],269,sum(map(little,edges),[]),0)
    # Deliberate bad stop after four staged bytes. Only one fault may be visible.
    data,centers=schedule(0x81,48,5,[0]*18,stuck=True)
    yield ('A_stop',0,data,centers,centers[-1]+18,[2],1)
    # Last falling edge arrives one clock before CAP re-arms, then remains low.
    yield ('B7',1,list(zip([18,26,254,261],[1,0,1,0])),[],254+8+1024,[1],1)

class Plan:
    def __init__(self,r4=False):
        self.ui=0xdc  # UI3 high, UI5 low, CS high
        self.steps=[];self.outputs=[];self.frames=[];self.windows=[]
        self.phase=0
        self.put(10,control=0x40000)
        self.put(12)
        img=image(r4)
        self.tag=0x5ad0 if r4 else crc_hqx(img,0xffff)^0x5ad0
        bits=''.join(f'{v:08b}' for v in img)
        self.image_bits=bits
        first,self.go=self.wire(bits+bits.translate(str.maketrans('01','10'))+f'{self.tag:016b}')
        self.echo=first+len(bits)*4
        for case in cases():self.job(*case)
        self.put(10)

    def put(self,n,ui=None,control=0x70000):
        k=len(self.steps)
        self.steps.extend([control|((self.ui if ui is None else ui)<<8)|255]*n)
        self.outputs.extend([0xf20000]*n)
        return k

    def wire(self,bits):
        base=self.ui&0xf8
        self.put(5,base)
        first=len(self.steps)+4
        for bit in bits:
            data=base|int(bit)<<1
            self.put(1,data);self.put(2,data|1);self.put(1,data)
        self.put(3,base)
        close=self.put(10)+3
        return first,close

    def frame(self,lane,rw,expect):
        word=(lane<<15)|(rw<<13)|1
        word|=(bin(word).count('1')&1)<<9
        start,close=self.wire(f'{word:018b}')
        self.frames.append((start,close,self.phase,expect))
        self.phase^=1  # accepted transfer request, even if the final empty pop has no grant
        return close

    def job(self,name,lane,data,centers,end,answers,error):
        for _ in range((5,8)[lane]):close=self.frame(lane,2,0x800)
        start=close+1
        self.windows.append((name,start,end))
        self.put(end+10)
        mask=1<<(8+(3,5)[lane])
        for (a,v),(b,_) in zip(data,data[1:]+[(end+4,0)]):
            # UI synchronizes twice before a polling instruction sees it.
            for k in range(start+a-2,start+b-2):
                self.steps[k]=(self.steps[k]&~mask)|(mask if v else 0)
        for t in range(2,end):
            self.outputs[start+t]^=(1<<(18 if lane==0 else 20))
        if lane==0:
            for mid in centers[1:]:self.outputs[start+mid+4]|=1<<19
        for v in answers:
            self.frame(lane,1,(0x600 if error else 0xc00)|(v<<1))
        self.frame(lane,1,0 if error else 0x800)

    def stimulus(self):
        return ''.join(f'{sum(1 for _ in g)} {v:05x}\n' for v,g in groupby(self.steps)).encode('ascii')

    def check(self,log):
        need(len(log)==len(self.steps),'sample count')
        def bit(t):return log[t]>>16&1
        need(bit(self.go),'boot close refused')
        for i,b in enumerate(self.image_bits):
            need(bit(self.echo+i*4)==int(b),f'boot echo {i}')
        for first,close,phase,value in self.frames:
            bits=''.join(str(bit(first+4*i)) for i in range(18))
            need(bits[:3]=='000' and int(bits[3])==phase and bits.count('1')%2==0 and bit(close),
                 f'host preamble/phase/parity/ACK at {close}')
            need(int(bits[5:],2)==value,f'host result at {close}: {bits} expected {value:04x}')
        for t,(v,want) in enumerate(zip(log,self.outputs)):
            need(v&0xfeffff==want,f'public pins at {t}: {v:06x} vs {want:06x}')

def main(action,*flags):
    need(action in ('make','check') and flags in ((),('--r4',)), 'endpoint.py make|check [--r4]')
    p=Plan(bool(flags))
    stimulus=p.stimulus()
    print('6AD7' if flags else '6AD8',f'boot tag {p.tag:04X}',len(p.steps),'clocks',len(p.frames),'transfers')
    print('stim SHA256',sha256(stimulus).hexdigest())
    if action=='make':
        Path('stim.txt').write_bytes(stimulus)
        for name,start,end in p.windows:print(name,start,end)
        return
    need(Path('stim.txt').read_bytes()==stimulus,'stimulus changed')
    raw=Path('out.hex').read_bytes()
    rows=raw.splitlines()
    need(all(len(s)==6 and all(v in b'0123456789abcdefABCDEF' for v in s) for s in rows),'unknown pin sample')
    log=[int(s,16) for s in rows]
    p.check(log)
    for t,mask in [(p.go,1<<16),(p.windows[0][1]+40,1<<19),(p.frames[-1][0]+20,1<<16)]:
        log[t]^=mask
        try:p.check(log)
        except ValueError:pass
        else:raise ValueError('accepted corrupted pin trace')
        log[t]^=mask
    print('PASS public pin cases',len(p.windows),'mutations rejected 3','out SHA256',sha256(raw).hexdigest())

if __name__=='__main__':main(*sys.argv[1:])
