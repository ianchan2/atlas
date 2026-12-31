"""Six digital exercises. One clock is one sample, with active-low pulses on OUT."""
from functools import reduce
from operator import xor

CASES = []


def ones(value):
    return bin(value).count("1")


def need(ok, why):
    if not ok:
        raise ValueError(why)


def span(wire, t, duration):
    need(0 <= t < t + duration <= len(wire), 'short capture')
    v = wire[t]
    need(wire.count(v, t, t + duration) == duration, 'glitch')
    return v


def event(tx, ticks, payload, damage, **more):
    return dict(tx=bytes(tx), ticks=ticks, expected=bytes(payload), damage=('out', damage), **more)


def add(name, family, mhz, ref, scope, src, vectors, decode):
    CASES.append(dict(name=name, family=family, clock=mhz, scope=scope, url=ref,
                      asm='\n'.join(src), trials=vectors, decode=decode))


def railcom():
    """The externally detected final edge of a DCC packet marks the reference."""
    src = ['WAIT IN LOW 8', 'DELAY 84', 'PAYLOAD', 'PIN OUT LOW 4']
    src += ['SEND OUT LSB 4'] * 8
    src += ['PIN OUT HIGH 2', 'NEXT', 'PAYLOAD', 'PIN OUT LOW 4']
    src += ['SEND OUT LSB 4'] * 8 + ['PIN OUT HIGH 4', 'HALT']

    def decode(wire, clk, aux):
        t = wire.index(0)
        need(80 <= t and t + 80 <= 177, 'channel 1 window')
        words = []
        for j in range(2):
            bits = [span(wire, t + i * 4, 4) for i in range(10)]
            need(bits[0] == 0 and bits[-1] == 1 and sum(bits) == 5, 'framing or weight')
            words.append(sum(b << k for k, b in enumerate(bits[1:9])))
            t += 40
        need(all(wire[t:]), 'late drive')
        # The supported subset is the fixed address prefix and six short addresses.
        table = {0xaa: 1, 0xa9: 2, 0xa5: 3, 0xa3: 4, 0xa6: 5, 0x9c: 6, 0x9a: 7}
        need(words[0] == 0xa3 and words[1] in table, 'ID, address or symbol')
        return bytes([table[words[1]]])

    vectors = [event([0xa3, code], 220, [n], 92, input=[(0, 0), (195, 1)])
               for n, code in [(1, 0xaa), (3, 0xa5), (7, 0x9a)]]
    add('RailCom channel 1 address', 'Railway telemetry', 1,
        'https://www.nmra.org/sites/default/files/s-9.3.2_2012_12_10.pdf#page=7',
        'After a packet-end marker on IN, send a 250 kbit/s adr_low datagram on OUT using two host-coded 4-of-8 symbols within the channel 1 window, excluding channel 2 and track currents.',
        src, vectors, decode)


def diseqc():
    """A 45-clock carrier period, with either eleven or twenty-two periods per bit."""
    src = ['DELAY 16']
    for i in range(4):
        for k in range(8, -1, -1):
            src.append('NEXT' if k == 0 or (k == 8 and i) else 'DELAY 1')
            src += ['X_PAYLOAD', f'ANDI {1 << (k-1) if k else 1}', 'CALL burst']
    src += ['DELAY 3200', 'DELAY 2800', 'JMP end',
            'burst:', 'JXZ longburst', 'DELAY 1', 'few:',
            'PIN OUT LOW 23', 'PIN OUT HIGH 20', 'LOOP 11 few', 'DELAY 997', 'RET',
            'longburst:', 'many:', 'PIN OUT LOW 23', 'PIN OUT HIGH 20', 'LOOP 11 many',
            'DELAY 1', 'more:', 'PIN OUT LOW 23', 'PIN OUT HIGH 20', 'LOOP 11 more',
            'DELAY 502', 'RET', 'end:', 'HALT']

    def decode(wire, clk, aux):
        start = wire.index(0)
        need(len(wire) >= start+60000, 'short carrier trace')
        data = []
        for j in range(36):
            t = start + 1500*j
            k = 0
            while k < 23 and not wire[t + 45*k]:
                a = t + 45*k
                need(not span(wire, a, 23) and span(wire, a+23, 22), 'carrier')
                k += 1
            need(k in (11, 22) and span(wire, t + 45*k, 1500 - 45*k), 'burst or silence')
            data.append(int(k == 11))
        need(len(wire) >= start+60000 and all(wire[start+54000:]), 'end guard')
        fields = bytearray()
        for i in range(0, 36, 9):
            need(sum(data[i:i+9]) % 2 == 1, 'odd parity')
            fields.append(sum(bit << (7-j) for j, bit in enumerate(data[i:i+8])))
        need(fields[:3] == b'\xe0\x10\x38' and fields[3] >> 4 == 15, 'switch transaction')
        return bytes(fields)

    vectors = []
    for v in (0xf0, 0xf2, 0xff):
        fields = [0xe0, 0x10, 0x38, v]
        queued = [x for b in fields for x in (b, 1-(ones(b) & 1))]
        vectors.append(event(queued, 60200, fields, 28))
    add('DiSEqC committed switch', 'Gated carrier', 1,
        'https://educypedia.karadimov.info/library/bus_spec.pdf#page=5',
        'Generate the active-low 22.22 kHz carrier on OUT, gate 11 or 22 cycles per bit for a Write N0 command with host odd parity and leave 6 ms quiet, excluding coax power and replies.',
        src, vectors, decode)


def opentherm():
    """Send the temperature reply only. A low on OUT requests an active state."""
    src = ['DELAY 8', 'PIN OUT LOW 250', 'DELAY 250', 'PIN OUT HIGH 250', 'DELAY 247']
    for j in range(4):
        if j:
            src.append('NEXT')
        src += ['X_PAYLOAD', 'XORI 255']
        for k in range(7, -1, -1):
            remaining = 249 if k else (246 if j < 3 else 250)
            src += [f'MANCHESTER {k}', 'SEND OUT MSB 250', 'DELAY 250',
                    'SEND OUT MSB 250', f'DELAY {remaining}']
    src += ['PIN OUT LOW 250', 'DELAY 250', 'PIN OUT HIGH 250', 'DELAY 250', 'HALT']

    def decode(wire, clk, aux):
        start = wire.index(0)
        frame = []
        for t in range(start, start+34000, 1000):
            a, b = span(wire, t, 500), span(wire, t+500, 500)
            need(a != b, 'missing mid-bit transition')
            frame.append(b)
        need(frame[0] == frame[-1] == 1 and all(wire[start+34000:]), 'framing')
        need(sum(frame) % 2 == 0, 'even parity')
        data = sum(b << (31-i) for i, b in enumerate(frame[1:-1]))
        need((data >> 16) & 0x7fff == 0x4019, 'READ-ACK type, spare or ID')
        return (data & 65535).to_bytes(2, 'big')

    vectors = []
    for temp in (0x1580, 0x2940, 0x3380):
        word = 0x40190000 | temp
        tx = word | (ones(word) % 2 << 31)
        vectors.append(event(tx.to_bytes(4, 'big'), 34100, temp.to_bytes(2, 'big'), 16990, rx=b'\1'*4))
    add('OpenTherm temperature reply', 'Manchester telemetry', 1,
        'https://ihormelnyk.com/Content/Pages/opentherm_library/Opentherm%20Protocol%20v2-2.pdf#page=18',
        'Emit a 1 kbit/s active-low Manchester READ-ACK for data ID 25 with an 8.8 fixed-point temperature and host parity, excluding the preceding request and electrical interface.',
        src, vectors, decode)


def knx():
    """A zero sinks for the first 35 of 104 clocks. Spacing includes two idle cells."""
    head = [0xbc, 0x11, 0x01, 0x09, 0x01, 0xe1, 0x00]
    src = ['DELAY 3020', 'DELAY 3020']
    for i, v in enumerate(head + [None, None]):
        if i:
            src += ['DELAY 308']
        src.append('NEXT' if i > len(head) else 'DELAY 1')
        if v is not None:
            src += [f'BYTE {v}', 'CALL octet', 'DELAY 1', f'BYTE {ones(v)%2}']
        else:
            src += ['PAYLOAD', 'CALL octet', 'NEXT', 'PAYLOAD']
        src += ['SEND OUT LSB 35', 'PIN OUT HIGH 69']
    src += ['DELAY 1600', 'JMP end', 'octet:', 'PIN OUT LOW 35', 'PIN OUT HIGH 69']
    src += ['SEND OUT LSB 35', 'PIN OUT HIGH 69'] * 7
    src += ['SEND OUT LSB 35', 'PIN OUT HIGH 65', 'RET', 'end:', 'HALT']
    def decode(wire, clk, aux):
        start = wire.index(0)
        need(start >= 53*104, 'idle interval')
        fields = []
        for i in range(9):
            bits = []
            for k in range(13):
                t = start + 104 * (13*i+k)
                z = span(wire, t, 35)
                need(span(wire, t+35, 69), 'missing recovery')
                bits.append(z)
            need(bits[0] == 0 and sum(bits[1:10]) % 2 == 0 and all(bits[10:]), 'character')
            fields.append(sum(v << j for j, v in enumerate(bits[1:9])))
        need(all(wire[start+117*104:]), 'late drive')
        need(reduce(xor, fields) == 255 and fields[:7] == head and fields[7] in (128, 129), 'APCI or check byte')
        return bytes(fields[3:5] + [fields[7] & 1])

    vectors = []
    for value in (0, 1):
        data = 0x80 | value
        tail = [data, reduce(xor, head, data ^ 255)]
        vectors.append(event([x for b in tail for x in (b, ones(b)%2)], 20000, [9, 1, value], 6050))
    add('KNX TP1 group write', 'Pulse-coded building bus', 1,
        'https://www.ti.com/lit/an/swra497/swra497.pdf#page=6',
        'Issue a one-bit GroupValueWrite as nine 8E1 characters with 35 µs active-low pulses, 104 µs cells, two gap bits, parity and complemented XOR prepared before launch, without ACK or contention.',
        src, vectors, decode)


railcom()
diseqc()
opentherm()
knx()


def uart(wire, bit):
    """Find character boundaries on the trace rather than assuming a byte schedule."""
    t = 0
    data = bytearray()
    while True:
        a = wire.find(0, t)
        if a < 0:
            break
        need(not t or a-t <= 40, 'unexpected byte gap')
        b = [span(wire, a + i*bit, bit) for i in range(10)]
        need(b[0] == 0 and b[9] == 1, 'UART framing')
        data.append(sum(v << j for j, v in enumerate(b[1:9])))
        t = a + 10*bit
    need(len(wire) - t > 10, 'short idle')
    return bytes(data)


def heartbeat():
    """MAVLink v2. Fold eight bits into CRCP while sending each character."""
    src = ['RESET_CODEC', 'LDX 16', 'POLY_HI_X', 'LDX 33', 'POLY_LO_X',
           'LDX 255', 'CRC_HI_X', 'CRC_LO_X', 'BYTE 253', 'PIN OUT LOW 104']
    src += ['SEND OUT LSB 104'] * 8 + ['PIN OUT HIGH 104']
    later = False
    for v in (9, 0, 0, None, None, 1, 0, 0, 0, 0, 0, 0, 0, 2, 3, 0, None, 3):
        if v is None:
            if later:
                src.append('NEXT')
            src.append('X_PAYLOAD')
            later = True
        else:
            src.append(f'LDX {v}')
        src.append('CALL octet')
    src += ['LDX 50'] + [f'CRCP {i}' for i in range(8)]
    for half in ['HI', 'LO']:
        src += [f'X_CRC_{half}', 'XORI 255', 'TX_X', 'PIN OUT LOW 104']
        src += ['SEND OUT MSB 104'] * 8 + ['PIN OUT HIGH 104']
    src += ['JMP end', 'octet:', 'TX_X', 'PIN OUT LOW 103']
    for i in range(8):
        src += [f'CRCP {i}', f'SEND OUT LSB {104 if i == 7 else 103}']
    src += ['PIN OUT HIGH 104', 'RET', 'end:', 'HALT']

    def decode(wire, clk, aux):
        f = uart(wire, 104)
        need(len(f) == 21 and f[:4] == b'\xfd\x09\x00\x00', 'version, size or flags')
        need(f[5] and f[6:10] == b'\x01\x00\x00\x00', 'ID')
        need(f[10:17] == bytes([0, 0, 0, 0, 2, 3, 0]) and f[18] == 3, 'heartbeat fields')
        crc = 0xffff
        for value in f[1:19] + bytes([50]):
            crc ^= value
            for i in range(8):
                crc = (crc >> 1) ^ (0x8408 if crc & 1 else 0)
        need(crc ^ 0xffff == int.from_bytes(f[19:], 'little'), 'CRC-16')
        return bytes([f[4], f[5], f[17]])

    vectors = [event(fields, 22400, fields, 1000) for fields in [(0, 1, 2), (127, 2, 3), (255, 76, 4)]]
    add('MAVLink 2 HEARTBEAT', 'Framed telemetry', 12,
        'https://mavlink.io/en/guide/serialization.html',
        'Send an unsigned 21-byte heartbeat on OUT at nominal 115200 baud, folding each byte and the message-specific extra into the programmable checksum on the lane, with no link management.',
        src, vectors, decode)


def sport():
    """Check the poll on IN, then escape data in real time on OUT."""
    src = []
    for value in (0x7e, 0):
        src += ['WAIT IN LOW 32', 'DELAY 311']
        src += [f'TEST IN {(value>>i)&1} 208' for i in range(8)]
        src += ['TEST IN HIGH 104']
    src += ['DELAY 3600', 'DELAY 3600', 'stuff:', 'X_PAYLOAD', 'XORI 125',
            'JXZ quote', 'XORI 3', 'JXZ quote', 'X_PAYLOAD', 'JMP send',
            'quote:', 'LDX 125', 'CALL octet', 'X_PAYLOAD', 'XORI 32',
            'send:', 'CALL octet', 'JLAST end', 'NEXT', 'JMP stuff',
            'octet:', 'TX_X', 'PIN OUT LOW 208']
    src += ['SEND OUT LSB 208']*8 + ['PIN OUT HIGH 208', 'RET', 'end:', 'HALT']

    def decode(wire, clk, aux):
        first = wire.index(0)
        need(11380 <= first <= 11550, 'turnaround')
        payload = bytearray()
        pending = False
        for value in uart(wire, 208):
            if pending:
                need(value in (0x5e, 0x5d), 'bad quote')
                payload.append(value ^ 32)
                pending = False
            elif value == 125:
                pending = True
            else:
                need(value != 126, 'poll inside data')
                payload.append(value)
        need(not pending and len(payload) == 8 and payload[:3] == bytes([16, 0, 1]), 'altitude')
        s = sum(payload)
        while s > 255:
            s = (s & 255) + (s >> 8)
        need(s == 255, 'end-around carry')
        return bytes(payload[3:7])

    poll = []
    last = 1
    for j, b in enumerate((0x7e, 0)):
        for k, v in enumerate([0] + [(b >> i) & 1 for i in range(8)] + [1]):
            if v != last:
                poll.append((24 + (j*10+k)*208, v))
                last = v
    vectors = []
    for cm in (100, 0x7d, 0x7e, 0x7e7d):
        value = cm.to_bytes(4, 'little')
        raw = bytes([16, 0, 1]) + value
        check = 255 - (1 + (sum(raw)-1) % 255)
        vectors.append(event(raw+bytes([check]), 33400, value, 11532, input=poll))
    add('FrSky S.Port altitude', 'Polled telemetry', 12,
        'https://github.com/yaapu/FrskyTelemetryScript/wiki/FrSky-SPort-protocol-specs',
        'Recognize a 7E 00 poll on IN and byte-stuff an altitude response on OUT at nominal 57600 baud, with host checksum and external inversion and direction control.',
        src, vectors, decode)


heartbeat()
sport()
