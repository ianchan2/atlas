"""Independent interpreter of the particular A bank. Inputs relative to START.
Assumes one payload, default pin map, no deadline, no concurrency effects.
No assembler, scheduler, RTL, archived outputs or packet knowledge.
"""
from struct import unpack

def simulate(image, sample, incoming):
    assert image[:6]==bytes.fromhex('6ad811111100')
    words=unpack('>256H',image[6:518])
    pc=tx=rx=x=crc=poly=0
    stack=loop=None
    t=2
    changes=[]
    line=1
    steps=0
    def drive(value):
        nonlocal line
        if line!=value:changes.append(t)
        line=value
    def sense():
        return incoming[t-3] if 3<=t<len(incoming)+3 else 1
    def finish(value,err=0):
        drive(1)
        return dict(end=t,steps=steps,byte=value,error=err,edges=changes)
    while t<=65535:
        w=words[pc];op=w>>12;v=w&255;b=w>>8&1
        n=v+1;advance=1;dest=pc+1;steps+=1
        if not w:return finish(rx)
        if op in (1,2,3,4,5):
            assert (w>>9)&7==3,'only UIO0 is used'
            advance=n
            if op==1:drive(b)
            elif op==2:
                drive((tx&1) if b else tx>>7)
                tx=(tx>>1) if b else (tx<<1)&255
            elif op==3:rx=(rx>>1|sense()<<7) if b else ((rx<<1)|sense())&255
            elif op==4:
                if sense()!=b:return finish(2,2)
            else:
                limit=t+n*64
                while t<limit and sense()!=b:t+=1
                if t==limit:return finish(1,1)
                advance=1
        elif op==6:advance=(w&4095)+1
        elif w>>8==0x70:tx=v
        elif op==8:
            if loop is None:loop=(v,pc,(w>>8)&15)
            assert loop[:2]==(v,pc)
            if loop[2]:
                dest=v;advance=2;loop=(v,pc,loop[2]-1)
            else:loop=None
        elif op==9:
            assert stack is None
            stack=pc+1;dest=v;advance=2
        elif w==0xa000:
            assert stack is not None
            dest,stack=stack,None;advance=2
        elif op==11:
            if (rx&1,True,True,rx==0,x==0)[w>>8&15]:
                dest=v;advance=2
                if loop and not loop[0]<=dest<=loop[1]:loop=None
        elif w==0xc000:tx=sample
        elif w==0xc010:tx=rx
        elif w==0xc011:tx=x
        elif w==0xc012:x=rx
        elif w==0xc013:rx=x
        elif w==0xc014:x^=rx
        elif w==0xc015:x=sample
        elif w>>8==0xc1:x=v
        elif w>>8==0xc2:x^=v
        elif w>>8==0xc3:x&=v
        elif w>>8==0xc4:x=(x+v)&255
        elif w==0xc600:crc=poly=0
        elif w==0xc601:crc=crc&65280|x
        elif w==0xc602:crc=x<<8|crc&255
        elif w==0xc603:x=crc&255
        elif w==0xc604:x=crc>>8
        elif w==0xc606:poly=poly&65280|x
        elif w==0xc607:poly=x<<8|poly&255
        elif w>>8==0xc6 and 8<=v<=31:
            size=8 if 16<=v<24 else 16
            coeff=poly if v<16 else (7 if v<24 else 0x1021)
            crc=((crc<<1)&((1<<size)-1))^(coeff if ((crc>>(size-1))^(x>>(v&7)))&1 else 0)
        else:raise ValueError(('outside model subset',pc,hex(w)))
        t+=advance;pc=dest
    raise ValueError('outside allowed duration')
