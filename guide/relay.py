# SPDX-License-Identifier: Apache-2.0
"""Reconstruct every transmitted byte, start and line transition from the two-chip pins."""
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parents[1]/'test/ring'
sys.path.insert(0,str(HERE))
import validate as v


def packets(name):
    receipt=json.loads((HERE/'receipt.json').read_bytes())[name]
    frames={}
    for side,label in enumerate(('left','right')):
        raw=gzip.decompress((HERE/f'{name}-{label}.hex.gz').read_bytes())
        assert sha256(raw).hexdigest()==receipt[label]['trace']
        outputs,enables=v.read(raw,side)
        period,offset,width=v.CLOCK[side]
        for kind in v.ROUTE:
            mask=1<<v.PINS[kind][1]
            for start,value in v.decode(side,kind,outputs,enables):
                launch=offset+period//2+start*period
                edges=[t for t in range(24*width) if (enables[start+t]^enables[start+t-1])&mask]
                assert len(edges)%2==0
                frames[side,kind,start]=[start,launch,side,kind,width,value,edges]
    runs=[]
    for ns,side,length in zip((4050000,4050000,8550000,8800000),(0,1,0,0),receipt['hops']):
        rows=[]
        tick=ns*1000//v.CLOCK[side][0]
        for i in range(length):
            kind=v.ROUTE[i%3]
            start=tick+v.latency(side,kind)
            rows.append(frames.pop((side,kind,start)))
            tick=v.arrival(side,start)
            side=1-side
        runs.append(rows)
    assert not frames
    return runs


def graphic(rows):
    # A short route through the six transmitters after the damaged input.
    assert [r[5] for r in rows]==[34,71,108,145,182,219]
    svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 410" role="img">',
         '<title>After recovery each transmitter adds 37. Six hops from FD to DB before the next addition reaches zero.</title>',
         '<rect width="900" height="410" rx="16" fill="#102c40"/>',
         '<g font-family="system-ui,sans-serif" fill="#f1f7f5">',
         '<text x="28" y="36" font-size="21" font-weight="600">One byte through two chips</text>',
         '<text x="872" y="36" text-anchor="end" font-size="16" fill="#bfdbdf">Last injection · FD hex</text>']
    for i,(start,t,side,kind,w,value,edges) in enumerate(rows):
        y=82+50*i
        col=['#81e6ce','#ffbf7d'][side]
        label=['Left','Right'][side]+' · '+['A → B','C → D','F → E'][i%3]
        svg.append(f'<text x="28" y="{y}" font-size="17" fill="{col}">{label}</text>')
        svg.append(f'<text x="175" y="{y}" font-size="16">{["UART","Pulse width","Manchester"][i%3]}</text>')
        svg.append(f'<text x="321" y="{y}" fill="{col}" font-weight="600" font-family="monospace" font-size="20">{value:02X}</text>')
        path=f'M378 {y-15}'+''.join(f'H{378+round(20*edge/w,3)}v{19 if j%2==0 else -19}' for j,edge in enumerate(edges))+'H858'
        svg.append(f'<path d="{path}" fill="none" stroke="{col}" stroke-width="2.3"/>')
        svg.append(f'<path d="M28 {y+18}H872" stroke="#254859"/>')
    svg.append('<text x="28" y="386" font-size="16" fill="#bdd9e0">Rows start at each strobe. The data wire carries the byte and its complement.</text></g></svg>')
    return '\n'.join(svg)+'\n'


if __name__=='__main__':
    fault=packets('flip')
    clear=packets('clean')
    assert fault[:2]==clear[:2] and fault[3]==clear[3] and fault[2]==clear[2][:1]
    drawing=graphic(fault[-1])
    if '--svg' in sys.argv:
        sys.stdout.write(drawing)
    else:
        assert drawing==(HERE.parents[1]/'docs/relay.svg').read_text()
        print(json.dumps([*fault,clear[2]],separators=(',',':')))
