"""Host-only Atlas 6AD8 I²C register-read fixture and falling-edge trace check."""
from pathlib import Path
from array import array
from itertools import groupby
import sys,json,re
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from fixture import Bench,host,join,receive

HERE=Path(__file__).resolve().parent
SCL,SDA=0x40,0x80

def build():
    source,(image,listing)=join({'C':(HERE/'C.asm').read_text()})
    timing=listing['banks']['C']['entries'][0]
    assert listing['profile']=='6AD8' and timing['path_min']==timing['path_max']==20883
    b=Bench(90)
    b.boot(image)
    b.cmd(host.transaction('C',0x39))
    close=b.cmd(host.transaction('C',0))
    b.tick(21200)
    # The peer owns SDA only on three ACKs and zero bits of its read byte.
    # Slot zero begins at the first SCL falling edge in each segment.
    write=close+4+180
    read=write+18*540+630
    zeros=[9+i for i,bit in enumerate(f'{0x5a:08b}') if bit=='0']
    for start,slots in ((write,[8,17]),(read,[8,*zeros])):
        for k in slots:
            b.overlay(start+540*k+96,540-96+28,pad_mask=SDA,outside=0)
    for result in (0,0x5a):
        b.cmd(host.transaction('C',pop=True),byte=result)
    b.cmd(host.transaction('C',pop=True),snapshot=0x800)
    b.tick(12,enable=False,rst_n=False)
    return b,source,image

def require(ok,why):
    if not ok:raise ValueError(why)

def decode(data,stim,close):
    """Derive frames from edges alone, then compare bytes, ownership and timing."""
    bus=SCL|SDA
    prev=bus
    starts=[];stops=[];falls=[];rises=[];parts=[]
    for t,word in enumerate(data):
        uo,oe,out=word>>16,(word>>8)&255,word&255
        outside=stim[t]&255
        if (uo&0xfe)!=0xf2 or oe&~bus or out or oe&~outside:
            raise ValueError(('unexpected pin activity or dual drive',t))
        now=outside&~oe&bus
        if prev==now:continue
        delta=prev^now
        require(delta!=bus,('simultaneous changes',t))
        if delta==SCL:
            require(parts and not stops,('clock outside transaction',t))
            if now&SCL:
                rises.append(t)
                parts[-1].append((int(bool(now&SDA)),bool(oe&SDA),not bool(outside&SDA)))
            else:falls.append(t)
        elif now&SCL:
            if now&SDA:
                require(parts and not stops,('unexpected STOP',t))
                stops.append(t)
            else:
                require(oe&SDA and not stops,('unexpected START',t))
                starts.append(t)
                parts.append([])
        prev=now
    require(prev==bus and len(stops)==1 and len(parts)==2 and
            [len(part) for part in parts]==[19,19],'missing framing or bus release')
    require(len(falls)==len(rises)==38 and starts[0]==close+4,'clock count or launch')
    require(all(r-f==270 for f,r in zip(falls,rises)),'SCL low duration')
    require(all(f-r==(360 if i==18 else 270) for i,(r,f) in enumerate(zip(rises,falls[1:]))),
            'SCL high duration')
    require(falls[0]-starts[0]==starts[1]-rises[18]==falls[19]-starts[1]==stops[0]-rises[-1]==180,
            'START, repeated START or STOP timing')
    payload=[];acks=[]
    for i,part in enumerate(parts):
        for k,(bit,chip,peer) in enumerate(part):
            remote=k==8 or (i==0 and k==17) or (i==1 and 9<=k<=16)
            require((chip,peer)==(not bit and not remote,not bit and remote),('SDA owner',i,k))
        for offset in (0,9):
            payload.append(sum(part[offset+j][0]<<(7-j) for j in range(8)))
            acks.append(part[offset+8][0])
    require([p[-1][0] for p in parts]==[1,0],'repeated START and STOP setup')
    require(acks==[0,0,0,1],'ACK / NACK sequence')
    require(payload==[0xa4,0x39,0xa5,0x5a],'address or data')
    return dict(start=starts[0],restart=starts[1],stop=stops[0],scl_rises=len(rises),
                wire_bytes=bytes(payload).hex(),ack_bits=acks),falls

def check(folder,trace,b,source,image):
    require((folder/'boot.asm').read_text()==source and (folder/'image.bin').read_bytes()==image,
            'source or image differs')
    require(json.loads((folder/'calls.json').read_bytes())==dict(clocks=len(b),calls=b.calls),
            'host schedule differs')
    expected=''.join(f'{sum(1 for _ in g)} {v:05x}\n' for v,g in groupby(b.stim))
    require((folder/'stim.txt').read_text()==expected,'pin stimulus differs')
    raw=trace.read_bytes()
    require(len(raw)==7*len(b) and all(re.fullmatch(b'[0-9a-fA-F]{6}',x) for x in raw.splitlines()),
            'expected six hex digits per clock')
    answers=receive(folder,trace)
    require(len(answers)==5 and not answers[-1]['rx_granted'],'queue drain')
    data=array('I',(int(v,16) for v in raw.splitlines()))
    close=b.calls[2]['close']
    result,falls=decode(data,b.stim,close)
    # Change the first address bit from released to driven low for its whole slot.
    # Serial receipts stay untouched and the modified waveform still has valid edges.
    for t in range(falls[0]+64,falls[1]+64):data[t]|=SDA<<8
    try:decode(data,b.stim,close)
    except ValueError as e:
        if str(e)!='address or data':raise
    else:raise AssertionError('address mutation escaped')
    return dict(result,rx=[a['byte'] for a in answers if a['rx_granted']],
                rejected='address MSB cleared',released=True)

def main():
    if len(sys.argv) not in (3,4) or (sys.argv[1],len(sys.argv)) not in [('make',3),('check',4)]:
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
    folder=Path(sys.argv[2])
    b,source,image=build()
    result=dict(clocks=len(b),mhz=90,profile='6AD8')
    if sys.argv[1]=='make':
        folder.mkdir()
        (folder/'boot.asm').write_text(source)
        (folder/'image.bin').write_bytes(image)
        b.save(folder)
    else:result.update(check(folder,Path(sys.argv[3]),b,source,image))
    print(json.dumps(result,sort_keys=True))

if __name__=='__main__':main()
