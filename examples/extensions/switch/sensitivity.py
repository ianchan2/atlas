"""Try single-tick edits to the saved switch capture. These are checker tests only."""
from pathlib import Path
import gzip
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from case import schedule, check_host, check_pins, host, peers

def test(data):
    b, w, _ = schedule()
    assert len(data)==len(b)
    host_result=check_host(b,data)
    pin_result=check_pins(b,w,data)
    count=0
    def probe(name,tick,mask,host_only=False):
        nonlocal count
        data[tick]^=mask
        try:
            if host_only:
                check_host(b,data)
            else:
                check_pins(b,w,data)
        except (ValueError,AssertionError,host.LostSession):
            print('Rejected',name,'at tick',tick)
            count+=1
        else:
            raise AssertionError((name,tick))
        finally:
            data[tick]^=mask
    for key in ('matched','refused','rollback'):
        probe(key+' ACK',host_result[key][0],0x10000,True)
    swap=next(c for c in b.calls if c['op']=='swap')
    probe('echo bit',swap['first']+4*(4114+19),0x10000,True)
    for phase in ('reject','install','rollback'):
        probe('D drift during '+phase,w[phase]['base']+peers.EDGE,0x800000)
    probe('B drives before handoff',w['status_03']['base']+11998,0x1000)
    probe('false response to unknown command',w['unknown']['base']+16000,0x1000)
    probe('lost B stop',w['restored']['base']+peers.EDGE+1700,0x1000)
    probe('disabled data bit',w['before']['base']+11,1)
    record=pin_result['endpoint']['status_23']
    probe('one-clock ID glitch',record['start']+record['response']['start']+101,0x1000)
    assert count==12
    print('All',count,'mutations rejected')

if __name__=='__main__':
    test([int(row,16) for row in gzip.decompress((HERE/'capture/pins.hex.gz').read_bytes()).splitlines()])
