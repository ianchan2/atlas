"""Build a fixed open-loop pin script for a six-bank 6E64 core. No DUT access."""
from pathlib import Path
import sys, itertools, struct
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
from spi_base import program
PERIOD=3200
def delay(n):
    assert 1<=n<=4096
    return 0x6000+n-1
def timed(lane,body,duration):
    # PUSH starts are staggered by the host. Align first actions, then leave
    # one missing period for the HALT/queued START boundary between jobs.
    head=2400-(190+200*(lane-1))-1
    assert duration==sum(1+(w&255) if w>>12 in [1,2,3,4] else 1+(w&4095) if w>>12==6 else 1 for w in body)
    return [delay(head),0xc000,*body,delay(PERIOD-duration-2),0x8f01,delay(PERIOD-head-2),0]
def banks(variant):
    a=program.copy()
    assert len(a)==23 and a[15]==0xc012
    if variant:a[15]=0xc014 # X ^= RX instead of X = RX
    b=timed(1,[0x104f,*([0x214f]*8),0x114f],800) # UART 8N1 LSB first
    c=timed(2,[0x1009,*([0x1800,0x2608,0x1909]*8),0x1700,0x1100],172)
    d=timed(3,[0x10bf,0x11ff,0x102f,0x1100],497)
    e=[0x567f,0x1000,0x577f,0x1100,0x8f00,0] # 16 low/high handshakes
    f=timed(5,[0x163f,0x1809,*([0x2659,0x1963,0x1809]*8),
               0x1759,0x1931,0x4600,delay(49),0x1809,0x1659,0x194f,0x1700],2045)
    return [a,b,c,d,e,f]
def image(x):
    return bytes.fromhex('6e6411111100')+b''.join(struct.pack('>64H',*(lane+[65535]*(64-len(lane)))) for lane in banks(x))
def inputs(dest):
    # External low mask drives MOSI, request on UIO1 and ACK on UIO3 only.
    ui=bytearray();low=bytearray();rst=bytearray()
    def span(n,v=236,r=1):
        assert n>=0
        ui.extend(bytes([v])*n);low.extend(bytes(n));rst.extend(bytes([r])*n)
    def host(x,n):
        for j in reversed(range(n)):
            z=232+2*(x>>j&1)
            span(5,z);span(5,z+1)
    def frame(x):
        host(x,18);span(5,232);span(15)
    def boot(variant):
        span(8,r=0);span(12)
        raw=image(variant);assert len(raw)==774
        (dest/('xor.bin' if variant else 'store.bin')).write_bytes(raw)
        for x in raw:host(x,8)
        for x in raw:host(x^255,8)
        span(20,232);host(0x5ad0,16);span(5,232);span(15)
        frame(0x54b)
    def spi(start,word,h=10,bits=16,tail=None):
        stop=start+2*h*bits+(h if tail is None else tail)
        assert stop+16<len(ui) and all(b==236 for b in ui[start-16:stop+16])
        for t in range(start,stop):
            i=min((t-start)//(2*h),bits-1)
            ui[t]=228+(16 if (t-start)//h%2 else 0)
            low[t]|=1-(word>>(15-i)&1)
        return stop
    boot(0)
    anchor=len(ui)+2400
    for payloads in [(0x96,0xa5,0,0,0xa4),(0x69,0x3c,0,0,0xb4)]:
        for k,val in enumerate(payloads,1):
            x=(k<<15)|0x4001|(val<<1)
            frame(x|(bin(x).count('1')%2<<9))
    span(anchor+35*PERIOD-len(ui))
    for j in range(32):
        t=anchor+PERIOD*(j+(j>=16))
        for i in range(t+22,t+22+[46,78,110][j%3]):low[i]|=2
        for i in range(t+1700,t+1868):low[i]|=8
    spi(anchor-164,0x0300)
    spi(anchor+520,0x02a6)
    t=anchor+23*PERIOD-164
    t=spi(t,0x0300)+24
    t=spi(t,0x0239,h=20,bits=12)+24
    t=spi(t,0x0300,h=20)+24
    t=spi(t,0x0239,h=20)+24
    t=spi(t,0x0300)+24
    for tail in range(11):
        t=spi(t,0x0280+tail,tail=tail)+24
        t=spi(t,0x0300)+24
    # Cold reset. The second boot changes a single instruction on A.
    boot(1)
    t=len(ui)+40;span(4000)
    for w in [0x0300,0x02a6,0x0300,0x0239,0x0300]:t=spi(t,w,h=20)+24
    with (dest/'vectors.txt').open('w') as out:
        for values,group in itertools.groupby(zip(rst,ui,low)):
            print(sum(1 for _ in group),*values,file=out)
    print('ticks',len(ui),'anchor',anchor,'words',list(map(len,banks(0))))
if __name__=='__main__':inputs(Path(sys.argv[1]) if len(sys.argv)>1 else D)
