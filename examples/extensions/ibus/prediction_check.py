"""Check the timing predictions recorded before simulation against the binary interpreter.
Supplementary arithmetic sweep. The only wrapper vectors are the 15 locked polls.
"""
import sys,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from case import build,locked,signal,machine,oracle
if not __debug__:raise ValueError('enable assertions')

def prediction(row,decision):
    p,q=row['bit_ticks']
    starts=[row['start']+(k*10*p+q//2)//q for k in range(4)]
    response=oracle.request(row)
    if not response:
        j,delay,fault={
            'wrong-size':(0,4956,0),'wrong-address':(1,4963,0),'unknown':(1,4963,0),
            'bad-sum-low':(2,4957,0),'bad-sum-high':(3,4958,0),
            'stop-mid':(1,4948,2),'stop-final':(3,4948,2),'cut':(2,6236,1)
        }[row['id']]
        assert decision['end']==starts[j]+3+delay
        assert decision['byte']==decision['error']==fault and decision['edges']==[]
        return
    start=starts[3]+11208
    cmd=response[1]
    assert decision['byte']==cmd and not decision['error']
    assert decision['end']==start+{0x81:20833,0x91:31251,0xa1:31252}[cmd]
    line=1;edges=[]
    for j,d in enumerate(response):
        t=start+j*5209+int(j==5 and cmd==0xa1)
        for k,lev in enumerate([0]+[(d>>i)&1 for i in range(8)]+[1]):
            if lev!=line:edges.append(t+min(521*k,4688))
            line=lev
    assert edges==decision['edges']
    assert max(abs(6*(time-start)-round(6*(time-start)/3125)*3125) for time in edges)<36

def main():
    _,rows,image,_,_=build()
    for i,s in enumerate(locked()):prediction(s,rows[i]['model'])
    print('All 15 predictions agree with the independent instruction model.')
    count=0;max_tick=0
    for p,q in [(3125,6),(3125*99,600),(3125*101,600)]:
        for launch in [160,1200]:
            s=dict(locked()[2],start=launch,bit_ticks=[p,q])
            data=signal(s)
            for sample in range(256):
                d=machine.simulate(image,sample,data)
                prediction(dict(s,sample=sample),d)
                max_tick=max(max_tick,d['end'])
                count+=1
    print('Supplemental model only',count,'measurements, latest end tick',max_tick)
if __name__=='__main__':main()
