"""USB low-speed, fixed OUT endpoint. See README.md for the exact exercise."""
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from fixture import Bench, host, join, receive


def need(ok, *msg):
    if not ok:
        raise ValueError(*msg)


def firmware():
    """The fixed header tests and ACK symbols are literal, independent of peer encoding."""
    code = []

    def emit(*strings):
        code.extend(strings)

    def match(symbols, trim=0):
        for i, s in enumerate(symbols):
            dm, dp = {'J': ('HIGH', 'LOW'), 'K': ('LOW', 'HIGH'), '0': ('LOW', 'LOW')}[s]
            hold = 59 - (trim if i == len(symbols)-1 else 0)
            emit(f'TEST DM {dm} 1', f'TEST DP {dp} {hold}')

    emit('.lane A 2', '.pin DM UI3', '.pin DP UI4',
         '# OUT device 1 endpoint 1, raw SYNC, E1, address and CRC5.',
         'WAIT DM LOW 16', 'DELAY 27', 'CALL sync')
    match('KJKJKKKK', 2)
    emit('CALL sync')  # ADDR/ENDP byte 81 encodes the same symbols here.
    match('JKJJJKKJ00JJ', 2)
    emit('LDX 1', 'POLY_LO_X',
         '# Fresh SOP. Validate DATA toggle from private byte zero.',
         'WAIT DM LOW 4', 'DELAY 27', 'CALL sync')
    match('KKJ', 3)
    emit('PLOAD 0', 'JXZ data0', 'DELAY 1')
    match('JKJJK', 5)
    emit('LDX 12', 'JMP body', 'data0:')
    match('KJKKK', 3)
    emit('LDX 8', 'body:', '# X = 2 * remaining until stuffing plus D-.',
         'CALL sample', *['CALL bit']*7,
         '# Polynomial 0001 as shift register. Reverse wire order for POP.',
         'RX_X', 'X_CRC_LO', *[f'CRCP {i}' for i in range(8)], 'X_RX', 'CRC_HI_X',
         'X_CRC_LO', 'RX_X', 'NEXT', 'X_CRC_HI', 'RX_X',
         '# Restore wire order, seed FFFF XOR (wire << 8), fold eight zeros.',
         'LDX 0', 'CRC_HI_X', 'X_CRC_LO', *[f'CRCP {i}' for i in range(8)],
         'X_CRC_LO', 'XORI 255', 'CRC_HI_X', 'LDX 255', 'CRC_LO_X',
         'LDX 128', 'POLY_HI_X', 'LDX 5', 'POLY_LO_X',
         'X_RX', *['CRCP 7']*8,
         '# Fold the transmitted CRC16, continuing the same run and line state.',
         'CALL sample', *['CALL bit']*15,
         'DELAY 37')
    match('00J', 10)
    emit('# A failed residue deliberately traps and discards staged data.',
         'X_CRC_HI', 'XORI 128', 'JXZ low_byte', '.BAD_COMMAND',
         'low_byte:', 'X_CRC_LO', 'XORI 13', 'JXZ ack', '.BAD_COMMAND',
         'ack:', 'DELAY 91', '# D-, D+, OE for low-speed SYNC ACK EOP.')
    for s, run in groupby('KJKJKJKKJJKJJKKK'):
        emit(f'MASK UO 7 {5 if s == "J" else 6} 1', f'DELAY {60 * len(list(run)) - 1}')
    emit('MASK UO 7 4 1', 'DELAY 119', 'MASK UO 7 5 1', 'DELAY 56',
         'PLOAD 0', 'XORI 1', 'RX_X', 'PSTORE 0', 'sync:')
    match('KJKJKJKK', 2)
    emit('RET', 'bit:', 'DELAY 41', 'sample:', 'TAKE DM MSB 1', 'J1 j',
         'TEST DP HIGH 1', 'RX_X', 'J1 changed_k', 'JMP one',
         'j:', 'TEST DP LOW 1', 'RX_X', 'J1 one',
         'LDX 13', 'CRCP 7', 'DELAY 7', 'RET',
         'changed_k:', 'LDX 12', 'CRCP 7', 'DELAY 7', 'RET',
         'one:', 'ADDI 128', 'CRCP 7', 'ADDI 126',
         'JXZ stuff_j', 'XORI 1', 'JXZ stuff_k', 'XORI 1', 'DELAY 1', 'RET',
         'stuff_j:', 'DELAY 48', 'TEST DM HIGH 1', 'TEST DP LOW 1', 'LDX 13',
         'DELAY 12', 'RET',
         'stuff_k:', 'DELAY 46', 'TEST DM LOW 1', 'TEST DP HIGH 1', 'LDX 12',
         'DELAY 12', 'RET')
    return '\n'.join(code)


# name, DATA toggle, intended byte, expected fault (0 = accepted), wire diagnosis
TRIALS = (
    ('plain', 0, 0x5A, 0, ''),
    ('stale', 0, 0x5A, 2, 'toggle'),
    ('alternate', 1, 0xFF, 0, ''),
    ('other-endpoint', 0, 0xFC, 2, 'endpoint'),
    ('token-check', 0, 0xFC, 2, 'crc5'),
    ('sync', 0, 0xFC, 2, 'sync'),
    ('pid', 0, 0xFC, 2, 'pid'),
    ('illegal-state', 0, 0xFC, 2, 'se1'),
    ('stuff', 0, 0xFC, 2, 'stuff'),
    ('data-check', 0, 0xFC, 4, 'crc16'),
    ('flipped-data', 0, 0xFC, 4, 'crc16'),
    ('short', 0, 0xFC, 2, 'length'),
    ('eop', 0, 0xFC, 2, 'eop'),
    ('stuff-last', 0, 0xFC, 0, ''),
    ('another', 1, 0xA7, 0, ''),
    ('cross-pid', 0, 0xFF, 0, ''),
    ('zero', 1, 0x00, 0, ''),
)


def wire(n, width):
    return f'{n:0{width}b}'[::-1]


def checkbits(bits, width):
    """Peer serializer, reflected, low bit first."""
    rem = mask = (1 << width)-1
    for bit in bits:
        feedback = (rem & 1) ^ int(bit)
        rem >>= 1
        if feedback:
            rem ^= {5: 0x14, 16: 0xA001}[width]
    return rem ^ mask


def packet(pid, bits, corrupt=False):
    raw = '00000001' + wire(pid, 8) + bits
    coded = raw.replace('111111', '1111110')
    if corrupt:
        need('1111110' in coded, 'no stuff position')
        coded = coded.replace('1111110', '1111111', 1)
    level = 1
    out = ''
    for bit in coded:
        level ^= (bit == '0')
        out += 'KJ'[level]
    return out + '00J'


def send(name, toggle, byte):
    address = wire(1, 7) + wire(2 if name == 'other-endpoint' else 1, 4)
    crc5 = checkbits(address, 5) ^ (name == 'token-check')
    token = packet(0xE1, address + wire(crc5, 5))
    pid = (0x4B if toggle else 0xC3) ^ (name == 'pid')
    crc16 = checkbits(wire(byte, 8), 16) ^ (name == 'data-check')
    data = wire(byte ^ (name == 'flipped-data'), 8) + wire(crc16, 16)
    pkt = packet(pid, data[:-8] if name == 'short' else data, name == 'stuff')
    if name == 'sync':
        pkt = pkt[:3] + 'K' + pkt[4:]
    if name == 'illegal-state':
        pkt = pkt[:17] + 'S' + pkt[18:]
    if name == 'eop':
        pkt = pkt[:-3] + '0J'
    return token, pkt


def generate():
    src, (image, report) = join({'A': firmware()})
    need(image[:6] == bytes.fromhex('6ad821111100'), 'profile or width')
    b = Bench(90)
    b.boot(image)
    tests = []
    for i, (name, toggle, byte, fault, _) in enumerate(TRIALS):
        # Two identical reservations, regardless of outcome, PID, stuffing or data.
        for _ in range(2):
            b.cmd(host.transaction('A', tx=0), snapshot=0x800)
        b.tick(60 + (i * 23) % 79)
        token, data = send(name, toggle, byte)
        t = b.tick(60*len(token))
        b.tick(60*(2+i % 2))
        d = b.tick(60*len(data))
        b.tick(60*25)
        tests.append((t, token, d, data))
        if fault:
            b.cmd(host.transaction('A', pop=True), byte=fault, error=True)
            b.cmd(host.service('A', 9))
        else:
            for value in (byte, toggle ^ 1):
                b.cmd(host.transaction('A', pop=True), byte=value)
    b.tick(12, enable=False, rst_n=False)
    b.overlay(0, len(b), ui_mask=16)
    for t, token, d, data in tests:
        for start, p in ((t, token), (d, data)):
            for i, s in enumerate(p):
                b.overlay(start+60*i, 60, ui_mask=24, ui={'J': 8, 'K': 16, '0': 0, 'S': 24}[s])
    return src, image, b, tests


def make(folder):
    src, image, b, tests = generate()
    folder.mkdir()
    b.save(folder)
    (folder/'boot.asm').write_text(src)
    (folder/'image.bin').write_bytes(image)
    print(len(tests), 'USB OUT trials,', len(b), 'ticks, SHA256', sha256(image).hexdigest())


def packet_fields(levels, kind):
    """Independent line decoder, using polynomial division over received check bits."""
    def require(ok, problem):
        if not ok:
            raise ValueError(problem)

    require(len(levels) % 60 == 0, 'cadence')
    raw = levels[::60]
    require(all(levels[i*60:(i+1)*60] == bytes([v])*60 for i, v in enumerate(raw)), 'cadence')
    require(raw[-3:] == bytes((0, 0, 1)) and 0 not in raw[:-3], 'eop')
    require(3 not in raw, 'se1')
    require(raw[:8] == bytes((2, 1, 2, 1, 2, 1, 2, 2)), 'sync')
    ones, prev, stream = 0, 1, []
    for level in raw[:-3]:
        bit, prev = int(level == prev), level
        if ones == 6:
            require(bit == 0, 'stuff')
            ones = 0
        else:
            stream.append(bit)
            ones = (ones + 1) * bit
    require(ones != 6, 'stuff')
    require(len(stream) == dict(out=32, data=40, ack=16)[kind], 'length')
    def field(a, b):
        return sum(x << i for i, x in enumerate(stream[a:b]))
    pid = field(8, 16)
    require(pid >> 4 == (~pid & 15), 'pid')
    if kind == 'ack':
        require(pid == 0xD2, 'handshake')
        return
    width, divisor, good = (5, 0x25, 0x0C) if kind == 'out' else (16, 0x18005, 0x800D)
    # Seed term XOR transmitted polynomial * x^width, all incoming CRC bits included.
    value = (1 << width) - 1
    for bit in stream[16:]:
        value = (value << 1) ^ (bit << width)
    while value.bit_length() > width:
        value ^= divisor << (value.bit_length() - 1 - width)
    require(value == good, f'crc{width}')
    if kind == 'out':
        require(pid == 0xE1 and field(16, 23) == 1 and field(23, 27) == 1, 'endpoint')
    else:
        require(pid in (0xC3, 0x4B), 'data type')
        return int(pid == 0x4B), field(16, 24), len(raw)-43


def inputs(b, tests):
    rx = bytes((word >> 11) & 3 for word in b.stim)
    expected, rows = 0, []
    for i, ((t, token, d, data), (name, toggle, byte, fault, why)) in enumerate(zip(tests, TRIALS)):
        end_t, end_d = t+60*len(token), d+60*len(data)
        need(d-end_t in (120, 180), 'peer gap')
        need(rx[end_t:d] == b'\1'*(d-end_t), 'peer park')
        need(all((v >> 8) & 7 == 4 for v in b.stim[t:end_d+24*60]), 'host activity')
        result, stuffed = '', None
        try:
            packet_fields(rx[t:end_t], 'out')
            phase, payload, stuffed = packet_fields(rx[d:end_d], 'data')
            need((phase, payload) == (toggle, byte), 'wrong request')
            if phase != expected:
                result = 'toggle'
        except ValueError as exc:
            result = str(exc)
        need(result == why and bool(result) == bool(fault), 'bad peer vector', name, result)
        if not fault:
            expected ^= 1
        # DATA EOP SE0 -> J is the start of the minimum interpacket delay.
        rows.append((name, t, d, end_d-60, why or 'ok', stuffed, fault))
    return rows


def responses(tx, rows):
    spans = []
    i = 0
    while i < len(tx):
        if tx[i] == 1:
            i += 1
            continue
        start = i
        while i < len(tx) and tx[i] & 4:
            i += 1
        need(i > start, 'output changed while released', i)
        spans.append((start, i))
    valid = [row for row in rows if not row[-1]]
    need(len(spans) == len(valid), 'ACK count', spans)
    for (start, end), (name, _, _, eop, _, _, _) in zip(spans, valid):
        need(start == eop+180 and end-start == 19*60, 'ACK timing', name, eop, start, end)
        packet_fields(bytes(v & 3 for v in tx[start:end]), 'ack')
    return spans


def check(folder, trace):
    src, image, b, tests = generate()
    need((folder/'boot.asm').read_text() == src and (folder/'image.bin').read_bytes() == image,
         'firmware change')
    need(json.loads((folder/'calls.json').read_bytes()) == dict(calls=b.calls, clocks=len(b)),
         'host change')
    with (folder/'stim.txt').open() as f:
        for word, run in groupby(b.stim):
            need(f.readline() == f'{sum(1 for _ in run)} {word:05x}\n', 'stimulus change')
        need(not f.read(), 'extra stimulus')
    rows = inputs(b, tests)
    need(trace.stat().st_size == len(b)*7, 'trace length')
    tx = bytearray()
    with trace.open('rb') as f:
        for i, line in enumerate(f):
            need(re.fullmatch(rb'[a-fA-F0-9]{6}\n', line), 'trace syntax', i)
            word = int(line, 16)
            need(word & 0xf0ffff == 0xf00000, 'unexpected other output', i)
            tx.append((word >> 17) & 7)
    need(len(tx) == len(b), 'trace length')
    answers = receive(folder, trace)
    need(len(answers) == 4*len(tests) and all(a['accepted'] for a in answers), 'receipts')
    spans = responses(tx, rows)
    # Try a corrupted ACK and one illegal reply after a rejected transaction.
    for start, end, mask, reason in ((spans[0][0]+480, spans[0][0]+540, 3, 'pid'),
                                     (rows[1][3]+180, rows[1][3]+181, 4, 'ACK count')):
        bad = tx.copy()
        bad[start:end] = bytes(x ^ mask for x in bad[start:end])
        try:
            responses(bad, rows)
        except ValueError as exc:
            if exc.args[0] != reason:
                raise
        else:
            raise ValueError('corrupt response accepted')
    print('case,out_start,data_start,eop_to_J,diagnosis,data_stuffs,fault,ack_start,byte,phase')
    starts = iter(spans)
    for row, (_, phase, byte, fault, _) in zip(rows, TRIALS):
        suffix = ('', '', '') if fault else (next(starts)[0], f'{byte:02X}', phase)
        print(*('' if x is None else x for x in row + suffix), sep=',')
    print('PASS USB low-speed OUT,', len(spans), 'ACK,', len(tests)-len(spans),
          'rejected,', len(b), 'ticks, two damaged traces rejected')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'make':
        make(Path(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == 'check':
        check(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
