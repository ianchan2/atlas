"""An external controller writes and reads a persistent F register at address 52 hex."""
from pathlib import Path
from array import array
import json,sys
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parents[2])]
from fixture import Bench,host,join,receive
from i2c_monitor import monitor
# Each tuple specifies a command and external data, never a target reply.
PLAN=[(100,'R',0),(100,'W',0x36),(400,'R',0),(400,'other',0),
      (400,'W',0xa5),(100,'R',0),(400,'cut',0x13),(400,'R',0),
      (100,'W',0),(400,'R',0),(400,'W',255),(100,'R',0),(400,'R',0)]
def build():
    source,(image,listing)=join({'F':(HERE/'F.asm').read_text()})
    b=Bench(60)
    b.boot(image)
    register=0;spans=[]
    for j,(rate,action,external) in enumerate(PLAN):
        # An identical host push arms the target before each independent exchange.
        b.cmd(host.transaction('F',0))
        start=b.tick(480+3*j)
        low,high,edge=(306,294,300) if rate==100 else (90,60,60)
        master=0
        def line(clocks,scl,level):
            b.tick(clocks,outside=(0xd7|(scl<<3)|(level<<5)))
        line(edge,1,0)
        cell=0
        def bit(v):
            nonlocal master,cell
            before=1 if v is None else 24
            target=1 if v is None else v
            line(before,0,master)
            master=target
            line(low-before,0,master)
            # Delay selected high phases only in later transfers.
            line(high+((cell+j)%3 if j>=4 else 0),1,master)
            cell+=1
        def write(x):
            for k in range(7,-1,-1):bit(x>>k&1)
            bit(None)
        command={'other':0xa6,'R':0xa5}.get(action,0xa4)
        write(command)
        wire=[command]
        if action=='R':
            for i in range(8):bit(None)
            bit(1)
            wire.append(register)
        elif action in ('W','cut'):
            write(external)
            wire.append(external)
            if action=='W':register=external
        # Prepare a STOP. In the negative case keep SDA low across the timeout.
        line(24,0,master);line(low-24,0,0)
        line(edge if action!='cut' else 1500,1,0)
        b.tick(480)
        spans.append((start,len(b),wire,rate,action))
        fault=action=='cut'
        expected=1 if fault else 0 if action=='other' else register
        b.cmd(host.transaction('F',pop=True),byte=expected,error=fault)
        if fault:b.cmd(host.service('F',9))
    b.tick(12,enable=False,rst_n=False)
    return b,source,image,listing['banks']['F']['used'],spans

def main():
    b,source,image,used,spans=build()
    d=Path(sys.argv[2])
    if sys.argv[1]=='make':
        d.mkdir()
        (d/'boot.asm').write_text(source);(d/'image.bin').write_bytes(image);b.save(d)
        print(len(b),used)
        return
    if sys.argv[1]!='check':raise ValueError('make DIR or check DIR TRACE')
    assert (d/'boot.asm').read_text()==source and (d/'image.bin').read_bytes()==image
    assert json.loads((d/'calls.json').read_bytes())==dict(clocks=len(b),calls=b.calls)
    original=array('I')
    for row in (d/'stim.txt').read_text().splitlines():
        n,v=row.split();original.extend(array('I',[int(v,16)])*int(n))
    assert original==b.stim
    trace=Path(sys.argv[3])
    raw=array('I',(int(v,16) for v in trace.read_bytes().splitlines()))
    assert len(raw)==len(b)
    assert all((x&0xfedfff)==0xf20000 and not ((x>>8)&~s&255) for x,s in zip(raw,b.stim))
    last=0
    print('clock_kHz command wire_bytes ACK_bits measured_period_ticks target_changes_after_fall')
    for lo,hi,wire,rate,action in spans:
        assert all(not (v&0x2000) for v in raw[last:lo])
        last=hi
        stim=b.stim[lo:hi];pins=raw[lo:hi]
        summary=monitor(stim,pins,wire,rate)
        nominal=60000//rate
        assert nominal <= summary['scl_period'][0] <= summary['scl_period'][1] <= nominal+2
        if action=='cut':
            assert summary['ack_bits']==[0,0] and summary['stop_setup']==1500
            assert all(not (v&0x2000) for v in pins[-1900:])
            # The bus later frees. No STOP was offered in the legal response window.
            assert all((v&40)==8 for v in stim[-1980:-480])
            print('cut',bytes(wire).hex(),summary['ack_bits'],'stalled STOP, timeout checked on POP')
            continue
        assert summary['stop_setup']==(300 if rate==100 else 60)
        print(rate,action,bytes(wire).hex(),summary['ack_bits'],summary['scl_period'],summary['target_after_fall'])
        if action=='R':
            # Remove actual ACK. Keep serial replies, other bits and inputs unchanged.
            changed=array('I',pins)
            falls=[i for i in range(1,len(stim)) if stim[i-1]&8 and not stim[i]&8]
            # Suppress the entire ninth clock, including SDA setup and hold.
            assert len(falls)==19
            for t in range(falls[8]+1,falls[9]+16):changed[t]&=~0x2000
            try:monitor(stim,changed,wire,rate)
            except ValueError as e:assert e.args[0]=='ACK/NACK',e
            else:raise AssertionError('missed ACK mutation')
    assert all(not (v&0x2000) for v in raw[last:])
    receive(d,trace)
    print('PASS',len(b),'ticks',used,'words, stale write rejected, seven ACK mutations rejected')
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    main()
