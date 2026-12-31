"""Pack separately sourced protocol programs and check an external Atlas pin trace."""
from pathlib import Path
from hashlib import sha256
import sys
import re
import json
import itertools
sys.path.insert(0,str(Path(__file__).resolve().parent))
from firmware import asm, programs, drive, require, inspect, predict, check, image, source
import atlas_host as sdk

OUT=(1,4,6,7)
IN=(3,5,7,6)
IDLE=0xf20000
PINS=0xfeffff

def grouped(cards):
    # The first collection already has a published RTL digest. Keep each image
    # unchanged when appending the three collections written after layout.
    for late in (False,True):
        yield from place([c for c in cards if c.get('later',False)==late])

def place(cards):
    # One cold load per image. Each page entry point remains aligned to 64 words.
    by_rate={}
    for c in cards:
        check(c)
        if 'listener' in c:
            yield c['clock'],[[(c,4)],[],[],[]]
            continue
        length=sum(bool(s) and not s.endswith(':') and not s.startswith('.')
                   for s in (a.split('#')[0].strip() for a in c['asm'].splitlines()))
        by_rate.setdefault(c['clock'],[]).append((c, (length+63)//64))
    for mhz,rows in sorted(by_rate.items()):
        groups=[]
        for c,slots in sorted(rows,key=lambda pair:(not pair[0].get('wide'),-pair[1])):
            for g in groups+[None]:
                if g is None:
                    g=[[] for _ in IN]
                    groups.append(g)
                free=[i for i,l in enumerate(g) if
                        (not c.get('wide') or i==0) and
                        sum(k for _,k in l)+slots<=4 and
                        (not l or len(l[0][0]['trials'][0]['tx'])==len(c['trials'][0]['tx']))]
                if free:
                    g[free[0]].append((c,slots))
                    break
        yield from ((mhz,g) for g in groups)

def assemble(group):
    src=[]
    for i in range(6):
        lane=chr(65+i)
        if i==1 and group[0] and 'listener' in group[0][0][0]:
            case=group[0][0][0]
            src.extend([f".lane B {len(case['listen_expect'](case['trials'][0]))}",case['listener'].replace(' IN ',' UI5 ')])
            continue
        if i>=len(group) or not group[i]:
            src.extend([f'.lane {lane}','HALT'])
            continue
        src.append(f".lane {lane} {len(group[i][0][0]['trials'][0]['tx'])}")
        at=0
        for c,slots in group[i]:
            text=source(c,lane)
            text='\n'.join(row.split('#')[0] for row in text.splitlines())
            labels={n.upper():f'P{at}_'+n for n in re.findall(r'^\s*([A-Za-z_]\w*):',text,re.M)}
            def qualify(row):
                parts=row.strip().split()
                if parts and parts[0].endswith(':'):
                    parts[0]=labels[parts[0][:-1].upper()]+':'
                elif parts and parts[0].upper() in asm.TARGET:
                    parts[-1]=labels.get(parts[-1].upper(),parts[-1])
                return ' '.join(parts)
            text='\n'.join(map(qualify,text.splitlines()))
            src.extend([f'.page {at}',text])
            at+=slots
    listing='\n'.join(src)+'\n'
    return listing,asm.assemble(listing)

class Plan:
    def __init__(self,group):
        self.u=[]
        self.frames=[]
        self.samples=[]
        self.jobs=[]
        self.listing,self.image=assemble(group)
        self.u.extend([0xfc]*16)
        self.u.extend([0x1fc]*20)
        self.echo,self.boot_ack=self.wire(''.join(f'{n:08b}' for n in sdk.boot_stream(self.image)))
        for lane,cases in enumerate(group):
            if not cases:continue
            self.command(sdk.debug(lane,'pause'))
            page=0
            for c,slots in cases:
                mem=image({'A':c})[1]
                if page:self.command(sdk.page(lane,page))
                if 'listener' in c:
                    self.command(sdk.debug(1,'pause'))
                for t in c['trials']:
                    for byte in t['tx']:self.command(sdk.transaction(lane,tx=byte))
                    if 'listener' in c:
                        for _ in c['listen_expect'](t):self.command(sdk.transaction(1,tx=0))
                        self.command(sdk.debug(1,'step'))
                    start=self.command(sdk.debug(lane,'step'))+2
                    stop=start+t['ticks']
                    self.u.extend([0x1fc]*(max(len(self.u),stop)+16-len(self.u)))
                    for k,level in enumerate(drive(t)):
                        if not level:self.u[start+k]&=~(1<<IN[lane])
                    expected=predict(c,t,mem)
                    if 'listener' in c:
                        from loopback import model
                        model(c,t,expected[0])
                        for byte in c['listen_expect'](t):self.command(sdk.transaction(1,pop=True),byte)
                    self.jobs.append((lane,c,t,start,stop,expected))
                    for byte in t.get('rx',bytes(len(t['tx']))):
                        self.command(sdk.transaction(lane,pop=True),byte)
                page+=slots
        self.u.extend([0xfc]*8)
        if 'listener' in self.jobs[0][1]:
            self.u=[v|0x200 for v in self.u]

    def wire(self,bits):
        self.u.extend([0x1f8]*6)
        first=len(self.u)+4
        for v in bits:
            b=0x1f8|(int(v)<<1)
            self.u.extend((b,b+1,b+1,b))
        self.u.extend([0x1f8]*4)
        close=len(self.u)+3
        self.u.extend([0x1fc]*14)
        return first,close

    def command(self,frame,expect=None):
        start,finish=self.wire(frame.bits())
        self.frames.append((frame,start,finish,expect))
        return finish

    def stimulus(self,mhz):
        return ''.join(f'{mhz} {sum(1 for x in block)} {v:03x}\n'
                       for v,block in itertools.groupby(self.u)).encode()

    def judge(self,rows):
        require(len(rows)==len(self.u),'truncated capture')
        serial=bytes((r>>16)&1 for r in rows)
        bits=bytes((b>>k)&1 for b in self.image for k in range(7,-1,-1))
        start=self.echo+len(bits)*4
        require(serial[start:start+4*len(bits):4]==bits,'bad cold boot echo')
        require(serial[self.boot_ack:self.boot_ack+4]==b'\1'*4,'missing GO')
        session=sdk.Session()
        for f,start,close,want in self.frames:
            raw=serial[start:start+72:4]
            word=sum(v<<(17-i) for i,v in enumerate(raw))
            require(serial[close:close+4]==b'\1'*4,('refused frame',close,hex(f.pack())))
            reply=session.receive(f,word,1)
            if f.rw&2:require(reply.tx_granted,('push refused',close))
            if want is not None:
                require(reply.rx_granted and not reply.error and reply.byte==want,
                        ('bad result',close,reply,want))
        cursor=0
        evidence=[]
        for lane,c,t,start,stop,expected in self.jobs:
            require(all(v&PINS==IDLE for v in rows[cursor:start]),('unexpected active outputs',cursor,start))
            cursor=stop
            bits=[16+OUT[lane]]+([18,19] if c.get('wide') else [])
            other=PINS & ~sum(1<<n for n in bits)
            samples=rows[start:stop]
            require(all((s&other)==(IDLE&other) for s in samples),('pin isolation',c['name']))
            act=tuple(bytes((s>>b)&1 for s in samples) for b in bits)
            if len(act)==1:act+=(None,None)
            if act!=expected:
                d=next((j,k,v,w) for j,(a,b) in enumerate(zip(act,expected)) if a!=b
                       for k,(v,w) in enumerate(zip(a,b)) if v!=w)
                raise ValueError((c['name'],start,'line,tick,actual,expected',d))
            damage=inspect(c,t,act)
            evidence.append(dict(name=c['name'],lane=chr(65+lane),start=start,stop=stop,
                                decoded=t['expected'].hex(),tx=t['tx'].hex(),negative=damage,receiver=(c['listen_expect'](t).hex() if 'listener' in c else None)))
        require(all(v&PINS==IDLE for v in rows[cursor:]),'unexpected trailing activity')
        return evidence

def main(folder,action,files):
    dest=Path(folder)
    names=programs(files)
    if action=='build':dest.mkdir(exist_ok=False)
    result=[]
    boundaries=[]
    count=0
    with (dest/'stim.txt').open('xb' if action=='build' else 'rb') as vector:
        if action=='verify':trace=(dest/'out.hex').open('rb')
        for n,(rate,g) in enumerate(grouped(names)):
            batch=Plan(g)
            listing=dest/f'image{n:03d}.asm'
            packed=batch.stimulus(rate)
            if action=='build':
                listing.write_text(batch.listing)
                vector.write(packed)
                count+=len(batch.u)
                boundaries.append((vector.tell(),count))
            else:
                require(listing.read_text()==batch.listing and vector.read(len(packed))==packed,
                        'source or inputs changed')
                b=trace.read(7*len(batch.u))
                samples=[int(x,16) for x in b.splitlines()]
                ev=batch.judge(samples)
                result.append(dict(rate_MHz=rate,clocks=len(samples),image=sha256(batch.image).hexdigest(),
                                   trace=sha256(b).hexdigest(),trials=ev))
            print(n,rate,len(batch.u),[a['name'] for lane in g for a,_ in lane])
        if action=='build':(dest/'boundaries.json').write_text(json.dumps(boundaries))
        if action=='verify':
            require(not trace.read(1) and not vector.read(1),'unexpected extra data')
            trace.close()
            report=dict(protocols=len(names),jobs=sum(len(x['trials']) for x in result),
                        clocks=sum(x['clocks'] for x in result),images=result)
            (dest/'report.json').write_text(json.dumps(report,indent=2)+'\n')
            print('Trace checked',report['jobs'],'jobs,',report['clocks'],'clocks')

if __name__=='__main__':
    mode,folder,*paths=sys.argv[1:]
    require(mode in ('build','verify'),'build|verify DIRECTORY [cards/..]')
    main(folder,mode,paths)
