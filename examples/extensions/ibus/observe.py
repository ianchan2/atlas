"""Make compact annotations for the saved iBus pin capture, rooted at tick zero."""
from array import array
from pathlib import Path
import gzip,hashlib,sys,json
h=Path(__file__).resolve().parent
sys.path.insert(0,str(h))
import case,oracle
if not __debug__:raise RuntimeError('enable assertions')
def physical_poll(port,spec):
    p,q=spec['bit_ticks']
    t=port.index(0)
    assert t==spec['start']
    boundaries=lambda n:t+(n*p+q//2)//q
    data=[];bad=[]
    for j in range(len(spec['rx'])):
        frame=[]
        for i in range(10*j,10*j+10):
            start,end=boundaries(i),boundaries(i+1)
            assert port.count(port[start],start,end)==end-start
            frame.append(port[start])
        assert frame[0]==0
        if not frame[-1]:bad.append(j)
        data.append(int(''.join(map(str,frame[8:0:-1])),2))
    end=boundaries(10*len(data))
    assert all(port[end:]) and data==spec['rx']
    assert bad==([] if spec['low_stop_byte'] is None else [spec['low_stop_byte']])
    return t,end,bytes(data).hex().upper()

def timeline(raw):
    serial,rows,img,src,cost=case.build()
    pins=array('I',(int(line,16) for line in raw.splitlines()))
    assert len(serial)==len(pins)
    results=[]
    for i,s in enumerate(case.locked()):
        solo=rows[i]['at'];active=rows[i+15]['at']
        en=[]
        for origin in (solo,active):
            poll=bytes(v&1 for v in serial.stim[origin:origin+case.SPAN])
            begin,end,request=physical_poll(poll,s)
            en.append(bytes((p>>8)&1 for p in pins[origin:origin+case.SPAN]))
        assert en[0]==en[1]
        r,delay,err=oracle.decode(s,en[0])
        response=case.edges_at(en[0])
        assert response==rows[i]['model']['edges']
        result=rows[i]['model']
        results.append(dict(id=s['id'],sample=s['sample'],request=request,reply=r.upper(),
            isolated_start=solo,concurrent_start=active,rx_window=[begin,end],turnaround=delay,
            tx_low_or_release=response,uart_tag=rows[i+15]['tag'],fault=result['error'],
            job_result=result['byte'],edge_error_max=err))
    return dict(units='60 MHz ticks, zero based. RX interval half-open and TX edges relative to each START. UIO0 falls first.',
                trace=hashlib.sha256(raw).hexdigest(),trials=results)
if __name__=='__main__':
    content=gzip.decompress((h/'capture/pins.hex.gz').read_bytes())
    result=timeline(content)
    assert result['trace']==json.loads((h/'capture/receipt.json').read_bytes())['capture']['gate']
    print(json.dumps(result,indent=2))
