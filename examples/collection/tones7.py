"""Original offline Atlas programs. No transmitters, drivers or test-bench imports."""
import binascii
from itertools import groupby

CASES = []


def _check(ok, why):
    if not ok:
        raise ValueError(why)


def _code(rows):
    return '\n'.join([*rows, 'HALT'])


def _trial(tx, want, n, flip, **options):
    return dict(tx=tx, expected=want, ticks=n, damage=('out', flip), **options)


def _bits(data):
    return [v >> j & 1 for v in data for j in range(8)]


def _value(bits):
    return sum(v << i for i, v in enumerate(bits))


def _pack(bits):
    _check(len(bits) % 8 == 0, 'octet alignment')
    return bytes(_value(bits[i:i+8]) for i in range(0, len(bits), 8))


def _cells(out, n, width, hidden=0):
    start = out.index(0) - hidden*width
    end = start + n*width
    _check(0 <= start < end < len(out) and all(out[end:]), 'capture extent')
    for i in range(start, end, width):
        _check(out.count(out[i], i, i+width) == width, 'unstable cell')
    return out[start:end:width]


def _fcs(data, init=65535):
    # Use the normal-direction library CRC for reflected, low-bit-first data.
    def rev(bs):
        return bytes(int(f'{v:08b}'[::-1], 2) for v in bs)
    register = binascii.crc_hqx(rev(data), init) ^ init
    return rev(register.to_bytes(2, 'big'))


def _residue(data, init=65535):
    r = init
    for byte in data:
        r ^= byte
        for _ in range(8):
            r = (r >> 1) ^ (0x8408 if r & 1 else 0)
    _check(r == (0xf0b8 if init else 0), '16-bit check sequence')


# AX.25 UI command. The fixed section ends before the four ones in PID F0.
_AX = bytes.fromhex('86 a2 40 40 40 40 e0 9c 60 86 82 98 98 61 03')


def _ax_trial(info):
    body = b'\xf0' + info
    stream = []
    run = 0
    for bit in _bits(body + _fcs(_AX + body)):
        stream.append(bit)
        run = (run+1) * bit
        if run == 5:
            stream.append(0)
            run = 0
    _check(len(stream) == 51, 'fixture needs three inserted zeros')
    return _trial(_pack(stream + [0]*5), info, 58462, 46714)


def _ax_program():
    # At 3 MHz, two cells span 625 clocks. Handle the odd-sized tail explicitly.
    rows = ['LDX 1', 'LINE_X', 'JMP frame', 'octet:']
    for j in range(8):
        rows += [f'NRZI {j}', 'SEND OUT MSB 256',
                 f'DELAY {56-(j%2)-(6 if j == 7 else 0)}']
    rows += ['RET', 'frame:']
    for v in b'\x7e' + _AX:
        rows += ['DELAY 1', f'LDX {v}', 'CALL octet']
    for j in range(6):
        rows += ['NEXT' if j else 'DELAY 1', 'X_PAYLOAD', 'CALL octet']
    rows += ['NEXT', 'X_PAYLOAD', 'DELAY 2']
    for j in range(11):
        if j == 3:
            rows += ['LDX 126']
        rows += [f'NRZI {j if j < 3 else j-3}', 'SEND OUT MSB 256',
                 f'DELAY {56-(j%2)-(j==2)+(j==10)}']
    return _code(rows)


def _ax_read(out, clk, aux):
    base = out.index(0)
    last = 1
    bits = []
    for j in range(187):
        a, b = (base + (625*i+1)//2 for i in (j, j+1))
        _check(b < len(out) and out.count(out[a], a, b) == b-a, 'NRZI timing')
        bits.append(int(last == out[a]))
        last = out[a]
    _check(all(out[b:]) and _value(bits[:8]) == _value(bits[-8:]) == 126, 'flags')
    frame = []
    run = 0
    for bit in bits[8:-8]:
        if run == 5:
            _check(not bit, 'stuff bit')
            run = 0
        else:
            frame.append(bit)
            run = (run+1) if bit else 0
    data = _pack(frame)
    _residue(data)
    for i, name, ssid in [(0, b'CQ    ', 224), (7, b'N0CALL', 97)]:
        address = data[i:i+6]
        _check(not any(b & 1 for b in address) and
               bytes(b >> 1 for b in address) == name and data[i+6] == ssid, 'callsign')
    _check(data[14:16] == b'\x03\xf0' and len(data) == 21, 'UI control, PID, size')
    return data[16:-2]


CASES.append(dict(name='AX.25 UI radio frame', family='NRZI', clock=3,
    url='https://files.tapr.org/tech_docs/AX25/AX25.2.2.pdf#page=16',
    scope='At 3 MHz OUT carries a 9600 bit/s UI command from N0CALL to CQ with NRZI flags, addresses, PID, information and host-stuffed FCS, before modem scrambling or RF.',
    asm=_ax_program(), decode=_ax_read,
    trials=[_ax_trial(v) for v in (b'A~B', b'\xff~\x00', b'\x00\xff\xff')]))


# PSK125. One idle reversal, one complete Varicode character and its delimiter.
def _psk_program():
    rows = ['LDX 1', 'LINE_X', 'X_PAYLOAD']
    for c in b'etir':
        rows += [f'XORI {c}', f'JXZ letter{c}', f'XORI {c}']
    rows += ['HALT']  # Skip unsupported queue values.
    for c, word in zip(b'etir', ('11', '101', '1101', '10101')):
        rows += [f'letter{c}:', f'LDX {int(word,2)<<2}', f'JMP bit{len(word)+2}']
    for j in reversed(range(8)):
        rows += [f'bit{j}:', f'NRZI {j}', 'SEND OUT MSB 256', 'DELAY 4096',
                 f'DELAY {3647+(j==0)}']
    return _code(rows)


def _psk_read(out, clk, aux):
    a = out.index(0)
    prior = 1
    digits = ''
    while a+8000 < len(out):
        _check(out.count(out[a], a, a+8000) == 8000, 'phase changed mid-symbol')
        digits += '1' if out[a] == prior else '0'
        prior = out[a]
        a += 8000
        if digits.endswith('00'):
            break
    table = {'11': b'e', '101': b't', '1101': b'i', '10101': b'r'}
    _check(digits.startswith('01') and digits.endswith('00') and all(out[a:]) and
           digits[1:-2] in table, 'Varicode or delimiter')
    return table[digits[1:-2]]


CASES.append(dict(name='PSK125 Varicode character', family='DBPSK', clock=1,
    url='https://www.arrl.org/psk31-spec',
    scope='At 1 MHz OUT indicates the 0 or 180 degree phase for one 125 baud idle reversal, a queued letter from a four-character alphabet and both delimiter zeros, without pulse shaping, audio or RF.',
    asm=_psk_program(), decode=_psk_read,
    trials=[_trial(bytes([c]), bytes([c]), n*8000+36, 19235)
            for c, n in zip(b'etir', (5, 6, 7, 8))]))


# Bell 103. Equal Hamming weights allow the two branches to rejoin in phase.
def _tone_edges(value):
    edges = []
    phase = 0  # Units of 1/300 of a half-cycle.
    for i, bit in enumerate([0] + _bits([value]) + [1]):
        rate = 2*(1270 if bit else 1070)
        for turn in range((-phase) % 300, rate, 300):
            edges.append(round((i+turn/rate)*1e6/300))
        phase += rate
    return edges + [33333]


def _bell_program():
    a, b = map(_tone_edges, b'KM')
    start = next(i for i, pair in enumerate(zip(a, b)) if pair[0] != pair[1]) - 1
    stop = 1 + max(i for i, pair in enumerate(zip(a, b)) if pair[0] != pair[1])
    rows = ['X_PAYLOAD', 'XORI 75', 'JXZ known', 'XORI 6', 'JXZ known', 'HALT',
            'known:', 'X_PAYLOAD', 'XORI 75']

    def spans(edges, first, after, debt=0):
        for i in range(first, after):
            width = edges[i+1]-edges[i]-(debt if i+1 == after else 0)
            if i == 0:
                rows.extend(['MASK UO 3 2 1', f'DELAY {width-1}'])
            else:
                rows.extend([f"PIN OUT {('LOW', 'HIGH')[i%2]} 256", f'DELAY {width-256}'])

    spans(a, 0, start, 2)
    rows += ['JXZ keyK', 'DELAY 1']
    spans(b, start, stop, 2)
    rows += ['JMP common', 'keyK:']
    spans(a, start, stop)
    rows += ['common:']
    spans(a, stop, len(a)-1)
    return _code(rows)


def _bell_read(out, clk, aux):
    a = clk.index(1)
    end = clk.index(0, a)
    _check(end-a == 33333 and not any(clk[end:]) and all(out[:a]) and
           all(out[end:]) and not out[a], 'gate, start phase or duration')
    # Recover each tone from its interior half cycles, then check phase against
    # every observed crossing, including half cycles that straddle a bit edge.
    edge = [0] + [j for j in range(1, end-a) if out[a+j-1] != out[a+j]]
    result = []
    phase = 0
    for j in range(10):
        events = [(i, t) for i, t in enumerate(edge) if j*1e6 <= 300*t < (j+1)*1e6]
        _check(6 <= len(events) <= 9, 'half-cycle count')
        bit = int((events[-1][1]-events[0][1])/(len(events)-1) < 430)
        rate = 2540 if bit else 2140
        for i, t in events:
            _check(abs(phase + (t*300-j*1e6)*rate/1e6 - i*300) <= .4,
                   'phase discontinuity')
        result.append(bit)
        phase += rate
    _check(result[0] == 0 and result[9] == 1 and len(edge) == (phase+299)//300,
           '8N1 framing or dropped crossing')
    return _pack(result[1:-1])


CASES.append(dict(name='Bell 103 originate character', family='FSK', clock=1, wide=True,
    url='https://www.tapr.net/product_docs/Pic-E/datasheets/73k302l.pdf#page=3',
    scope='At 1 MHz a queued K or M selects a continuous-phase 1070/1270 Hz square reference on OUT with CLK gating one 300 baud 8N1 character, without analog filtering, line or answer channel.',
    asm=_bell_program(), decode=_bell_read,
    trials=[_trial(bytes([k]), bytes([k]), 33348, 10944) for k in b'KM']))


# 2.4 GHz O-QPSK. Enter either 32-chip ring on a quartet boundary.
def _chips_program():
    rows = ['JMP frame', 'symbol:', 'RX_X', 'J1 odd', 'DELAY 2']
    # Both parity paths select the first chip after exactly 23 ticks.
    for parity in (0, 1):
        if parity:
            rows += ['odd:', 'XORI 1']
        for i in range(8):
            if i:
                rows += [f'XORI {(2*i)^(2*i-2)}']
            rows += [f'JXZ select{2*i+parity}']
        for i in range(8):
            v = 2*i+parity
            rows += [f'select{v}:']
            if i < 7:
                rows += [f'DELAY {14-2*i}']
            rows += ['LDX 8', f'JMP row{v}']
    for family in (0, 8):
        for i, quad in enumerate('d9c3522e'):
            rows += [f'row{family+(-i)%8}:']
            group = int(quad, 16) ^ (5 if family else 0)
            levels = ['HIGH' if group & bit else 'LOW' for bit in (8, 4, 2, 1)]
            rows += [f'PIN OUT {levels[0]} 30', f'PIN OUT {levels[1]} 30',
                     f'PIN OUT {levels[2]} 27', 'ADDI 255', f'JXZ end{group&1}',
                     'DELAY 1', f'PIN OUT {levels[3]} {28 if i == 7 else 30}']
        rows += [f'JMP row{family}']
    rows += ['end0:', 'PIN OUT LOW 1', 'RET', 'end1:', 'PIN OUT HIGH 1', 'RET', 'frame:']
    # The ring count in X reaches zero on each return.
    rows += ['LDX 0', 'CALL symbol'] + ['DELAY 2', 'CALL symbol']*7
    for nibble in (7, 10, 5, 0, 2, 0, 0, 0):
        rows += (['DELAY 1', f'LDX {nibble}'] if nibble else ['DELAY 2']) + ['CALL symbol']
    for j in range(6):
        rows += ['NEXT' if j else 'DELAY 1', 'X_PAYLOAD', 'CALL symbol']
    return _code(rows + ['DELAY 27'])


def _chips_read(out, clk, aux):
    # Independent literal chip labels in air order, CC2420 Table 3.
    table = (0xd9c3522e, 0xed9c3522, 0x2ed9c352, 0x22ed9c35,
             0x522ed9c3, 0x3522ed9c, 0xc3522ed9, 0x9c3522ed,
             0x8c96077b, 0xb8c96077, 0x7b8c9607, 0x77b8c960,
             0x077b8c96, 0x6077b8c9, 0x96077b8c, 0xc96077b8)
    chips = _cells(out, 704, 30, 2)
    values = [table.index(_value(chips[i:i+32][::-1])) for i in range(0, 704, 32)]
    data = bytes(lo + 16*hi for lo, hi in zip(values[::2], values[1::2]))
    _check(data[:8] == bytes.fromhex('00000000 a7 05 0200'), 'SHR, PHR or control')
    _residue(data[6:], 0)
    return data[8:9]


def _ack(seq):
    ds = bytes([seq])
    tx = bytes(n for b in ds+_fcs(b'\x02\x00'+ds, 0) for n in (b & 15, b >> 4))
    return _trial(tx, ds, 21165, 16310, rx=tx)


CASES.append(dict(name='IEEE 802.15.4 DSSS acknowledgment', family='O-QPSK', clock=60,
    url='https://www.ti.com/lit/ds/symlink/cc2420.pdf#page=24',
    scope='At 60 MHz OUT spreads an immediate ACK from preamble through sequence number and host FCS into 704 serial chips at 2 Mchip/s, before I/Q separation, shaping or RF.',
    asm=_chips_program(), decode=_chips_read, trials=[_ack(s) for s in (0x03, 0x9a, 0xef)]))


# Long PLCP, DBPSK 1 Mb/s. The prefix is constant through RA octet two.
def _wifi_phases(octets):
    header = bytes.fromhex('0a007000')
    stream = b'\xff'*16 + b'\xa0\xf3' + header + _fcs(header) + octets
    history = [0, 0, 1, 1, 0, 1, 1]   # oldest through newest
    phase = 0
    packed = []
    for value in _bits(stream):
        history.append(value ^ history[-4] ^ history[-7])
        phase ^= history[-1]
        packed.append(phase)
    return _pack(packed)


def _wifi_program():
    rows = ['JMP begin', 'spread:', 'RX_X']
    for j in range(8):
        debt = 4 + (7 if j == 7 else 0)
        rows += ['X_RX', f'ANDI {1<<j}', f'JXZ plus{j}', 'DELAY 1']
        for phase in (1, 0):
            if not phase:
                rows += [f'plus{j}:']
            for value, count in ((1,1), (0,1), (1,2), (0,1), (1,3), (0,3)):
                length = 5*count - (debt+2*phase if not value and count == 3 else 0)
                rows += [f"PIN OUT {('LOW','HIGH')[value^phase]} {length}"]
            if phase:
                rows += [f'JMP done{j}']
        rows += [f'done{j}:']
    rows += ['RET', 'begin:']
    # Duration zero after the final fragment. A locally administered unicast RA.
    for byte in _wifi_phases(bytes.fromhex('d40000000200')):
        rows += ['DELAY 1', f'LDX {byte}', 'CALL spread']
    for j in range(8):
        rows += ['NEXT' if j else 'DELAY 1', 'X_PAYLOAD', 'CALL spread']
    return _code(rows + ['DELAY 9'])


def _wifi_trial(address):
    mac = bytes.fromhex('d4000000') + address
    psdu = mac + binascii.crc32(mac).to_bytes(4, 'little')
    tx = _wifi_phases(psdu)[-8:]
    return _trial(tx, address, 16750, 13726, rx=tx)


def _wifi_read(out, clk, aux):
    chips = _cells(out, 3344, 5, 1)
    reference = (1, -1, 1, 1, -1, 1, 1, 1, -1, -1, -1)
    prior = 1
    register = 0b1101100
    message = []
    for i in range(0, len(chips), 11):
        dot = sum(a*(2*b-1) for a, b in zip(reference, chips[i:i+11]))
        _check(abs(dot) == 11, 'invalid Barker symbol')
        bit = int(dot*prior < 0)
        prior = dot
        message.append(bit ^ (register >> 3 & 1) ^ (register & 1))
        register = (register >> 1) | (bit << 6)
    data = _pack(message)
    _check(data[:16] == b'\xff'*16 and data[16:20] == b'\xa0\xf3\x0a\x00' and
           int.from_bytes(data[20:22], 'little') == 8*len(data[24:]), 'PLCP fields')
    _residue(data[18:24])
    _check(data[24:28] == b'\xd4\0\0\0' and not data[28] & 1, 'ACK or unicast')
    syndrome = 0xffffffff
    for bit in message[192:]:
        syndrome = (syndrome >> 1) ^ (0xedb88320 if (syndrome ^ bit) & 1 else 0)
    _check(syndrome == 0xdebb20e3, 'MAC FCS')
    return data[28:34]


CASES.append(dict(name='IEEE 802.11b long-preamble ACK', family='DBPSK', clock=55,
    url='https://simson.net/ref/1999/802.11b-1999.pdf#page=21',
    scope='At 55 MHz OUT spreads a complete 1 Mbit/s long-PLCP ACK into 3344 Barker chips using host checksums, scrambler and differential phase, without MAC scheduling, filtering or RF.',
    asm=_wifi_program(), decode=_wifi_read,
    trials=[_wifi_trial(bytes.fromhex(s)) for s in ('02001a02a809', '0200de009bd5')]))


# RadioHead's six-bit alphabet comprises the balanced codes in ascending order
# with four exclusions. The decoder below uses the published labels directly.
def _ask_program():
    alphabet = [n for n in range(64) if bin(n).count('1') == 3 and
                n not in (7, 11, 49, 56)]
    rows = ['JMP preamble']
    for name, scale in [('upper', 16), ('lower', 1)]:
        rows += [name+':', 'X_PAYLOAD', f'ANDI {15*scale}']
        for k in range(16):
            if k:
                rows += [f'XORI {(k^(k-1))*scale}']
            rows += [f'JXZ {name}{k}']
        for k, label in enumerate(alphabet):
            rows += [f'{name}{k}:', f'DELAY {31-2*k}', f'BYTE {label}', 'JMP send']
    rows += ['send:'] + ['SEND OUT LSB 250']*5 + ['SEND OUT LSB 207', 'RET']
    rows += ['preamble:', 'pair:', 'PIN OUT LOW 250', 'PIN OUT HIGH 248', 'LOOP 16 pair',
             'DELAY 1', 'PIN OUT LOW 250', 'PIN OUT HIGH 250', 'PIN OUT LOW 250',
             'PIN OUT HIGH 249']
    for i, v in enumerate((0x38, 0x2c, alphabet[0], alphabet[9])):
        rows += [f'BYTE {v}'] + ['SEND OUT LSB 250']*5
        rows += ['SEND OUT LSB 209' if i == 3 else 'SEND OUT LSB 249']
    for j in range(8):
        rows += ['NEXT' if j else 'DELAY 1', 'CALL upper', 'DELAY 1', 'CALL lower']
    return _code(rows + ['DELAY 41'])


def _ask_trial(info):
    data = b'\xff\x20\x00\x00'+info
    return _trial(data+_fcs(b'\x09'+data), info, 39016, 28519)


def _ask_read(out, clk, aux):
    bits = _cells(out, 156, 250)
    _check(bits[:36] == b'\0\1'*18 and _value(bits[36:48]) == 0xb38, 'training or sync')
    labels = bytes.fromhex('0d0e131516191a1c232526292a2c3234')
    nibbles = [labels.index(_value(bits[i:i+6])) for i in range(48, len(bits), 6)]
    message = bytes(hi*16+lo for hi, lo in zip(nibbles[::2], nibbles[1::2]))
    _check(message[0] == len(message) and message[1:5] == b'\xff\x20\0\0', 'count or header')
    _residue(message)
    return message[5:-2]


CASES.append(dict(name='RadioHead RH_ASK datagram', family='ASK', clock=1,
    url='https://www.airspayce.com/mikem/arduino/RadioHead/classRH__ASK.html',
    scope='At 1 MHz OUT frames a 4000 bit/s RadioHead broadcast with training, sync, count and on-lane 4-to-6 coding of the headers, two data bytes and host FCS, without an RF envelope or receiver.',
    asm=_ask_program(), decode=_ask_read,
    trials=[_ask_trial(b'Hi'), _ask_trial(bytes.fromhex('e30c'))]))


# EnOcean ERP1. A polynomial shifted by eight keeps the CRC-8 in CRC_HI.
def _erp_program():
    rows = ['RESET_CODEC', 'LDX 7', 'POLY_HI_X', 'JMP start', 'octet:']
    for i in reversed(range(8)):
        rows += [f'CRCP {i}', f'MANCHESTER {i}']
        if i in (5, 2):
            rows += ['SEND OUT MSB 8']
        rows += ['SEND OUT MSB 6']
    rows += ['RET', 'start:']
    for bit in '101010101001':
        rows += [f"PIN OUT {('LOW','HIGH')[int(bit)]} 8"]
    rows[-1] = 'PIN OUT HIGH 3'
    fields = ['LDX 213'] + ['X_PAYLOAD']*5 + ['LDX 128', 'X_CRC_HI']
    for j, op in enumerate(fields):
        if 2 <= j <= 5:
            rows += ['NEXT']
        rows += [op, 'CALL octet']
        if j+1 < len(fields):
            rows += ['PIN OUT LOW 8', f'PIN OUT HIGH {2 if 1 <= j <= 4 else 3}']
    return _code(rows + ['PIN OUT HIGH 8', 'PIN OUT LOW 6', 'X_CRC_HI', 'RX_X'])


def _erp_read(out, clk, aux):
    bits = _cells(out, 108, 8, 1)
    _check(_value(bits[:12][::-1]) == 0xaa9, 'preamble or variant 2 SOF')
    data = bytearray()
    for i in range(12, len(bits), 12):
        word = bits[i:i+12]
        _check(word[2] != word[3] and word[6] != word[7], 'inverse markers')
        _check(word[10:] == (b'\1\0' if i+12 == len(bits) else b'\0\1'), 'sync or EOF')
        data.append(_value((word[:3]+word[4:7]+word[8:10])[::-1]))
    residue = int.from_bytes(data, 'big')
    while residue.bit_length() > 8:
        residue ^= 0x107 << (residue.bit_length()-9)
    _check(not residue and data[0] == 0xd5 and data[-2] == 128, 'CRC, RORG or STATUS')
    return bytes(data[1:6])


CASES.append(dict(name='EnOcean ERP1 one-byte subtelegram', family='ASK', clock=1,
    url='https://www.enocean.com/wp-content/uploads/support/download/EnOceanRadioProtocol1.pdf#page=9',
    scope='At 1 MHz OUT uses HIGH for low power and emits one 125 kbit/s 1BS subtelegram with variant 2 start, 8-to-12 coding, sender ID, status and on-lane CRC-8, excluding RF and repetition scheduling.',
    asm=_erp_program(), decode=_erp_read,
    trials=[_trial(data, data, 896, 412, rx=bytes([1,1,1,1,0]))
            for data in (bytes.fromhex('0801145298'), bytes.fromhex('09015a302b'))]))


# PT2262 RF format, eight trits + four binary data bits. One complete code frame.
def _trits_program():
    rows = ['JMP begin', 'word:']
    for a in 'F0F11F00':
        for wide in (a == '1', a != '0'):
            rows += [f'PIN OUT LOW {240 if wide else 80}', f'PIN OUT HIGH {80 if wide else 240}']
    rows[-1] = 'PIN OUT HIGH 236'
    for i in reversed(range(4)):
        debt = 4 if i else 0
        rows += ['X_PAYLOAD', f'ANDI {1<<i}', f'JXZ zero{i}', 'DELAY 1',
                 'PIN OUT LOW 240', 'PIN OUT HIGH 80', 'PIN OUT LOW 240',
                 f'PIN OUT HIGH {78-debt}', f'JMP done{i}', f'zero{i}:',
                 'PIN OUT LOW 80', 'PIN OUT HIGH 240', 'PIN OUT LOW 80',
                 f'PIN OUT HIGH {240-debt}', f'done{i}:']
    rows += ['PIN OUT LOW 80', 'PIN OUT HIGH 256', 'DELAY 2220', 'RET', 'begin:']
    return _code(rows + ['CALL word']*4 + ['DELAY 2'])


def _trits_read(out, clk, aux):
    runs = [(bit, len(list(g))) for bit, g in groupby(out)]
    _check(len(runs) == 201 and runs[0][0] == 1, 'four words with sync')
    result = []
    for k in range(4):
        signs = []
        for i in range(25):
            lo, hi = runs[1+k*50+2*i][1], runs[2+k*50+2*i][1]
            if i == 24:
                _check(lo == 80 and (hi == 2480 if k != 3 else hi >= 2480), 'sync')
            else:
                _check(lo+hi == 320 and lo in (80, 240), 'RF pulse pair')
                signs.append(int(lo == 240))
        trits = [(0, 1, None, 2)[2*a+b] for a, b in zip(signs[::2], signs[1::2])]
        _check(trits[:8] == [1,0,1,2,2,1,0,0] and set(trits[8:]) <= {0, 2},
               'trinary address or binary data')
        result.append(_value([int(x == 2) for x in trits[:7:-1]]))
    _check(len(set(result)) == 1, 'frame repetition')
    return bytes(result[:1])


CASES.append(dict(name='PT2262 trinary RF frame', family='OOK', clock=1,
    url='https://www.futurlec.com/Datasheet/Others/PT2262.pdf#page=7',
    scope='At 1 MHz active-low OUT sends four complete RF code words with an eight-trit address, four queued data bits and 128-period sync using a nominal 50 kHz encoder oscillator, without a carrier or decoder.',
    asm=_trits_program(), decode=_trits_read,
    trials=[_trial(bytes([n]), bytes([n]), 40978, 26753) for n in (5, 10)]))
