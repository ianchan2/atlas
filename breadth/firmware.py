"""Small cycle model for the dedicated digital pins used in the anthology.

The chip remains the authority. This model is only an early check on timing.
The serial loader, queues, analog interface, memory and controller are outside it.
"""
import importlib.util
import re
import sys
from pathlib import Path

HOME = Path(__file__).resolve().parent
TOOLS = HOME.parent / 'tools'
if not TOOLS.is_dir():
    TOOLS = HOME.parents[1] / "atlas-r5" / 'tools'
sys.path.insert(0, str(TOOLS))
import atlas_asm as asm

def require(value, reason):
    if not value:
        raise ValueError(reason)

def programs(paths=()):
    result = []
    for p in paths or sorted((HOME / 'cards').glob('*.py')):
        handle = importlib.util.spec_from_file_location(Path(p).stem, p)
        card = importlib.util.module_from_spec(handle)
        handle.loader.exec_module(card)
        if Path(p).stem in ('field_signals','ic_interfaces','legacy_io'):
            for c in card.CASES:c['later']=True
        result.extend(card.CASES)
    names = [c['name'].casefold() for c in result]
    require(names and len(set(names)) == len(names), 'empty program list or duplicate names')
    for f in sorted((HOME/'partners').glob('*.py')):
        handle=importlib.util.spec_from_file_location(f.stem,f)
        mod=importlib.util.module_from_spec(handle)
        handle.loader.exec_module(mod)
        for c in result:
            before=c.get('listener')
            mod.attach(c)
            if before:require(before==c['listener'],'duplicate listener '+c['name'])
    for c in result:
        if 'listener' in c:
            c.setdefault('listen_expect',lambda t:t['tx'])
            c.setdefault('listen_scope','Recovers variable fields and any supplied parity. Fixed fields are checked separately by the pin decoder.')
            got=[c['listen_expect'](t) for t in c['trials']]
            require(all(isinstance(v,bytes) and 1<=len(v)==len(got[0])<=8 for v in got),'listener return width '+c['name'])
            require(len(set(got))>1,'unchanging receiver '+c['name'])
    return result

def source(c, lane='A'):
    m = dict(OUT=asm.PADS[lane][1][0], IN=asm.PADS[lane][0][0])
    if c.get('wide'):
        require(lane=='A', 'The clocked example needs lane A')
        m.update(CLK='UO2', AUX='UO3')
    return re.sub(r'\b(OUT|IN|CLK|AUX)\b', lambda a:m[a[1]], c['asm'])

def image(assignments):
    banks = []
    for lane in 'ABCDEF':
        c = assignments.get(lane)
        if c:
            banks.extend([f".lane {lane} {len(c['trials'][0]['tx'])}", source(c,lane)])
        else:
            banks.extend([f'.lane {lane}', 'HALT'])
    text='\n'.join(banks)+'\n'
    return text,asm.assemble(text)

def drive(t):
    inputs = bytearray([1])*t['ticks']
    previous = -1
    for index,value in t.get('input',[]):
        require(previous<index<len(inputs) and value in (0,1), 'bad input schedule')
        inputs[index:]=bytes([value])*(len(inputs)-index)
        previous=index
    return inputs

def predict(c, t, mem):
    program = [int.from_bytes(mem[i:i+2],'big') for i in range(6,518,2)]
    values = t['tx']
    cursor = pc = tx = x = rx = stamp = 0
    samples,received = bytearray(),bytearray()
    inputs = bytearray([1,1])+drive(t)+bytearray([1])*8
    levels = 1
    remaining = {}
    crc=poly=line=0
    link = None
    while True:
        k=len(samples)
        require(k<65534 and pc<256, f'watchdog or overflow pc={pc} t={k}')
        instr,*a = asm.decode(program[pc])
        pc += 1
        dt=1
        take=False
        if instr=='HALT':
            received.append(rx)
            require(cursor+1==len(values),'wrong queue width')
            break
        if instr in ('PIN','SEND'):
            out,v,dt=a
            if instr=='SEND':
                if v: v,tx=tx&1,tx>>1
                else: v,tx=tx>>7,(tx<<1)&255
            levels=(levels&~(1<<out))|(v<<out)
        elif instr=='MASK':
            group,mask,bits,dt=a
            require(group==0,'only UO supported')
            levels=(levels & ~mask)|bits
        elif instr=='TAKE':
            p,lsb,dt=a
            require(p==0,'one input only')
            rx=(rx>>1)|(inputs[k]<<7) if lsb else ((rx<<1)&255)|inputs[k]
        elif instr in ('TEST','WAIT','CAP'):
            p,v=a[:2]
            require(p==0,'one input only')
            if instr=='TEST':
                require(inputs[k]==v,'input test fault')
                dt=a[2]
            else:
                edge=instr=='CAP' and a[3]
                while k+dt-1<len(inputs) and (inputs[k+dt-1]!=v or
                        edge and inputs[k+dt-2]==v):
                    dt+=1
                require(dt<=64*a[-1] and k+dt<=len(inputs),'poll timeout')
                if instr=='CAP':rx=((rx<<1)|inputs[k+dt-1])&255
        elif instr=='DELAY':dt=a[0]
        elif instr=='BYTE':tx=a[0]
        elif instr=='PAYLOAD':tx=values[cursor]
        elif instr=='NEXT':
            received.append(rx)
            rx=0
            cursor+=1
        elif instr=='X_PAYLOAD':x=values[cursor]
        elif instr=='RX_X':rx=x
        elif instr=='TX_X':tx=x
        elif instr=='TX_RX':tx=rx
        elif instr=='X_RX':x=rx
        elif instr=='X_XOR_RX':x^=rx
        elif instr=='RESET_CODEC':crc=poly=line=0
        elif instr=='LINE_X':line=x&1
        elif instr=='NRZI':
            line^=1^((x>>a[0])&1)
            tx=line<<7
            rx=0
        elif instr=='MANCHESTER':
            line=1^((x>>a[0])&1)
            tx=((line^1)<<7)|(line<<6)
            rx=1
        elif instr=='POLY_HI_X':poly=(poly&255)|(x<<8)
        elif instr=='POLY_LO_X':poly=(poly&0xff00)|x
        elif instr=='CRC_HI_X':crc=(crc&255)|(x<<8)
        elif instr=='CRC_LO_X':crc=(crc&0xff00)|x
        elif instr=='X_CRC_HI':x=crc>>8
        elif instr=='X_CRC_LO':x=crc&255
        elif instr=='CRCP':
            feedback=(crc>>15)^((x>>a[0])&1)
            crc=((crc<<1)&65535)^(poly if feedback else 0)
        elif instr=='STAMP': stamp=k+1
        elif instr=='X_TLO':x=stamp&255
        elif instr=='X_THI':x=stamp>>8
        elif instr=='LDX':x=a[0]
        elif instr=='ADDI':x=(x+a[0])&255
        elif instr=='XORI':x^=a[0]
        elif instr=='ANDI':x&=a[0]
        elif instr=='CALL':
            link=pc
            pc,dt=a[0],2
        elif instr=='RET':
            pc,link,dt=link,None,2
        elif instr=='LOOP':
            r=remaining.pop(pc,a[0]-1)
            if r:
                remaining[pc]=r-1
                pc,dt=a[1],2
        elif instr in asm.BRANCH:
            take={'J1':rx&1,'JMP':1,'JLAST':cursor+1==len(values),'JRXZ':not rx,'JXZ':not x}[instr]
            if take:pc,dt=a[0],2
        else:raise ValueError('outside reference subset '+instr)
        samples.extend(bytes([levels])*dt)
    require(len(samples)<=t['ticks'],f"operation longer than capture {len(samples)} > {t['ticks']}")
    require(bytes(received)==t.get('rx',bytes(len(values))),('result',received))
    samples.extend(b'\1'*(t['ticks']-len(samples)))
    return tuple(bytes((v>>i)&1 for v in samples) if not i or c.get('wide') else None for i in range(3))

def read_lines(c,lines):
    # At completion all dedicated pins in the observation return to idle.
    for line,idle in zip(lines,(1,0,0)):
        if line is not None:
            require(line[-1]==idle,'wrong idle level')
    return c['decode'](*lines)

def inspect(c,t,lines):
    result=read_lines(c,lines)
    require(type(result)==bytes and result==t['expected'],('message',result,t['expected']))
    name,i=t['damage']
    j=('out','clk','aux').index(name)
    req=lines[j]
    require(req is not None and 0<=i<len(req),'mutation index')
    bad=list(lines)
    bad[j]=req[:i]+bytes([1-req[i]])+req[i+1:]
    try: mutant=read_lines(c,bad)
    except ValueError: return 'rejected'
    require(mutant!=result,'mutation not detected')
    return 'changed'

def check(c):
    text,mem=image({'A':c})
    trials=c['trials']
    require(c['url'].startswith('https://') or c['url'].startswith('http://'),'source required')
    require(c['scope'] and c['family'] and isinstance(c['clock'],int) and 1<=c['clock']<=90,'metadata')
    require(len({t['expected'] for t in trials})>=2,'two distinct messages required')
    for t in trials:
        require(0<t['ticks']<=65500 and len(t['tx'])==len(trials[0]['tx']),'trial limits')
        inspect(c,t,predict(c,t,mem))
    return len(trials)

if __name__=='__main__':
    errors=0
    for card in programs(sys.argv[1:]):
        try: print(card['name'], check(card), 'model checks passed')
        except Exception as e:
            errors+=1
            print('ERROR',card['name'],str(e)[:280],file=sys.stderr)
    sys.exit(int(errors>0))
