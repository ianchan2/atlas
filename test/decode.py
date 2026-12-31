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
            require(prev<t<366920 and (prev>=0 or t==0),'unordered trace')
            require(d==0 and not z&0x17 and o&12==0,'illegal drive')
            require(r or (o,z)==(242,0),'reset')
            v.extend([old]*(t-len(v)));old=r,u,p,b,o,z;prev=t
    v.extend([old]*(366920-len(v)))
    rst,ui,peer,bus,uo,oe=map(bytearray,zip(*v))
    t=0
    for line in (D/'vectors.txt').read_text().splitlines():
        k,r,u,p=map(int,line.split())
        require(all(w[t:t+k]==bytes([b])*k for w,b in [(rst,r),(ui,u),(peer,p)]),'stimulus '+str(t))
        t+=k
    require(t==366920 and all(bus[i]==255-(peer[i]|oe[i-1]) for i in range(1,t)),'line resolution')
    require(list(runs(not x for x in rst))==[(0,8),(238660,238668)],'reset sequence')
    return ui,peer,bus,uo,oe
def boot_host(ui,uo):
    boots=[];cmds=[];records=[]
    for a,b in runs(not x&4 for x in ui):
        clk=rise(ui,1,a,b)
        tx=[ui[t]>>1&1 for t in clk];rx=[uo[t+3]&1 for t in clk]
        require(uo[b+3]&1,'rejected host frame')
        if len(clk)==12400:
            require(pack(tx[-16:])==0x5ad0 and all(x!=y for x,y in zip(tx[:6192],tx[6192:12384])),'GO / inverse')
            require(tx[:6192]==rx[6192:12384],'VERIFY pin readback')
            im=pack(tx[:6192]).to_bytes(774,'big')
            require(im[:6]==bytes.fromhex('6e6411111100') and im==(D/('xor.bin' if boots else 'store.bin')).read_bytes(),'image')
            boots.append(im)
        else:
            x=pack(tx)
            require(len(clk)==18 and sum(tx)%2==0 and x&1,'host parity')
            if x==0x54b:cmds.append('arm')
            else:
                require(x&0x7c00==0x4000 and pack(rx[-13:])&0x800,'push credit')
                cmds.append([x>>15,x>>1&255])
        records.append([a,b])
    require(len(boots)==2 and [i for i,(x,y) in enumerate(zip(*boots)) if x!=y]==[37],'only A word 15 low byte changes')
    require(cmds==['arm',[1,150],[2,165],[3,0],[4,0],[5,164],[1,105],[2,60],[3,0],[4,0],[5,180],'arm'],'host stream')
    return records
def spi(ui,bus,uo,oe):
    rows=[]
    for a,b in runs(not x&8 for x in ui):
        rise_t=rise(ui,16,a,b)
        h=rise_t[0]-a; w=len(rise_t);tail=b-a-2*h*w
        require(h in (10,20) and w in (12,16) and 0<=tail<=h and not ui[b]&16,'SPI select and SCLK')
        require(all(bool(ui[t]&16)==bool(((t-a)//h)%2) for t in range(a,b)),'mode 0')
        require(all(not ((bus[t]^bus[t-1])&1) for t in range(a+1,b) if (t-a)%(2*h)),'MOSI changes on low')
        require(all(not ((uo[t]^uo[t-1])&2) for t in range(a,b) if ui[t]&16),'MISO changed during high')
        require(all((uo[t-2]&2)==(uo[t-1]&2)==(uo[t]&2)==(uo[t+1]&2) for t in rise_t),'MISO unstable')
        tx=pack(bus[t]&1 for t in rise_t)
        rx=pack(uo[t-1]>>1&1 for t in rise_t)
        rows.append([a,b,40//h,w,tail,f'{tx:0{w//4}X}',f'{rx:0{w//4}X}'])
    require(all(uo[t]&2 for t in range(len(ui)) if ui[t]&8) and not any(x&1 for x in oe),'dedicated MISO or MOSI contention')
    expected=[('0300','FF00'),('02A6','FFFF'),('0300','FFA6'),('023','FFF'),('0300','FFA6'),('0239','FFFF'),('0300','FF39')]
    for k in range(11):
        expected.extend([(f'02{128+k:02X}','FFFF'),('0300','FF39' if k<4 else f'FF{128+k:02X}')])
        require(rows[7+k*2][4]==k,'release offset')
    expected.extend([('0300','FF00'),('02A6','FFFF'),('0300','FFA6'),('0239','FFFF'),('0300','FF9F')])
    require([tuple(x[-2:]) for x in rows]==expected,'SPI readback or commit boundary')
    require(rows[28][1]<238660<rows[29][0],'cold boot separation')
    return rows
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
        require(all((o&240)==240 for o in uo[last:a]) and not any(oe[last:a]),'idle peers')
        # B: start, 8 LSB-first samples and stop, 80 ticks per bit.
        uart=[uo[a+80*k+40]>>4&1 for k in range(10)]
        val=pack(reversed(uart[1:9]))
        require(uart[0]==0 and uart[9]==1 and val==(0x96 if j<16 else 0x69),'B UART byte')
        require(all((uo[a+k]>>4&1)==uart[k//80] for k in range(800)) and all(o&16 for o in uo[a+800:a+2045]),'B bit width')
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
        frames.append([j+1,a,f'{val:02X}',f'{out:02X}',192,48,f-e,4,f'{wire>>1:02X}',0])
        last=a+2045
    require(all((o&240)==240 for o in uo[last:]) and not any(oe[last:]),'peer tail')
    return frames
def audit(path):
    ui,p,b,o,z=trace(path)
    hosts=boot_host(ui,o)
    rows=spi(ui,b,o,z)
    peers=services(p,b,o,z)
    lo,hi=rows[1][1],rows[2][0]
    require(hi-lo==72586 and all(x==236 for x in ui[lo:hi]),'quiet gap')
    quiet=sum(lo<=a and a+2045<hi for j,a,*_ in peers)
    require(quiet==21 and all(x&7==4 for x in ui[rows[0][0]:rows[28][1]]),'quiet overlap')
    # Count simultaneous low activity on A MISO, B TX, C CS, D timer, E ACK
    # and F open-drain SDA during the data byte of the first A read.
    start,end=rows[0][0]+160,rows[0][0]+320
    overlap=[t for t in range(start,end) if (o[t]&0xf2)==0 and z[t]&8]
    require(overlap==list(range(126686,126732)),'six concurrent lows')
    def reject(label,where,bit,index,check):
        where[index]^=bit
        try:check()
        except ValueError as err:negatives[label]=str(err)
        else:raise RuntimeError('accepted '+label)
        finally:where[index]^=bit
    negatives={}
    a=peers[0][1]
    a_check=lambda:spi(ui,b,o,z)
    rest=lambda:services(p,b,o,z)
    reject('A high-phase MISO glitch',o,2,hi+170,a_check)
    reject('A MOSI driven by chip',z,1,hi,a_check)
    reject('B changed serial sample',o,16,a+120,rest)
    reject('C missing clock',z,128,a+10,rest)
    reject('D short pulse',o,128,a+191,rest)
    reject('E early release',o,32,a+71,rest)
    reject('F missing peer ACK',b,8,a+1811,rest)
    reject('host verify mismatch',o,1,20+61920+8,lambda:boot_host(ui,o))
    return rows,peers,dict(ticks=len(ui),boots=2,host_transactions=len(hosts),spi_transactions=len(rows),
        simultaneous_low_ticks=[overlap[0],overlap[-1]],overlap_count=len(overlap),idle_ticks=hi-lo,
        complete_peer_rounds_during_idle=quiet,peer_rounds=len(peers),negative_controls=negatives)
def table(headers,rows):
    return headers+'\n'+''.join(','.join(map(str,r))+'\n' for r in rows)
if __name__=='__main__':
    path=Path(sys.argv[1]) if len(sys.argv)>1 else D/'edges.csv'
    rows,peers,report=audit(path)
    for name,s in [('spi.csv',table('cs_low,cs_high,mhz,bits,tail_ticks,mosi_hex,miso_hex',rows)),
                   ('peers.csv',table('round,start,B_uart_hex,C_serial_hex,D_first,D_second,E_width,E_latency,F_address_hex,F_ack',peers)),
                   ('audit.json',json.dumps(report,indent=2)+'\n')]:
        if sys.argv[2:]==['save']:
            with (D/name).open('x') as f:f.write(s)
        else:require((D/name).read_text()==s,name)
    print(json.dumps(report))
