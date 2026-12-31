"""Generate or verify the portable SPI mode-0 register example."""
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from fixture import Bench,host,join,receive

HALF=18
IDLE=0xec  # UI3 high, UI4 low, host deselected
def need(ok,*reason):
    if not ok:raise ValueError(*reason)

def generate():
    src,(image,report)=join({'A':(HERE/'A.asm').read_text()},armed=True)
    need(image[:6]==bytes.fromhex('6ad811111100') and len(image)==3078,'cold header')
    need(report['banks']['A']['used']==24,'instruction count')
    b=Bench(90)
    b.boot(image)
    b.cmd(host.arm_listener())
    b.tick(48,IDLE)
    def transfer(command,data,count=16):
        stream=f'{command:08b}{data:08b}'[:count]
        for bit in stream:
            outside=0xfe|int(bit)
            b.tick(HALF,0xe4,outside)
            b.tick(HALF,0xf4,outside)
        b.tick(HALF,0xe4,outside)
        b.tick(48,IDLE)
    transfer(3,0)
    transfer(2,0xa6)
    b.tick(15000,IDLE)
    transfer(3,0)
    transfer(2,0x39,12)
    transfer(3,0)
    transfer(2,0x39)
    transfer(3,0)
    transfer(6,0x5c)
    transfer(3,0)
    transfer(2,0xd3)
    transfer(3,0)
    b.tick(12,IDLE,enable=False,rst_n=False)
    return src,image,b

def make(folder):
    src,image,b=generate()
    folder.mkdir()
    b.save(folder)
    (folder/'boot.asm').write_text(src)
    (folder/'image.bin').write_bytes(image)
    print('SPI mode 0, 90 MHz core,',len(b),'ticks, image SHA256',sha256(image).hexdigest())

def recorded(folder):
    src,image,b=generate()
    need((folder/'image.bin').read_bytes()==image and (folder/'boot.asm').read_text()==src,'changed firmware')
    need(json.loads((folder/'calls.json').read_bytes())==dict(calls=b.calls,clocks=len(b)),'changed calls')
    ui=bytearray();bus=bytearray()
    with (folder/'stim.txt').open() as f:
        for word,g in groupby(b.stim):
            n=sum(1 for _ in g)
            need(f.readline()==f'{n} {word:05x}\n','unexpected stimulus',len(ui))
            ui.extend(bytes([(word>>8)&255])*n)
            bus.extend(bytes([word&255])*n)
        need(not f.read(),'trailing stimulus')
    return ui,bus

def pack(seq):
    x=0
    for bit in seq:x=x*2+bit
    return x

# Independent external wire transaction oracle, including 12-bit aborted write.
EXPECT=[('0300','FF00'),('02A6','FFFF'),('0300','FFA6'),('023','FFF'),
        ('0300','FFA6'),('0239','FFFF'),('0300','FF39'),('065C','FFFF'),
        ('0300','FF39'),('02D3','FFFF'),('0300','FFD3')]

def decode(ui,bus,miso):
    need(len(ui)==len(bus)==len(miso) and ui[0]&8 and ui[-1]&8,'incomplete trace')
    frames=[];first=None
    for t,u in enumerate(ui):
        if u&8:
            need(miso[t]==1,'MISO not parked',t)
            if first is not None:
                frames.append((first,t))
                first=None
        elif first is None:first=t
    need(len(frames)==len(EXPECT),'select count',frames)
    records=[]
    for j,((a,b),(want_tx,want_rx)) in enumerate(zip(frames,EXPECT)):
        width=4*len(want_tx)
        need(b-a==(2*width+1)*18 and not (ui[a-1]|ui[b])&16,'CS timing',j)
        if j:need(a-frames[j-1][1]==(15048 if j==2 else 48),'select gap',j)
        need(all(ui[t]&7==4 and bus[t]&0xfe==0xfe for t in range(a,b)),'unexpected peer activity',j)
        rises=[t for t in range(a,b) if ui[t]&16 and not ui[t-1]&16]
        falls=[t for t in range(a,b) if not ui[t]&16 and ui[t-1]&16]
        need(rises==list(range(a+18,b,36)) and falls==[t+18 for t in rises],'SCLK cadence',j)
        need(all(bus[t]==bus[t-1] for t in range(a+1,b) if (t-a)%36),'MOSI changed off falling edge',j)
        tx=pack(bus[t]&1 for t in rises)
        rx=pack(miso[t-1] for t in rises)
        need(tx==int(want_tx,16) and rx==int(want_rx,16),'SPI data',j,hex(tx),hex(rx))
        need(all(miso[t-2]==miso[t-1]==miso[t]==miso[t+1] for t in rises),'MISO aperture',j)
        need(all(miso[t]==miso[t-1] for t in range(a,b) if ui[t]&16),'MISO moved with SCLK high',j)
        need(miso[b-1]==1,'MISO release',j)
        records.append((a,b,f'{tx:0{width//4}X}',f'{rx:0{width//4}X}'))
    return records

def challenge(ui,bus,miso):
    records=decode(ui,bus,miso)
    # Flip a complete sample window so the rejection must be for wrong data.
    t=records[2][0]+8*36+18
    bad=bytearray(miso)
    for k in range(t-3,t+18):bad[k]^=1
    try:decode(ui,bus,bad)
    except ValueError as e:
        if e.args[:2]!=('SPI data',2):raise
    else:raise ValueError('corrupted read accepted')
    return records

def check(folder,trace):
    ui,bus=recorded(folder)
    need(trace.stat().st_size==7*len(ui),'trace length')
    miso=bytearray()
    with trace.open('rb') as f:
        for i,line in enumerate(f):
            need(re.fullmatch(rb'[0-9a-fA-F]{6}\n',line),'trace syntax',i)
            p=int(line,16)
            need(p&0xfcffff==0xf00000,'unexpected UO, OE or UIO output',i,hex(p))
            miso.append((p>>17)&1)
    answers=receive(folder,trace)
    need(len(answers)==1 and answers[0]['accepted'],'arm receipt')
    records=challenge(ui,bus,miso)
    print('select_tick,release_tick,mosi_hex,miso_hex')
    for row in records:print(*row,sep=',')
    print('PASS SPI mode 0, 11 transfers,',len(ui),'ticks, corrupt MISO rejected')

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='make':make(Path(sys.argv[2]))
    elif len(sys.argv)==4 and sys.argv[1]=='check':check(Path(sys.argv[2]),Path(sys.argv[3]))
    else:raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
