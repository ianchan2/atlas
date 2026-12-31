"""Portable, synchronous host and external pad scheduler for the Atlas wrapper."""
from pathlib import Path
from itertools import groupby
from array import array
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parent/'tools'))
import atlas_asm as asm, atlas_host as host
if not __debug__:raise RuntimeError('Assertions required')
def bits(value):return ''.join(f'{x:08b}' for x in value)
def octets(value):return int(value,2).to_bytes(len(value)//8,'big')
def join(lanes,pinmap=0,armed=False):
    """Each lane source has .lane and its own entries. Supply any nonempty subset."""
    if not lanes or not set(lanes)<=set(host.NAMES):raise ValueError('lane names')
    asm.pads(pinmap)
    src=f'.pinmap {pinmap}\n'
    for lane in host.NAMES:
        body=lanes.get(lane,f'.lane {lane}\nHALT\n')
        entries=[line.split('#')[0].upper().split() for line in body.splitlines()]
        names=[r[1:2] for r in entries if r[:1]==['.LANE']]
        if names!=[[lane]]:raise ValueError(('expected just lane',lane))
        src+=body.rstrip()+'\n'
    return src,asm.compile_source(src,armed=armed)
class Bench:
    """Zero-based ticks. Peer owns UI[7:3] and un-driven UIOs. Rising capture, falling log."""
    def __init__(self,mhz=90):
        if mhz not in (60,90):raise ValueError(mhz)
        self.rate=0x40000 if mhz==90 else 0
        self.stim=array('I');self.calls=[]
    def __len__(self):return len(self.stim)
    def tick(self,n,ui=252,outside=255,enable=True,rst_n=True):
        assert type(n) is int and n>0 and 0<=ui<=255 and 0<=outside<=255
        v=self.rate|int(enable)<<17|int(rst_n)<<16|ui<<8|outside
        at=len(self)
        self.stim.extend(array('I',[v])*n)
        return at
    def overlay(self,first,n,ui_mask=0,ui=0,pad_mask=0,outside=0):
        """Add concurrent peers to an existing timeline, preserving UI[2:0]."""
        if first<0 or n<1 or first+n>len(self) or ui_mask&~248 or pad_mask&~255 or ui&~ui_mask or outside&~pad_mask:
            raise ValueError('peer interval or ownership')
        m=ui_mask<<8|pad_mask
        for i in range(first,first+n):self.stim[i]=(self.stim[i]&~m)|(ui<<8|outside)
    def _exchange(self,s,op,**info):
        self.tick(6,248);start=len(self)+4
        for bit in s:
            v=248|int(bit)*2
            self.tick(1,v);self.tick(2,v|1);self.tick(1,v)
        self.tick(4,248)
        close=self.tick(14)+3
        self.calls.append(dict(op=op,first=start,close=close,n=len(s),**info))
        return close
    def boot(self,image):
        self.tick(12,enable=False,rst_n=False);self.tick(16)
        return self._exchange(bits(host.boot_stream(image)),'cold',image=image.hex())
    def cmd(self,frame,*,ack=True,snapshot=None,byte=None,error=False):
        return self._exchange(frame.bits(),'frame',frame=vars(frame),ack=ack,snapshot=snapshot,byte=byte,error=error)
    def replace(self,lane,bank):
        """Positive-control transfer only. Pause, diagnostic, trial, rollback/retire belong to caller."""
        return self._exchange(host.replacement(lane,bank),'swap',lane=lane,bank=bank.hex())
    def save(self,folder):
        folder=Path(folder)
        with (folder/'stim.txt').open('x') as f:
            for v,rows in groupby(self.stim):f.write(f'{sum(1 for x in rows)} {v:05x}\n')
        with (folder/'calls.json').open('x') as f:
            json.dump(dict(clocks=len(self),calls=self.calls),f,indent=2)
def receive(folder,trace):
    """Check recorded replies, phase, expected receipts and every boot/readback bit."""
    rec=json.loads((Path(folder)/'calls.json').read_bytes())
    data=array('I',(int(x,16) for x in Path(trace).read_bytes().splitlines()))
    if len(data)!=rec['clocks']:raise ValueError('clock count')
    serial=lambda k:data[k]>>16&1
    sess=None;answers=[]
    for j,c in enumerate(rec['calls']):
        wire=''.join(str(serial(c['first']+4*i)) for i in range(c['n']))
        ack=serial(c['close'])
        if c['op']=='cold':
            host.boot_receipt(bytes.fromhex(c['image']),octets(wire),ack)
            sess=host.Session()
        elif c['op']=='swap':
            def exchange(s):
                assert len(s)==len(wire)
                return int(wire[3:18],2),octets(wire[4114:8210]),ack
            assert sess.replace(c['lane'],bytes.fromhex(c['bank']),exchange)=='matched',j
        else:
            frame=host.Frame(**c['frame'])
            ans=sess.receive(frame,int(wire[3:],2),ack)
            assert ans.accepted==c['ack'],(j,frame,ack)
            if c['snapshot'] is not None:assert ans.value==c['snapshot'],(j,ans,c['snapshot'])
            if c['byte'] is not None:assert ans.rx_granted and ans.error==c['error'] and ans.byte==c['byte'],(j,ans,c['byte'])
            if frame.rw&2 and c['ack']:assert ans.tx_granted,(j,ans)
            answers.append(dict(tick=c['close'],**vars(ans)))
    return answers
