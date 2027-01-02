# SPDX-License-Identifier: Apache-2.0
"""Reduce the paired rate capture to transitions. Use actual UIO5 enable."""
import gzip
import json
from pathlib import Path
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'test/pace'))
import case


def rows():
    with tempfile.TemporaryDirectory() as td:
        folder=Path(td)
        events,size=case.schedule(folder,case.SEED)
        stim=[]
        for line in (folder/'stim.txt').read_text().splitlines():
            n,v=line.split()
            stim.extend([int(v,16)]*int(n))
    raw=gzip.decompress((case.HERE/'pins.hex.gz').read_bytes())
    samples=[int(x,16) for x in raw.splitlines()]
    case.check(samples,case.expected(events,size))
    assert len(stim)==size
    def transitions(signal,bit,at,inv):
        high=1
        changes=[]
        for tick in range(at-1400,at+1080):
            level=bool(signal[tick]&bit)^inv
            if level!=high:
                changes.append(tick-at)
                high=level
        assert high
        return changes
    for n in range(36):
        ports=[]
        for i,t,w,v in events[6*n:6*n+6]:
            at=t+12*w
            rx=transitions(stim,1<<(11,13,15,14,1,3)[i],at,False)
            tx=transitions(samples,case.LINES[i],at,i==5)
            assert rx[0]==-12*w and tx[0]==0
            bits=''.join(str(int(not sum(x<=int((k+1.5)*w) for x in tx)%2)) for k in range(8))
            byte=int(bits if i%2 else bits[::-1],2)
            assert byte==v^(53+29*i)
            ports.append([w,f'{v:02X}',f'{byte:02X}',rx,tx])
        yield [at,ports]


def picture(at,ports):
    x=lambda t: round(607+t*.32,2)
    lines=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 442" role="img">',
           f'<title>Six transponders begin replying at clock {at}</title>',
           '<rect width="1000" height="442" fill="#112e41" rx="12"/>',
           '<g fill="#effaf4" font-family="system-ui,sans-serif" font-size="18">',
           '<text x="22" y="36" font-size="21" font-weight="600">Six independent bit rates</text>',
           '<text x="409" y="36" fill="#69dac5">Input</text>',
           f'<text x="619" y="36" fill="#ffbc70">Reply at tick {at}</text>',
           '<path d="M607 51V417" stroke="#ffbc70" stroke-dasharray="4 4"/>']
    for i,(w,a,b,rx,tx) in enumerate(ports):
        y=76+i*60
        lines += [f'<text x="22" y="{y+13}" font-weight="600">{"ABCDEF"[i]}</text>',
                  f'<text x="57" y="{y+13}" font-size="16" fill="#c4dce4">{w} clk/bit</text>',
                  f'<path d="M151 {y+32}H965" stroke="#284757"/>']
        for begin,end,edges,color in [(-1400,0,rx,'#69dac5'),(0,1080,tx,'#ffbc70')]:
            path=f'M{x(begin)} {y}'+''.join(f'H{x(t)}v{20 if j%2==0 else -20}' for j,t in enumerate(edges))+f'H{x(end)}'
            lines.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2.4"/>')
    return '\n'.join(lines+['</g></svg>'])+'\n'


if __name__=='__main__':
    data=list(rows())
    svg=picture(*data[24])
    if '--svg' in sys.argv:
        sys.stdout.write(svg)
    else:
        assert svg==(root/'docs/rates.svg').read_text()
        print(json.dumps(data,separators=(',',':')))
