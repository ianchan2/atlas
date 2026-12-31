"""Five small wired stations. Inputs are scripted peers, decoders see OUT alone."""

CASES = []


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def peer(start, data, width=52, even=True):
    """Schedule raw UART cells before the two input synchronizer clocks."""
    events = []
    level = 1
    for value in data:
        bits = [0] + [(value >> j) & 1 for j in range(8)]
        if even:
            bits.append(sum(bits) & 1)
        for bit in bits + [1]:
            if bit != level:
                events.append((start, bit))
                level = bit
            start += width
    return events


def uart(line, width=52, even=True):
    """Check every tick of each character. Return bytes and extra mark times."""
    end = 0
    gaps = []
    data = bytearray()
    n = 10 + int(even)
    while True:
        k = line.find(b'\x00', end)
        stop = len(line) if k == -1 else k
        need(line.count(1, end, stop) == stop-end, 'mark')
        if k == -1:
            need(data and stop > end, 'missing frame or final idle')
            return bytes(data), gaps
        gaps.append(k-end)
        end = k+n*width
        need(end <= len(line), 'truncated character')
        cells = line[k:end:width]
        for i, v in enumerate(cells):
            j = k+i*width
            need(v in (0, 1) and line.count(v, j, j+width) == width, 'split cell')
        need(cells[0] == 0 and cells[-1] == 1, 'start or stop')
        if even:
            need(sum(cells[1:-1]) % 2 == 0, 'parity')
        data.append(sum(bit << j for j, bit in enumerate(cells[1:9])))


def read(width, even, wait):
    """Lane routine. Resync on every start, sample mid-cell, leave byte in RX and X."""
    s = ['read:', f'WAIT IN LOW {wait}', 'center:', f'DELAY {width//2-1}',
         f'TEST IN LOW {width}']
    s += [f'TAKE IN LSB {width}'] * 7
    if even:
        # The left-justified degree-one polynomial reduces the eight data bits.
        s += [f'TAKE IN LSB {width-15}', 'RESET_CODEC', 'LDX 128', 'POLY_HI_X', 'X_RX']
        s += [f'CRCP {i}' for i in range(8)]
        s += ['X_CRC_HI', 'JXZ zero', 'DELAY 1', f'TEST IN HIGH {width-2}',
              'JMP stop', 'zero:', f'TEST IN LOW {width}', 'stop:', 'LDX 0', 'CRC_HI_X']
    else:
        s += [f'TAKE IN LSB {width}']
    return s + ['TEST IN HIGH 1', 'X_RX', 'RET']


def write(width, even):
    """Send X. Adjacent load/call pairs give one stop bit including call overhead."""
    s = ['write:', 'TX_X', f'PIN OUT LOW {width}']
    if even:
        s[-1] = f'PIN OUT LOW {width-8}'
        s += [f'CRCP {i}' for i in range(8)]
        s += [f'SEND OUT LSB {width}'] * 7
        s += [f'SEND OUT LSB {width-2}', 'X_CRC_HI', 'TX_X', f'SEND OUT MSB {width}',
              f'PIN OUT HIGH {width-8}', 'LDX 0', 'CRC_HI_X']
    else:
        s += [f'SEND OUT LSB {width}'] * 8 + [f'PIN OUT HIGH {width-6}']
    return s + ['RET']


def send(s, values):
    for value in values:
        s += [f'LDX {value}' if isinstance(value, int) else value, 'CALL write']


def expect(s, values, sync=False):
    """Compare received fields on the lane, taking the refusal path on mismatch."""
    for value in values:
        label = f'field{len(s)}'
        s += ['CALL sync' if sync else 'CALL read', f'XORI {value}', f'JXZ {label}',
              'JMP reject', label+':']
        sync = False


def program(s, width=52, even=True, listener=False, wait=16):
    # A failed byte comparison fills the remaining results with FF and stops.
    # Physical TEST failures and WAIT timeouts are separate instruction faults.
    # Use the longer search only across a handshake or initial reply gap.
    s += ['JMP done']
    if 'CALL sync' in s:
        s += ['sync:', 'WAIT IN LOW 208', 'JMP center']
    s += read(width, even, wait)
    if not listener:
        s += write(width, even)
    s += ['reject:', 'LDX 255', 'RX_X', 'JLAST done', 'NEXT', 'JMP reject',
          'done:', 'HALT']
    return '\n'.join(s)


def add(name, family, url, scope, source, decoder, trials, listen=None):
    case = dict(name=name, family=family, url=url, scope=scope, clock=1,
                asm=source, decode=decoder, trials=trials)
    if listen is not None:
        code, result, limits = listen
        case.update(listener=code, listen_expect=result, listen_scope=limits)
    CASES.append(case)


# Siemens 3964R. The two data bytes can each be DLE, even both at once.
def block_decode(out, clk, aux):
    wire, gaps = uart(out, 104)
    need(len(wire) >= 6 and wire[0] == 2, 'STX')
    # Only a new connection attempt has a second permission interval.
    attempts = 2 if gaps[2] > 1000 else 1
    need(wire[:attempts] == b'\x02'*attempts, 'repeated STX')
    need(all(1144 <= g <= 2000 for g in gaps[1:attempts+1]), 'permission interval')
    need(all(g <= 16 for g in gaps[attempts+1:]), 'intercharacter gap')
    need(wire[-3:-1] == b'\x10\x03', 'DLE ETX')
    residue = 0
    for v in wire[attempts:]:
        residue ^= v
    need(residue == 0, 'longitudinal parity')
    logical = bytearray()
    i = attempts
    while i < len(wire)-3:
        v = wire[i]
        logical.append(v)
        i += 1
        if v == 16:
            need(i < len(wire)-3 and wire[i] == 16, 'DLE transparency')
            i += 1
    need(len(logical) == 2, 'block size')
    return bytes([attempts]) + logical


def block():
    s = ['RESET_CODEC', 'LDX 128', 'POLY_HI_X']
    send(s, [2])
    s += ['CALL read', 'XORI 16', 'JXZ granted', 'X_RX', 'XORI 21', 'JXZ again',
          'JMP reject', 'again:', 'DELAY 200']
    send(s, [2])
    expect(s, [16])
    s += ['LDX 21', 'RX_X', 'granted:', 'DELAY 200']
    # Retain the first handshake result for POP. A doubled DLE contributes zero.
    send(s, ['X_PAYLOAD'])
    s += ['X_PAYLOAD', 'XORI 16', 'JXZ double1', 'X_PAYLOAD', 'JMP first',
          'double1:', 'LDX 16', 'CALL write', 'LDX 0', 'first:', 'NEXT', 'RX_X']
    send(s, ['X_PAYLOAD'])
    s += ['X_PAYLOAD', 'XORI 16', 'JXZ double2', 'JMP close',
          'double2:', 'LDX 16', 'CALL write', 'close:']
    send(s, [16, 3])
    s += ['X_PAYLOAD', 'XORI 16', 'JXZ sum', 'X_PAYLOAD', 'sum:',
          'X_XOR_RX', 'XORI 19', 'CALL write']
    expect(s, [16])
    # STX is legal as the first data byte too. When the second character is
    # 02, sample just inside the next start slot. A mark means another grant
    # interval. A space means 02 was data and the next start is in progress.
    b = []
    expect(b, [2])
    b += ['CALL read', 'XORI 2', 'JXZ probe', 'JMP first', 'probe:', 'DELAY 67',
          'TAKE IN MSB 1', 'J1 retry', 'LDX 2', 'RX_X', 'JMP first',
          'retry:', 'CALL read', 'first:', 'X_RX', 'XORI 16', 'JXZ copyone',
          'JMP nextbyte', 'copyone:']
    expect(b, [16])
    b += ['nextbyte:', 'NEXT', 'CALL read', 'XORI 16', 'JXZ copytwo', 'JMP endblock',
          'copytwo:']
    expect(b, [16])
    b += ['endblock:', 'NEXT']
    expect(b, [16, 3])
    b += ['CALL read']

    trials = []
    for data, retry in ((b'\x02\x84', False), (b'\x10\x37', False),
                        (b'\x10\x37', True), (b'\x10\x10', True)):
        first = 21 if retry else 16
        pin = peer(1400, [first], 104)
        if retry:
            pin += peer(4200, [16], 104)
        # Even the longest stuffed block is complete before this acknowledgement.
        ack = 11600 + 2800*retry
        pin += peer(ack, [16], 104)
        bcc = 19
        for v in data:
            if v != 16:
                bcc ^= v
        trials.append(dict(tx=data, input=pin, rx=bytes([first, 16]), ticks=ack+1220,
                           listen=data+bytes([bcc]),
                           expected=bytes([1+retry])+data, damage=('out', 1090)))
    add('3964R transparent block with retry', 'Industrial point-to-point',
        'https://cache.industry.siemens.com/dl/files/093/59057093/att_896038/v2/s71500_cm_ptp_function_manual_en-US_en-US.pdf#page=55',
        'At 104 µs per 8E1 bit OUT sends STX and a two-byte block with DLE doubling and lane XOR, checking IN for permission, one optional setup retry and final DLE, excluding contention and data retransmission.',
        program(s, 104, wait=64), block_decode, trials,
        (program(b, 104, listener=True, wait=32), lambda t: t['listen'],
         'B distinguishes a repeated STX by the permission gap, checks parity and stuffing and returns two logical bytes and the BCC for XOR verification.'))


# OSDP v2.1.5. An already synchronized control panel at sequence number one.
def osdp_decode(out, clk, aux):
    wire, gaps = uart(out, even=False)
    need(7 <= len(wire) <= 9 and not any(gaps[1:]), 'OSDP character spacing')
    need(wire[:2] == b'\x53\x87' and int.from_bytes(wire[2:4], 'little') == len(wire),
         'SOM, reply address or length')
    need(wire[4] == 1 and sum(wire) % 256 == 0, 'sequence, mode or checksum')
    need((wire[5] == 64 and len(wire) == 7) or
         (wire[5] == 72 and len(wire) == 9 and max(wire[6:8]) <= 1), 'status report')
    return wire[5:-1]


def osdp():
    # Command checksums are 3E for POLL and 3A for LSTAT.
    s = []
    expect(s, [83, 7, 7, 0, 1])
    s += ['CALL read', 'XORI 96', 'JXZ poll', 'X_RX', 'XORI 100', 'JXZ status',
          'JMP reject', 'poll:']
    expect(s, [62])
    s += ['DELAY 1810']
    send(s, [83, 135, 7, 0, 1, 64, 222])
    s += ['LDX 96', 'RX_X', 'JMP done', 'status:']
    expect(s, [58])
    # Store tamper and power as separate bytes. Compute the two's complement
    # checksum from the fixed header sum plus these two flags.
    # D4 minus the two flag bits is the status checksum.
    s += ['DELAY 1810', 'X_PAYLOAD', 'ANDI 1', 'CRC_HI_X', 'X_PAYLOAD', 'ANDI 2',
          'JXZ normal', 'LDX 1', 'normal:', 'CRC_LO_X', 'X_CRC_HI', 'XORI 255',
          'ADDI 213', 'RX_X', 'X_CRC_LO', 'JXZ ready', 'X_RX', 'ADDI 255', 'RX_X',
          'ready:']
    send(s, [83, 135, 9, 0, 1, 72, 'X_CRC_HI', 'X_CRC_LO', 'X_RX'])
    s += ['LDX 100', 'RX_X']

    b = []
    expect(b, [83, 135], sync=True)
    b += ['CALL read', 'XORI 7', 'JXZ short', 'X_RX', 'XORI 9', 'JXZ long',
          'JMP reject', 'short:']
    expect(b, [0, 1, 64])
    b += ['NEXT']
    expect(b, [222])
    b += ['JMP done', 'long:']
    expect(b, [0, 1, 72])
    b += ['NEXT', 'CALL read', 'ANDI 254', 'JXZ power', 'JMP reject',
          'power:', 'X_RX', 'CRC_LO_X', 'CALL read', 'ANDI 254', 'JXZ flags',
          'JMP reject', 'flags:', 'X_CRC_LO', 'J1 failure', 'JMP count',
          'failure:', 'ADDI 1', 'count:', 'XORI 255', 'ADDI 213', 'CRC_LO_X',
          'CALL read', 'X_CRC_LO', 'X_XOR_RX', 'JXZ done', 'JMP reject']

    tests = []
    for flags, cmd in ((1, 96), (1, 100), (2, 100), (3, 100), (0, 100)):
        request = bytes((83, 7, 7, 0, 1, cmd))
        pin = peer(1800, request+bytes([-sum(request) % 256]), even=False)
        body = bytes((72, flags & 1, flags >> 1)) if cmd == 100 else bytes([64])
        check = -sum(bytes((83, 135, 6+len(body), 0, 1))+body) % 256
        tests.append(dict(tx=bytes([flags]), input=pin, rx=bytes([cmd]), expected=body,
                          listen=bytes([body[0], check]), ticks=12100, damage=('out', 7700)))
    add('OSDP panel poll and local status', 'Wired site supervision',
        'https://s3-us-west-1.amazonaws.com/ptab-filings%2FIPR2023-00046%2F1014#page=9',
        'At 52 µs per 8N1 bit a status station checks a checksum-mode POLL or LSTAT on IN and sends ACK or a two-flag report on OUT, assuming no pending events and omitting secure messaging and sequence history.',
        program(s, even=False, wait=32), osdp_decode, tests,
        (program(b, even=False, listener=True), lambda t: t['listen'],
         'B checks framing, fixed fields, length, flag ranges and the checksum and returns the reply code and check byte.'))


def terminator(s):
    """Test an 8E1 16h delimiter without overwriting the preceding result."""
    s += ['WAIT IN LOW 16', 'DELAY 25', 'TEST IN LOW 52']
    for v in (0, 1, 1, 0, 1, 0, 0, 0, 1):
        s += ['TEST IN HIGH 52' if v else 'TEST IN LOW 52']
    s += ['TEST IN HIGH 1']


# IEC 60870-5-101 unbalanced outstation. COT, link and common addresses each
# occupy one byte, object addresses two. One queued event and one cyclic value.
def tele_decode(out, clk, aux):
    wire, gaps = uart(out)
    need(not any(gaps[1:]) and len(wire) in (15, 17), 'FT1.2 length or gaps')
    need(wire[0] == wire[3] == 104 and wire[1] == wire[2] == len(wire)-6, 'FT1.2 header')
    need(wire[-1] == 22 and sum(wire[4:-2]) % 256 == wire[-2], 'FT1.2 end or sum')
    ctrl, link, kind, vsq, cause, common = wire[4:10]
    ioa = int.from_bytes(wire[10:12], 'little')
    value = wire[12:-2]
    need(link == common == 7 and vsq == 1, 'station or object count')
    if kind == 1:
        need((ctrl, cause, ioa) == (8, 3, 100) and len(value) == 1 and
             not value[0] & 14, 'single-point information')
    else:
        need((kind, ctrl, cause, ioa) == (11, 40, 1, 101) and len(value) == 3 and
             value[1:] == b'\x00\x00', 'scaled value or quality')
    return bytes((kind, value[0]))


def telecontrol():
    # The sums of the constant user octets are 127 and 168.
    s = []
    expect(s, [16])
    s += ['CALL read', 'XORI 122', 'JXZ event', 'X_RX', 'XORI 123', 'JXZ cyclic',
          'JMP reject', 'event:']
    expect(s, [7, 129, 22])
    s += ['X_PAYLOAD', 'ANDI 14', 'JXZ valid', 'JMP reject', 'valid:',
          'DELAY 1300', 'X_PAYLOAD', 'ADDI 127', 'RX_X']
    send(s, [104, 9, 9, 104, 8, 7, 1, 1, 3, 7, 100, 0, 'X_PAYLOAD', 'X_RX', 22])
    # The event occupies the first queue position, the measurement the second.
    s += ['X_RX', 'CRC_LO_X', 'LDX 122', 'RX_X', 'NEXT', 'X_CRC_LO', 'RX_X',
          'JMP done', 'cyclic:']
    expect(s, [7, 130, 22])
    s += ['LDX 123', 'RX_X', 'NEXT', 'DELAY 1300', 'X_PAYLOAD', 'ADDI 168', 'RX_X']
    send(s, [104, 11, 11, 104, 40, 7, 11, 1, 1, 7, 101, 0, 'X_PAYLOAD', 0, 0, 'X_RX', 22])

    b = []
    expect(b, [104], sync=True)
    b += ['CALL read', 'XORI 9', 'JXZ point', 'X_RX', 'XORI 11', 'JXZ scaled',
          'JMP reject', 'point:']
    expect(b, [9, 104, 8, 7, 1])
    b += ['NEXT']
    expect(b, [1, 3, 7, 100, 0])
    b += ['CALL read', 'ANDI 14', 'JXZ legal', 'JMP reject', 'legal:', 'NEXT',
          'JMP check', 'scaled:']
    expect(b, [11, 104, 40, 7, 11])
    b += ['NEXT']
    expect(b, [1, 1, 7, 101, 0])
    b += ['CALL read', 'NEXT']
    expect(b, [0, 0])
    b += ['check:', 'CALL read']
    terminator(b)

    trials = []
    for point, value, cls in ((1, 212, 1), (1, 212, 2), (0x20, 37, 1), (0x20, 37, 2)):
        fc = 0x79+cls
        pin = peer(192, [16, fc, 7, fc+7, 22])
        if cls == 1:
            data = bytes((8, 7, 1, 1, 3, 7, 100, 0, point))
        else:
            data = bytes((40, 7, 11, 1, 1, 7, 101, 0, value, 0, 0))
        check = sum(data) & 255
        seen = bytes([data[2], data[8]])
        trials.append(dict(tx=bytes([point, value]), input=pin, ticks=14200,
                           expected=seen, listen=seen+bytes([check]), rx=bytes([fc, check]),
                           damage=('out', 4830)))
    add('IEC 60870-5-101 class polling', 'Utility telecontrol',
        'https://library.e.abb.com/public/08d6bcc883a1159ec1257b0c0056134c/rec523_IECprotENc.pdf#page=7',
        'At 52 µs per 8E1 bit a class 1 or 2 poll on IN selects a spontaneous single point or cyclic scaled measurement with access demand on OUT, using fixed FCB and no link reset or duplicate history.',
        program(s), tele_decode, trials,
        (program(b, listener=True), lambda t: t['listen'],
         'B checks frame fields, parity and end, returning type, variable value and checksum for separate sum verification.'))


# DL/T 645-2007, clauses 5 and 7.1 and the voltage entries in Annex A.
def meter_decode(out, clk, aux):
    wire, gaps = uart(out)
    need(len(wire) == 18 and not any(gaps[1:11]+gaps[12:14]+gaps[15:]) and
         gaps[11] <= 3 and gaps[14] <= 1,
         'meter byte count or spacing')
    need(wire[0] == wire[7] == 104 and int.from_bytes(wire[1:7], 'little') == 1,
         'meter address')
    need(wire[8:10] == b'\x91\x06' and wire[-1] == 22 and
         sum(wire[:-2]) % 256 == wire[-2], 'read control, length, end or sum')
    data = bytes((x-51) & 255 for x in wire[10:16])
    need(int.from_bytes(data[:4], 'little') in (0x02010100, 0x02010200), 'voltage ID')
    need(data[5] == 0x23 and data[4] >> 4 <= 9 and data[4] & 15 <= 9, 'voltage BCD')
    return bytes([data[1], data[4], data[5]])


def meter():
    # Keep the calls unrolled. The parity routine has jumps outside the
    # caller's range, which would cancel a surrounding hardware LOOP.
    s = []
    expect(s, [254]*4 + [104, 1] + [0]*5 + [104, 17, 4, 51])
    s += ['CALL read', 'XORI 52', 'JXZ phaseA', 'X_RX', 'XORI 53', 'JXZ phaseB',
          'JMP reject', 'phaseA:']
    expect(s, [52, 53, 182, 22])
    s += ['JMP quiet', 'phaseB:']
    expect(s, [52, 53, 183, 22])
    # The current queue position now identifies the selected channel.
    # The reply sum has a fixed contribution of 193 on A, 194 on B.
    # This includes the offset added to the low byte of the voltage.
    s += ['LDX 2', 'RX_X', 'NEXT', 'quiet:'] + ['DELAY 4000']*5
    # Reject digits A..F in either nibble of the selected queue byte.
    # A nondecimal digit has both bits of mask A or both bits of mask C.
    for mask in (10, 12, 160, 192):
        s += ['X_PAYLOAD', f'ANDI {mask}', f'XORI {mask}', 'JXZ reject']
    s += ['DELAY 484', 'X_PAYLOAD', 'ADDI 193', 'JLAST extra', 'JMP sum',
          'extra:', 'ADDI 1', 'sum:', 'RX_X']
    send(s, [104, 1, 0, 0, 0, 0, 0, 104, 145, 6, 51])
    s += ['JLAST second', 'LDX 52', 'JMP ident', 'second:', 'DELAY 1', 'LDX 53',
          'ident:', 'CALL write']
    send(s, [52, 53])
    s += ['X_PAYLOAD', 'ADDI 51', 'CALL write']
    send(s, [86, 'X_RX', 22])
    s += ['JLAST done', 'X_RX', 'CRC_LO_X', 'LDX 1', 'RX_X', 'NEXT', 'X_CRC_LO', 'RX_X']

    # Wait through the quiet interval before arming the bounded start search.
    b = ['DELAY 4096']*5
    expect(b, [104, 1, 0, 0, 0, 0, 0, 104, 145, 6, 51], sync=True)
    b += ['CALL read', 'ADDI 205', 'RX_X', 'NEXT']
    expect(b, [52, 53])
    b += ['CALL read', 'ADDI 205', 'RX_X', 'NEXT']
    expect(b, [86])
    b += ['CALL read']
    terminator(b)

    trials = []
    for a, v, phase in ((0x15, 0x84, 1), (0x15, 0x84, 2), (0x00, 0x99, 1), (0x00, 0x99, 2)):
        address = bytes.fromhex('68 01 00 00 00 00 00 68')
        ident = (0x02010000 + (phase << 8)).to_bytes(4, 'little')
        field = bytes(x+0x33 for x in ident)
        req = address+b'\x11\x04'+field
        pin = peer(180, b'\xfe'*4+req+bytes((sum(req) % 256, 22)))
        low = a if phase == 1 else v
        check = sum(address+b'\x91\x06'+field+bytes((low+0x33, 0x23+0x33))) % 256
        trials.append(dict(tx=bytes([a, v]), input=pin, ticks=42600,
                           expected=bytes([phase, low, 0x23]), rx=bytes([phase, check]),
                           listen=bytes([phase, low, check]), damage=('out', 32600)))
    add('DL/T 645 phase voltage read', 'Wired energy metering',
        'https://www.hodacigna.com/static/upload/file/20231011/1697020286775347.pdf#page=13',
        'At 52 µs per 8E1 bit a wired meter checks four wake bytes and an addressed phase A or B request on IN and sends offset BCD and a lane checksum on OUT after 20 ms, limited to 230.0 through 239.9 V and no subsequent frames.',
        program(s), meter_decode, trials,
        (program(b, listener=True, wait=8), lambda t: t['listen'],
         'B samples the reply after a fixed blind interval, checks fixed fields and parity, subtracts 33 hex from phase and low voltage byte and returns both plus the sum for checking.'))


# SEMI E4 and E5. A factory host receives S1F1 and returns S1F2 with L[0].
def secs_decode(out, clk, aux):
    wire, gaps = uart(out, even=False)
    need(len(wire) == 18 and wire[:3] == b'\x04\x06\x05', 'EOT ACK ENQ')
    need(13*520 <= gaps[1] <= 8500 and 250 <= gaps[2] <= 500 and
         520 <= gaps[3] <= 2000 and not any(gaps[4:]), 'block or handshake spacing')
    n = wire[3]
    block = wire[4:-2]
    need(n == len(block) == 12 and sum(block) == int.from_bytes(wire[-2:], 'big'),
         'SECS length or checksum')
    device = int.from_bytes(block[:2], 'big')
    system = int.from_bytes(block[6:10], 'big')
    need(device in (1, 2) and block[2:6] == b'\x01\x02\x80\x01' and
         system < 64 and block[10:] == b'\x01\x00', 'S1F2 header or empty list')
    return bytes((device, system))


def secs():
    s = ['X_PAYLOAD', 'XORI 1', 'JXZ valid', 'X_PAYLOAD', 'XORI 2', 'JXZ valid',
         'JMP reject', 'valid:']
    expect(s, [5])
    s += ['DELAY 200']
    send(s, [4])
    expect(s, [10, 128])
    s += ['CALL read', 'X_PAYLOAD', 'X_XOR_RX', 'JXZ address', 'JMP reject', 'address:']
    expect(s, [129, 1, 128, 1, 0, 0, 0])
    # Store the received system byte and the expected low sum. The admitted
    # range keeps the primary sum in 01xx and the secondary sum in 00xx.
    s += ['CALL read', 'CRC_LO_X', 'ANDI 192', 'JXZ tag', 'JMP reject', 'tag:',
          'X_PAYLOAD', 'XORI 1', 'JXZ one', 'X_CRC_LO', 'ADDI 133', 'JMP sum',
          'one:', 'X_CRC_LO', 'ADDI 132', 'sum:', 'CRC_HI_X', 'CALL read',
          'XORI 1', 'JXZ low', 'CALL read', 'JMP nak', 'low:', 'CALL read',
          'X_CRC_HI', 'X_XOR_RX', 'JXZ accept', 'nak:', 'DELAY 200']
    send(s, [21])
    s += ['JMP reject', 'accept:', 'DELAY 200']
    send(s, [6])
    s += ['DELAY 320']
    send(s, [5])
    expect(s, [4])
    # Clear R and W, change F1 to F2 and include a two-byte empty list.
    s += ['DELAY 200', 'X_CRC_HI', 'ADDI 2', 'CRC_HI_X']
    send(s, [12, 0, 'X_PAYLOAD', 1, 2, 128, 1, 0, 0, 0, 'X_CRC_LO', 1, 0, 0, 'X_CRC_HI'])
    expect(s, [6])
    s += ['X_CRC_LO', 'RX_X']

    b = []
    expect(b, [4])
    expect(b, [6, 5, 12, 0], sync=True)
    b += ['CALL read', 'CRC_LO_X', 'NEXT']
    expect(b, [1, 2, 128, 1, 0, 0, 0])
    b += ['CALL read', 'CRC_HI_X', 'ANDI 192', 'JXZ small', 'JMP reject', 'small:', 'NEXT']
    expect(b, [1, 0, 0])
    # Independently subtract the device-dependent constant from the wire sum.
    b += ['CALL read', 'X_CRC_LO', 'XORI 1', 'JXZ devone', 'X_CRC_LO',
          'XORI 2', 'JXZ devtwo', 'JMP reject', 'devone:', 'X_RX', 'ADDI 122',
          'JMP compare', 'devtwo:', 'X_RX', 'ADDI 121', 'compare:', 'RX_X',
          'X_CRC_HI', 'X_XOR_RX', 'JXZ verified', 'JMP reject', 'verified:',
          'LDX 1', 'RX_X']

    tests = []
    for device, tag in ((1, 5), (1, 58), (2, 0), (2, 63)):
        header = bytes([128, device, 129, 1, 128, 1])+tag.to_bytes(4, 'big')
        block = bytes([len(header)])+header+sum(header).to_bytes(2, 'big')
        pin = []
        for at, data in ((180, [5]), (1800, block), (10500, [4]), (19600, [6])):
            pin += peer(at, data, even=False)
        tests.append(dict(tx=bytes([device]), input=pin, ticks=20300, rx=bytes([tag]),
                          expected=bytes([device, tag]), damage=('out', 1310)))
    add('SECS-I host online exchange', 'Factory equipment messaging',
        'https://cfile202.uf.daum.net/attach/237BE146521E18FC08DFE0#page=5',
        'At 52 µs per 8N1 bit a host accepts one S1F1 on IN and returns S1F2 on OUT with both handshakes and echoed system bytes, limited to devices 1 and 2 and six-bit tags without contention or retry.',
        program(s, even=False), secs_decode, tests,
        (program(b, even=False, listener=True, wait=24), lambda t: t['expected']+b'\x01',
         'B checks host handshakes, header, empty list and restricted checksum and returns device, tag and success.'))


block()
osdp()
telecontrol()
meter()
secs()
