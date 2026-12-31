"""Compare two assembled one-byte D5 implementations in an instruction model."""
import struct,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import atlas_asm as a

if not __debug__:raise SystemExit('enable assertions')
def src(use):
    out='.lane A\n'
    if use:
        out+='LDX 213\nPOLY_HI_X\nX_PAYLOAD\n'
        for n in reversed(range(8)):out+=f'CRCP {n}\n'
        out+='X_CRC_HI\n'
    else:
        for n in reversed(range(8)):
            out+=f'''X_PAYLOAD
ANDI {1<<n}
JXZ ZERO{n}
X_CRC_LO
XORI 128
JMP TEST{n}
ZERO{n}:
X_CRC_LO
TEST{n}:
ANDI 128
JXZ NEXT{n}
X_PAYLOAD
CRC8 {n}
X_CRC_LO
XORI 210
CRC_LO_X
JMP END{n}
NEXT{n}:
X_PAYLOAD
CRC8 {n}
END{n}:
'''
        out+='X_CRC_LO\n'
    return out+'RX_X\nHALT\n'+''.join(f'.lane {key}\nHALT\n' for key in 'BCDEF')
def reference(b):
    v=b<<8
    for i in reversed(range(8)):
        if v>>(i+8):v^=469<<i
    return v
def execute(words,byte):
    t=1;pc=crc=x=poly=0
    while t<256:
        w=words[pc];pc+=1;t+=1
        if w==0:return t,result
        elif w==0xc015:x=byte
        elif w==0xc013:result=x
        elif w>>8==0xc1:x=w&255
        elif w>>8==0xc2:x^=w&255
        elif w>>8==0xc3:x&=w&255
        elif w==0xc603:x=crc&255
        elif w==0xc604:x=crc>>8
        elif w==0xc601:crc=crc&0xff00|x
        elif w==0xc607:poly=x<<8
        elif w>>8 in (0xb1,0xb4):
            if w>>8==0xb1 or x==0:pc=w&255;t+=1
        elif w>>3==0xc610>>3:crc=((crc<<1)&255)^((crc>>7^(x>>(w&7))&1)*7)
        elif w>>3==0xc608>>3:crc=((crc<<1)&65535)^((crc>>15^(x>>(w&7))&1)*poly)
        else:raise ValueError(hex(w))
    raise RuntimeError('runaway')
for v,name in enumerate(['CRC8 with correction','CRCP']):
    blob,meta=a.compile_source(src(v))
    words=struct.unpack('>256H',blob[6:518])
    ticks=[]
    for val in range(256):
        t,res=execute(words,val)
        assert res==reference(val),(val,res,reference(val))
        ticks.append(t)
    report=meta['banks']['A']['entries'][0]
    assert min(ticks)>=report['path_min'] and max(ticks)<=report['path_max']
    n=sum(k!=65535 for k in words)
    assert (n,min(ticks),max(ticks))==[(139,84,126),(14,15,15)][v]
    print(name,n,'words',min(ticks),max(ticks),'busy clocks, all 256 input bytes correct')
