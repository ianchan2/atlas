# SPDX-License-Identifier: Apache-2.0
"""Optional external check. Supply reviewed, pinned pd.py files offline."""
import hashlib
import json
from pathlib import Path
import sys
from types import ModuleType

HERE=Path(__file__).resolve().parent
DIGEST={'caliper':'85eb629656922679c4ca048a9b97530cadd57f526fdd1b0fbf3d199d162310af',
        'am230x':'a33268464d84d6e172e3c6052e3390158de1aacdafb55ccda6aee8777d4f8406'}


class End(Exception):
    pass


def decoder(name, folder):
    code=(folder/(name+'.py')).read_bytes()
    if hashlib.sha256(code).hexdigest()!=DIGEST[name]:
        raise ValueError('unexpected upstream decoder bytes')
    # Minimal libsigrokdecode host for an isolated sequence of digital edges.
    api=sys.modules['sigrokdecode']=ModuleType('sigrokdecode')
    api.Decoder=object
    api.OUTPUT_ANN=1
    api.SRD_CONF_SAMPLERATE=2
    helpmod=sys.modules['common.srdhelper']=ModuleType('common.srdhelper')
    helpmod.bitpack=lambda xs:sum(b<<i for i,b in enumerate(xs))
    scope={'__name__':name}
    exec(compile(code,name+'/pd.py','exec'),scope)
    return scope['Decoder']


def annotations(cls,row):
    d=cls()
    d.options={option['id']:option['default'] for option in d.options}
    if '/dht11/' in row['file']:
        d.options['device']='dht11'
    out=[]
    d.register=lambda k:k
    d.put=lambda start,end,what,value:out.append(value)
    d.metadata(2,row['hz'])
    d.start()
    elapsed=0
    old=1 if cls.id=='am230x' else 0
    transitions=[]
    for value,count in row['runs']:
        if (value^old)&1:
            transitions.append((elapsed,value))
        elapsed+=count
        old=value
    it=iter(transitions)
    def wait(condition):
        rule=condition[0] if isinstance(condition,list) else condition
        for pos,val in it:
            if val&1==int(rule[0]=='r'):
                d.samplenum=pos
                d.matched=[True,False]
                return (val&1,val>>1)
        raise End
    d.wait=wait
    try:
        d.decode()
    except End:
        return out


def report(folder):
    models={name:decoder(name,folder) for name in DIGEST}
    records={}
    for row in json.loads((HERE/'windows.json').read_bytes()):
        path=row['file']
        name=path.split('/')[0]
        if 'runs' not in row:
            records[path]='no excerpt'
            continue
        a=annotations(models[name],row)
        if name=='caliper':
            records[path]=next(text[0] for idx,text in a if idx==0)
        else:
            data=bytes(int(text[1],16) for idx,text in a if idx==4)
            records[path]=data.hex() if len(data)==5 else 'incomplete'
    return records


if __name__=='__main__':
    print(json.dumps(report(Path(sys.argv[1])), indent=2,sort_keys=True))
