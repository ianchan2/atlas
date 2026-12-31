"""Synthetic open radio and space packets for the Atlas dedicated-pin model."""

from binascii import crc_hqx

CASES = []


def need(ok, why):
    if not ok:
        raise ValueError(why)


def bits(data):
    return [b >> j & 1 for b in data for j in range(7, -1, -1)]


def schedule(data, width):
    """IN is high until the first cell, then returns high after the packet."""
    stream = bits(data) + [1]
    return [(width * (i + 1), b) for i, b in enumerate(stream) if b != stream[i-1]]


def read(out, start, width, count, manchester=False):
    """Known launch grid. Test both idle intervals and every sample of each cell."""
    stop = start + 8 * count * width
    need(stop < len(out), 'short capture')
    need(out.count(1, 0, start) == start and out.count(1, stop) == len(out)-stop,
         'edge outside frame')
    unit = width // 2 if manchester else width
    levels = []
    for k in range(start, stop, unit):
        level = out[k]
        need(level in (0, 1) and out.count(level, k, k+unit) == unit, 'off-grid edge')
        levels.append(level)
    if manchester:
        need(all(x != y for x, y in zip(levels[::2], levels[1::2])), 'Manchester pair')
        levels = levels[::2]
    value = 0
    for b in levels:
        value = 2 * value + b
    return value.to_bytes(count, 'big')


def verify(data, generator, seed, invert=0):
    """Long division over the captured word, including its transmitted check."""
    width = generator.bit_length() - 1
    n = int.from_bytes(data, 'big') ^ (seed << (8*len(data)-width)) ^ invert
    while n.bit_length() > width:
        n ^= generator << (n.bit_length()-1-width)
    need(n == 0, 'bad check sequence')


def test(level, ticks):
    return f'TEST IN {("LOW", "HIGH")[level]} {ticks}'


def align(period):
    return ['WAIT IN LOW 256', f'DELAY {period//2-1}']


def capture(n, period, last=None):
    return [f'TAKE IN MSB {period}']*(n-1) + [f'TAKE IN MSB {last or period}']


def init(poly, seed):
    return ['RESET_CODEC', f'LDX {poly >> 8}', 'POLY_HI_X', f'LDX {poly & 255}',
            'POLY_LO_X', f'LDX {seed >> 8}', 'CRC_HI_X', f'LDX {seed & 255}', 'CRC_LO_X']


def status():
    """Commit 0 for a zero remainder, 1 otherwise, after the data results."""
    return ['X_CRC_HI', 'JXZ lower', 'JMP bad', 'lower:', 'X_CRC_LO', 'JXZ done',
            'bad:', 'LDX 1', 'done:', 'RX_X', 'HALT']


def emit16(fields):
    """20 ticks/bit. Feed back the high byte to shift up the low, then jump to finish."""
    lines = []
    for value in list(fields) + ['X_CRC_HI', 'X_CRC_HI']:
        lines += [f'LDX {value}' if isinstance(value, int) else value, 'CALL octet']
    lines += ['DELAY 2', 'JMP finish', 'octet:', 'TX_X']
    # RET + load + CALL + TX_X consume six ticks across bytes.
    for j in range(7, -1, -1):
        gap = 0 if j else 6
        lines += [f'SEND OUT MSB {19-gap}', f'CRCP {j}']
    return lines + ['RET']


def compare16():
    # With zero feedback polynomial CRCP becomes a shift. Compare each
    # arriving CRC bit against the old remainder MSB without consuming RX.
    return ['LDX 0', 'POLY_HI_X', 'POLY_LO_X', 'compare:', 'X_CRC_HI', 'ANDI 128',
            'JXZ low', test(1, 12), 'JMP shift', 'low:', test(0, 13),
            'shift:', 'CRCP 0', 'LOOP 16 compare', 'DELAY 19']


def receive16(poly, count, keep):
    """Recompute CRC from wire samples. NEXT saves only the selected bytes."""
    lines = init(poly, 65535) + ['WAIT IN LOW 256', 'DELAY 7']
    for i in range(count):
        lines += ['CALL octet', 'NEXT' if i in keep else 'DELAY 1']
    byte = ['octet:'] + capture(8, 20, 6) + ['X_RX']
    byte += [f'CRCP {i}' for i in range(7, -1, -1)] + ['RET']
    return ['JMP start'] + byte + ['start:'] + lines + status()


def job(tx, expected, end, flip, rx=None, peer=None):
    t = dict(tx=tx, expected=expected, ticks=end+48, damage=('out', flip))
    if rx is not None:
        t['rx'] = rx
    if peer is not None:
        t['input'] = schedule(peer, 20)
    return t


def add(name, family, url, scope, tx, decode, trials, listener, role,
        result=lambda t: t['expected'] + b'\0', clock=20):
    CASES.append(dict(name=name, family=family, url=url, scope=scope, clock=clock,
                      asm='\n'.join(tx), trials=trials, decode=decode,
                      listener='\n'.join(listener), listen_expect=result, listen_scope=role))


# CSP v1, normal network byte order. Only the point-to-point ping service.
def csp_read(out, clk, aux):
    frame = read(out, 1000, 20, 6)
    h = int.from_bytes(frame[:4], 'big')
    sender, dest = (h >> 25) & 31, (h >> 20) & 31
    port, source = (h >> 14) & 63, (h >> 8) & 63
    need(h >> 30 == 1 and 0 < sender < 31 and dest == 3, 'priority or nodes')
    need(source == 1 and port >= 48 and not h & 255, 'ping ports or flags')
    return bytes([sender, port]) + frame[4:]


def csp():
    # A checks the five-bit destination against the queued node, then copies
    # it into the source position using one more zero from the port prefix.
    a = align(20) + [test(b, 20) for b in (0, 1, 0, 0, 0, 1, 1)]
    a += capture(5, 20, 16) + ['X_PAYLOAD', 'X_XOR_RX', 'JXZ local']
    a += ['LDX 255', 'RX_X', 'HALT', 'local:']
    a += [test(0, 1), 'TAKE IN MSB 16', 'X_RX', 'ADDI 64', 'TX_X']
    a += [test(b, 20) for b in (0, 0, 0, 0, 1)]
    # Capture a return port in 48..63 and left-align it with two flag bits.
    a += [test(1, 1), 'TAKE IN MSB 19']*2 + capture(4, 20)
    a += [test(0, 1), 'TAKE IN MSB 19', test(0, 1), 'TAKE IN MSB 17']
    a += ['X_RX', 'CRC_HI_X'] + [test(0, 20)]*6
    # No checksum requested. Use the two codec bytes as temporary storage.
    a += capture(8, 20, 18) + ['X_RX', 'CRC_LO_X'] + capture(8, 20, 28)
    a += ['SEND OUT MSB 20']*8 + ['PIN OUT LOW 40', 'PIN OUT HIGH 38']
    a += ['X_CRC_HI', 'TX_X'] + ['SEND OUT MSB 20']*6
    a += ['PIN OUT LOW 100', 'PIN OUT HIGH 20', 'PIN OUT LOW 158', 'X_CRC_LO', 'TX_X']
    a += ['SEND OUT MSB 20']*7 + ['SEND OUT MSB 19', 'TX_RX'] + ['SEND OUT MSB 20']*8
    a += ['HALT']
    b = align(20) + [test(0, 20), test(1, 20)] + capture(5, 20, 19) + ['NEXT']
    b += [test(v, 20) for v in (0, 0, 0, 1, 1)] + capture(6, 20, 19) + ['NEXT']
    b += [test(0, 20)]*5 + [test(1, 20)] + [test(0, 20)]*8
    b += capture(8, 20, 19) + ['NEXT'] + capture(8, 20) + ['HALT']
    trials = []
    for node, port, echo in ((7, 49, b'\xa5\x5a'), (7, 62, b'\xa5\x5a'),
                             (7, 62, b'\x00\xff'), (18, 48, b'\x81\x0e')):
        header = (1 << 30) | (3 << 25) | (node << 20) | (1 << 14) | (port << 8)
        request = header.to_bytes(4, 'big') + echo
        trials.append(job(bytes([node]), bytes([node, port])+echo, 1960, 1370,
                          echo[-1:], request))
    add('CubeSat Space Protocol ping echo', 'Satellite packet service',
        'https://github.com/libcsp/libcsp/blob/develop/src/csp_id.c',
        'At a 1 Mbit/s packet boundary A checks a six-octet CSP v1 ping on IN, reverses addresses and ports and echoes both data octets on OUT, with no link framing, routing or optional flags.',
        a, csp_read, trials, b,
        'B tests priority, destination, ping source port and flags and recovers the replying node, return port and both echo octets.',
        result=lambda t: t['expected'])


# CFDP small-file EOF. The test file is exactly one four-octet modular sum.
def cfdp_read(out, clk, aux):
    pdu = read(out, 3100, 20, 12)
    verify(pdu, 0x11021, 65535)
    need(pdu[0] == 0x2a and int.from_bytes(pdu[1:3], 'big') == len(pdu)-7,
         'ACK direction, flags or data length')
    need(pdu[3:5] == b'\0\x12' and pdu[6] == 0x34, 'transaction endpoints')
    need(pdu[7:9] == b'\x06\x40' and pdu[9] in (1, 2), 'EOF subtype, condition or status')
    return bytes([pdu[5], pdu[9]])


def cfdp():
    head = bytes.fromhex('22000c0012')
    tail = b'\x34\x04\x00GEN1\0\0\0\x04'
    # TEST enforces every bit of this invariant prefix. Seed immediately
    # after those five bytes. The live sequence remains in RX throughout.
    a = init(0x1021, crc_hqx(head, 65535)) + align(20)
    a += [test(v, 20) for v in bits(head)]
    a += capture(8, 20, 7) + ['X_RX', 'CALL fold']
    for i, v in enumerate(tail):
        # Shorten the last hold to center the first CRC comparison.
        hold = 1 if i == len(tail)-1 else 7
        a += [test(v >> j & 1, 20 if j else hold) for j in range(7, -1, -1)]
        a += [f'LDX {v}', 'CALL fold']
    a += compare16()
    a += init(0x1021, 65535)
    a += emit16([0x2a, 0, 5, 0, 0x12, 'X_RX', 0x34, 6, 0x40, 'X_PAYLOAD'])
    a += ['fold:'] + [f'CRCP {i}' for i in range(7, -1, -1)] + ['RET', 'finish:', 'HALT']
    trials = []
    for seq, state in ((0x2d, 1), (0x2e, 1), (0x2e, 2)):
        eof = head + bytes([seq]) + tail
        peer = eof + crc_hqx(eof, 65535).to_bytes(2, 'big')
        trials.append(job(bytes([state]), bytes([seq, state]), 5020, 4870, bytes([seq]), peer))
    add('CFDP end-of-file acknowledgement', 'Space file delivery',
        'https://ccsds.org/Pubs/727x0b5e1.pdf#page=82',
        'At a 1 Mbit/s PDU boundary A validates a fixed small-file EOF with variable sequence and CRC on IN and emits the corresponding checked ACK on OUT, with host transaction status and no filestore or transport.',
        a, cfdp_read, trials, receive16(0x1021, 12, (5, 9)),
        'B samples all twelve octets, returns sequence and condition/status, and appends its zero or nonzero CRC verdict.')



def m17_read(out, clk, aux):
    lsf = read(out, 4860, 20, 30)
    verify(lsf, 0x15935, 65535)
    names = []
    for start in (0, 6, 14):
        code = int.from_bytes(lsf[start:start+6], 'big')
        decoded = ''
        while code:
            code, digit = divmod(code, 40)
            decoded += ' ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/.'[digit]
        names.append(decoded)
    need(names[:2] == ['LABNODE', 'RELAY1'], 'station fields')
    need(len(names[2]) == 6 and names[2][0].isalpha() and names[2][1:] == '1NODE',
         'originator outside fixture')
    mode = int.from_bytes(lsf[12:14], 'big')
    need(mode & 0xf87f == 0x40 and lsf[20:28] == bytes(8), 'packet mode or extended META')
    return bytes([mode >> 7]) + names[2].encode('ascii')


def address(name):
    alphabet = ' ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/.'
    number = sum(alphabet.index(c)*40**i for i, c in enumerate(name))
    return number.to_bytes(6, 'big')


def m17_crc(data):
    """Peer fixture only. The output decoder instead divides the received word."""
    n = 65535
    for byte in data:
        n ^= byte << 8
        for _ in range(8):
            n = ((n << 1) & 65535) ^ (0x5935 if n & 32768 else 0)
    return n.to_bytes(2, 'big')


def m17():
    # Receive a client LSF with no supplied text. Only the low source octet
    # varies. Check eleven leading octets while clocking actual bits into CRC.
    prefix = address('LABNODE') + address('A1NODE')[:5]
    a = init(0x5935, 65535) + ['WAIT IN LOW 256', 'DELAY 7']
    for i, v in enumerate(prefix):
        a += ['CALL incoming', f'XORI {v}', f'JXZ match{i}', 'JMP refuse', f'match{i}:']
    a += ['CALL incoming', 'DELAY 5']
    # Keep RX for the variable source octet. Check TYPE and unused META
    # against constants and advance the CRC over those verified values.
    for v in (2, 128):
        a += [test(v >> j & 1, 20 if j else 7) for j in range(7, -1, -1)]
        a += [f'LDX {v}', 'CALL fold']
    a += ['unused:'] + [test(0, 20)]*7 + [test(0, 5), 'LDX 0', 'CALL fold']
    a += ['LOOP 13 unused', 'DELAY 1']
    a += [test(0, 20)]*7 + [test(0, 1), 'LDX 0', 'CALL fold']
    a += compare16() + init(0x5935, 65535)
    # Local RF repeat. Source becomes RELAY1, and the first META slot
    # holds the checked client source. Queue supplies CAN bits 3..1.
    fields = list(prefix[:6] + address('RELAY1')) + ['X_PAYLOAD', 0xc0]
    fields += list(prefix[6:]) + ['X_RX'] + [0]*8
    a += emit16(fields)
    a += ['refuse:', 'LDX 255', 'RX_X', 'HALT', 'incoming:'] + capture(8, 20, 4)
    a += ['X_RX', 'fold:'] + [f'CRCP {i}' for i in range(7, -1, -1)] + ['RET', 'finish:', 'HALT']
    trials = []
    for origin, can in (('A1NODE', 5), ('B1NODE', 5), ('Z1NODE', 5), ('Z1NODE', 9)):
        source = address(origin)
        need(source[:5] == prefix[6:], 'source prefix')
        raw = prefix[:6] + source + bytes([2, 128]) + bytes(14)
        expected = bytes([can]) + origin.encode('ascii')
        trials.append(job(bytes([can >> 1]), expected, 9660, 7990, source[-1:], raw+m17_crc(raw)))
    add('M17 repeater link setup', 'Amateur radio link setup',
        'https://spec.m17project.org/files/M17_spec.pdf#page=39',
        'At a 1 Mbit/s Type 1 boundary A checks a packet-mode LSF on IN and emits a new LSF on OUT with the originator in extended callsign data and a fresh CRC, excluding later packet data, FEC and RF.',
        a, m17_read, trials, receive16(0x5935, 30, (12, 14, 15, 16, 17, 18, 19)),
        'B checks all 30 bytes by M17 CRC and returns the first TYPE byte, six originator octets and a nonzero-residue flag.',
        result=lambda t: t['tx'] + address(t['expected'][1:].decode('ascii')) + bytes(1))


def fac_read(out, clk, aux):
    fac = read(out, 12, 20, 9)
    verify(fac, 0x11d, 255, 255)
    data = int.from_bytes(fac[:-1], 'big')
    need(data >> 44 == 0x07080, 'FAC channel parameters')
    service = (data >> 20) & 0xffffff
    need((data >> 17) & 7 == 0 and not data & 0x107f, 'short ID, access, audio or spare')
    lang, genre = (data >> 13) & 15, (data >> 7) & 31
    need(genre < 30, 'special service descriptor')
    return service.to_bytes(3, 'big') + bytes([lang, genre])


def fac():
    # A emits the 20-bit channel record and 44-bit audio record in fields.
    # Non-byte host fields arrive left-aligned for the MSB shift register.
    fields = [(8, 7), (8, 8), (4, 0), (8, None), (8, None), (8, None),
              (3, 0), (4, None), (1, 0), (5, None), (7, 0)]
    a = init(0x1d00, 0xff00)
    b = ['JMP start', 'sample:', 'TAKE IN MSB 10', 'X_RX', 'CRCP 0', 'RET', 'start:']
    b += init(0x1d00, 0xff00) + ['WAIT IN LOW 256', 'DELAY 7']
    seen = False
    for width, value in fields:
        if value is None:
            a += ['NEXT' if seen else 'DELAY 1', 'X_PAYLOAD']
            seen = True
        else:
            a += ['DELAY 1', f'LDX {value}']
        a += ['TX_X']
        for j in range(7, 7-width, -1):
            last = j == 8-width
            a += [f'SEND OUT MSB {16 if last else 19}', f'CRCP {j}']
            b.append('CALL sample')
            if last and value is None:
                b += ['X_RX', f'ANDI {(1 << width)-1}', 'RX_X', 'NEXT']
            else:
                b.append('DELAY 4')
    a += ['X_CRC_HI', 'XORI 255', 'TX_X'] + ['SEND OUT MSB 20']*8 + ['HALT']
    # Processing the inverted trailing octet gives the fixed residue C4.
    b += ['CALL sample', 'DELAY 4']*8
    b += ['X_CRC_HI', 'XORI 196', 'RX_X', 'HALT']
    trials = []
    for sid, lang, genre in ((0x152a9c, 5, 8), (0x4c105e, 14, 16), (0x8011ff, 6, 5)):
        identity = sid.to_bytes(3, 'big')
        tx = identity + bytes([lang << 4, genre << 3])
        trials.append(job(tx, identity + bytes([lang, genre]), 1452, 1112))
    add('Digital Radio Mondiale fast access block', 'Broadcast service signalling',
        'https://www.etsi.org/deliver/etsi_es/201900_201999/201980/04.02.01_60/es_201980v040201p.pdf#page=46',
        'OUT builds a 72-bit FAC block at a 1 Mbit/s channel-coder boundary with one audio service, non-octet language and genre fields and inverted CRC-8, without the rest of a multiplex or OFDM.',
        a, fac_read, trials, b,
        'B extracts service ID, language and programme type from the bit stream and returns the received CRC residue XOR C4, zero for a valid block.')


def poll_read(out, clk, aux):
    packet = read(out, 0, 118, 16, manchester=True)
    need(packet[:6] == bytes(6) and packet[6:8] == b'\xb2\x4d', 'preamble or sync')
    verify(packet[8:], 0x11021, 0)
    need(packet[8] == len(packet)-10 and packet[9:13] == b'\0\xff\xff\0', 'poll header')
    need(packet[13] in (0, 1, 3, 7, 15), 'invalid final slot')
    return packet[13:14]


def poll():
    # Three loops each supply exactly 16 Manchester zeros, accounting for
    # the two-tick taken branch and one-tick fall-through.
    a = []
    b = init(0x1021, 0) + align(59)
    for i in range(3):
        loop = [f'LOOP 16 pre{i}', 'DELAY 1']
        a += [f'pre{i}:', 'PIN OUT LOW 59', 'PIN OUT HIGH 57'] + loop
        b += [f'pre{i}:', test(0, 59), test(1, 57)] + loop
    for i, v in enumerate(bits(b'\xb2M')):
        first, second = ('HIGH', 'LOW') if v else ('LOW', 'HIGH')
        a += [f'PIN OUT {first} 59', f'PIN OUT {second} {46 if i == 15 else 59}']
        b += [test(v, 59), test(1-v, 57 if i == 15 else 59)]
    a += init(0x1021, 0)
    for load in ('LDX 6', 'LDX 0', 'LDX 255', 'LDX 255', 'LDX 0',
                 'X_PAYLOAD', 'X_CRC_HI', 'X_CRC_HI'):
        a += [load, 'CALL octet']
    a += ['DELAY 2', 'JMP finish', 'octet:']
    for j in range(7, -1, -1):
        a += [f'MANCHESTER {j}', 'SEND OUT MSB 58', f'CRCP {j}',
              f'SEND OUT MSB {58 if j else 53}']
    a += ['RET', 'finish:', 'HALT']
    for i in range(8):
        b += ['CALL pairbyte', 'NEXT' if i == 5 else 'DELAY 1']
    pairs = ['JMP start', 'pairbyte:']
    for j in range(7, -1, -1):
        gap = 0 if j else 14
        pairs += ['TAKE IN MSB 58', f'J1 one{j}', test(1, 57-gap), f'JMP join{j}',
                  f'one{j}:', test(0, 58-gap), f'join{j}:']
    pairs += ['X_RX'] + [f'CRCP {i}' for i in range(7, -1, -1)] + ['RET', 'start:']
    b = pairs + b + status()
    trials = [job(bytes([n]), bytes([n]), 15104, 12656, b'\1') for n in (0, 1, 3, 7, 15)]
    add('NFCIP-1 passive polling request', 'Near-field discovery',
        'https://www.ecma-international.org/wp-content/uploads/ECMA-340_4th_edition_june_2024.pdf#page=22',
        'OUT sends an ECMA-340 fc/64 poll as Manchester field levels at 25 MHz divided by 118, including synchronization, slot limit and lane CRC, excluding carrier, target responses and slot timing.',
        a, poll_read, trials, b,
        'B tests preamble and sync, checks complementary half-cells, takes the slot limit and flags any nonzero CRC residue.',
        clock=25)


csp()
cfdp()
m17()
fac()
poll()
