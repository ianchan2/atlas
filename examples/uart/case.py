"""Six 90 MHz simultaneous one-wire half-duplex 8N1 responders."""
from pathlib import Path
import sys, json
from itertools import groupby
from hashlib import sha256
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from fixture import Bench,host,join,receive
if not __debug__:raise SystemExit('Assertions required')

HZ=90_000_000
# Lane, pad, bit rate, peer offset ppm, request, host mask.
CASES=(('A',0,115200,-15000,0x00,0x33),('B',4,128000,-8700,0xff,0x62),
       ('C',6,153600,-1400,0xa5,0x91),('D',2,192000,3500,0x5a,0xc0),
       ('E',1,230400,9900,0x81,0xef),('F',3,250000,15000,0x7e,0x1e))

def firmware(lane,pad,baud):
    # As in the accepted 90 MHz six-lane program, round cumulative boundaries.
    at=lambda k:(k*HZ+baud)//(2*baud)
    pin=f'UIO{pad}'
    seq=[f'.lane {lane}',f'WAIT {pin} LOW 128',f'DELAY {at(1)-1}']
    def emit(op,duration):
        seq.extend((op+' 1',f'DELAY {duration-1}'))
    emit(f'TEST {pin} LOW',at(3)-at(1))
    for k in range(3,19,2):
        emit(f'TAKE {pin} LSB',at(k+2)-at(k))
    seq.extend((f'TEST {pin} HIGH 1','X_PAYLOAD','X_XOR_RX'))
    seq.extend(f'CRC8 {k}' for k in reversed(range(8)))
    seq.extend(('X_CRC_LO','TX_X',f'DELAY {at(22)-at(19)-13}'))
    for i in range(10):
        op=f'PIN {pin} LOW' if i==0 else f'PIN {pin} HIGH' if i==9 else f'SEND {pin} LSB'
        emit(op,at(2*i+2)-at(2*i))
    return '\n'.join(seq+['HALT'])+'\n'

def schedule():
    src,(img,report)=join({n:firmware(n,p,r) for n,p,r,*_ in CASES})
    assert img[:2]==b'\x6a\xd8' and all(bank['used']<=64 for bank in report['banks'].values())
    b=Bench(90);b.boot(img)
    for n,_,_,_,_,mask in CASES:b.cmd(host.transaction(n,mask))
    start=b.tick(18000)
    def peer(t,pad,rate,ppm,value,stop):
        hz=rate*(1000000+ppm)
        edges=[t+(i*HZ*1000000+hz//2)//hz for i in range(11)]
        for a,z,v in zip(edges,edges[1:],[0]+[(value>>i)&1 for i in range(8)]+[stop]):
            if not v:b.overlay(a,z-a,pad_mask=1<<pad,outside=0)
    for n,p,r,ppm,x,_ in CASES:
        peer(start+9000-(11*HZ+r//2)//r,p,r,ppm,x,1)
    for n,_,_,_,x,_ in CASES:b.cmd(host.transaction(n,pop=True),byte=x)
    b.cmd(host.transaction('F',0x46))
    fault=b.tick(4400)
    peer(fault+60,3,250000,0,0xc3,0)
    b.cmd(host.transaction('F',pop=True),byte=2,error=True)
    b.tick(12,enable=False,rst_n=False)
    return b,img,src,report,start,fault

def crc(value):
    # Long division, MSB first, x^8+x^2+x+1.
    dividend=value<<8
    for shift in reversed(range(8)):
        if dividend&(256<<shift):dividend^=0x107<<shift
    return dividend

def decode(pins,origin,baud,stop=1):
    # Independent nearest-centre samples of a physical line, LSB first.
    symbols=[pins[origin+round((k+0.5)*HZ/baud)] for k in range(10)]
    assert symbols[0]==0 and symbols[-1]==stop,'8N1 framing'
    return sum(symbols[k+1]<<k for k in range(8))

def inspect(b,start,fault,trace):
    oe=bytearray(len(b));records=[]
    for n,p,r,_,x,mask in CASES:
        peer=[b.stim[t]>>p&1 for t in range(start,fault)]
        first=peer.index(0)
        request=decode(peer,first,r)
        assert request==x
        sampled=[1-((v>>(8+p))&1) for v in trace[start:fault]]
        first_tx=sampled.index(0)
        assert first_tx==first+3+int(11*HZ/r+0.5)
        assert all(peer[first_tx:]),'turnaround'
        reply=decode(sampled,first_tx,r)
        assert reply==crc(request^mask),'wrong UART reply'
        records.append((n,request,reply,start+first_tx))
        for i,sym in enumerate([0]+[(reply>>j)&1 for j in range(8)]+[1]):
            if not sym:
                lo=start+first_tx+int(i*HZ/r+0.5)
                hi=start+first_tx+int((i+1)*HZ/r+0.5)
                for t in range(lo,hi):oe[t]|=1<<p
    assert len({row[3] for row in records})==1
    assert len({row[2] for row in records})==6
    negative=[b.stim[t]>>3&1 for t in range(fault,len(b))]
    assert decode(negative,negative.index(0),250000,stop=0)==0xc3
    for i,w in enumerate(trace):
        assert (w&0xfeffff)==0xf20000|(oe[i]<<8),('unexpected drive',i)
        assert not (oe[i]&~b.stim[i]),('collision',i)
    return records

def run():
    if len(sys.argv)<3 or (sys.argv[1],len(sys.argv)) not in [('make',3),('check',4)]:
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
    mode=sys.argv[1];folder=Path(sys.argv[2])
    b,img,src,report,start,fault=schedule()
    files={'boot.asm':src.encode(),'image.bin':img,'wire.bin':host.boot_stream(img)}
    if mode=='make':
        folder.mkdir()
        for name,data in files.items():(folder/name).write_bytes(data)
        b.save(folder)
    else:
        for name,data in files.items():assert (folder/name).read_bytes()==data,name
        assert json.loads((folder/'calls.json').read_bytes())==dict(clocks=len(b),calls=b.calls)
        assert (folder/'stim.txt').read_text()==''.join(f'{sum(1 for _ in g)} {v:05x}\n' for v,g in groupby(b.stim))
        trace=Path(sys.argv[3])
        assert len(receive(folder,trace))==14
        rows=trace.read_bytes().splitlines()
        assert len(rows)==len(b) and all(len(v)==6 for v in rows)
        samples=[int(w,16) for w in rows]
        replies=inspect(b,start,fault,samples)
        # Toggle just the centre of lane A data bit zero, preserving all receipts.
        at=replies[0][3]+round(1.5*HZ/115200)
        samples[at]^=1<<8
        try:inspect(b,start,fault,samples)
        except AssertionError as e:assert str(e)=='wrong UART reply'
        else:raise AssertionError('undetected output mutation')
        print('PASS 8N1', ' '.join(f'{n} {a:02X}->{z:02X}' for n,a,z,_ in replies))
        print('Concurrent reply starts',replies[0][3],'F bad stop fault 2, no reply. Mutated sample rejected',at)
    print('90 MHz clocks',len(b),'words per lane',[v['used'] for v in report['banks'].values()],'image',sha256(img).hexdigest())
if __name__=='__main__':run()
