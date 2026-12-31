"""Wired peripheral and computer links. Each parser sees output pins only."""

CASES = []


def require(condition, field):
    if not condition:
        raise ValueError(field)


def cell(pin, start, length):
    """Require a complete undivided bit, including its last sample."""
    require(0 <= start < start + length <= len(pin), 'short cell')
    bit = pin[start]
    require(bit in (0, 1) and pin.count(bit, start, start + length) == length, 'split cell')
    return bit


def idle(pin, start, level=1):
    require(cell(pin, start, len(pin) - start) == level, 'idle')


def little(bits):
    return sum(v << i for i, v in enumerate(bits))


def transitions(start, width, bits):
    """Apply the peer's bits at the pad, before synchronizer delay."""
    previous = 1
    edges = []
    for i, value in enumerate([*bits, 1]):
        if value != previous:
            edges.append((start + width*i, value))
        previous = value
    return edges


def bits_of(value):
    return [(value >> i) & 1 for i in range(8)]


def add(name, family, url, scope, clock, lines, decode, trials, **options):
    CASES.append(dict(name=name, family=family, url=url, scope=scope, clock=clock,
                      asm='\n'.join(lines), decode=decode, trials=trials, **options))


def swd_program():
    """AP write. Sample on falling edges and use CRC of width one for parity."""
    a = ['LDX 128', 'POLY_HI_X', 'JMP begin', 'request:', 'BYTE 163']
    # 20 ticks per clock. Reset RX inside the first high half, including retry.
    for i in range(8):
        a += ['PIN CLK LOW 2' if i else 'MASK UO 6 4 2', 'SEND OUT LSB 8']
        a += ['PIN CLK HIGH 10'] if i else ['PIN CLK HIGH 8', 'LDX 0', 'RX_X']
    a += ['MASK UO 6 0 8', 'DELAY 2', 'PIN CLK HIGH 10']
    a += ['PIN CLK LOW 2', 'TAKE IN MSB 8', 'PIN CLK HIGH 10'] * 3
    # Return 13 ticks into the final turnaround. RX holds ACK0 in bit 2.
    a += ['PIN CLK LOW 2', 'X_RX', 'XORI 4', 'DELAY 6', 'PIN CLK HIGH 1', 'RET',
          'begin:', 'CALL request', 'JXZ ok', 'XORI 6', 'JXZ retry',
          'DELAY 2', 'JMP denied', 'retry:', 'CALL request', 'JXZ ok',
          'DELAY 4', 'JMP denied', 'ok:', 'DELAY 3',
          'word:', 'X_PAYLOAD', 'PAYLOAD']
    for i in range(8):
        a += ['PIN CLK LOW 2' if i else 'MASK UO 6 4 2', 'SEND OUT LSB 8',
              'PIN CLK HIGH 9' if i < 7 else 'PIN CLK HIGH 3', f'CRCP {i}']
    a += ['JLAST parity', 'NEXT', 'JMP word', 'parity:', 'X_CRC_HI', 'TX_X',
          'DELAY 2', 'PIN CLK LOW 2', 'SEND OUT MSB 8', 'PIN CLK HIGH 8',
          'JMP finish', 'denied:', 'MASK UO 6 4 2', 'PIN OUT LOW 3', 'NEXT', 'NEXT', 'NEXT',
          'JMP high', 'finish:', 'MASK UO 6 4 2', 'PIN OUT LOW 8', 'high:', 'PIN CLK HIGH 10']
    # First idle low half must occupy ten ticks including the jump.
    a += ['PIN CLK LOW 10', 'PIN CLK HIGH 10'] * 7
    return a + ['PIN CLK LOW 10', 'HALT']


def read_swd(out, clk, aux):
    """Parse clock cells, ownership gaps, AP requests, WDATA and idle."""
    require(len(out) == len(clk) == len(aux), 'pin lengths')
    t = 7
    require(cell(out, 0, t) and not cell(clk, 0, t) and not cell(aux, 0, t), 'prelude')
    bits = []
    prev = 1
    while t + 10 < len(clk) and clk[t+10]:
        require(not cell(clk, t, 10) and cell(clk, t+10, 10), 'SWCLK')
        owner = cell(aux, t, 20)
        if owner:
            require(cell(out, t, 2) == prev, 'hold')
            prev = cell(out, t+2, 18)
            bits.append(prev)
        else:
            require(cell(out, t, 20) == 1, 'parked transmitter')
            bits.append(None)
        t += 20
    require(cell(out, t, 10) == 0 and cell(aux, t, 10), 'end hold')
    idle(clk, t, 0)
    idle(out, t+10)
    idle(aux, t+10, 0)
    require(bits[-8:] == [0]*8, 'eight idle clocks')
    body = bits[:-8]
    count = 0
    while len(body) in (13, 26, 46, 59):
        header = body[:8]
        require(None not in header and header[:5] == [1, 1, 0, 0, 0]
                and header[6:] == [0, 1] and sum(header[1:6]) % 2 == 0, 'AP write')
        require(body[8:13] == [None]*5, 'turnaround and ACK')
        count += 1
        body = body[13:]
    require(count in (1, 2) and len(body) in (0, 33), 'phase count')
    require(None not in body and sum(body) % 2 == 0, 'WDATA parity')
    return bytes([count] + [little(body[i:i+8]) for i in range(0, len(body)-1, 8)])


def swd():
    trials = []
    for word, acks in ((0x8D4A1B26, (1,)), (0x01020304, (1,)), (0x01020304, (2, 1)),
                       (0x01020304, (4,)), (0x01020304, (2, 2))):
        peer = []
        for i, ack in enumerate(acks):
            peer += transitions(7 + 260*i + 170, 20, bits_of(ack)[:3])
        data = word.to_bytes(4, 'little')
        status = {1: 4, 2: 2, 4: 1}[acks[-1]]
        trials.append(dict(tx=data, input=peer, ticks=1380, rx=bytes([status, 0, 0, 0]),
                           expected=bytes([len(acks)]) + (data if status == 4 else b''),
                           damage=('aux', 179)))
    add('Arm SWD AP write with WAIT retry', 'Debug port',
        'https://documentation-service.arm.com/static/622222b2e6f58973271ebc21#page=106',
        'At 1 MHz SWCLK the host sends an AP write on OUT with AUX drive enable, samples ACK on IN, retries WAIT once and emits 32 data bits plus computed parity only on OK, assuming a selected target and overrun detection off.',
        20, swd_program(), read_swd, trials, wide=True)


swd()


def t1_header(value):
    """Verify a fixed T=1 direct-convention character through the guard."""
    digits = [0] + bits_of(value) + [value.bit_count() & 1]
    return (['WAIT IN LOW 32', 'DELAY 49'] +
            [f"TEST IN {('LOW', 'HIGH')[b]} 100" for b in digits] + ['TEST IN HIGH 1'])


def t1_program():
    """One chained response I-block. The queue selects expected N(S)."""
    a = ['JMP header', 'read:', 'WAIT IN LOW 32', 'DELAY 49', 'TEST IN LOW 95',
         'JXZ clean', 'DELAY 900', 'TEST IN HIGH 1', 'RET',
         'clean:', 'DELAY 3', 'digit:', 'TAKE IN MSB 95', 'J1 flip', 'JMP more',
         'flip:', 'XORI 1', 'more:', 'LOOP 8 digit', 'JXZ even']
    # RX holds a bit-reversed octet. Polynomial x^8 + 1 XORs it into
    # the prior LRC in natural byte order. X carries a sticky parity fault.
    fold = ['X_RX'] + [f'CRCP {i}' for i in range(8)] + ['TAKE IN MSB 88']
    a += fold + ['J1 valid', 'JMP bad', 'even:'] + fold
    a += ['J1 bad', 'valid:', 'LDX 0', 'JMP guard', 'bad:', 'LDX 1',
          'guard:', 'TEST IN HIGH 1', 'RET', 'header:', 'LDX 1', 'POLY_HI_X']
    a += t1_header(0) + ['X_PAYLOAD', 'JXZ first'] + t1_header(0x60)
    a += ['LDX 98', 'JMP length', 'first:'] + t1_header(0x20)
    a += ['LDX 34', 'length:', 'CRC_HI_X'] + t1_header(2)
    a += ['LDX 0', 'CALL read', 'CALL read', 'CALL read', 'JXZ check',
          'JMP error', 'check:', 'X_CRC_HI', 'JXZ good',
          'error:', 'X_PAYLOAD', 'JXZ err0', 'LDX 145', 'JMP reply',
          'err0:', 'LDX 129', 'JMP reply',
          'good:', 'X_PAYLOAD', 'JXZ ack1', 'LDX 128', 'JMP reply',
          'ack1:', 'LDX 144', 'reply:', 'RX_X', 'RESET_CODEC',
          'LDX 128', 'POLY_HI_X', 'X_RX']
    a += [f'CRCP {i}' for i in range(8)] + ['DELAY 1300']
    # NAD and LEN are zero, so the outbound LRC equals the PCB.
    for _ in range(2):
        a += ['PIN OUT LOW 100', 'DELAY 900', 'PIN OUT HIGH 199', 'TX_RX',
              'PIN OUT LOW 100'] + ['SEND OUT LSB 100']*7
        a += ['SEND OUT LSB 98', 'X_CRC_HI', 'TX_X', 'SEND OUT MSB 100',
              'PIN OUT HIGH 200']
    return a + ['HALT']


def t1_listener():
    """Read an independent R-block and check all four character parities."""
    a = ['JMP block', 'char:', 'WAIT IN LOW 180', 'DELAY 49', 'TEST IN LOW 100']
    a += ['TAKE IN LSB 100']*7 + ['TAKE IN LSB 85', 'RESET_CODEC', 'LDX 128',
                                 'POLY_HI_X', 'X_RX']
    a += [f'CRCP {i}' for i in range(8)]
    a += ['X_CRC_HI', 'JXZ zero', 'TEST IN HIGH 98', 'JMP guard',
          'zero:', 'TEST IN LOW 99', 'guard:', 'TEST IN HIGH 1', 'RET', 'block:']
    return '\n'.join(a + ['CALL char', 'NEXT']*3 + ['CALL char', 'HALT'])


def read_t1(out, clk, aux):
    start = out.find(b'\x00')
    # Last incoming character starts at tick 6030 in this timing profile.
    require(2200 < start - 6030 < 2600 and cell(out, 0, start), 'block guard')
    chars = []
    for t in range(start, start + 4800, 1200):
        require(not cell(out, t, 100) and cell(out, t+1000, 200), 'T=1 framing')
        digits = [cell(out, t+j*100, 100) for j in range(1, 10)]
        require(sum(digits) % 2 == 0, 'even parity')
        chars.append(little(digits[:8]))
    idle(out, start+4800)
    nad, pcb, length, edc = chars
    require(nad == length == 0 and pcb in (0x80, 0x81, 0x90, 0x91), 'R-block')
    require(nad ^ pcb ^ length ^ edc == 0, 'LRC')
    return bytes(chars)


def t1():
    tests = []
    for sequence, info, error, answer in (
            (0, b'\xd2\x4b', '', 0x90), (1, b'\x08\x7c', '', 0x80),
            (0, b'\xd2\x4b', 'lrc', 0x81), (1, b'\x08\x7c', 'parity', 0x91)):
        pcb = 0x20 | (sequence << 6)
        check = pcb ^ 2 ^ info[0] ^ info[1] ^ int(error == 'lrc')
        symbols = []
        for i, value in enumerate([0, pcb, 2, *info, check]):
            parity = (value.bit_count() & 1) ^ (i == 3 and error == 'parity')
            symbols += [0, *bits_of(value), parity, 1, 1]
        tests.append(dict(tx=bytes([sequence]), ticks=13600, rx=bytes([answer]),
                          input=transitions(30, 100, symbols),
                          expected=bytes([0, answer, 0, answer]), damage=('out', 10550)))
    add('ISO 7816 T=1 chained block acknowledgement', 'Smart card',
        'https://www.etsi.org/deliver/etsi_ts/102200_102299/102221/15.04.00_60/ts_102221v150400p.pdf#page=43',
        'As terminal at 100 µs per etu with separate IN and OUT views of I/O, the lane checks a two-byte chained response I-block, requests retransmission on body parity or LRC failure and otherwise acknowledges the next sequence, without activation or chain reassembly.',
        1, t1_program(), read_t1, tests, listener=t1_listener(),
        listen_expect=lambda t: (bytes(1) + t['rx'])*2,
        listen_scope='Waits for each R-block character, tests start, even parity and guard samples and returns all four bytes without interpreting the PCB.')


t1()


def serial_get(stop):
    return (['get:', 'WAIT IN LOW 240', 'DELAY 51', 'TEST IN LOW 104'] +
            ['TAKE IN LSB 104']*8 + [f'TEST IN HIGH {stop}', 'RET'])


def serial_code(stop):
    """Common 9600 baud, 8N1 subroutines. GET preserves X."""
    return (['JMP main', 'put:', 'PIN OUT LOW 104'] + ['SEND OUT LSB 104']*8 +
            ['PIN OUT HIGH 104', 'RET'] + serial_get(stop))


def serial_peer(t, data):
    bits = [b for x in data for b in [0, *bits_of(x), 1]]
    return transitions(t, 104, bits)


def read_serial(out, start, count):
    """Read tightly spaced 8N1 characters. Any residue must be idle."""
    chars = []
    cursor = start
    for _ in range(count):
        t = out.find(b'\0', cursor)
        require(0 <= t-cursor <= 104, 'intercharacter gap')
        if t > cursor:
            require(cell(out, cursor, t-cursor), 'mark')
        require(not cell(out, t, 104) and cell(out, t+936, 104), '8N1 framing')
        chars.append(little(cell(out, t+104*j, 104) for j in range(1, 9)))
        cursor = t+1040
    idle(out, cursor)
    return bytes(chars)


def rsp_program():
    """Add the flag/count word 0201h to the queued word with end-around carry."""
    return serial_code(52) + ['main:',
        'CALL get', 'X_RX', 'XORI 16', 'JXZ packet', 'XORI 20', 'JXZ reset',
        'NEXT', 'JMP done',
        'reset:', 'PIN OUT LOW 104', 'DELAY 1144', 'PIN OUT HIGH 208',
        'BYTE 4', 'CALL put', 'BYTE 4', 'CALL put', 'NEXT', 'CALL get', 'JMP done',
        'packet:', 'BYTE 1', 'CALL put', 'BYTE 2', 'CALL put', 'PAYLOAD', 'CALL put',
        'X_PAYLOAD', 'ADDI 1', 'CRC_LO_X', 'NEXT', 'PAYLOAD', 'CALL put',
        'JXZ three', 'X_PAYLOAD', 'ADDI 2', 'JMP common',
        'three:', 'X_PAYLOAD', 'ADDI 3', 'CRC_HI_X', 'XORI 2', 'JXZ wrap', 'XORI 2',
        'common:', 'CRC_HI_X', 'JXZ wrap', 'XORI 1', 'JXZ wrap', 'JMP sum',
        'wrap:', 'X_CRC_LO', 'ADDI 1', 'CRC_LO_X', 'JXZ carry', 'JMP sum',
        'carry:', 'X_CRC_HI', 'ADDI 1', 'CRC_HI_X',
        'sum:', 'X_CRC_LO', 'TX_X', 'CALL put', 'X_CRC_HI', 'TX_X', 'CALL put',
        'done:', 'HALT']


def read_rsp(out, clk, aux):
    t = out.find(b'\0')
    require(1080 <= t < 1184 and cell(out, 0, t), 'flag turnaround')
    if out.find(b'\1', t) - t >= 1040:
        require(not cell(out, t, 1248) and cell(out, t+1248, 208), 'break')
        pair = read_serial(out, t+1456, 2)
        require(pair == b'\x04\x04', 'double INIT')
        return pair
    block = read_serial(out, t, 6)
    require(block[:2] == b'\1\2', 'data flag/count')
    s = sum(int.from_bytes(block[i:i+2], 'little') for i in (0, 2))
    require(int.from_bytes(block[4:], 'little') == (s & 65535) + (s >> 16),
            'end-around checksum')
    return block


def rsp():
    trials = []
    for data, checksum in ((0x219A, 0x239B), (0xFDFF, 0x0001), (0xFFFE, 0x0200),
                           (0xFDFE, 0xFFFF), (0xFFFE, None)):
        tx = data.to_bytes(2, 'little')
        if checksum is None:
            levels = serial_peer(40, [4]) + serial_peer(8000, [16])
            expected, rx = b'\4\4', b'\4\x10'
        else:
            levels = serial_peer(40, [16])
            expected, rx = b'\1\2' + tx + checksum.to_bytes(2, 'little'), b'\x10\0'
        trials.append(dict(tx=tx, ticks=9300, input=levels, expected=expected, rx=rx,
                           damage=('out', 1130)))
    add('DEC Radial Serial Protocol data packet', 'Serial storage',
        'https://www.bitsavers.org/pdf/dec/dectape/tu58/EK-0TU58-UG-004_TU58_DECtape_II_Users_Guide_Dec83.pdf#page=25',
        'At nominal 9600 baud the host sees Continue on IN and sends a two-byte RSP data packet with end-around checksum on OUT, or responds to INIT with Break and two INITs and samples the next flag, excluding tape commands and end packets.',
        1, rsp_program(), read_rsp, trials)


rsp()


def kermit_program():
    """Check a short D packet and synthesize a same-sequence Y or N."""
    a = serial_code(1)
    # Add each set bit directly to X. Either branch takes three ticks.
    a += ['accum:', 'WAIT IN LOW 32', 'DELAY 51', 'TEST IN LOW 104']
    for j in range(8):
        a += ['TAKE IN MSB 101', f'J1 add{j}', f'JMP end{j}', f'add{j}:',
              f'ADDI {1 << j}', f'end{j}:']
    a += ['TEST IN HIGH 1', 'RET']
    # Fold bits 7:6 into the bottom six, then translate to printable ASCII.
    a += ['fold:', 'CRC_LO_X', 'ANDI 192', 'JXZ plus0', 'XORI 64', 'JXZ plus1',
          'XORI 192', 'JXZ plus2', 'X_CRC_LO', 'ADDI 3', 'JMP mask',
          'plus2:', 'X_CRC_LO', 'ADDI 2', 'JMP mask',
          'plus1:', 'X_CRC_LO', 'ADDI 1', 'JMP mask', 'plus0:', 'X_CRC_LO',
          'mask:', 'ANDI 63', 'ADDI 32', 'RET']
    # TX[0] is the data count, TX[1] is the expected sequence (unbiased).
    a += ['main:', 'CALL get', 'X_RX', 'XORI 1', 'JXZ size', 'JMP early',
          'size:', 'X_PAYLOAD', 'CRC_HI_X', 'ADDI 35', 'CALL get', 'X_XOR_RX',
          'JXZ seq', 'early:', 'NEXT', 'JMP done', 'seq:', 'NEXT',
          'X_PAYLOAD', 'ADDI 32', 'CALL get', 'X_XOR_RX', 'JXZ kind', 'JMP done',
          'kind:', 'CALL get', 'X_RX', 'XORI 68', 'JXZ start', 'JMP done',
          'start:', 'X_PAYLOAD', 'ADDI 135', 'data:', 'ADDI 1', 'CALL accum',
          'CRC_LO_X', 'X_CRC_HI', 'ADDI 255', 'CRC_HI_X', 'JXZ check',
          'X_CRC_LO', 'JMP data', 'check:', 'X_CRC_LO', 'CALL fold', 'CALL get',
          'X_XOR_RX', 'CRC_HI_X', 'CALL get', 'X_RX', 'XORI 13', 'JXZ decide',
          'JMP done', 'decide:', 'X_CRC_HI', 'JXZ yes',
          'LDX 78', 'RX_X', 'X_PAYLOAD', 'ADDI 145', 'JMP send',
          'yes:', 'LDX 89', 'RX_X', 'X_PAYLOAD', 'ADDI 156',
          'send:', 'DELAY 52', 'CALL fold', 'CRC_HI_X', 'BYTE 1', 'CALL put', 'BYTE 35',
          'CALL put', 'X_PAYLOAD', 'ADDI 32', 'TX_X', 'CALL put', 'TX_RX',
          'CALL put', 'X_CRC_HI', 'TX_X', 'CALL put', 'BYTE 13', 'CALL put',
          'done:', 'HALT']
    return a


def read_kermit(out, clk, aux):
    t = out.find(b'\0')
    require(t >= 7300 and cell(out, 0, t), 'early Kermit reply')
    # A reply follows a complete packet of 6 overhead + 1..8 data bytes.
    length, lag = divmod(t-32, 1040)
    require(7 <= length <= 14 and lag < 104, 'reply turnaround')
    packet = read_serial(out, t, 6)
    mark, length, seq, kind, check, end = packet
    require(mark == 1 and length == 35 and end == 13, 'short packet')
    require(32 <= seq < 96 and kind in b'YN', 'Kermit response')
    octet = (length + seq + kind) % 256
    require(check == 32 + ((octet % 64 + octet // 64) % 64), 'type 1 block check')
    return packet


def kermit_listener():
    """Check framing, return sequence and type, and compute check discrepancy."""
    def fixed(value):
        return (['WAIT IN LOW 240', 'DELAY 51', 'TEST IN LOW 104'] +
                [f"TEST IN {('LOW', 'HIGH')[b]} 104" for b in bits_of(value)] +
                ['TEST IN HIGH 1'])

    a = ['JMP reply'] + serial_get(1) + ['reply:'] + fixed(1) + fixed(35)
    # For N and Y the sum is 145..219, hence bit 7 contributes two.
    a += ['CALL get', 'X_RX', 'NEXT', 'CALL get', 'J1 y', 'ADDI 113', 'JMP sum',
          'y:', 'ADDI 124', 'sum:', 'NEXT', 'CRC_LO_X', 'ANDI 64', 'JXZ two',
          'X_CRC_LO', 'ADDI 3', 'JMP check', 'two:', 'X_CRC_LO', 'ADDI 2',
          'check:', 'ANDI 63', 'ADDI 32', 'CALL get', 'X_XOR_RX', 'RX_X']
    return '\n'.join(a + fixed(13) + ['HALT'])


def kermit():
    tests = []
    # Fixed checks make the single-bit corruption in the third packet explicit.
    for seq, data, chk, reply, check in (
            (3, b'Map', 0x4d, 89, 0x41), (63, b'AB12', 0x52, 89, 0x3e),
            (63, b'AB12', 0x53, 78, 0x33), (0, b'Wire', 0x42, 89, 0x3e)):
        length = len(data)+35
        wire = bytes([1, length, 32+seq, 68]) + data + bytes([chk, 13])
        packet = bytes([1, 35, seq+32, reply, check, 13])
        tests.append(dict(tx=bytes([len(data), seq]), input=serial_peer(32, wire),
                          ticks=17000, rx=bytes([length, reply]), expected=packet,
                          damage=('out', 32+1040*len(wire)+80)))
    add('Kermit short data packet exchange', 'Serial file transfer',
        'https://www.kermitproject.org/kpackets.html',
        'At nominal 9600 baud a receiver checks a sequenced short D packet on IN, folds the type 1 sum and constructs an ACK or NAK on OUT, with a prearranged count and no quoting, file storage or session negotiation.',
        1, kermit_program(), read_kermit, tests, listener=kermit_listener(),
        listen_expect=lambda t: t['expected'][2:4] + bytes(1),
        listen_scope='Checks the marker, length, CR and 8N1 samples and returns sequence, type and checksum discrepancy assuming Y or N, with the exact type checked by the host.')


kermit()


def bsc_program():
    """Receive transparent EBCDIC text and check both BCC bytes by residue."""
    a = ['LDX 128', 'POLY_HI_X', 'LDX 5', 'POLY_LO_X',
         'WAIT IN LOW 64', 'DELAY 51']
    # The first low is the second bit of 55. First SYN serves as leading pad.
    header = (0x55, 0x55, 0x32, 0x32, 0x32, 0x10, 0x02)
    for bit in [b for x in header for b in bits_of(x)][1:]:
        a += [f"TEST IN {('LOW', 'HIGH')[bit]} 104"]
    get = ['TAKE IN LSB 104']*7 + ['TAKE IN LSB 64']
    digest = ['X_RX'] + [f'CRCP {i}' for i in range(8)]
    a += ['read:'] + get + ['X_RX', 'XORI 16', 'JXZ escape', 'DELAY 1', 'JMP data',
                            'escape:', 'DELAY 36'] + get
    # DLE DLE counts once, DLE ETX includes just the ETX in the CRC.
    a += ['X_RX', 'XORI 3', 'JXZ etx', 'XORI 19', 'JXZ data', 'JMP reject',
          'data:'] + digest + ['DELAY 23', 'JMP read', 'etx:'] + digest + ['DELAY 27']
    a += (['TAKE IN LSB 104']*7 + ['TAKE IN LSB 95'] + digest)*2
    a += ['TEST IN HIGH 104']*7 + ['TEST IN HIGH 52', 'X_CRC_HI', 'JXZ lower',
                                     'JMP nak', 'lower:', 'X_CRC_LO', 'JXZ ack',
                                     'nak:', 'LDX 61', 'JMP answer', 'ack:', 'X_PAYLOAD',
                                     'answer:', 'RX_X', 'DELAY 832']
    # TX shifts just after falling edges. One subroutine per continuous octet.
    for v in (85, 85, 50, 50):
        a += [f'BYTE {v}', 'CALL put', 'DELAY 3']
    a += ['BYTE 50', 'CALL put', 'XORI 61', 'JXZ negative', 'DELAY 1', 'BYTE 16',
          'CALL put', 'DELAY 3', 'negative:', 'TX_RX', 'CALL put', 'DELAY 3',
          'BYTE 255', 'CALL put', 'DELAY 6', 'PIN CLK LOW 52', 'JMP stop',
          'put:']
    a += ['PIN CLK LOW 2', 'SEND OUT LSB 50', 'PIN CLK HIGH 52'] * 7
    a += ['PIN CLK LOW 2', 'SEND OUT LSB 50', 'PIN CLK HIGH 44', 'RET',
          'reject:', 'LDX 0', 'RX_X', 'stop:', 'HALT']
    return a


def read_bsc(out, clk, aux):
    """Clocked BSC response. Read operation, ACK phase and final pad."""
    require(len(clk) == len(out) == len(aux) and not any(aux), 'extra line')
    first = clk.find(b'\x01')
    t = first-52
    require(t > 12*832 and not any(clk[:t]) and cell(out, 0, t), 'early response')
    require((t-32) % 832 < 52, 'BSC character phase')
    symbols = []
    previous = 1
    while t+52 < len(clk) and clk[t+52]:
        require(not cell(clk, t, 52) and cell(clk, t+52, 52), 'BSC clock')
        require(cell(out, t, 2) == previous, 'data hold')
        previous = cell(out, t+2, 102)
        symbols.append(previous)
        t += 104
    idle(clk, t, 0)
    idle(out, t)
    require(len(symbols) in (56, 64), 'response length')
    octets = bytes(little(symbols[i:i+8]) for i in range(0, len(symbols), 8))
    require(octets[:5] == b'\x55\x55\x32\x32\x32' and octets[-1] == 255, 'sync or pad')
    response = octets[5:-1]
    require(response in (b'\x10\x61', b'\x10\x70', b'\x3d'), 'BSC reply')
    return response


def bsc():
    tests = []
    # Literal transparent field, end delimiter and CRC-16, least significant bit first.
    for phase, block, response in (
            (0x61, '10 10 32 03 10 03 E5 FE', '10 61'),
            (0x70, '23 45 10 03 83 5B', '10 70'),
            (0x61, '10 10 32 03 10 03 E5 FF', '3D'),
            (0x61, 'FF 10 10 10 10 10 03 7C 10', '10 61')):
        wire = bytes.fromhex('55 55 32 32 32 10 02 ' + block + ' FF')
        peer = transitions(32, 104, [b for octet in wire for b in bits_of(octet)])
        reply = bytes.fromhex(response)
        tests.append(dict(tx=bytes([phase]), ticks=22500, input=peer, rx=reply[-1:],
                          expected=reply, damage=('clk', 32+832*(len(wire)+1)+70)))
    add('IBM Bisync transparent text exchange', 'Synchronous computer link',
        'https://www.bitsavers.org/pdf/ibm/datacomm/GA27-3004-2_General_Information_Binary_Synchronous_Communications_Oct70.pdf#page=23',
        'At 104 µs per synchronous bit a receiver checks a transparent EBCDIC text block on IN, removes doubled DLEs and uses the CRC residue to send a clocked ACK or NAK on OUT and CLK, with preset ACK phase and no payload storage or modem.',
        1, bsc_program(), read_bsc, tests, wide=True)


bsc()
