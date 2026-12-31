"""One 6AD8 cold boot, two lane C I²C register reads and a pin-level checker."""
from array import array
from itertools import groupby
from pathlib import Path
import json, re, sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from fixture import Bench, host, join, receive

SCL, SDA = 0x40, 0x80
BUS = SCL | SDA
SOURCE = Path(__file__).resolve().with_name('C.asm')

def require(condition, message):
    if not condition:
        raise ValueError(message)

def build():
    source,(image,listing) = join({'C':SOURCE.read_text()})
    timing = listing['banks']['C']['entries']
    require(listing['profile']=='6AD8' and set(timing)=={0,1}, 'profile or pages')
    b = Bench(60)
    b.boot(image)
    # Page, pointer, returned byte, period, guard, initial peer settle, peer hold.
    for page,pointer,response,period,guard,settle,hold in (
        (0,0x39,0x5a,600,300,96,24), (1,0xb1,0xa6,150,60,36,12)):
        if page:
            b.cmd(host.page('C',page))
        b.cmd(host.transaction('C',pointer))
        close = b.cmd(host.transaction('C',0))
        finish = (23715,5883)[page]
        require(timing[page]['path_min']==timing[page]['path_max']==finish,'successful issue bound')
        b.tick(finish+96)
        # Target owns SDA on three ACKs and the returned data. SCL is untouched.
        first = close+4+guard
        second = first+18*period+(306,90)[page]+2*guard
        zeros = [9+i for i,v in enumerate(f'{response:08b}') if v=='0']
        for start,slots in ((first,[8,17]),(second,[8,*zeros])):
            for k in slots:
                b.overlay(start+period*k+settle,period-settle+hold,pad_mask=SDA,outside=0)
        for result in (0,response):
            b.cmd(host.transaction('C',pop=True),byte=result)
        b.cmd(host.transaction('C',pop=True),snapshot=0x800)
    b.tick(12,enable=False,rst_n=False)
    return b,source,image

def decode(words,stim,closes):
    """Resolve open drains and extract sessions entirely from observed pin transitions."""
    old=BUS
    frames=[]
    active=None
    for tick,word in enumerate(words):
        uo,oe,out=word>>16,(word>>8)&255,word&255
        outside=stim[tick]&255
        if (uo&254)!=0xf2 or oe&~BUS or out or oe&~outside or not outside&SCL:
            raise ValueError(('unexpected pin activity or ownership',tick))
        now=outside&~oe&BUS
        if now==old:
            continue
        change=old^now
        old=now
        require(change!=BUS,('simultaneous SCL/SDA edges',tick))
        if change==SDA and now&SCL:
            if not now&SDA:
                require(oe&SDA,('foreign START',tick))
                if active is None:
                    active=dict(starts=[],parts=[],rises=[],falls=[],changes=[])
                active['starts'].append(tick)
                active['parts'].append([])
            else:
                require(active is not None,('unexpected STOP',tick))
                active['stop']=tick
                frames.append(active)
                active=None
            continue
        require(active is not None,('edge outside transfer',tick))
        if change==SDA:
            active['changes'].append((len(active['falls'])-1,tick))
        elif not now&SCL:
            active['falls'].append(tick)
        else:
            active['rises'].append(tick)
            active['parts'][-1].append((int(bool(now&SDA)),bool(oe&SDA),not bool(outside&SDA)))
    require(old==BUS and active is None and len(frames)==2,'bus release or frame count')
    measurements=[]
    for i,f in enumerate(frames):
        starts,stop,parts=f['starts'],f['stop'],f['parts']
        falls,rises=f['falls'],f['rises']
        require([len(p) for p in parts]==[19,19] and len(falls)==len(rises)==38,'framing')
        require(starts[0]==closes[i]+4,'launch offset')
        # Check independent tick bounds at the two wire rates. The repeated
        # START uses a separate setup and hold interval on the 19th clock.
        low,high,guard=(306,294,300) if i==0 else (90,60,60)
        require(all(r-t==low for t,r in zip(falls,rises)),'low width')
        require(all(t-r==(2*guard if k==18 else high)
                    for k,(r,t) in enumerate(zip(rises,falls[1:]))),'high width')
        require(falls[0]-starts[0]==starts[1]-rises[18]==falls[19]-starts[1]==stop-rises[-1]==guard,
                'START, repeated START or STOP width')
        periods={b-a for k,(a,b) in enumerate(zip(falls,falls[1:])) if k!=18}
        require(periods=={(600,150)[i]},'data period')
        hold=min(t-falls[k] for k,t in f['changes'])
        setup=min(rises[k]-t for k,t in f['changes'])
        require(hold>=(24,12)[i] and setup>=(210,54)[i],'data timing')
        octets=[];acks=[]
        for j,part in enumerate(parts):
            for k,(bit,chip,peer) in enumerate(part):
                remote=k==8 or (j==0 and k==17) or (j==1 and 9<=k<=16)
                require((chip,peer)==(not bit and not remote,not bit and remote),('SDA owner',j,k))
            for offset in (0,9):
                octets.append(sum(part[offset+k][0]<<(7-k) for k in range(8)))
                acks.append(part[offset+8][0])
        require([p[-1][0] for p in parts]==[1,0] and acks==[0,0,0,1],'ACK or boundary setup')
        require(bytes(octets).hex()==('a439a55a','a4b1a5a6')[i],'address or data')
        measurements.append(dict(khz=60000//next(iter(periods)),low=low,high=high,
                                 start=starts[0],restart=starts[1],stop=stop,wire=bytes(octets).hex(),
                                 ack_bits=acks,min_data_setup=setup,min_data_hold=hold))
    require(frames[1]['starts'][0]-frames[0]['stop']>=300,'bus free interval')
    return measurements,frames

def check(folder,trace,b,source,image):
    require((folder/'boot.asm').read_text()==source and (folder/'image.bin').read_bytes()==image,
            'firmware differs')
    require(json.loads((folder/'calls.json').read_bytes())==dict(clocks=len(b),calls=b.calls),
            'host schedule differs')
    expected=''.join(f'{sum(1 for _ in g)} {v:05x}\n' for v,g in groupby(b.stim))
    require((folder/'stim.txt').read_text()==expected,'stimulus differs')
    raw=trace.read_bytes()
    require(len(raw)==7*len(b) and all(re.fullmatch(b'[0-9a-fA-F]{6}',x) for x in raw.splitlines()),
            'expected one six-digit hex word per clock')
    answers=receive(folder,trace)
    rx=[a['byte'] for a in answers if a['rx_granted']]
    require(len(answers)==11 and rx==[0,0x5a,0,0xa6] and
            not any(answers[k]['rx_granted'] for k in (4,10)),'results or queue drain')
    words=array('I',(int(x,16) for x in raw.splitlines()))
    closes=[b.calls[k]['close'] for k in (2,8)]
    decoded,frames=decode(words,b.stim,closes)
    # Keep the serial replies, host results and transferred bytes intact.
    # Delay just the first 400 kHz SCL release by one tick in memory.
    words[frames[1]['rises'][0]] |= SCL<<8
    try:
        decode(words,b.stim,closes)
    except ValueError as exc:
        if str(exc)!='low width':
            raise
    else:
        raise AssertionError('one-tick low-width mutation escaped')
    return dict(transfers=decoded,rx=rx,released=True,rejected='fast SCL release delayed one tick')

def main():
    if (len(sys.argv),sys.argv[1:2]) not in [(3,['make']),(4,['check'])]:
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
    folder=Path(sys.argv[2])
    b,source,image=build()
    summary=dict(profile='6AD8',clocks=len(b),mhz=60)
    if sys.argv[1]=='make':
        folder.mkdir()
        (folder/'boot.asm').write_text(source)
        (folder/'image.bin').write_bytes(image)
        b.save(folder)
    else:
        summary.update(check(folder,Path(sys.argv[3]),b,source,image))
    print(json.dumps(summary,sort_keys=True))

if __name__=='__main__':
    main()
