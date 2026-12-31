"""Switch one shared pad from UART to Joybus ID and back during five other jobs."""
from hashlib import sha256
from itertools import groupby
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[2]), str(HERE)]
from fixture import Bench, asm, host, octets
from examples.extensions.mixed import case as peers
from examples.extensions.mixed import observe as observer

if not __debug__:
    raise SystemExit('Please enable assertions')

SLOT = 32928
PAIRS = ('reject','install','rollback')
# Peer offsets relative to the original five-service schedule. Shift entire
# select/clock/data groups, and both phases of the mechanical encoder.
GROUPS = (('A',0x1801), ('D',0x4004))


def firmware():
    old = (HERE.parent/'mixed/six.asm').read_text()
    source = old[:old.index('.lane B')] + (HERE/'joy.asm').read_text() + '\n' + old[old.index('.lane C'):]
    image = asm.compile_source(old)[0]
    new = asm.compile_source(source)[0]
    bank = host.extract_bank('B', image, new)
    assert new == image[:518] + bank + image[1030:] and image != new
    return image,bank


def shift(rows, lo, hi, mask, offset):
    """Shift a group of signals without wrapping the active interval."""
    if not offset:
        return
    values = [v & mask for v in rows[lo:hi]]
    n = abs(offset)
    assert all(v == values[0] for v in values[:n+1] + values[-n-1:])
    for i,value in enumerate(values):
        old = lo+i
        rows[old] = (rows[old] & ~mask) | values[i-offset if i-offset < len(values) else -1]


def schedule():
    image,bank = firmware()
    b = Bench(90)
    windows = {}
    b.boot(image)

    def diag(value):
        b.cmd(host.diagnostic('B'))
        b.cmd(host.transaction('B'), snapshot=value)

    def pause(value):
        b.cmd(host.debug('B','pause'))
        diag(value)

    def job(name, mode='quiet', *, offsets=(0,0), status=None, start=11000):
        first = len(b)
        # Keep the seven host command windows identical in length, even
        # for an unused B job. F takes two pushes and returns two bytes.
        active = mode != 'quiet'
        for lane,byte in zip('FABDECF',[0,0,status or 0,0,0x43,0x39,0]):
            if lane=='B' and not active:
                b.cmd(host.transaction(lane))
            else:
                base=b.cmd(host.transaction(lane,byte),snapshot=0x800)
        window = len(b)
        assert window == base + 11
        if name=='reject':
            good = host.replacement('B',bank)
            damaged = good[:-1] + str(1-int(good[-1]))
            b._exchange(damaged,'damaged',lane='B',bank=bank.hex())
        elif name=='install':
            b.replace('B',bank)
        elif name=='rollback':
            b.tick(peers.EDGE-11-85)
            close=b.cmd(host.rollback('B'))
            assert close == base+peers.EDGE
            b.tick(SLOT-(len(b)-window))
        else:
            b.tick(SLOT if not active else 26000)
        end=len(b)
        if not active:
            assert end-window == SLOT
        peers.peers(b,base,'quiet',0x76)
        for (_,mask),phase in zip(GROUPS,offsets):
            shift(b.stim,window,end,mask,phase)
        if mode=='uart':
            for i,v in enumerate(peers.serial(0x69)):
                if not v:
                    b.overlay(base+peers.EDGE-1982+180*i,180,ui_mask=32)
        if mode in ('id','bad'):
            for j,v in enumerate([*peers.msb(int(mode=='bad')),1]):
                b.overlay(base+start+j*450,112 if v else 338,pad_mask=16)
        windows[name]=dict(first=first,base=base,end=end,mode=mode,
                           offsets=list(offsets),status=status)
        for lane,expected in zip('ABCDEFF',[0x76,status or 0x69,0,0xa5,0x43,0xbe,0xef]):
            if lane=='B' and not active:
                continue
            bad = mode=='bad' and lane=='B'
            value = 2 if bad else expected
            b.cmd(host.transaction(lane,pop=True),byte=value,error=bad,
                  snapshot=(0x600 if bad else 0xc00) | (value<<1))
        if mode=='bad':
            b.cmd(host.transaction('B',pop=True),snapshot=0)
            diag(0x831)
            b.cmd(host.service('B',9))
            diag(0x031)

    job('before','uart')
    pause(1)
    for tag,offsets in [('reject',(-17,37)),('install',(31,-23))]:
        job(tag+'_control',offsets=offsets)
        job(tag,offsets=offsets)
        diag(1 if tag=='reject' else 0x31)
        b.cmd(host.debug('B','resume'))
        if tag=='reject':
            job('retained','uart')
            pause(1)
    job('unknown','bad',status=3)
    job('status_23','id',status=35,start=9703)
    job('status_03','id',status=3,start=11997)
    pause(0x31)
    job('rollback_control')
    job('rollback')
    diag(1)
    b.cmd(host.debug('B','resume'))
    job('restored','uart')
    b.tick(12,enable=False,rst_n=False)
    return b,windows,{'image.bin':image, 'B.bin':bank}


def check_host(b,data):
    session = host.Session()
    summary = {}
    for c in b.calls:
        wire=''.join(str(data[c['first']+4*i]>>16&1) for i in range(c['n']))
        ack=data[c['close']]>>16&1
        if c['op']=='cold':
            host.boot_receipt(bytes.fromhex(c['image']),octets(wire),ack)
        elif c['op'] in ('damaged','swap'):
            bank=bytes.fromhex(c['bank'])
            def exchange(request):
                sent=''.join(str(b.stim[c['first']-4+4*i]>>9&1) for i in range(c['n']))
                assert len(request)==len(sent)==8226
                assert [i for i,(u,v) in enumerate(zip(request,sent)) if u!=v]==([8225] if c['op']=='damaged' else [])
                echo=octets(wire[4114:8210])
                assert echo==bank
                return int(wire[3:18],2),echo,ack
            result=session.replace('B',bank,exchange)
            assert result==('refused' if c['op']=='damaged' else 'matched')
            summary[result]=[c['close'],ack,sha256(bank).hexdigest()]
        else:
            frame=host.Frame(**c['frame'])
            a=session.receive(frame,int(wire[3:],2),ack)
            assert a.accepted==c['ack'],(c,a)
            if c['snapshot'] is not None:
                assert a.value==c['snapshot'],(c,a)
            if c['byte'] is not None:
                assert a.rx_granted and a.error==c['error'] and a.byte==c['byte']
            if frame.rw&2 and frame.lane<6:
                assert a.tx_granted
            if frame==host.rollback('B'):
                summary['rollback']=[c['close'],ack]
    assert set(summary)=={'refused','matched','rollback'}
    return summary


def main():
    if len(sys.argv) not in (3,4):
        raise SystemExit('case.py make DIR | case.py check DIR TRACE')
    b,w,files=schedule()
    path=Path(sys.argv[2])
    if sys.argv[1]=='make':
        path.mkdir()
        b.save(path)
        for k,v in files.items():
            (path/k).write_bytes(v)
        print(len(b),'ticks')
        return
    assert sys.argv[1]=='check' and len(sys.argv)==4
    for k,v in files.items():
        assert (path/k).read_bytes()==v
    assert (path/'stim.txt').read_text()==''.join(f'{sum(1 for _ in g)} {v:05x}\n' for v,g in groupby(b.stim))
    assert json.loads((path/'calls.json').read_bytes())==dict(clocks=len(b),calls=b.calls)
    raw=Path(sys.argv[3]).read_bytes()
    data=[int(x,16) for x in raw.splitlines()]
    assert len(data)==len(b) and len(raw)==len(b)*7
    print(json.dumps(dict(clocks=len(b),host=check_host(b,data),pins=check_pins(b,w,data)),indent=2))


def check_pins(b,windows,data):
    from decode_b import decode
    assert len(data)==len(b) and all(0<=p<1<<24 for p in data)
    assert not any((p>>8)&~s&255 for p,s in zip(data,b.stim))
    spans={key:(w['first'],w['base'],w['end']) for key,w in windows.items()}
    expected=observer.expected(len(b),spans)
    ports=[p&observer.PORTS for p in data]
    # Check B directly on its two wires. The five original services get
    # an independent comparison to their own time-domain model below.
    aligned=[p&~observer.LANES['B'] | observer.IDLE&observer.LANES['B'] for p in ports]
    stimulus=list(b.stim)
    allowed=bytearray(len(b))
    received={}
    for name,w in windows.items():
        first,base,end=spans[name]
        at=base+11
        mode=w['mode']
        if mode in ('uart','id'):
            allowed[at:end]=bytes([1])*(end-at)
        obs=decode(b.stim[at:end],ports[at:end],mode,w['status'] if mode=='id' else None)
        if mode in ('uart','id'):
            assert obs['gap_ticks']==(182 if mode=='uart' else 3),obs
        # Align only the two shifted groups to reuse the original decoder.
        # This does not alter the raw comparison against the control.
        for (lane,mask),phase in zip(GROUPS,w['offsets']):
            shift(aligned,at,end,observer.LANES[lane],-phase)
            shift(stimulus,at,end,mask,-phase)
        five=observer.decode('quiet',spans[name],stimulus,aligned)
        assert five['lanes']=='ACDEF'
        if mode!='quiet':
            received[name]=dict(start=at,**obs)
    for t,p in enumerate(ports):
        assert (p&0x100010)==0x100000 and (allowed[t] or not p&0x1000),t
    observer.check_pins(aligned,expected)
    pairs={}
    for op in PAIRS:
        x,y=[spans[k][1]+11 for k in (op+'_control',op)]
        assert all((s&0x700)==0x400 for s in b.stim[x:x+SLOT])
        assert all((a^b)&~0x700==0 for a,b in zip(b.stim[x:x+SLOT],b.stim[y:y+SLOT]))
        assert sum((s>>8)&1 for s in b.stim[y:y+SLOT])==2*(18 if op=='rollback' else 8226)
        a,busy=ports[x:x+SLOT],ports[y:y+SLOT]
        assert a==busy
        assert all(any((v^u)&mask for u,v in zip(a,a[1:]))
                   for lane,mask in observer.LANES.items() if lane!='B')
        pairs[op]=dict(starts=[x,y],ticks=SLOT,phase=windows[op]['offsets'],
                       sha256=sha256(b''.join(p.to_bytes(3,'big') for p in a)).hexdigest())
    return dict(pairs=pairs,endpoint=received)


if __name__=='__main__':
    main()
