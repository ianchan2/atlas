"""Six peripheral exercises. Tick zero is the first instruction.
IN is a scripted peer. OUT is idle high. Voltages and analog drivers are external.
"""


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def cell(pin, start, width):
    seq = pin[start:start + width]
    need(len(seq) == width and seq.count(seq[0]) == width, 'missing or split bit')
    return seq[0]


def card(name, family, url, clock, scope, code, decode, trials, wide=False):
    return dict(name=name, family=family, url=url, clock=clock, scope=scope,
                asm='\n'.join(code + ['HALT']) + '\n', wide=wide, decode=decode, trials=trials)


def odd_weight(v):
    return bin(v).count("1") % 2


def trace(changes):
    levels = []
    old = 1
    for tick, v in changes:
        if v != old:
            levels.append((tick, v))
            old = v
    return levels


def hp_loop():
    # CLK and AUX control the two polarities of the external pulse driver.
    neg = ['MASK UO 6 4 4', 'MASK UO 6 2 4']
    pos = ['MASK UO 6 2 4', 'MASK UO 6 4 4']
    p = ['DELAY 4'] + neg * 2 + ['MASK UO 6 0 8'] + neg + ['MASK UO 6 0 8']
    p += neg + ['MASK UO 6 0 4']
    for i in reversed(range(8)):
        p += ['X_PAYLOAD', f'ANDI {1<<i}', f'JXZ zero{i}', 'DELAY 1']
        p += pos + ['MASK UO 6 0 2', f'JMP done{i}', f'zero{i}:']
        p += neg + ['MASK UO 6 0 4', f'done{i}:']
    return p + ['DELAY 4']


def read_hp(out, clk, aux):
    need(all(out) and not any(clk[:4]+aux[:4]), 'idle')
    bits = []
    tick = 4
    for count in [4]+[2]*10:
        seq = [(cell(clk, t, 4), cell(aux, t, 4)) for t in range(tick, tick+4*count, 4)]
        need(seq[0] in ((1,0),(0,1)), 'missing polarity')
        need(seq == [seq[0], seq[0][::-1]] * (count//2), 'pulse pair')
        bits.append(seq[0][0])
        tick += 4*count
        need(not any(clk[tick:tick+8]+aux[tick:tick+8]), 'no return to zero')
        tick += 8
    need(bits[:3] == [0,0,0] and not any(clk[tick:]+aux[tick:]), 'wrong frame type')
    return bytes([sum(v<<(7-i) for i,v in enumerate(bits[3:]))])


def pcjr():
    # The envelope is active low here. A degree-one remainder computes
    # the complement of the odd parity bit for an eight-bit scan code.
    p = ['RESET_CODEC','LDX 128','POLY_HI_X','X_PAYLOAD','XORI 255',
         'PIN OUT LOW 220','PIN OUT HIGH 219']
    for bit in range(8):
        dwell = 217 if bit == 7 else 218
        p += [f'MANCHESTER {bit}', 'SEND OUT MSB 220', f'SEND OUT MSB {dwell}', f'CRCP {bit}']
    return p + ['X_CRC_HI','MANCHESTER 7','SEND OUT MSB 220','SEND OUT MSB 220',
                'PIN OUT HIGH 256','DELAY 4096','DELAY 488','RX_X']


def read_pcjr(out, clk, aux):
    start = out.find(b'\0')
    need(start >= 0, 'missing start')
    bits = []
    for i in range(10):
        j = start + i*440
        x,y = cell(out, j, 220), cell(out,j+220,220)
        need(x != y, 'missing phase change')
        bits.append(y)
    need(bits[0] and sum(bits[1:])%2 == 1, 'start or parity')
    need(len(out) >= start + 21*440 and all(out[start+4400:]), 'inter-frame quiet')
    return bytes([sum(v<<j for j,v in enumerate(bits[1:9]))])


def printer():
    # Invert the cable clock at the driver. Each low/high half takes 61 ticks.
    p = ['JMP packet']
    for label, take in [('write',False),('read',True)]:
        p += [label+':','PIN CLK HIGH 1','SEND OUT MSB 60']
        p += ['PIN CLK LOW 1','TAKE IN MSB 58'] if take else ['PIN CLK LOW 59']
        p += [f'LOOP 8 {label}','DELAY 1','RET']
    p += ['packet:']
    for n in [0x88,0x33,None,0,0,0,None,0]:
        p += ['PAYLOAD' if n is None else f'BYTE {n}', 'CALL write', 'DELAY 315']
    return p + ['BYTE 0','CALL read','DELAY 314','NEXT','BYTE 0','CALL read',
                'PIN OUT HIGH 100']


def printer_case(cmd, status):
    stream = [(5 + 1296*(8+n) + 122*j + 5, (v>>(7-j))&1)
              for n,v in enumerate([0x81,status]) for j in range(8)]
    return dict(tx=bytes([cmd,0]), ticks=13200,
                input=trace(stream + [(12600,1)]), rx=bytes([0x81,status]),
                expected=bytes([cmd]), damage=('clk',69))


def read_printer(out, clk, aux):
    need(not any(aux),'auxiliary output')
    starts = [i for i in range(1,len(clk)) if clk[i]>clk[i-1]]
    need(len(starts)==80 and clk.count(1)==80*61, 'extra or missing transfer')
    frame = []
    for i,t in enumerate(starts):
        need(cell(clk,t,61)==1 and cell(clk,t+61,61)==0, 'clock')
        if i:
            gap = t-starts[i-1]-122
            need(270<=gap<=5000 if i%8==0 else gap==0, 'spacing')
        v = cell(out,t+1,121)
        if i%8==0:
            frame.append(0)
        frame[-1] = 2*frame[-1]+v
    need(frame[:2]==[0x88,0x33] and frame[2] in (1,15), 'packing')
    need(frame[3:6]==[0,0,0] and frame[8:]==[0,0], 'header or dummy')
    need(sum(frame[2:6]) == frame[6]+256*frame[7], 'sum')
    return bytes([frame[2]])


def incoming(raw, width, offset, odd=False):
    changes = []
    for v in raw:
        fields = [0]+[(v>>i)&1 for i in range(8)]
        if odd:
            fields.append(1-sum(fields)%2)
        for value in fields+[1]:
            changes.append((offset, value))
            offset += width
    return trace(changes)


def receive(v, width, odd=False):
    # Each WAIT reacquires the next start. A None byte is sampled into RX.
    p = ['WAIT IN LOW 12', f'DELAY {width//2-1}', f'TEST IN LOW {width}']
    if v is None:
        p += [f'TAKE IN LSB {width}'] * 8
    else:
        p += [f'TEST IN {(v>>i)&1} {width}' for i in range(8)]
    if odd:
        p += [f'TEST IN {1-odd_weight(v)} {width}']
    return p + [f'TEST IN HIGH {width//2}']


def serial_bytes(out, width, odd=False):
    packet = []
    t = out.find(b'\0')
    need(t>=0, 'missing response')
    while t>=0:
        bits = [cell(out, t+i*width, width) for i in range(11 if odd else 10)]
        need(bits[0]==0 and bits[-1]==1,'framing')
        if odd:
            need(sum(bits[1:10])%2==1, 'odd parity')
        packet.append(sum(v<<i for i,v in enumerate(bits[1:9])))
        t = out.find(b'\0',t+len(bits)*width)
    return bytes(packet)


def uart(width):
    return ['JMP listen','send:',f'PIN OUT LOW {width}'] + [f'SEND OUT LSB {width}']*8 + [
        f'PIN OUT HIGH {width}', 'RET','listen:']


def mouse():
    p = receive(0x50,208,True) + ['DELAY 208','reply:','RESET_CODEC','LDX 128',
                                 'POLY_HI_X','CRC_HI_X','X_PAYLOAD','TX_X','PIN OUT LOW 208']
    for i in range(8):
        dwell = 205 if i == 7 else 207
        p += [f'SEND OUT LSB {dwell}',f'CRCP {i}']
    return p+['X_CRC_HI','TX_X','SEND OUT MSB 208','PIN OUT HIGH 208',
              'JLAST done','NEXT','JMP reply','done:']


def read_mouse(out, clk, aux):
    raw = serial_bytes(out,208,True)
    need(len(raw)==3 and raw[0]&0xe0==0x80 and max(raw[1:])<128,'position layout')
    return raw


def player():
    p = uart(208)
    for v in [63,None,13]:
        p += receive(v,208)
    p += ['DELAY 1000','X_RX','XORI 67','JXZ chapter','X_RX','XORI 70','JXZ frame']
    p += ['NEXT']*6 + ['JMP done', 'chapter:', 'PAYLOAD','CALL send','NEXT','PAYLOAD','CALL send']
    p += ['NEXT']*5 + ['JMP finish', 'frame:','NEXT','NEXT','digits:','PAYLOAD','CALL send',
                      'JLAST finish','NEXT','JMP digits','finish:','BYTE 13','CALL send','done:']
    return p


def read_player(out,clk,aux):
    s = serial_bytes(out,208)
    need(len(s) in (3,6) and s[-1]==13 and s[:-1].isdigit(),'ASCII reply')
    need(len(s)!=3 or int(s[:-1])<=79, 'chapter')
    return s[:-1]


def switches():
    p = uart(104)
    for v in [224,1,4,32,None,1]:
        p += receive(v,104)
    # Distinguish one- and two-player reads with one byte per player.
    p += ['X_RX','XORI 1','JXZ one','X_RX','XORI 2','JXZ two','JMP done','two:']
    p += receive(0x28,104) + ['JMP turn','one:'] + receive(0x27,104)
    p += ['turn:', 'DELAY 560', 'BYTE 224', 'CALL send','BYTE 0','CALL send',
          'J1 small','BYTE 6','JMP length','small:','BYTE 5','length:','CALL send',
          'BYTE 1','CALL send','BYTE 1','CALL send','BYTE 0','CALL send']
    for label, start in [('mask',['X_PAYLOAD']),('check',['J1 single','BYTE 0','CALL send',
            'X_PAYLOAD','ADDI 8','JMP sum','single:','X_PAYLOAD','ADDI 7','sum:'])]:
        # Unescaped checksum is the mask plus address, length and two status bytes.
        p += start + ['TX_X','XORI 208',f'JXZ d{label}','XORI 48',f'JXZ e{label}',
                      f'JMP emit{label}',f'd{label}:','BYTE 208','CALL send','BYTE 207',
                      f'JMP emit{label}',f'e{label}:','BYTE 208','CALL send','BYTE 223',
                      f'emit{label}:','CALL send']
    p += ['done:']
    return p


def read_jvs(out,clk,aux):
    s = serial_bytes(out,104)
    need(s[0]==224 and len(s)>=8,'sync')
    values = []
    mark = False
    for v in s[1:]:
        need(v!=224,'unescaped sync')
        if mark:
            need(v in [0xcf,0xdf],'marked value')
            values.append(v+1)
            mark=False
        elif v==208:
            mark=True
        else:
            values.append(v)
    need(not mark and len(values) in [7,8] and values[0]==0,'address or length')
    need(values[1]==len(values)-2 and values[2:5]==[1,1,0],'status or count')
    need(sum(values[:-1])%256 == values[-1],'checksum')
    return bytes(values[5:-1])


CASES=[
    card('HP-IL data byte','Bipolar loop',
         'https://literature.hpcalc.org/community/hp82166-is-en.pdf#page=14',4,
         'A 46 µs data frame on separate positive CLK and negative AUX requests with four-pulse sync, excluding the transformer and loop return.',
         hp_loop(),read_hp,[dict(tx=bytes([v]),ticks=208,expected=bytes([v]),
                                 damage=('aux',5)) for v in [0x4d,0x39]],True),
    card('IBM PCjr keyboard','Biphase envelope',
         'https://bitsavers.trailing-edge.com/pdf/ibm/pc/pc_jr/PCjr_Technical_Reference_Nov83.pdf#page=131',1,
         'A 440 µs biphase scan code with odd parity and eleven quiet cells on active-low OUT, excluding the infrared carrier and optics.',
         pcjr(),read_pcjr,[dict(tx=bytes([v]),ticks=9300,rx=bytes([(odd_weight(v))<<7]),
                               expected=bytes([v]),damage=('out',205)) for v in [0x2e,0xae]]),
    card('Game Boy Pocket Printer poll','Clocked peripheral',
         'https://files.nekoblog.org/uploads/pdf/39999184-GameBoy-Programming-Manual.pdf#page=233',1,
         'Send a complete initialization or NUL packet with inverted CLK at 61 µs half-periods and read ID and status on IN, excluding print data and mechanics.',
         printer(),read_printer,[printer_case(1,0),printer_case(15,2)],True),
    card('DEC VSXXX prompt reply','Polled serial report',
         'https://bitsavers.trailing-edge.com/pdf/dec/ethernet/depca/EK-DEPCA-PR-001_Apr89.pdf#page=54',1,
         'Recognize a P request and emit a three-byte position report with computed odd parity at about 4,808 baud on OUT, excluding streaming and aborted requests.',
         mouse(),read_mouse,[dict(tx=d,ticks=10400,input=incoming(b'P',208,o,True),expected=d,
                              damage=('out',o+2600)) for d,o in [(bytes.fromhex('941709'),41),(bytes.fromhex('894337'),331)]]),
    card('Pioneer Level III CAV queries','Serial player',
         'https://dragons-lair-project.com/tech/manuals/Pioneer_CLD-V2600_and_CLD-V2400_Programmers_Reference_Guide.pdf#page=93',1,
         'The same queued disc position answers either ?C or ?F on IN at about 4,808 baud, excluding playback, invalid discs and command batching.',
         player(),read_player,[dict(tx=b'0713024',ticks=21200,input=incoming(command,208,90),
                              rx=command[1:2]+bytes(6),expected=reply,damage=('out',7400))
                              for command,reply in [(b'?C\r',b'07'),(b'?F\r',b'13024')]]),
    card('JAMMA JVS switch poll','Arcade cabinet',
         'https://github.com/joypad-ai/joypad-os/blob/main/docs/protocols/jvs.md',12,
         'An addressed one- or two-player switch poll selects reply length and checksum with reserved data and checksum bytes escaped at about 115,385 baud, excluding enumeration and RS-485 switching.',
         switches(),read_jvs,[dict(tx=bytes([mask]),ticks=20000,rx=bytes([n]),
                               input=incoming(bytes([224,1,4,32,n,1,38+n]),104,100),
                               expected=bytes([mask])+bytes(n-1),damage=('out',8000))
                               for mask,n in [(208,1),(208,2),(224,2),(201,1),(1,2)]])
]
