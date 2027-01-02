# SPDX-License-Identifier: Apache-2.0
"""Reconstruct compact digital excerpts. Inputs are supplied offline."""
from collections import Counter
from pathlib import Path
from hashlib import sha256
from itertools import groupby
from zipfile import ZipFile
import re, json, sys

REV = '0ad13477abc959d37fc9a5acbd23901c371c9c76'


def signal(path):
    with ZipFile(path) as z:
        meta=z.read('metadata').decode()
        rate,unit=re.search(r'samplerate=(\d+) (kHz|MHz)',meta).groups()
        hz=int(rate)*(1000 if unit=='kHz' else 1000000)
        assert 'unitsize=1' in meta
        probes={label:int(pin)-1 for pin,label in re.findall(r'probe(\d+)=(\w+)',meta)}
        key=['CLK','DATA'] if 'CLK' in probes else ['SDA' if 'SDA' in probes else 'RHT_IO']
        table=bytes(sum(((a>>probes[label])&1)<<i for i,label in enumerate(key)) for a in range(256))
        # Only the first complete transaction is needed. Stop once there
        # is a 24-edge group or a complete 40-cell sensor reply.
        buf=bytearray()
        for i in range(1,len(z.namelist())-1):
            buf.extend(z.read('logic-1-'+str(i)).translate(table))
            result=first(buf,hz,len(key))
            if result:
                return result
        return None


def first(buf,hz,wires):
    clock=buf if wires==1 else buf.translate(bytes(i&1 for i in range(256)))
    if wires==2:
        times=[m.start()+1 for m in re.finditer(b'\0\1',clock)]
        groups=[]
        for t in times:
            if not groups or t-groups[-1][-1]>hz//100:
                groups.append([])
            groups[-1].append(t)
        for g in groups:
            if len(g)==24 and g[0]>=100 and len(buf)>g[-1]+100:
                return hz,g[0]-100,bytes(buf[g[0]-100:g[-1]+100])
    else:
        pulses=list(re.finditer(b'\0+',clock))
        for i,pulse in enumerate(pulses[:-42]):
            # A controller request, a response low, 40 cells and trailer.
            end=pulses[i+42].end()
            if (pulse.end()-pulse.start())*1000000>=400*hz and (end-pulse.end())*1000000<=5500*hz and end<len(buf):
                return hz,pulse.start(),bytes(buf[pulse.start():end+1])


def rows(root):
    for family,n in [('am230x',30),('caliper',14)]:
        paths=sorted((root/family).rglob('*.sr'))
        assert len(paths)==n
        for path in paths:
            row=dict(file=path.relative_to(root).as_posix(),sha256=sha256(path.read_bytes()).hexdigest())
            data=signal(path)
            if data:
                hz,start,buf=data
                row.update(hz=hz,first=start,runs=[[k,len(list(g))] for k,g in groupby(buf)])
            yield row


if __name__=='__main__':
    print(json.dumps(list(rows(Path(sys.argv[1]))),separators=(',',':')))
