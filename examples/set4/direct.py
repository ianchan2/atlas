"""Physical-format tests at the pins of ideal line interfaces."""

CASES = []


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(levels):
    v = 0
    for b in levels:
        v = (v << 1) | b
    return v


def cells(wire, start, count, width):
    """Reject even a single sample outside the ideal level in each interval."""
    require(0 <= start and start+count*width <= len(wire), 'truncated field')
    values = []
    for i in range(start, start+count*width, width):
        require(wire.count(wire[i], i, i+width) == width, 'edge off grid')
        values.append(wire[i])
    return values


def idle(wire, start, stop, level=1):
    require(0 <= start <= stop <= len(wire) and
            wire.count(level, start, stop) == stop-start, 'non-idle pin')


def pin(v, width):
    return f'PIN OUT {("LOW", "HIGH")[v]} {width}'


def qi_read(out, clk, aux):
    idle(out, 0, 5)
    halves = cells(out, 5, 90, 250)
    idle(out, 22505, len(out))
    data = []
    prior = 1
    for a, b in zip(halves[::2], halves[1::2]):
        require(prior != a, 'missing boundary')
        data.append(a ^ b)
        prior = b
    require(all(data[:12]), 'Qi preamble')
    packet = []
    for i in (12, 23, 34):
        frame = data[i:i+11]
        require(frame[0] == 0 and frame[-1] == 1, 'Qi framing')
        require(sum(frame[1:-1]) % 2 == 1, 'odd parity')
        packet.append(number(frame[1:9][::-1]))
    h, strength, check = packet
    require(h == 1 and h ^ strength ^ check == 0, 'SIG header or XOR check')
    return bytes([strength])


def qi():
    # Two NRZI operations on complementary bits toggle once. The third
    # toggles only on a data one. A single feedback bit accumulates parity.
    code = ['RESET_CODEC', 'LDX 128', 'POLY_HI_X', 'LDX 1', 'LINE_X',
            'lead:', pin(0, 250), pin(1, 248), 'LOOP 11 lead', 'DELAY 1',
            pin(0, 250), pin(1, 240)]
    for load in (['LDX 1', 'DELAY 1'], ['X_PAYLOAD', 'DELAY 1'], ['X_PAYLOAD', 'XORI 1']):
        code += ['LDX 128', 'CRC_HI_X'] + load + ['CALL octet']
    code += ['DELAY 10', 'HALT', 'octet:']
    toggle = ['NRZI 0', 'XORI 1', 'NRZI 0', 'XORI 1']
    code += toggle + ['SEND OUT MSB 250', 'DELAY 246']  # start
    for i in range(8):
        code += toggle + ['SEND OUT MSB 247', f'CRCP {i}', f'XORI {1 << i}', f'NRZI {i}',
                          'SEND OUT MSB 245', f'XORI {1 << i}']
    code += toggle + ['SEND OUT MSB 247', 'X_CRC_HI', 'XORI 128', 'NRZI 7',
                      'SEND OUT MSB 248', 'LDX 0', 'NRZI 0', 'SEND OUT MSB 249',
                      'NRZI 0', 'SEND OUT MSB 238', 'RET']
    # The receiver times from the first low, checks the preamble, and
    # compares both halves of each payload cell in its own X and RX.
    listen = ['WAIT IN LOW 256', 'DELAY 124', 'pre:', 'TEST IN LOW 250',
              'TEST IN HIGH 248', 'LOOP 12 pre', 'DELAY 1',
              'DELAY 3000', 'DELAY 2500', 'TEST IN HIGH 250', 'TEST IN HIGH 250']
    for k in range(8):
        listen += ['TAKE IN MSB 249', 'X_RX', 'TAKE IN MSB 246',
                   'X_XOR_RX', 'ANDI 1', 'RX_X', 'NEXT' if k < 7 else 'HALT']
    CASES.append(dict(
        name='Qi signal strength packet', family='Inductive power',
        url='https://www.wirelesspowerconsortium.com/media/mxdjdezs/qi-v13-comms-physical.pdf#page=11',
        scope='At 1 MHz OUT drives differential biphase for a 2 kbit/s receiver SIG packet with on-lane odd parity and XOR checksum, omitting ping timing, analog coupling and power transfer.',
        clock=1, asm='\n'.join(code), decode=qi_read,
        listener='\n'.join(listen),
        listen_scope='Checks the preamble and payload start, then compares the two half cells of each strength bit and returns one byte per bit, least significant first.',
        listen_expect=lambda t: bytes((t['tx'][0] >> i) & 1 for i in range(8)),
        trials=[dict(tx=bytes([v]), expected=bytes([v]), ticks=22530, damage=('out', 21780))
                for v in (0x35, 0xa8)]))


qi()


# EN 13757-4:2019 table 10, indexed by uncoded nibble.
WORDS = (22, 13, 14, 11, 28, 25, 26, 19, 44, 37, 38, 35, 52, 49, 50, 41)


def remainder(word, polynomial):
    """Integer long division, highest coefficient first."""
    n = polynomial.bit_length()
    while word.bit_length() >= n:
        word ^= polynomial << (word.bit_length()-n)
    return word


def meter_read(out, clk, aux):
    idle(out, 0, 3)
    bits = cells(out, 3, 314, 80)
    idle(out, 3+314*80, len(out))
    require(number(bits[:48]) == 0x55555555543d, 'T1 preamble or synchronization')
    require(bits[-3] != bits[-2] != bits[-1], 'T1 postamble')
    # Decode with code words in numerical order, separate from the encoder.
    alphabet = {11: 3, 13: 1, 14: 2, 19: 7, 22: 0, 25: 5, 26: 6, 28: 4,
                35: 11, 37: 9, 38: 10, 41: 15, 44: 8, 49: 13, 50: 14, 52: 12}
    half = []
    for i in range(48, 312, 6):
        w = number(bits[i:i+6])
        require(w in alphabet, 'invalid 3-of-6 code')
        half.append(alphabet[w])
    raw = bytes(a*16+b for a, b in zip(half[::2], half[1::2]))
    for block in (raw[:12], raw[12:]):
        require(remainder(int.from_bytes(block, 'big') ^ 65535, 0x13d65) == 0, 'block CRC')
    require(raw[0] == len(raw)-5 and raw[1:10] == bytes.fromhex('44 43 04 78563412 01 07'),
            'length or meter header')
    require(raw[12:19] == bytes.fromhex('7a 07 00 00 00 01 13'), 'unexpected meter record')
    return raw[19:20]


def protected(data):
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) & 65535) ^ (0x3d65 if crc & 32768 else 0)
    return data + (65535 ^ crc).to_bytes(2, 'big')


def nibbles(data):
    return bytes(v for b in data for v in (b >> 4, b & 15))


def translate(receive):
    # Fixed execution time across all 16 branches. Leave the two legal
    # postamble chips in the low bits of TX for use after the final word.
    table = ['mapword:']
    last = 0
    for i, word in enumerate(WORDS):
        key = word if receive else i
        table += [f'XORI {key ^ last}', f'JXZ m{i}']
        last = key
    table += ['DELAY 10', 'LDX 255', 'RX_X', 'RET'] if receive else ['DELAY 10', 'BYTE 0', 'RET']
    for i, word in enumerate(WORDS):
        table += [f'm{i}:', f'DELAY {39-2*i}']
        if receive:
            table += [f'LDX {i}', 'RX_X']
        else:
            table += [f'BYTE {word*4 + 2 - (word & 1)}']
        table += ['RET']
    return table


def meter():
    header = protected(bytes.fromhex('11 44 43 04 78563412 01 07'))
    record = bytes.fromhex('7a 07 00 00 00 01 13')
    fixed = '01'*19 + '0000111101' + ''.join(f'{WORDS[n]:06b}' for n in nibbles(header+record))
    code = []
    for k in range(0, len(fixed)-4, 8):
        code += [f'BYTE {int(fixed[k:k+8],2)}', 'CALL group']
    code += ['DELAY 3'] + [pin(int(v), 80) for v in fixed[-4:-1]] + [pin(int(fixed[-1]), 32)]
    for k in range(6):
        code += (['NEXT'] if k else []) + ['X_PAYLOAD', 'CALL mapword']
        code += ['SEND OUT MSB 80']*5 + [f'SEND OUT MSB {31 if k < 5 else 80}']
    code += ['SEND OUT MSB 80']*2 + ['HALT', 'group:'] + ['SEND OUT MSB 80']*7
    code += ['SEND OUT MSB 75', 'RET'] + translate(False)
    listen = ['WAIT IN LOW 256', 'DELAY 39']
    listen += ['TEST IN '+('HIGH' if int(v) else 'LOW')+' 80' for v in fixed[:48]]
    listen += ['DELAY 3648']*5
    for k in range(6):
        listen += ['TAKE IN MSB 80']*5 + ['TAKE IN MSB 30', 'X_RX', 'CALL mapword']
        listen += ['NEXT' if k < 5 else 'HALT']
    listen += translate(True)
    trials = []
    for litres in (37, 108):
        data = bytes([litres])
        trials.append(dict(tx=nibbles(protected(record+data)[len(record):]), expected=data, ticks=25150,
                           damage=('out', 3+292*80+40)))
    CASES.append(dict(
        name='Wireless M-Bus T1 meter telegram', family='Meter radio',
        url='https://www.ti.com/lit/an/swra522e/swra522e.pdf#page=6',
        scope='At 8 MHz OUT sends a 100 kchip/s T1 format A volume telegram with host CRCs and on-lane 3-of-6 coding of the changing fields, excluding FSK, radio scheduling and meter hardware.',
        clock=8, asm='\n'.join(code), trials=trials, decode=meter_read,
        listener='\n'.join(listen),
        listen_scope='Checks preamble and sync, skips the fixed fields, then decodes the six symbols carrying volume and second CRC to six nibbles for comparison. Software checks both CRCs.',
        listen_expect=lambda t: t['tx']))


meter()


def position_read(out, clk, aux):
    # Both clock and resolved data are inverted at the digital interface.
    idle(clk, 0, 3, 0)
    require(cells(clk, 3, 65, 8) == [1, 0]*32+[1], 'EnDat clock train')
    idle(clk, 523, len(clk), 0)
    idle(aux, 0, 3, 0)
    idle(aux, 3, 131)
    idle(aux, 131, len(aux), 0)
    idle(out, 0, 35)
    mode = [1-b for b in cells(out, 35, 6, 16)]
    require(mode == [0, 0, 0, 1, 1, 1], 'position mode')
    idle(out, 131, 156)
    reply = [1-b for b in cells(out, 156, 23, 16)]
    require(reply[0] == 1, 'encoder start')
    require(remainder(number(reply[1:]) ^ 31, 0x2b) == 0, 'position CRC')
    idle(out, 524, 555, out[523])
    idle(out, 555, len(out))
    return bytes([reply[1]]) + number(reply[2:18][::-1]).to_bytes(2, 'little')


def position():
    # A synthesizes the clock and a resolved bus. During the first eight
    # clocks AUX marks controller ownership. TEST checks the six incoming
    # command bits. After turnaround, reuse IN for the encoder F1 input.
    init = ['RESET_CODEC', 'LDX 88', 'POLY_HI_X']
    code = init + ['MASK UO 7 7 8', 'MASK UO 7 5 8']*2
    for level in (0, 0, 0, 1, 1, 1):
        code += [f'MASK UO 7 {7-level} 6', f'TEST IN {("LOW","HIGH")[level]} 2',
                 'PIN CLK LOW 8']
    code += ['MASK UO 7 3 8', 'PIN CLK LOW 8', 'PIN CLK HIGH 8',
             'PIN CLK LOW 1', pin(0, 2), 'TAKE IN MSB 1', 'X_RX', 'CRCP 0', 'XORI 1',
             'TX_X', 'PIN CLK HIGH 8', 'PIN CLK LOW 1', 'SEND OUT LSB 7']
    for byte in range(2):
        for k in range(8):
            setup = []
            if not k:
                setup = (['NEXT'] if byte else []) + ['X_PAYLOAD', 'XORI 255', 'TX_X', 'XORI 255']
            code += [f'PIN CLK HIGH {7-len(setup)}'] + setup + [f'CRCP {k}',
                      'PIN CLK LOW 1', 'SEND OUT LSB 7']
    for k in range(5):
        setup = ['X_CRC_HI', 'TX_X'] if not k else []
        code += [f'PIN CLK HIGH {8-len(setup)}'] + setup + ['PIN CLK LOW 1', 'SEND OUT MSB 7']
    code += ['PIN CLK HIGH 8', 'PIN CLK LOW 32', 'HALT']
    # B starts at the first one of the inverted mode suffix. Fold each
    # non-inverted bit into the top five bits of an independent register.
    listen = init + ['WAIT IN LOW 256', 'DELAY 7'] + ['TEST IN LOW 16']*3
    listen += ['TEST IN HIGH 16', 'TEST IN HIGH 9', 'TEST IN LOW 16',
               'TAKE IN MSB 11', 'X_RX', 'XORI 1', 'CRCP 0', 'RX_X', 'NEXT']
    for _ in range(2):
        for k in range(8):
            listen += [f'TAKE IN LSB {10 if k == 7 else 13}', 'X_RX', 'XORI 128', 'CRCP 7']
        listen += ['XORI 127', 'RX_X', 'NEXT']
    listen += ['TAKE IN MSB 14', 'X_RX', 'CRCP 0']*5 + ['X_CRC_HI', 'RX_X', 'HALT']
    trials = []
    for pos, f1 in ((0x0c51, 0), (0xa639, 0), (0xa639, 1)):
        tx = pos.to_bytes(2, 'little')
        edges = [(35, 0), (83, 1)] + ([(140, 0), (180, 1)] if not f1 else [])
        trials.append(dict(tx=tx, input=edges, ticks=600, damage=('out', 511),
                           rx=bytes([f1, 0]), expected=bytes([f1])+tx))
    CASES.append(dict(
        name='EnDat position cycle', family='Position feedback',
        url='https://www.analog.com/en/resources/app-notes/an-2634.html',
        scope='At 16 MHz inverted CLK and OUT model a 1 MHz EnDat mode 1 cycle with command tests on IN, a sampled F1 bit and a 16-bit position with lane CRC, excluding differential drivers, propagation compensation and parameter discovery.',
        clock=16, wide=True, asm='\n'.join(code), trials=trials, decode=position_read,
        listener='\n'.join(listen),
        listen_scope='Times from the mode suffix, checks turnaround and start, and returns F1, the two position bytes and a CRC remainder expected to be zero.',
        listen_expect=lambda t: t['expected']+b'\0'))


position()


def rblock_read(out, clk, aux):
    """Observe pause position, duration, suppression, and both EOF slots."""
    idle(out, 0, 23)
    pulses = []
    for t in range(23, 23+30*236, 236):
        for j in (t, t+118):
            pulses.append(1-cells(out, j, 1, 64)[0])
            idle(out, j+64, j+118)
    idle(out, 23+30*236, len(out))
    require(pulses[:2] == [1, 0] and pulses[-2:] == [0, 0], 'start or end')
    bits = []
    previous = 0
    for early, late in zip(pulses[2:-2:2], pulses[3:-2:2]):
        require(early == (not previous and not late), 'modified Miller suppression')
        bits.append(late)
        previous = late
    require(bits.pop() == 0, 'end marker')
    content = []
    for i in range(0, 27, 9):
        require(sum(bits[i:i+9]) % 2 == 1, 'odd parity')
        content.append(number(bits[i:i+8][::-1]))
    pcb, lo, hi = content
    require(pcb & 0xee == 0xa2, 'R-block without DID')
    # Reflected CRC-A, independent of the left-shifting lane implementation.
    crc = 0x6363 ^ pcb
    for _ in range(8):
        crc = (crc >> 1) ^ (0x8408 if crc & 1 else 0)
    require(crc == (lo | (hi << 8)), 'CRC-A')
    return bytes(content)


def rblock():
    # X holds the current bit on entry to emit. RX retains the previous
    # bit, running parity and sampled negative-ack request in bits 0..2.
    init = ['RESET_CODEC', 'LDX 16', 'POLY_HI_X', 'LDX 33', 'POLY_LO_X',
            'LDX 198', 'CRC_HI_X', 'CRC_LO_X']
    code = init + ['TAKE IN MSB 1', 'J1 nak', 'LDX 0', 'RX_X', 'X_PAYLOAD', 'JMP fold',
                   'nak:', 'LDX 4', 'RX_X', 'X_PAYLOAD', 'XORI 16', 'fold:']
    code += [f'CRCP {i}' for i in range(8)] + [pin(0, 64), pin(1, 161)]
    for byte, load in enumerate(('X_PAYLOAD', 'X_CRC_HI', 'X_CRC_LO')):
        for bit in range(8):
            code += ['X_RX', 'ANDI 5', 'RX_X'] if not bit else ['DELAY 3']
            if not byte and bit == 4:
                code += ['X_RX', 'ANDI 4']
            else:
                code += [load, f'ANDI {1 << (7-bit if byte else bit)}']
            code += ['CALL emit']
        code += ['DELAY 2', 'X_RX', 'XORI 2', 'ANDI 2', 'CALL emit']
    code += ['DELAY 4', 'LDX 0', 'CALL emit', 'DELAY 247', 'X_RX', 'ANDI 4', 'RX_X', 'HALT']
    # All three branches return 11 clocks before the next bit.
    code += ['emit:', 'JXZ zero', 'X_RX', 'ANDI 6', 'XORI 3', 'RX_X', 'DELAY 117',
             pin(0, 64), pin(1, 41), 'RET', 'zero:', 'J1 silent', 'DELAY 1',
             pin(0, 64), pin(1, 159), 'RET', 'silent:', 'X_RX', 'ANDI 6', 'RX_X', 'DELAY 220', 'RET']
    listen = init + ['WAIT IN LOW 256', 'DELAY 31', 'TEST IN LOW 118', 'TEST IN HIGH 236']
    for _ in range(3):
        for k in range(8):
            listen += [f'TAKE IN LSB {230 if k == 7 else 233}', 'X_RX', 'XORI 128', 'CRCP 7']
        listen += ['XORI 127', 'RX_X', 'NEXT', 'DELAY 236']
    listen += ['TEST IN HIGH 236', 'TEST IN HIGH 1', 'X_CRC_HI', 'RX_X',
               'NEXT', 'X_CRC_LO', 'RX_X', 'HALT']
    trials = []
    for pcb in (0xa2, 0xb2, 0xa3, 0xb3):
        serial = number((pcb >> i) & 1 for i in range(8))
        residue = remainder((0xc6c6 ^ (serial << 8)) << 8, 0x11021)
        check = number((residue >> i) & 1 for i in range(16)).to_bytes(2, 'little')
        trials.append(dict(tx=bytes([pcb & 0xef]), expected=bytes([pcb])+check,
                           input=[] if pcb & 16 else [(0, 0), (20, 1)],
                           rx=bytes([(pcb & 16) >> 2]), ticks=7150,
                           damage=('out', 23+15*236+150)))
    CASES.append(dict(
        name='ISO 14443 Type A R-block', family='Proximity link',
        url='https://www.st.com/resource/en/datasheet/srtag2kl-p.pdf#page=34',
        scope='At 25 MHz OUT indicates modified Miller pauses for one nominal 106 kbit/s reader R-block with IN selecting ACK or NAK, lane parity and CRC-A, excluding RF, activation and chain management.',
        clock=25, asm='\n'.join(code), trials=trials, decode=rblock_read,
        listener='\n'.join(listen),
        listen_scope='Checks the start, samples late pauses, returns all three bytes and two CRC remainder bytes, and checks the last two late half cells. Software checks parity and legal early pauses.',
        listen_expect=lambda t: t['expected']+bytes(2)))


rblock()
