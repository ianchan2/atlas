"""USB low-speed IN token. The host sends the 11 address/endpoint bits.

The lane calculates CRC5 and emits NRZI at one symbol per 60 core cycles.
UO1 is J=1/K=0. UO2 is a separate SE0 request to the line interface.
This example stops at the interface. It neither requests nor drives a bus.
"""
def program():
    code=['RESET_CODEC','LDX 40','POLY_HI_X','LDX 248','CRC_HI_X','X_PAYLOAD']
    code += [f'CRCP {i}' for i in range(8)]
    j=1
    for i in range(16):
        j ^= 1 ^ ((0x6980>>i)&1)
        code.append(f"PIN OUT {('LOW','HIGH')[j]} {60 if i<15 else 39}")
    code.extend([f'LDX {j}', 'LINE_X', 'LDX 6', 'RX_X'])
    for i in range(16):
        if i==8:
            code.extend(['NEXT','RX_X','X_PAYLOAD','CRCP 0','CRCP 1','CRCP 2'])
        elif i<11:
            code.extend(['DELAY 5','X_PAYLOAD'])
        else:
            code.extend(['DELAY 4','X_CRC_HI','XORI 255'])
        k = i%8 if i<11 else 18-i
        code.extend([f'ANDI {1<<k}','CALL bit'])
    code.extend(['DELAY 17','MASK UO 3 2 1','DELAY 119','MASK UO 3 1 1',
                 'X_CRC_HI','RX_X','DELAY 57','HALT'])
    # RX holds distance to the next stuffed zero. All paths reach SEND
    # eight ticks after subroutine entry. A stuff extends the path by 60.
    code.extend(('bit:', 'JXZ zero','X_RX','ADDI 255','JXZ stuff',
                 'XORI 128','NRZI 7','XORI 128','RX_X','SEND OUT MSB 41','RET',
                 'zero:', 'LDX 6','NRZI 7','RX_X','DELAY 3','SEND OUT MSB 41','RET',
                 'stuff:', 'LDX 134','NRZI 7','LDX 6','SEND OUT MSB 58','NRZI 7','RX_X',
                 'SEND OUT MSB 41','RET'))
    return '\n'.join(code)

def need(ok):
    if not ok: raise ValueError("malformed IN token")

def residue(bits):
    # Receiver runs a reflected, 5-bit, right-shifting recurrence.
    reg=31
    for bit in bits:
        reg=(reg>>1) ^ (20 if (reg^bit)&1 else 0)
    return reg

def decode(line, se0, unused):
    need(not any(unused))
    try:
        begin=line.index(0)
        end=se0.index(1)
    except ValueError:
        raise ValueError('no sync or EOP')
    need(end>begin and (end-begin)%60==0 and end+180<=len(line))
    need(se0[end:]==bytes([1])*120+bytes(len(se0)-end-120))
    need(line[end:]==bytes(120)+bytes([1])*(len(line)-end-120))
    prev=1
    run=0
    bits=[]
    for i in range(begin,end,60):
        need(line[i:i+60]==bytes([line[i]])*60)
        b=int(line[i]==prev)
        prev=line[i]
        if run==6:
            need(b==0)
            run=0
        else:
            bits.append(b)
            run=run+1 if b else 0
    need(run<6 and len(bits)==32)
    need(sum(x<<i for i,x in enumerate(bits[:16]))==0x6980)
    need(residue(bits[16:])==6)
    val=sum(b<<i for i,b in enumerate(bits[16:27]))
    return bytes([val&127,val>>7])

def trial(word):
    b=[(word>>i)&1 for i in range(11)]
    run=0
    for x in b[:8]:
        run=(run+1)%6 if x else 0
    crc=residue(b)
    raw=sum(((crc>>i)&1)<<(7-i) for i in range(5))
    return dict(tx=word.to_bytes(2,'little'),ticks=2400,
                rx=bytes([6-run,raw]),expected=bytes([word&127,word>>7]),damage=('out',1092))

CASES=[dict(name='USB low-speed IN token', family='Differential line coding', clock=90,
            wide=True,asm=program(),decode=decode,
            scope='A 1.5 Mbit/s IN token with CRC5, six-one stuffing, NRZI and separate SE0 control for an external driver. No PHY, device response or transaction scheduler.',
            url='https://www.usb.org/document-library/usb-20-specification',
            trials=[trial(n) for n in (0,1,0x33,0x8a,0x7f,0x2ff,0x40c,0x53f,0x7bf,0x7fb,0x7fd,0x7fe,0x7ff)])]
