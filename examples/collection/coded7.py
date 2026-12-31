"""Five isolated digital units. Each has a separate, edge-started lane reader."""

CASES = []


def need(test, reason):
    if not test:
        raise ValueError(reason)


def bits(v, n=8):
    return [int(b) for b in f'{v:0{n}b}']


def value(seq):
    n = 0
    for b in seq:
        n = (n << 1) | b
    return n


def octets(seq):
    need(len(seq) % 8 == 0, 'partial byte')
    return bytes(value(seq[i:i+8]) for i in range(0, len(seq), 8))


def observe(out, start, width, count):
    """Check the *entire* digital capture against an ideal clock grid."""
    stop = start + count * width
    need(stop < len(out), 'truncated unit')
    need(out.count(1, 0, start) == start and
         out.count(1, stop) == len(out)-stop, 'activity outside unit')
    samples = []
    for i in range(start, stop, width):
        v = out[i]
        need(v in (0, 1) and out.count(v, i, i+width) == width, 'off-grid edge')
        samples.append(v)
    return samples


def checkword(seq, polynomial, seed):
    """Divide the received word, check bits included, by the full generator."""
    width = polynomial.bit_length()-1
    word = value(seq) ^ (seed << (len(seq)-width))
    while word.bit_length() > width:
        word ^= polynomial << (word.bit_length()-width-1)
    need(word == 0, 'nonzero remainder')


def pin(v, ticks):
    return f'PIN OUT {("LOW", "HIGH")[v]} {ticks}'


def crc16():
    return ['RESET_CODEC', 'LDX 16', 'POLY_HI_X', 'LDX 33', 'POLY_LO_X',
            'LDX 255', 'CRC_HI_X', 'CRC_LO_X']


def listener(plan, period, order='MSB', invert=False):
    """0/1 test a known cell, d shifts in data, - skips a check field."""
    need(plan[0] == 0 and plan.count('d') % 8 == 0, 'listener layout')
    code = ['WAIT IN LOW 256', f'DELAY {period//2-1}']
    left = plan.count('d')
    for symbol in plan:
        after = []
        if symbol == 'd':
            left -= 1
            if left % 8 == 0:
                if invert:
                    after += ['X_RX', 'XORI 255', 'RX_X']
                if left:
                    after += ['NEXT']
            op = 'TAKE IN ' + order
        elif symbol == '-':
            op = 'DELAY'
        else:
            op = 'TEST IN ' + ('HIGH' if symbol else 'LOW')
        code += [f'{op} {period-len(after)}'] + after
    return '\n'.join(code + ['HALT'])


def register(name, family, url, scope, clock, code, reader, plan, width, start,
             damage, pairs, role, *, order='MSB', invert=False, coded=False):
    trials = [dict(tx=tx, expected=data, damage=('out', start+damage*width+width//2),
                   ticks=start+width*(len(plan)+2)) for tx, data in pairs]
    CASES.append(dict(name=name, family=family, url=url, scope=scope, clock=clock,
                      asm='\n'.join(code), trials=trials, decode=reader,
                      listener=listener(plan, width, order, invert),
                      listen_expect=lambda t: t['tx' if coded else 'expected'],
                      listen_scope=role))


def fm_read(out, clk, aux):
    slots = observe(out, 0, 16, 208)
    clock_map = octets([1-v for v in slots[::2]])
    data = octets([1-v for v in slots[1::2]])
    need(clock_map == b'\xff'*6+b'\xc7'+b'\xff'*6, 'FM clock exceptions')
    need(data[:9] == bytes(6)+b'\xfe\0\0', 'mark or track address')
    need(1 <= data[9] <= 16 and data[10] == 0, 'sector or size')
    checkword([1-v for v in slots[97::2]], 0x11021, 65535)
    return data[9:10]


def fm():
    # A low half-cell requests a transition at its leading boundary.
    # Invert for SEND only. The original sector address feeds the EDC.
    # Use three distinct loop targets so that the sync is exactly 48 cells.
    code = []
    for k in range(3):
        code += [f'sync{k}:', pin(0, 16), pin(1, 14), f'LOOP 16 sync{k}', 'DELAY 1']
    for i in range(8):
        code += [pin(int(i in (2, 3, 4)), 16), pin(int(i == 7), 16 if i < 7 else 8)]
    code += crc16()
    # The mark and two zero bytes are known. Fold them during the first
    # zero address cell, then finish transmitting the address.
    fold = []
    for load in ('LDX 254', 'LDX 0', 'LDX 0'):
        fold += [load] + [f'CRCP {i}' for i in range(7, -1, -1)]
    code += [pin(0, 2)] + fold[:14] + [pin(1, 3)] + fold[14:]
    code += ['zeros:', pin(0, 16), pin(1, 14), 'LOOP 15 zeros', 'DELAY 1']
    for load in ('X_PAYLOAD', 'LDX 0', 'X_CRC_HI', 'X_CRC_LO'):
        code += [pin(0, 12), load, 'XORI 255', 'TX_X', 'XORI 255']
        for i in range(7, -1, -1):
            if i != 7:
                code += [pin(0, 16)]
            if load in ('X_PAYLOAD', 'LDX 0'):
                code += ['SEND OUT MSB 15', f'CRCP {i}']
            else:
                code += ['SEND OUT MSB 16']
    plan = [0, 1]*48
    for i in range(8):
        plan += [int(i in (2, 3, 4)), int(i == 7)]
    plan += [0, 1]*16 + [0, 'd']*8 + [0, 1]*8 + [0, '-']*16
    register('ECMA-70 FM sector identifier', 'Magnetic disk',
             'https://www.ecma-international.org/wp-content/uploads/ECMA-70_2nd_edition_june_1986.pdf#page=31',
             'OUT marks flux events LOW in 4 us slots for a full track 00 side 0 FM identifier, including missing clocks and lane EDC, excluding gaps, sector data and head physics.',
             4, code+['HALT'], fm_read, plan, 16, 0, 100,
             [(bytes([s]), bytes([s])) for s in (1, 9, 16)],
             'Checks clock slots, sync, mark and fixed fields, returning the sector number before separate EDC validation.',
             invert=True)


def v_read(out, clk, aux):
    b = observe(out, 0, 125, 80)
    need(not any(b[:8]) and value(b[40:48]) == 0xbf, 'alignment or E bits')
    rows = [b[i:i+8] for i in range(8, 80, 8) if i != 40]
    need(all(row[0] and not row[7] for row in rows), 'framing or S/X state')
    return octets([x for row in rows for x in row[1:7]])


def v110():
    code = [pin(0, 250)]*4
    plan = [0]*8
    for row in range(8):
        if row == 4:
            code += [pin(1, 125), pin(0, 125)] + [pin(1, 250)]*3
            plan += bits(0xbf)
        code += [pin(1, 125)]
        plan += [1]+['d']*6+[0]
        for i in range(6*row, 6*row+6):
            if i % 8 == 0:
                # Load in the previous cell, even across a row boundary.
                op, n = code.pop().rsplit(' ', 1)
                code += [op+' '+str(int(n)-1-int(i != 0))]
                if i:
                    code += ['NEXT']
                code += ['PAYLOAD']
            code += ['SEND OUT MSB 125']
        code += [pin(0, 125)]
    register('V.110 synchronous rate adaptation', 'ISDN',
             'https://www.itu.int/rec/dologin_pub.asp?id=T-REC-V.110-200002-I%21%21PDF-E&lang=e&type=items#page=13',
             'OUT maps 9600 bit/s synchronous data into one 16 kbit/s 80-bit intermediate frame with controls ON and unused clock correction, omitting link establishment and further bearer adaptation.',
             2, code+['HALT'], v_read, plan, 125, 0, 41,
             [(d, d) for d in (b'ABCDEF', bytes.fromhex('80ff01aa5500'))],
             'Tests all alignment, status and E bits and regroups the six-bit rows into six octets.')


def battery_read(out, clk, aux):
    wire = observe(out, 5, 24, 120)
    frame = bytearray()
    for i in range(0, 120, 10):
        need(not wire[i] and wire[i+9], 'start or stop')
        frame.append(value(wire[i+1:i+9][::-1]))
    need(frame[:3] == b'\xc8\x0a\x08' and frame[10] <= 100, 'header or percent')
    checkword([b for v in frame[2:] for b in bits(v)], 0x1d5, 0)
    return bytes(frame[3:11])


def battery():
    code = ['RESET_CODEC', 'LDX 213', 'POLY_HI_X']
    for v in (200, 10):
        code += [pin(0, 23), f'BYTE {v}'] + ['SEND OUT LSB 24']*8 + [pin(1, 24)]
    # Cover each octet MSB first during its start bit. Send LSB first.
    for i in range(9):
        code += [pin(0, 9), 'NEXT' if i > 1 else 'DELAY 1',
                 'X_PAYLOAD' if i else 'LDX 8', 'CALL checked']
    code += [pin(0, 22), 'X_CRC_HI', 'TX_X'] + ['SEND OUT LSB 24']*8
    code += [pin(1, 24), 'HALT']
    sub = ['checked:', 'TX_X'] + [f'CRCP {i}' for i in range(7, -1, -1)]
    sub += ['DELAY 2'] + ['SEND OUT LSB 24']*8 + [pin(1, 22), 'RET']
    code = ['JMP start'] + sub + ['start:'] + code
    plan = []
    for v in (200, 10, 8):
        plan += [0]+bits(v)[::-1]+[1]
    plan += ([0]+['d']*8+[1])*8 + [0]+['-']*8+[1]
    register('CRSF battery sensor', 'RC telemetry',
             'https://github.com/tbs-fpv/tbs-crsf-spec/blob/main/crsf.md#0x08-battery-sensor',
             'OUT sends an eight-byte battery report with on-lane CRC-8 over noninverted 8N1 at 10 MHz divided by 24, excluding routing, speed negotiation and RF.',
             10, code, battery_read, plan, 24, 5, 79,
             [(d, d) for d in (bytes.fromhex('009400210001f457'), bytes.fromhex('00760052000a1510'))],
             'Checks all UART boundaries and header fields, returning the complete payload for separate CRC checking.',
             order='LSB')


def sch_queue(fields):
    """Pack a 25-bit synchronization block for a fixed 14-bit coded prefix."""
    data = [b for v in fields[:3] for b in bits(v)[::-1]]+[fields[3]]
    need(not any(data[:7]) and fields[3] in (0, 1), 'SCH profile')
    crc = 0
    for b in data:
        feedback = b ^ (crc >> 9)
        crc = ((crc << 1) & 1023) ^ (0x175 if feedback else 0)
    history = 0
    coded = []
    for b in data + bits(crc ^ 1023, 10) + [0]*4:
        history = (history << 1) | b
        for taps in (0x19, 0x1b):
            coded.append((history & taps).bit_count() & 1)
    return octets(coded[14:])


def sch_read(out, clk, aux):
    b = observe(out, 0, 48, 148)
    need(not any(b[:3]+b[-3:]), 'burst tails')
    need(value(b[42:106]) == 0xb962040f2d45761b, 'training')
    pairs = b[3:42]+b[106:145]
    # The XOR of the two outputs is the previous input. Recover it
    # without using the transmitting shift register or a Viterbi search.
    delayed = [a ^ b for a, b in zip(pairs[::2], pairs[1::2])]
    u = [0]*4 + delayed[1:] + [0]
    need(delayed[0] == 0 and not any(u[-4:]) and not any(u[4:11]), 'SCH state')
    for k in range(39):
        need(pairs[2*k] == u[k+4] ^ u[k+1] ^ u[k], 'convolutional code')
    checkword(u[4:29]+[1-x for x in u[29:39]], 0x575, 0)
    fields = bytes([value(u[i:i+8][::-1]) for i in (4, 12, 20)]+[u[28]])
    need(((fields[2] >> 2) & 31) < 26 and 2*(fields[2] & 3)+fields[3] < 5,
         'reduced frame number')
    return fields


def sch():
    training = [b for x in bytes.fromhex('b962040f2d45761b') for b in bits(x)]
    # The 39/39 split falls inside byte four. PIN leaves the remaining
    # seven queued bits in TX undisturbed throughout the training sequence.
    code = [pin(0, 240)]*3 + [pin(0, 95), 'PAYLOAD']
    for i in range(64):
        if i == 25:
            code += [pin(b, 48) for b in training]
        change = i % 8 == 7 and i != 63
        code += ['SEND OUT MSB 46' if change else 'SEND OUT MSB 48']
        if change:
            code += ['NEXT', 'PAYLOAD']
    code += [pin(0, 144), 'HALT']
    plan = [0]*17+['d']*25+training+['d']*39+[0]*3
    # T1 even, T2 = 1, T3' = 0. These are independent synthetic epochs.
    pairs = [(sch_queue(v), v) for v in (b'\x00\x01\x04\x00', b'\x80\x37\x04\x00')]
    register('GSM synchronization burst', 'Cellular framing',
             'https://www.etsi.org/deliver/etsi_gts/05/0503/05.00.00_60/gsmts_0503v050000p.pdf#page=23',
             'OUT inserts tails and training around host block and convolutional coding at 13 MHz divided by 48 for one 148-bit SCH burst, without guard schedule, GMSK or RF.',
             13, code, sch_read, plan, 48, 0, 42, pairs,
             'Checks both tails, fixed prefix and training sequence, returning the 64 variable coded bits before software decoding.',
             coded=True)


def h5_read(out, clk, aux):
    b = observe(out, 6, 24, 120)
    framed = []
    for i in range(0, 120, 10):
        need((b[i], b[i+9]) == (0, 1), 'UART boundary')
        framed.append(value(b[i+1:i+9][::-1]))
    need(framed[0] == framed[-1] == 192, 'delimiters')
    decoded = bytearray()
    escaped = False
    for v in framed[1:-1]:
        if escaped:
            need(v in (220, 221), 'bad escape')
            decoded.append(192 if v == 220 else 219)
            escaped = False
        elif v == 219:
            escaped = True
        else:
            need(v != 192, 'premature end')
            decoded.append(v)
    need(not escaped and len(decoded) == 9, 'packet length')
    need(sum(decoded[:4]) % 256 == 255, 'header sum')
    need(decoded[:3] == b'\x80\x51\0', 'sequence, type or flags')
    need(decoded[4:7] == b'\x18\x0c\x02', 'opcode or parameter length')
    need(decoded[7] in (192, 219) and 1 <= decoded[8] < 128, 'timeout profile')
    return bytes(decoded[7:])


def h5():
    """First reliable command and a pure transport acknowledgment on IN."""
    # Pre-agreed profile. Only the low parameter octet needs quoting.
    prefix = [192, 128, 81, 0, 46, 24, 12, 2, 219]
    code = ['JMP start', 'uart:', pin(0, 24)] + ['SEND OUT LSB 24']*8
    code += [pin(1, 16), 'RET', 'start:']
    plan = []
    for i, v in enumerate(prefix):
        code += [f'BYTE {v}', 'DELAY 3' if i else 'DELAY 1', 'CALL uart']
        plan += [0]+bits(v)[::-1]+[1]
    code += ['X_PAYLOAD', 'ANDI 1', 'ADDI 220', 'TX_X', 'CALL uart',
             'NEXT', 'PAYLOAD', 'DELAY 2', 'CALL uart',
             'BYTE 192', 'DELAY 3', 'CALL uart', 'DELAY 6']
    plan += ([0]+['d']*8+[1])*2 + [0]+bits(192)[::-1]+[1]
    # Turn the first quoted byte back into a timeout low byte. J1 sees
    # bit zero after eight LSB-first takes. Both paths cost five ticks.
    receive = listener(plan, 24, 'LSB').splitlines()
    i = receive.index('NEXT')
    receive[i-1:i] = ['TAKE IN LSB 18', 'J1 quote', 'LDX 192', 'JMP put',
                       'quote:', 'LDX 219', 'DELAY 1', 'put:', 'RX_X']
    # The scripted peer sends ACK=1, sequence=0, type=0, length=0.
    # Sample the entire first header octet for host POP and test the rest.
    code += ['WAIT IN LOW 64', 'DELAY 11']
    transitions = []
    now, last = 6+124*24, 1
    for index, v in enumerate((192, 8, 0, 0, 247, 192)):
        for j, b in enumerate([0]+bits(v)[::-1]+[1]):
            if b != last:
                transitions.append((now, b))
                last = b
            now += 24
            if index == 1 and 1 <= j <= 8:
                code += ['TAKE IN LSB 24']
            else:
                code += ['TEST IN HIGH 24' if b else 'TEST IN LOW 24']
    code += ['HALT']
    trials = [dict(tx=d, expected=d, damage=('out', 6+41*24+12), ticks=now+48,
                   input=transitions, rx=b'\0\x08') for d in (b'\xc0\x01', b'\xdb\x12')]
    CASES.append(dict(name='Bluetooth HCI three-wire UART', family='Controller transport',
                      url='https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Core_v6.3/out/en/host-controller-interface/three-wire-uart-transport-layer.html',
                      scope='OUT sends a reliable Write Page Timeout packet with both SLIP quoting cases at 1 Mbaud and IN supplies a pure ACK, assuming an active link without optional integrity, retransmission or command completion.',
                      clock=24, asm='\n'.join(code), trials=trials, decode=h5_read,
                      listener='\n'.join(receive), listen_expect=lambda t: t['expected'],
                      listen_scope='Tests the fixed command prefix and UART boundaries and selects the unquoted low byte by the escape suffix low bit, leaving full escape validation to software.'))


fm()
v110()
battery()
sch()
h5()
