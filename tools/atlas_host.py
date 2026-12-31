"""Wire format for a single 6AD8 owner. There is no device or network access here."""
from dataclasses import dataclass
from struct import unpack
from binascii import crc_hqx
NAMES="ABCDEF"
SIZE=3078
PROFILE=0x6AD8
def _limit(v,m):
    if not isinstance(v,int) or not 0<=v<=m:
        raise ValueError((v,m))
    return v
def _bank(n):
    if isinstance(n,str):
        if len(n)!=1 or n not in NAMES: raise ValueError(n)
        return NAMES.index(n)
    if type(n) is not int:raise ValueError("integer lane 0..5 or A..F required")
    return _limit(n,5)
def boot_stream(image):
    if len(image)!=SIZE: raise ValueError("wrong boot length")
    header,c1,c2=unpack(">HHH",image[:6])
    if header!=PROFILE or c2&248 or any(not 1<=n<=8 for n in (c1>>12,c1>>8&15,c1>>4&15,c1&15,c2>>12,c2>>8&15)):
        raise ValueError("profile or queue counts")
    return image+bytes(255-n for n in image)+(0x5ad0 ^ crc_hqx(image,0xffff)).to_bytes(2,'big')
def boot_receipt(image,wire,ack):
    if len(wire)!=len(boot_stream(image)) or wire[SIZE:2*SIZE]!=image or type(ack) not in (int,bool) or ack!=1:
        raise ValueError("reset required after failed or unknown boot")
def parity(n):return bin(n).count('1')&1

@dataclass(frozen=True)
class Frame:
    lane:int
    rw:int=0
    ext:int=0
    op:int=0
    payload:int=0
    def pack(self):
        if type(self.lane) is not int:raise ValueError("integer wire lane required")
        v=(_limit(self.lane,7)<<15)|(_limit(self.rw,3)<<13)|(_limit(self.ext,1)<<12)|(_limit(self.op,3)<<10)|(_limit(self.payload,255)<<1)|1
        return v|(parity(v)<<9)
    @property
    def updates_phase(self):
        return self.lane!=6 and (self.rw or self.op or self.ext)!=0
    def bits(self):return format(self.pack(),'018b')
def transaction(lane,tx=None,pop=False):
    if type(pop) not in (int,bool) or pop not in (0,1):
        raise ValueError("pop must be a boolean or integer 0/1")
    return Frame(_bank(lane),2*(tx is not None)+int(pop),0,0,0 if tx is None else _limit(tx,255))
def page(lane,index):return Frame(_bank(lane),0,1,0,_limit(index,3))
def route(dst,src=None):
    d=_bank(dst)
    s=7 if src is None else _bank(src)
    if d==s:raise ValueError('self route')
    return Frame(d,0,1,1,s)
def debug(lane,action):
    return Frame(_bank(lane),0,1,2,('resume','pause','step').index(action))
def rate(lane,ticks):
    _limit(ticks,511)
    return Frame(_bank(lane),0,0,2+(ticks>>8),ticks&255)
def arm_listener():return Frame(0,0,0,1,0xa5)
def connector(uart,flipped):return Frame(2,0,0,1,0xd0+2*_limit(flipped,1)+_limit(uart,1))
def trace_select(lane,trigger):
    return Frame(7,0,1,0,8*('fault','pc','change','fall').index(trigger)+_bank(lane))
def trace_pc(pc):return Frame(7,0,1,1,_limit(pc,255))
def trace(action,index=0):
    if action=='fetch':return Frame(6,0,1,3,_limit(index,63))
    if index:raise ValueError('index only for fetch')
    if action in ('status','low','high','observed'):
        return Frame(6,('status','low','high','observed').index(action),1,0,0)
    return Frame(6,0,1,{'arm':1,'halt':2}[action])
def trace_entry(index,lo,hi):
    _limit(index,63)
    if lo>>8 != ((index>>3)<<2)|1 or hi>>8 != ((index&7)<<2)|3:
        raise ValueError("invalid data or stale trace tag")
    word=(hi&255)*256+(lo&255)
    return word>>5, bool(word&16),word&15
class LostSession(Exception):pass
@dataclass(frozen=True)
class Reply:
    accepted:bool
    value:int=0
    tx_granted:bool=False
    rx_granted:bool=False
    error:bool=False
    byte:int=0
class Session:
    """Construct once after successful cold boot. All accesses must be exclusive."""
    def __init__(self):self.phase=0
    def receive(self,frame,word,ack):
        """Use None when a bit is unknown or the close receipt is untrustworthy.

        A trustworthy low is a refusal only with a complete reply at the
        expected phase. Neither parity nor phase protects the separate ACK.
        """
        if self.phase is None: raise LostSession("acknowledge uncertainty then reload")
        if (type(ack) not in (int,bool) or ack not in (0,1) or
            type(word) is not int or word<0 or word>=1<<15 or
            parity(word) or self.phase != word>>14):
            self.phase=None
            raise LostSession("unknown effect; do not automatically repeat")
        if ack==0: return Reply(False)
        self.phase^=int(frame.updates_phase)
        value=word&8191
        rw=frame.rw if frame.lane<6 else 0
        tx=bool(rw&2 and value&2048)
        rx=bool(rw&1 and value&1024)
        return Reply(True,value,tx,rx,rx and bool(value&512),(value>>1)&255 if rx else 0)

    def rate_with_receipt(self,lane,ticks,exchange):
        """Request CFG, then check the shared last-commit receipt immediately.

        The caller owns exclusive access through both transactions. exchange
        sends one Frame once and returns (word, ack) without decoding or
        retrying. True means a matching receipt, not direct register readback.
        False means a trustworthy refusal of the first transaction only.
        """
        if self.phase is None:
            raise LostSession("reconcile before starting another session")
        if not callable(exchange):
            raise TypeError("exchange must be callable")
        request=rate(lane,ticks)
        probe=transaction(request.lane)
        expected=(request.lane<<10)|(ticks<<1)|1
        try:
            if not self.receive(request,*exchange(request)).accepted:
                return False
            result=self.receive(probe,*exchange(probe))
            if not result.accepted or result.value!=expected:
                raise LostSession("unconfirmed CFG receipt; reconcile before use")
            return True
        except LostSession:
            self.phase=None
            raise
        except Exception as exc:
            self.phase=None
            raise LostSession("uncertain CFG exchange; do not repeat") from exc
        except BaseException:
            self.phase=None
            raise

    def replace(self,lane,bank,exchange):
        """Exchange one continuous CS window exactly once, while paused.

        exchange(bits) returns (15-bit marker reply, 512-byte observed echo,
        clean-close ACK). A high ACK commits the device even on an echo error.
        The host owns the target and must check the bank status via diagnostic
        before any execution or retirement. No retry on uncertainty.
        """
        if self.phase is None:raise LostSession("uncertain previous transaction")
        m=marker(lane)
        bits=replacement(lane,bank)
        try:
            reply,echo,ack=exchange(bits)
            result=self.receive(m,reply,ack)
            if not result.accepted:return 'refused'
            if type(echo) is not bytes or echo!=bank:return 'hold-for-rollback'
            return 'matched'
        except BaseException:
            self.phase=None
            raise

def service(lane,mode):
    return Frame(_bank(lane),0,1,3,_limit(mode,10))
def deadline(lane,ticks=None):
    """Last legal busy tick from START. Set only on a drained, unowned lane."""
    if ticks is None: return Frame(_bank(lane),0,1,3,255)
    if type(ticks) is not int or not (8<=ticks<=1016) or ticks%8:
        raise ValueError("hardware deadline must be 8..1016 in steps of eight")
    return Frame(_bank(lane),0,1,3,127+ticks//8)
def marker(lane):return Frame(7,0,1,2,0xa0+_bank(lane))
def rollback(lane):return Frame(7,0,1,3,0xb0+_bank(lane))
def retire(lane):return Frame(7,0,1,3,0xc0+_bank(lane))
def diagnostic(lane):return Frame(7,0,1,3,0xd0+_bank(lane))
def replacement(lane,bank):
    if type(bank) is not bytes or len(bank)!=512:raise ValueError("exact 256-word program required")
    bits=''.join(f'{b:08b}' for b in bank)
    return marker(lane).bits()+bits+bits.translate(str.maketrans("01","10"))+format((0x5ab0+_bank(lane)) ^ crc_hqx(bank,0xffff),"016b")
def extract_bank(lane,boot,candidate):
    boot_stream(boot)
    boot_stream(candidate)
    if candidate[:6]!=boot[:6]:raise ValueError("live replacement cannot change counts or pad map")
    offset=6+512*_bank(lane)
    return bytes(candidate[offset:offset+512])
