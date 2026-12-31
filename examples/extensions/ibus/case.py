"""The evaluator, built apart from the programmer. Single boot. Same A inputs in both passes."""
from array import array
from pathlib import Path
import json,sys,hashlib
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parents[2])]
import machine,oracle
from fixture import Bench,join,host,receive
from oracle import require
SPAN=65600

def locked():
    for row in (HERE/'selection.sha256').read_text().splitlines():
        digest,file=row.split()
        require(hashlib.sha256((HERE/file).read_bytes()).hexdigest()==digest,'task changed',file)
    specs=json.loads((HERE/'inputs.json').read_bytes())['cases']
    require(len(specs)==15,'trial count')
    return specs

def signal(spec):
    line=bytearray(b'\1')*SPAN
    p,q=spec['bit_ticks']
    def edge(i):return spec['start']+(p*i+q//2)//q
    for j,v in enumerate(spec['rx']):
        for k in range(10):
            if k==0 or (k==9 and j==spec['low_stop_byte']) or (0<k<9 and not (v>>(k-1)&1)):
                lo=edge(10*j+k);hi=edge(10*j+k+1)
                line[lo:hi]=bytes(hi-lo)
    return line

def build():
    specs=locked()
    source,(image,listing)=join({n:(HERE/(n+'.asm')).read_text() for n in 'AB'})
    costs={n:listing['banks'][n]['used'] for n in 'AB'}
    b=Bench(60);b.boot(image);rows=[]
    for paired in (False,True):
        for j,s in enumerate(specs):
            wire=signal(s)
            model=machine.simulate(image,s['sample'],wire)
            want=oracle.request(s)
            ok=(not model['error'] and model['byte']==s['rx'][1]) if want else (
                (model['error'] in (1,2) and model['byte']==model['error']) or
                (not model['error'] and model['byte']==0))
            require(ok and model['end']<=65535,'unexpected model result',s['id'],model)
            tag=(j*37+0x96)&255
            if paired:b.cmd(host.transaction('B',tag))
            else:b.tick(96)
            at=b.cmd(host.transaction('A',s['sample']))+1
            b.tick(at+SPAN-len(b))
            for t,x in enumerate(wire):
                if not x:b.stim[at+t]&=~1
            b.overlay(at+48,20,ui_mask=32)
            b.cmd(host.transaction('A',pop=True),byte=model['byte'],error=bool(model['error']))
            if model['error']:b.cmd(host.service('A',9))
            if paired:b.cmd(host.transaction('B',pop=True),byte=0)
            else:b.tick(96)
            rows.append(dict(id=s['id'],paired=paired,at=at,tag=tag,model=model))
    b.tick(16,enable=False,rst_n=False)
    return b,rows,image,source,costs

def edges_at(span):
    return [i for i,v in enumerate(span) if v!=(span[i-1] if i else 0)]

def evaluate(rows,signals,model_only=False):
    specs=locked()
    results=[]
    for j,s in enumerate(specs):
        solo=signals[j];pair=signals[j+len(specs)]
        require(solo==pair,s['id'],'edge drift')
        msg,turn,err=oracle.decode(s,solo)
        require(edges_at(solo)==rows[j]['model']['edges'],s['id'],'execution timing mismatch')
        status=rows[j]['model']
        results.append([s['id'],s['sample'],msg,turn,err,status['end'],status['byte'],status['error'],status['steps']])
    return results

def model_pins(rows):
    def wave(m):
        bits=bytearray(SPAN)
        for a,b in zip(m['edges'][::2],m['edges'][1::2]):bits[a:b]=b'\1'*(b-a)
        require(len(m['edges'])%2==0,'unterminated response')
        return bits
    return [wave(r['model']) for r in rows]

def make(folder):
    folder.mkdir()
    b,rows,img,src,costs=build()
    b.save(folder)
    (folder/'image.bin').write_bytes(img)
    (folder/'boot.asm').write_text(src)
    predictions=evaluate(rows,model_pins(rows),True)
    (folder/'expected.json').write_text(json.dumps(dict(costs=costs,trials=predictions,windows=rows),indent=2)+'\n')
    print(len(b),costs,hashlib.sha256(img).hexdigest())

def check(folder,trace):
    b,rows,img,src,costs=build()
    require((folder/'image.bin').read_bytes()==img and (folder/'boot.asm').read_text()==src,'firmware changed')
    require(json.loads((folder/'calls.json').read_bytes())==dict(clocks=len(b),calls=b.calls),'changed calls')
    actual=array('I')
    for row in (folder/'stim.txt').read_text().splitlines():
        count,word=row.split()
        actual.extend(array('I',[int(word,16)])*int(count))
    require(actual==b.stim,'changed stimulus')
    pairs=json.loads((folder/'expected.json').read_bytes())
    require(pairs['windows']==rows and pairs['costs']==costs,'changed predictions')
    receive(folder,trace)
    pins=array('I',(int(line,16) for line in trace.read_bytes().splitlines()))
    cursor=0;signals=[]
    for r in rows:
        at=r['at']
        require(all((v&0xfeffff)==0xf20000 for v in pins[cursor:at]),'nonidle between jobs')
        cursor=at+SPAN
        win=pins[at:cursor]
        require(all((v&0xeefeff)==0xe20000 for v in win),'unexpected driver',r['id'])
        active=bytes((v>>8)&1 for v in win)
        signals.append(active)
        peer=bytes(v>>20&1 for v in win)
        if r['paired']:oracle.beacon(r['tag'],peer)
        else:require(all(peer),'B active in isolated control')
    require(all((v&0xfeffff)==0xf20000 for v in pins[cursor:]),'unreleased')
    result=evaluate(rows,signals)
    require(pairs['trials']==result,'model result changed')
    print('trial,sample,wire_hex,gap_ticks,max_edge_error_ticks,end_model,host_byte,fault,model_issues')
    for r in result:print(*r,sep=',')
    for i in [0,6]:
        alt=bytearray(signals[i]);alt[30000]^=1
        try:oracle.decode(locked()[i],alt)
        except ValueError:pass
        else:raise ValueError('line mutation accepted')
    changed=list(signals)
    changed[-1]=bytes(SPAN)
    try:evaluate(rows,changed)
    except ValueError:pass
    else:raise ValueError('concurrent deletion accepted')
    print('PASS',len(pins),'ticks, 15 isolated + 15 concurrent, 390 UART bytes, 3 trace mutations rejected',costs)
if __name__=='__main__':
    if not __debug__:raise SystemExit('Assertions required')
    if sys.argv[1]=='make':make(Path(sys.argv[2]))
    elif sys.argv[1]=='check':check(*map(Path,sys.argv[2:]))
    else:raise SystemExit('make NEW_DIR or check DIR TRACE')
