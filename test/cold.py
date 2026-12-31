"""Cold-load witness. All observations use the external pins."""
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'examples'),str(ROOT/'tools')]
import peers
import atlas_host as host
import atlas_asm as asm

def require(ok,why):
    if not ok:raise ValueError(why)

def program(mask):
    src=[f'.lane {n}\nHALT' for n in 'ABCDE']+['.lane F 1']
    if mask:src+=['PLOAD 3','RX_X','X_PAYLOAD','X_XOR_RX',f'XORI {mask}']
    else:src+=['X_PAYLOAD']
    width=6 if mask else 4
    src+=['RX_X','TX_X',f'PIN UIO3 LOW {width}']
    src+=[f'SEND UIO5 MSB {width}']*8
    src+=['PIN UIO5 HIGH 1','PIN UIO3 HIGH 1','HALT' if mask else 'PSTORE 3']
    return '\n'.join(src)+'\n'

class Cold(peers.Run):
    def build(self,identity):
        # Bind the second program to the selected netlist after compilation.
        self.mask=128|(int(identity[0:2],16)&127)
        self.programs=[program(0),program(self.mask)]
        self.blocked=[]
        self.expected=[]
        for index,text in enumerate(self.programs):
            data=asm.assemble(text)
            stream=peers.bits(host.boot_stream(data))
            if index:
                self.put(16,ctrl=0x50000)
                self.put(16)
                # A command from the old session must not have an effect.
                _,fail=self.wire(host.transaction(5,tx=0x96).bits())
                self.blocked.append(fail)
                self.put(16,ctrl=0x60000)
                self.put(16)
                # A full image and complement but the last tag bit is missing.
                _,fail=self.wire(stream[:-1])
                self.blocked.append(fail)
                self.put(500)
            self.put(16,ctrl=0x40000)
            self.put(16)
            self.phase=0
            first,ack=self.wire(stream)
            self.echo.append((first+len(data)*32,peers.bits(data),ack))
            self.put(200)
            self.command(5,2,1)
            self.command(5,0,0x96,rw=2,ext=0,expected=0x800)
            self.put(200)
            _,step=self.command(5,2,2)
            result=0x96^(self.mask if index else 0)
            self.expected.append((step+(9 if index else 5),6 if index else 4,result))
            self.put(100)
            self.command(5,0,0,ext=0,rw=1,expected=0xc00|(result<<1))
        self.put(20,ctrl=0x50000)
        return self
    def verify(self,samples):
        require(len(samples)==len(self.inputs),'lost sample')
        self.check_host(samples)
        for a in self.blocked:
            require(not any((x>>16)&1 for x in samples[a:a+4]),'unexpected ACK')
        want=[peers.IDLE]*len(samples)
        for start,width,result in self.expected:
            for t in range(9*width+1):
                want[start+t]|=1<<11
                if width<=t<9*width and not result&(128>>(t//width-1)):
                    want[start+t]|=1<<13
        for i,(a,b) in enumerate(zip(samples,want)):
            if a&peers.PINS!=b:raise ValueError(('pin change',i,hex(a),hex(b)))
    def check(self,samples):
        self.verify(samples)
        begin,width,_=self.expected[-1]
        tests=[(self.blocked[0],16),(self.blocked[1],16),(self.blocked[1]+100,13),(begin+width+1,13),(begin-1,11)]
        for t,b in tests:
            samples[t]^=1<<b
            try:self.verify(samples)
            except ValueError:pass
            else:raise ValueError(('escaped',t,b))
            finally:samples[t]^=1<<b
        print(json.dumps(dict(clocks=len(samples),mask=self.mask,
            frame_start_width_byte=self.expected,rejected_close=self.blocked,mutations=len(tests))))
