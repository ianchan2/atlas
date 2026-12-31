"""Check payload substitution, residue limits and field validation. Instruction model only."""
from binascii import crc_hqx
from collections import Counter
from itertools import combinations
from pathlib import Path
import sys

if not __debug__:
    raise SystemExit('Enable Python assertions')
root = Path(__file__).resolve().parents[2]
examples = root/'examples'/'set4'
sys.path.insert(0, str(root/'breadth'))
import firmware as fw
import loopback

cards = fw.programs([examples/'radio.py'])
assert len(cards) == 5
csp, cfdp, m17, fac, nfc = cards
images = {c['name']: fw.image({'A': c})[1] for c in cards}
layout = [(1000, 20, 6), (3100, 20, 12), (4860, 20, 30), (12, 20, 9), (0, 118, 16)]


def feed(signal):
    return [(k, v) for k, v in enumerate(signal) if v != (signal[k-1] if k else 1)]


def output(c, t):
    return fw.predict(c, t, images[c['name']])[0]


def serial(data, n):
    return bytes(int(b) for octet in data for b in format(octet, '08b') for _ in range(n))


def packet(signal, start, width, size):
    result = signal[start+width//4:start+width*8*size:width]
    return int(''.join(map(str, result)), 2).to_bytes(size, 'big')


def flip(signal, pos, n):
    return signal[:pos] + bytes(v ^ 1 for v in signal[pos:pos+n]) + signal[pos+n:]


def check_b(c, signal, expected):
    delayed = bytes([1])*101 + signal
    t = dict(tx=bytes(len(expected)), rx=expected, input=feed(delayed), ticks=len(delayed)+20)
    b = dict(asm=c['listener'], trials=[t])
    fw.predict(b, t, fw.image({'A': b})[1])


def reject(fn, *args, why=None):
    try:
        fn(*args)
    except ValueError as error:
        assert why is None or str(error) == why, error
        return
    raise AssertionError('negative control accepted')


def checksum(data, width, poly):
    # Byte-at-a-time short division using a table of per-octet remainders.
    table = []
    for value in range(256):
        word = value << width
        for j in reversed(range(8)):
            if word & (1 << (width+j)):
                word ^= poly << j
        table.append(word)
    mask = (1 << width)-1
    r = mask
    for x in data:
        r = table[(r >> (width-8)) ^ x] ^ ((r << 8) & mask)
    return r


def m17_check(raw):
    return checksum(raw, 16, 0x15935).to_bytes(2, 'big')


def fac_check(raw):
    return bytes([checksum(raw, 8, 0x11d) ^ 255])


def crc16(raw):
    return crc_hqx(raw, 65535).to_bytes(2, 'big')


def nfc_check(raw):
    return crc_hqx(raw[8:], 0).to_bytes(2, 'big')


assert m17_check(b'123456789').hex() == '772b'
assert m17_check(bytes(range(256))).hex() == '1c31'
assert crc_hqx(bytes.fromhex('03abcd'), 0) == 0x9035
assert crc16(b'123456789').hex() == '29b1'
assert fac_check(b'123456789').hex() == '4b'
print('Reference checks passed for M17 table 2.6, ECMA-340 A.4, CCITT and CRC-8.')

count = windows = different = 0
for c, (start, width, size) in zip(cards, layout):
    count += fw.check(c)
    words = []
    for key in ('asm', 'listener'):
        lines = c[key].splitlines()
        assert lines[-1] == 'HALT'
        words.append(sum(not line.endswith(':') for line in lines))
        assert words[-1] <= 256
    different += any(t['tx'] == u['tx'] and fw.drive(t) != fw.drive(u)
                     and t['expected'] != u['expected'] for t, u in combinations(c['trials'], 2))
    print(c['name'], 'words', *words)
    for t in c['trials']:
        windows += t['ticks']
        assert fw.drive(t)[-1] == 1
        s = output(c, t)
        assert fw.inspect(c, t, (s, None, None)) == 'rejected'
        assert loopback.model(c, t, s) == ['poll timeout']*3
        frame = packet(s, start, width, size)
        want = c['listen_expect'](t)
        print('  TX', t['tx'].hex(), 'wire', frame.hex(), 'B', want.hex())
        if c is csp:
            # Flip the source port's low bit. Then flip a payload bit.
            bad = flip(s, start+23*width, width)
            reject(check_b, c, bad, want, why='input test fault')
            changed = flip(s, start+47*width, width)
            changed_rx = want[:-1] + bytes([want[-1] ^ 1])
            check_b(c, changed, changed_rx)
            assert c['decode'](changed, None, None) == changed_rx
        else:
            # Flip the last whole check bit. For Manchester, invert both halves.
            bad = flip(s, start+(size*8-1)*width, width)
            syndrome = 0x1d if c is fac else 1
            check_b(c, bad, want[:-1]+bytes([syndrome]))
        reject(c['decode'], bad, None, None)
    # Exhaust all single-cell changes to one frame of each format.
    s = output(c, c['trials'][0])
    mutations = Counter()
    for bit in range(8*size):
        damaged = flip(s, start+width*bit, width)
        try:
            got = c['decode'](damaged, None, None)
        except ValueError:
            mutations['rejected'] += 1
        else:
            assert c is csp and got != c['trials'][0]['expected']
            mutations['changed'] += 1
    print('  Full-cell flips on first output', dict(mutations))
    # Supply correct checksums over structurally wrong bodies. B checks CRC,
    # but does not enforce these semantic constraints. The decoder must.
    if c is not csp:
        position, mask, check = {
            'CFDP': (8, 1, crc16), 'M17': (13, 64, m17_check),
            'Digital': (7, 1, fac_check), 'NFCIP-1': (13, 2, nfc_check)
        }[c['name'].split()[0]]
        raw = bytearray(packet(s, start, width, size))
        body = raw[:-1] if c is fac else raw[:-2]
        body[position] ^= mask
        malformed = bytes(body) + check(body)
        levels = serial(malformed, width)
        if c is nfc:
            levels = bytes(v ^ ((i // 59) % 2) for i, v in enumerate(levels))
        mutant = s[:start] + levels + s[start+len(levels):]
        reject(c['decode'], mutant, None, None)
        rx = c['listen_expect'](c['trials'][0])
        check_b(c, mutant, b'\2\0' if c is nfc else rx)
        print('  Good check on malformed field passed B residue and failed software syntax')
assert count == 19 and different == 3
print(count, 'trial windows,', windows, 'ticks,', different, 'same-TX peer cases,',
      count*3, 'B alignments and', count*3, 'missing-peer timeouts')

# Exercise all 16 incoming check positions and eight variable bits separately.
for c, pos, n in ((cfdp, 40, 152), (m17, 88, 240)):
    first = c['trials'][0]
    pin = bytes(fw.drive(first))
    for bit in list(range(pos, pos+8)) + list(range(n-16, n)):
        corrupt = flip(pin, 20+20*bit, 20)
        reject(output, c, dict(first, input=feed(corrupt)), why='input test fault')
    print(c['name'], '24 inbound wrong-check tests faulted')

for c, bit in ((csp, 11), (m17, 46)):
    first = c['trials'][0]
    pin = bytes(fw.drive(first))
    other = flip(pin, 20+20*bit, 20)
    if c is m17:
        raw = packet(other, 20, 20, 28)
        other = bytes([1])*20 + serial(raw+m17_check(raw), 20) + bytes([1])*20
    refusal = output(c, dict(first, input=feed(other), rx=b'\xff'))
    assert refusal == bytes([1])*len(refusal)
    print(c['name'], 'foreign destination left output high and returned FF')

# Extra A-only sweeps at valid timing, using input packets packed here.
def run(c, tx, rx, expected, body=None):
    t = dict(c['trials'][0], tx=tx, rx=rx, expected=expected)
    if body is not None:
        t['input'] = feed(bytes([1])*20 + serial(body, 20) + bytes([1])*20)
    out = output(c, t)
    assert fw.inspect(c, t, (out, None, None)) == 'rejected'
    return out


for node in range(1, 31):
    for port in range(48, 64):
        payload = bytes([node ^ port, (node*port) & 255])
        peer = bytes([0x46 | (node >> 4), (node & 15) << 4, 64+port, 0]) + payload
        frame = run(csp, bytes([node]), payload[-1:], bytes([node, port])+payload, peer)
        word = bytes([64+2*node, 48+(port >> 2), 1+64*(port & 3), 0]) + payload
        assert packet(frame, 1000, 20, 6) == word
print('CSP 480 node and port pairs')
for seq in range(256):
    value = bytes([seq])
    raw = bytes.fromhex('22000c0012') + value + bytes.fromhex('34040047454e3100000004')
    frame = run(cfdp, b'\1', value, value+b'\1', raw+crc16(raw))
    word = bytes.fromhex('2a00050012') + value + bytes.fromhex('34064001')
    assert packet(frame, 3100, 20, 12) == word+crc16(word)
print('CFDP 256 sequences')
for i in range(26):
    source = bytes.fromhex('00001f2fc1') + bytes([225+i])
    raw = bytes.fromhex('0004df75a8b4') + source + b'\x02\x80' + bytes(14)
    name = bytes([65+i]) + b'1NODE'
    frame = run(m17, b'\2', source[-1:], b'\5'+name, raw+m17_check(raw))
    word = bytes.fromhex('0004df75a8b40000aeb7d5da02c0') + source + bytes(8)
    assert packet(frame, 4860, 20, 30) == word+m17_check(word)
print('M17 26 originator initials')
for lang in range(16):
    for genre in range(30):
        tx = bytes.fromhex('152a9c') + bytes([lang << 4, genre << 3])
        frame = run(fac, tx, bytes(5), tx[:3]+bytes([lang, genre]))
        fields = (0x07080152a9c << 20) | (lang << 13) | (genre << 7)
        word = fields.to_bytes(8, 'big')
        assert packet(frame, 12, 20, 9) == word+fac_check(word)
print('FAC 480 language and programme combinations')
for slot in (0, 1, 3, 7, 15):
    tx = bytes([slot])
    word = bytes(6) + bytes.fromhex('b24d0600ffff00') + tx
    assert packet(run(nfc, tx, b'\1', tx), 0, 118, 16) == word+nfc_check(word)
print('NFCIP-1 all 5 permitted slot limits')
print('PASS. Functional model only.')
