"""Independent pin-only decoder. Never consults program construction, internal wires or the generator."""
from pathlib import Path
import csv,json,sys,itertools
D=Path(__file__).resolve().parent
def require(ok,why):
    if not ok:raise ValueError(why)
def runs(bits):
    a=None
    for t,b in enumerate(bits):
        if b and a is None:a=t
        elif not b and a is not None:yield a,t;a=None
    require(a is None,'unfinished frame')
def pack(bits):
    x=0
    for b in bits:x=x*2+b
    return x
def rise(stream,mask,a,b):
    return [i for i in range(a,b) if stream[i]&mask and not stream[i-1]&mask]
def trace(path):
    v=[];old=None;prev=-1
    with path.open() as f:
        rr=csv.reader(f)
        require(next(rr)==['tick','rst_n','ui','peer_low','bus_in','uo','data','oe'],'columns')
        for row in rr:
            t,r,u,p,b,o,d,z=map(int,row)
            require(prev<t<379000 and (prev>=0 or t==0),'unordered trace')
            require(d==0 and not z&0x17 and o&12==0,'illegal drive')
            require(r or (o,z)==(242,0),'reset')
            v.extend([old]*(t-len(v)));old=r,u,p,b,o,z;prev=t
    v.extend([old]*(379000-len(v)))
    rst,ui,peer,bus,uo,oe=map(bytearray,zip(*v))
    t=0
    for line in (D/'vectors.txt').read_text().splitlines():
        k,r,u,p=map(int,line.split())
        require(all(w[t:t+k]==bytes([b])*k for w,b in [(rst,r),(ui,u),(peer,p)]),'stimulus '+str(t))
        t+=k
    require(t==379000 and all(bus[i]==255-(peer[i]|oe[i-1]) for i in range(1,t)),'line resolution')
    require(list(runs(not x for x in rst))==[(0,8),(239060,239068)],'reset sequence')
    return ui,peer,bus,uo,oe
def services(peer,bus,uo,oe):
    cs=list(runs(not o&64 for o in uo))
    require(len(cs)==32 and all(b-a==171 for a,b in cs),'C CS')
    starts=[a for a,b in cs]
    require([y-x for x,y in zip(starts,starts[1:])]==[3200]*15+[6400]+[3200]*15,'peer cadence')
    req=list(runs(p&2 for p in peer))
    require(len(req)==32 and list(runs(not x&32 for x in uo))==[(a+4,b+4) for a,b in req],'E handshake')
    require(list(runs(not x&128 for x in uo))==[(a+offset,a+offset+w) for a in starts for offset,w in [(0,192),(448,48)]],'D dual pulse')
    require(list(runs(x&32 for x in oe))==[(a+j,a+j+100) for a in starts for j in range(64,2064,200)],'F SCL')
    require(list(runs(x&128 for x in oe))==[(a+j,a+j+10) for a in starts for j in range(10,170,20)],'C SCLK')
    frames=[];last=0
    for j,a in enumerate(starts):
        require(all((o&224)==224 for o in uo[last:a]) and not any(oe[last:a]),'idle peers')
        # C: pulled-up clock and data at the pins, sample on rising SCLK.
        c=rise(bus,128,a,a+172)
        require(c==list(range(a+21,a+172,20)),'C rising clock')
        out=pack(bus[t]>>6&1 for t in c)
        require(out==(0xa5 if j<16 else 0x3c) and all((bus[t-1]&64)==(bus[t]&64)==(bus[t+1]&64) for t in c),'C MOSI')
        require(not any(z&64 for z in oe[a+170:a+2045]),'C MOSI park')
        e,f=req[j];require(e==a+22 and f-e==(46,78,110)[j%3],'E request')
        # F: SDA falls for START, first 8 SCL high centers give the address,
        # ninth high requires SDA low from the peer only. STOP while SCL high.
        scl=rise(bus,32,a,a+2046)
        require(scl==list(range(a+165,a+1966,200)),'F resolved SCL')
        wire=pack(bus[t+48]>>3&1 for t in scl[:8])
        require(wire==(0xa4 if j<16 else 0xb4),'F write address')
        require(all((bus[t]&8)==(bus[t+96]&8) for t in scl[:9]),'F stable SDA')
        require(all(not oe[t]&8 and peer[t]&8 and not bus[t]&8 for t in range(scl[8],scl[8]+100)),'F external ACK')
        require([k-a for k in range(a,a+2046) if (bus[k]^bus[k-1])&8 and bus[k]&bus[k-1]&32]==[1,2045],'F START/STOP')
        frames.append([j+1,a,f'{out:02X}',192,48,f-e,4,f'{wire>>1:02X}',0])
        last=a+2045
    require(all((o&224)==224 for o in uo[last:]) and not any(oe[last:]),'peer tail')
    return frames

def host(ui,o):
    result=[];images=[]
    expected=[None,0x54b,0x4001,0xc201,0x8a01]
    for k,val in zip([2,3,4,5]*2,[0xa5,0,0,0xa4,0x3c,0,0,0xb4]):
        x=k*32768+16385+val*2
        expected.append(x+512*(bin(x).count('1')%2))
    expected += [None,0x54b]
    for j,(a,b) in enumerate(runs(not x&4 for x in ui)):
        edges=rise(ui,1,a,b)
        bits=[ui[t]>>1&1 for t in edges]
        ack=o[b+3]&1
        require(ack==int(j not in (2,3,4)),'unexpected host receipt')
        if expected[j] is None:
            require(len(bits)==12400 and pack(bits[-16:])==0x5ad0,'GO')
            require(all(x!=y for x,y in zip(bits[:6192],bits[6192:12384])),'complement')
            require(bits[:6192]==[o[t+3]&1 for t in edges[6192:12384]],'complementary readback')
            raw=pack(bits[:6192]).to_bytes(774,'big')
            require(raw[:6]==bytes.fromhex('6ed211111100') and raw==(D/'firmware'/('boot%d.bin'%len(images))).read_bytes(),'6ED2')
            images.append(raw);kind='6ED2'
        else:
            x=pack(bits)
            require(len(bits)==18 and x==expected[j] and not sum(bits)%2,'live frame')
            if 5<=j<=12:require(o[edges[6]+3]&1,'missing TX space')
            kind=f'{x:05X}'
        result.append([j+1,a,b,kind,ack])
    require(len(result)==15 and len(images)==2,'host count')
    require([j for j,(a,b) in enumerate(zip(*images)) if a!=b]==[134,135],'B-only reload')
    require(images[0][134:136]==b'\xc0\x00' and images[1][134:136]==b'\xff\xff','receiver negative')
    return result

# Independent transaction expectations. The controller sees FF on writes;
# only later reads and the UART output distinguish their disposition.
expected='''
02A6:FFFF 424C:FFFF 0300:FF4C 4300:FF01 4300:FF01
1239:FFFF 0288:FFFF 4300:FF07 0300:FF4C 1300:FF39
225A:FFFF 32C3:FFFF 2300:FF5A 3300:FFC3 4300:FF04 5200:FFFF 4300:FF00
045C:1FFF 2300:FF5A 67C0:FFFF 3300:FFC3
22D4:FFFF 2300:FF5A 22D5:FFFF 2300:FFD5
0214:FFFF 1284:FFFF 4300:FF03 1300:FF84 4300:FF00 5200:FFFF 4300:FF00
0215:FFFF 1285:FFFF 4300:FF06 1300:FF84 4300:FF04 5200:FFFF 4300:FF00
0252:FFFF 4300:FF01
0300:FF00 1300:FF00 2300:FF00 3300:FF00 4300:FF00
1297:FFFF 4300:FF08 1300:FF97 5200:FFFF 4300:FF00
'''.split()
def spi(ui,b,o,z):
    sel=list(runs(not u&8 for u in ui));out=[]
    require(len(sel)==len(expected)==51,'SPI count')
    require(all(o[t]&2 for t in range(len(ui)) if ui[t]&8) and not any(x&1 for x in z),'dedicated MISO or MOSI violation')
    for j,((a,end),word) in enumerate(zip(sel,expected),1):
        length=13 if j==18 else 16
        tail={22:4,24:5}.get(j,40)
        require(end-a==length*80+tail and not ui[end]&16,'SPI window')
        require(all(bool(ui[t]&16)==bool((t-a)//40%2) for t in range(a,end)),'clock')
        require(all(not ((b[t]^b[t-1])&1) for t in range(a+1,end) if (t-a)%80),'MOSI stable')
        clk=rise(ui,16,a,end)
        require(len(clk)==length and all(not ((o[t]^o[t-1])&2) for t in range(a,end) if ui[t]&16),'MISO changes while clock high')
        tx=pack(b[t]&1 for t in clk)
        rx=pack(o[t-1]>>1&1 for t in clk)
        require(all(o[t-2]&2==o[t-1]&2==o[t]&2==o[t+1]&2 for t in clk),'sample stability')
        require(f'{tx:04X}:{rx:04X}'==word,'SPI transaction '+str(j))
        out.append([j,a,end,length,tail,f'{tx:04X}',f'{rx:04X}'])
    require(all(u&7==4 for u in ui[sel[0][0]:239060]) and all(u&7==4 for u in ui[sel[41][0]:]),'unexpected host traffic')
    return out

def uart(ui,o,sp):
    permits=list(runs(x&32 for x in ui[:-1]+bytes(1)))
    starts=[x for x,y in permits]
    require(starts==[133456,sp[26][1]+1284,sp[33][1]+1285,239068],'external grant edges')
    wire=bytearray([16])*len(ui);out=[]
    for t,group in zip(starts,[[0xa6,0x39],[0x14,0x84],[0x15],[]]):
        s=t+4
        for x in group:
            bits=[0]+[(x>>k)&1 for k in range(8)]+[1]
            wire[s:s+6940]=b''.join(bytes([b*16])*694 for b in bits)
            sampled=[(o[s+round((k+.5)*80000000/115200)]>>4)&1 for k in range(10)]
            require(sampled==bits,'UART sampled byte')
            out.append([s,s+6940,f'{pack(reversed(sampled[1:9])):02X}'])
            s+=6943
    require(all((x&16)==y for x,y in zip(o,wire)),'UART timing or spurious delivery')
    return out

def inspect(path):
    ui,p,b,o,z=trace(path)
    h=host(ui,o);s=spi(ui,b,o,z);u=uart(ui,o,s);w=services(p,b,o,z)
    require(h[12][2]<s[0][1] and s[40][2]<239060<h[13][1] and h[14][2]<s[41][1],'host exclusion')
    require(all(ui[t]&7==4 for t in range(h[12][2],239060)),'host activity')
    # During SPI frame 5, A data byte, B start bit, C select, D timer,
    # E response and F SDA drive must all overlap at the external pins.
    t0=s[4][1]+640
    all_low=[t for t in range(t0,t0+640) if (o[t]&0xf2)==0 and z[t]&8]
    groups=[(t0+a,t0+e) for a,e in runs(t in all_low for t in range(t0,t0+640))]
    require(groups==[(133486,133534)],'six-way overlap')
    probes={}
    def corrupt(name,sig,t,mask,fn):
        positions=t if isinstance(t,range) else (t,)
        for k in positions:sig[k]^=mask
        try:fn()
        except ValueError as e:probes[name]=str(e)
        else:raise RuntimeError('accepted '+name)
        finally:
            for k in positions:sig[k]^=mask
    ck=lambda:spi(ui,b,o,z)
    cu=lambda:uart(ui,o,s)
    cp=lambda:services(p,b,o,z)
    corrupt('wrong image readback',o,20+61920+8,1,lambda:host(ui,o))
    corrupt('A attempts to drive MOSI',z,s[1][1],1,ck)
    for j in [8,19,23,25,29,36,42,48]:
        corrupt('SPI '+str(j),o,range(s[j-1][1]+1220,s[j-1][1]+1280),2,ck)
    corrupt('transmit wrong byte',o,u[0][0]+1042,16,cu)
    corrupt('extra UART start after reset',o,370000,16,cu)
    a=w[2][1]
    corrupt('C missing SCLK',z,a+10,128,cp)
    corrupt('D shortened pulse',o,a+191,128,cp)
    corrupt('E late reply',o,a+26,32,cp)
    corrupt('F missing ACK',b,a+1811,8,cp)
    summary=dict(ticks=len(ui),profile='6ED2',host_frames=len(h),autonomous_start=h[12][2],autonomous_end_exclusive=239060,
        host_quiet_ticks=239060-h[12][2],spi_frames=len(s),uart=[x[-1] for x in u],peer_rounds=len(w),
        simultaneous_low_intervals_end_exclusive=groups,negative_controls=probes)
    return s,h,u,w,summary
def table(head,rows):
    return head+'\n'+''.join(','.join(map(str,row))+'\n' for row in rows)
if __name__=='__main__':
    s,h,u,w,r=inspect(Path(sys.argv[1]) if len(sys.argv)>1 else D/'edges.csv')
    print(json.dumps(r,indent=2))
    for name,txt in {
      'spi.csv':table('frame,select,release,bits,tail_ticks,mosi_hex,miso_hex',s),
      'host.csv':table('frame,open,close,request_hex,receipt',h),
      'uart.csv':table('start,end_exclusive,byte_hex',u),
      'peers.csv':table('round,start,C_MOSI_hex,D_first,D_second,E_width,E_latency,F_address_hex,F_ack',w),
      'audit.json':json.dumps(r,indent=2)+'\n'}.items():
        if sys.argv[2:]==['save'] and not (D/name).exists():
            with (D/name).open('x') as f:f.write(txt)
        else:require((D/name).read_text()==txt,name)
