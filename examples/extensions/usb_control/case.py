"""One low-speed USB control read on Atlas lane A. See README.md for scope."""
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from fixture import Bench, host, join, receive


def need(ok, *why):
    if not ok:
        raise ValueError(*why)


def firmware():
    """Match both sampled pins. Fixed encoded words are independent of the peer serializer."""
    code = ['.lane A', '.pin DM UI3', '.pin DP UI4']

    def emit(*lines):
        code.extend(lines)

    def expect(label, words):
        emit('# ' + label, 'WAIT DM LOW 16', 'DELAY 26')
        for byte in bytes.fromhex(words):
            emit(f'LDX {byte}', 'CALL octet')
        emit('DELAY 1', 'CALL eop')

    def drive(label, words):
        # Compress a run of alternating single symbols into a two-bit LOOP.
        # A taken LOOP costs two clocks, the last one costs one.
        emit(label + ':')
        symbols = ''.join(f'{n:08b}' for n in bytes.fromhex(words))
        runs = [(6-int(s), len(list(g))) for s, g in groupby(symbols)]
        i = 0
        while i < len(runs):
            count = 0
            while i+count < len(runs) and count < 32 and runs[i+count][1] == 1:
                count += 1
            if count >= 4:
                a = f'{label}_pairs_{i}'
                emit(a + ':', f'MASK UO 7 {runs[i][0]} 1', 'DELAY 59',
                     f'MASK UO 7 {runs[i+1][0]} 1', 'DELAY 57',
                     f'LOOP {count//2} {a}', 'DELAY 1')
                i += count & ~1
            else:
                v, n = runs[i]
                emit(f'MASK UO 7 {v} 1', f'DELAY {60*n-1}')
                i += 1
        emit('MASK UO 7 4 1', 'DELAY 119', 'MASK UO 7 5 1', 'DELAY 59',
             'MASK UO 7 1 1', 'RET')

    expect('SETUP token at default address, endpoint zero', '54 72 AA A5')
    emit('DELAY 60')
    expect('DATA0 GET_DESCRIPTOR, wLength 8, including CRC16',
           '54 28 AB 15 55 AA AA AA B5 55 CF 64')
    emit('DELAY 116', 'CALL ack', 'DELAY 59')
    expect('IN token', '54 4E AA A5')
    emit('DELAY 116', 'CALL prefix', 'DELAY 59')
    expect('Host ACK', '54 D8')
    emit('DELAY 60')
    expect('Status OUT', '54 50 AA A5')
    emit('DELAY 60')
    expect('Status DATA1, zero bytes and CRC16', '54 36 AA AA')
    emit('DELAY 116', 'CALL ack', 'LDX 8', 'RX_X', 'HALT',
         '# Compare eight D- symbols with X. Require D+ complementary on every bit.',
         'octet:', 'TAKE DM MSB 1', 'J1 j', 'TEST DP HIGH 54', 'JMP repeat',
         'j:', 'TEST DP LOW 55', 'repeat:', 'LOOP 7 octet', 'DELAY 1',
         'TAKE DM MSB 1', 'J1 last_j', 'TEST DP HIGH 48', 'JMP compare',
         'last_j:', 'TEST DP LOW 49', 'compare:', 'X_XOR_RX', 'JXZ matched',
         '.BAD_COMMAND', 'matched:', 'RET',
         '# Two SE0 bits, one J. Return 62 ticks after SE0 -> J.',
         'eop:', 'TEST DM LOW 1', 'TEST DP LOW 59', 'TEST DM LOW 1',
         'TEST DP LOW 59', 'TEST DM HIGH 1', 'TEST DP LOW 27', 'RET')
    drive('ack', '54 D8')
    drive('prefix', '54 36 DA 55 55 2A AA AA AA B5 E6 10')
    return '\n'.join(code)


# Name, rejected packet number (zero-based), independent diagnosis, lane fault.
TRIALS = (
    ('read', None, '', 0),
    ('token-bit', 0, 'CRC5', 4),
    ('request-bit', 1, 'CRC16', 4),
    ('other-length', 1, 'request', 4),
    ('other-IN', 3, 'address', 4),
    ('bad-ACK', 5, 'PID', 4),
    ('no-ACK', 5, 'absent', 1),
    ('status-crc', 7, 'CRC16', 4),
    ('short-eop', 7, 'EOP', 2),
    ('read-again', None, '', 0),
)
PID = (0x2D, 0xC3, 0xD2, 0x69, 0x4B, 0xD2, 0xE1, 0x4B, 0xD2)
DEVICE = (2, 4, 8)


def wire(value, width):
    return f'{value:0{width}b}'[::-1]


def seal(stream, width, damage):
    rem = mask = (1 << width)-1
    for value in stream:
        odd = (rem & 1) ^ int(value)
        rem >>= 1
        if odd:
            rem ^= {5: 0x14, 16: 0xA001}[width]
    return stream + wire(rem ^ mask ^ int(damage), width)


def peer(i, case):
    """The scripted USB host. Never supplies device packets."""
    need(i not in DEVICE, 'peer ownership')
    if case == 'no-ACK' and i >= 5:
        return ''
    if i in (0, 3, 6):
        payload = seal(wire(int(i == 3 and case == 'other-IN'), 11), 5,
                       i == 0 and case == 'token-bit')
    elif i == 1:
        data = [128, 6, 0, 1, 0, 0, 9 if case == 'other-length' else 8, 0]
        payload = seal(''.join(wire(v, 8) for v in data), 16, case == 'request-bit')
    elif i == 7:
        payload = seal('', 16, case == 'status-crc')
    else:
        payload = ''
    pid = PID[i] ^ int(i == 5 and case == 'bad-ACK')
    bits = ('00000001' + wire(pid, 8) + payload).replace('111111', '1111110')
    level, out = 1, ''
    for bit in bits:
        level ^= bit == '0'
        out += 'KJ'[level]
    return out + ('0J' if i == 7 and case == 'short-eop' else '00J')


def generate():
    src, (image, report) = join({'A': firmware()})
    need(image[:6] == bytes.fromhex('6ad811111100'), 'wrong profile')
    b = Bench(90)
    b.boot(image)
    tests = []
    for j, (name, _, _, fault) in enumerate(TRIALS):
        b.cmd(host.transaction('A', tx=0), snapshot=0x800)
        b.tick(50+j*13)
        schedule = []
        for i in range(9):
            if i in DEVICE:
                # Reserved response interval. RX remains at idle, regardless of result.
                data = ''
                size = 99 if i == 4 else 19
            else:
                data = peer(i, name)
                size = len(data) or (19 if i == 5 else 35)
            start = b.tick(60*size)
            schedule.append((start, len(b), data))
            if i != 8:
                # Count from the final J transition. All device replies at three bits.
                b.tick(120 if i+1 in DEVICE else 120 + ((j*23+i*31) % 90))
        tests.append(schedule)
        b.tick(120)
        b.cmd(host.transaction('A', pop=True), byte=fault or 8, error=bool(fault))
        if fault:
            b.cmd(host.service('A', 9))
    b.tick(12, enable=False, rst_n=False)
    b.overlay(0, len(b), ui_mask=16)
    for schedule in tests:
        for start, _, data in schedule:
            for i, s in enumerate(data):
                b.overlay(start+60*i, 60, ui_mask=24, ui={'J': 8, 'K': 16, '0': 0}[s])
    return src, image, b, tests


def make(folder):
    src, image, b, tests = generate()
    folder.mkdir()
    b.save(folder)
    (folder/'boot.asm').write_text(src)
    (folder/'image.bin').write_bytes(image)
    print(len(tests), 'USB control reads and controls,', len(b), 'clocks, SHA256', sha256(image).hexdigest())


def decode(levels, index):
    """Check sampled electrical states, then decode in wire order including residues."""
    def expect(ok, reason):
        if not ok:
            raise ValueError(reason)

    states = levels[::60]
    expect(len(levels) % 60 == 0 and all(levels[i*60:i*60+60] == bytes([s])*60
           for i, s in enumerate(states)), 'unstable')
    expect(states != b'\1'*len(states), 'absent')
    expect(states[-3:] == bytes((0, 0, 1)) and 0 not in states[:-3], 'EOP')
    expect(3 not in states and states[:8] == bytes((2, 1, 2, 1, 2, 1, 2, 2)), 'SYNC')
    last, ones, bits = 1, 0, []
    for s in states[:-3]:
        value = int(s == last)
        last = s
        if ones == 6:
            expect(not value, 'stuff')
            ones = 0
        else:
            bits.append(value)
            ones = (ones+1)*value
    expect(ones != 6, 'stuff')
    expect(len(bits) in (16, 32, 96), 'length')
    octets = bytes(sum(v << i for i, v in enumerate(bits[j:j+8]))
                   for j in range(8, len(bits), 8))
    pid = octets[0]
    expect(pid >> 4 == (15 ^ (pid & 15)) and pid == PID[index], 'PID')
    if pid == 0xD2:
        expect(len(octets) == 1, 'handshake length')
        return 'ACK'

    # Long division over the whole protected field, including transmitted CRC.
    token = pid in (0x2D, 0x69, 0xE1)
    width, poly, good = (5, 0x25, 0x0C) if token else (16, 0x18005, 0x800D)
    n = (1 << width)-1
    for b in bits[16:]:
        n = (n << 1) ^ (b << width)
    while n.bit_length() > width:
        n ^= poly << (n.bit_length()-1-width)
    expect(n == good, f'CRC{width}')
    if token:
        expect(len(octets) == 3 and not any(bits[16:27]), 'address')
        return {0x2D: 'SETUP', 0x69: 'IN', 0xE1: 'OUT'}[pid]
    data = octets[1:-2]
    if index == 1:
        expect(data == bytes.fromhex('80 06 00 01 00 00 08 00'), 'request')
    elif index == 4:
        expect(data == bytes.fromhex('12 01 00 02 00 00 00 08'), 'descriptor')
    else:
        expect(index == 7 and len(octets) == 3 and not data, 'status')
    return data.hex().upper() or 'ZLP'


def requests(b, tests):
    """Derive device reply windows from peer packets, independent of host receipts."""
    rx = bytes((v >> 11) & 3 for v in b.stim)
    results = []
    for schedule, (name, bad_index, reason, fault) in zip(tests, TRIALS):
        start, stop = schedule[0][0], schedule[-1][1]
        need(all((v >> 8) & 7 == 4 for v in b.stim[start:stop]), 'host traffic', name)
        failure, replies = None, []
        for i, (a, z, _) in enumerate(schedule):
            if i:
                eop = schedule[i-1][1]-60
                need(180 <= a-eop < 270, 'gap', name, i)
                need(rx[eop:a] == b'\1'*(a-eop), 'bus not parked')
            if i in DEVICE:
                need(rx[a:z] == b'\1'*(z-a), 'peer at TX', name)
                if failure is None:
                    need(a-eop == 180, 'turnaround', name)
                    replies.append((i, a, z))
            elif failure is None:
                try:
                    decode(rx[a:z], i)
                except ValueError as exc:
                    failure = (i, str(exc))
        need(failure == ((bad_index, reason) if fault else None), 'peer diagnosis', name, failure)
        results.append((name, start, failure, replies))
    return results


def responses(tx, expected):
    cursor = 0
    lines = []
    for name, start, failure, replies in expected:
        row = [name, str(start)]
        for i, a, z in replies:
            need(tx[cursor:a] == b'\1'*(a-cursor), 'unexpected drive', name)
            need(all(s & 4 for s in tx[a:z]), 'driver disabled', name, i, a)
            packet = decode(bytes(s & 3 for s in tx[a:z]), i)
            row.extend((str(a), packet))
            cursor = z
        lines.append(','.join(row + ['']*(8-len(row)) + [failure[1] if failure else 'complete']))
    need(tx[cursor:] == b'\1'*(len(tx)-cursor), 'stray tail')
    return lines


def check(folder, trace):
    src, image, b, tests = generate()
    need((folder/'image.bin').read_bytes() == image and (folder/'boot.asm').read_text() == src,
         'changed firmware')
    need(json.loads((folder/'calls.json').read_bytes()) == dict(calls=b.calls, clocks=len(b)),
         'changed host')
    with (folder/'stim.txt').open() as f:
        for v, run in groupby(b.stim):
            need(f.readline() == f'{sum(1 for _ in run)} {v:05x}\n', 'changed stimulus')
        need(not f.read(), 'trailing stimulus')
    expected = requests(b, tests)
    tx = bytearray()
    need(trace.stat().st_size == 7*len(b), 'output length')
    with trace.open('rb') as f:
        for i, line in enumerate(f):
            need(re.fullmatch(rb'[a-fA-F0-9]{6}\n', line), 'capture syntax', i)
            word = int(line, 16)
            need(word & 0xf0ffff == 0xf00000, 'other output activity', i)
            tx.append((word >> 17) & 7)
    need(len(tx) == len(b), 'capture count')
    lines = responses(tx, expected)
    answers = receive(folder, trace)
    need(len(answers) == len(b.calls)-1 and all(r['accepted'] for r in answers), 'receipts')
    # Damage one complete device data symbol. Also insert an otherwise valid
    # final ACK after a failed status CRC. Neither transcript is acceptable.
    bad = tx.copy()
    bit = tests[0][4][0] + 32*60
    bad[bit:bit+60] = bytes(x ^ 3 for x in tx[bit:bit+60])
    extra = tx.copy()
    a, z, _ = tests[7][8]
    first, last, _ = tests[0][8]
    extra[a:z] = tx[first:last]
    for perturbed, why in ((bad, 'CRC16'), (extra, 'unexpected drive')):
        try:
            responses(perturbed, expected)
        except ValueError as exc:
            if exc.args[0] != why:
                raise
        else:
            raise ValueError('damaged response passed')
    print('trial,setup,first_reply,handshake,data_start,descriptor,status_reply,handshake,result')
    print(*lines, sep='\n')
    print('PASS USB EP0 GET_DESCRIPTOR, 2 complete, 8 negative,', len(b),
          'clocks, two altered responses rejected')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'make':
        make(Path(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == 'check':
        check(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
