"""Probe SWD, T=1, RSP, Kermit and Bisync with adverse inputs. Instruction model only."""
from pathlib import Path
import sys

if not __debug__:
    raise SystemExit('Enable Python assertions')
root = Path(__file__).resolve().parents[2]
examples = root/'examples'/'set4'
sys.path.insert(0, str(root/'breadth'))
import firmware as f
from loopback import model

cards = f.programs([examples/'peripheral.py'])
memory = [f.image({'A': c})[1] for c in cards]

def run(i, t):
    return f.predict(cards[i], t, memory[i])

def edges(line):
    return [(i, v) for i, v in enumerate(line) if v != (line[i-1] if i else 1)]

def flip(line, tick, n):
    edited = bytearray(line)
    assert 0 <= tick <= len(line)-n
    for p in range(tick, tick+n):
        edited[p] ^= 1
    return bytes(edited)

def verified(i, t):
    assert f.read_lines(cards[i], run(i, t)) == t['expected']

for i, c in enumerate(cards):
    total = f.check(c)
    for t in c['trials']:
        pins = run(i, t)
        assert f.inspect(c, t, pins) == 'rejected'
        if 'listener' in c:
            assert model(c, t, pins[0]) == ['poll timeout']*3
    print(c['name'], total, 'passed with rejected mutations')

# Invert whole output bits, keeping setup and hold intact.
for i, c in enumerate(cards):
    t = c['trials'][0]
    out, clk, aux = run(i, t)
    start = out.index(0)
    ranges = [
        [(269 + 20*j, 20) for j in range(33)],
        [(start + 1200 + 100*j, 100) for j in range(1, 10)],
        [(start + 2090 + 104*j, 104) for j in range(1, 9)],
        [(start + 2092 + 104*j, 104) for j in range(1, 9)],
        [((clk.index(1)-50) + (48+j)*104, 104) for j in range(8)] if clk else []
    ][i]
    for tick, width in ranges:
        assert len(set(out[tick:tick+width])) == 1
        try:
            c['decode'](flip(out, tick, width), clk, aux)
        except ValueError:
            continue
        raise AssertionError((i, tick))
    print(c['name'], len(ranges), 'whole output bits rejected')

# Feed damaged output to the listener model as well as the software parser.
for i, offset, width in [(1, 2100, 100), (3, 4287, 104)]:
    c = cards[i]
    t = c['trials'][0]
    o = run(i, t)[0]
    assert len(set(o[o.index(0)+offset:o.index(0)+offset+width])) == 1
    signal = bytes([1])*96 + flip(o, o.index(0)+offset, width)
    wanted = c['listen_expect'](t)
    if i == 3:
        wanted = wanted[:2] + bytes([1])
    u = dict(tx=bytes(len(wanted)), rx=wanted, ticks=len(signal)+16, input=edges(signal))
    b = dict(asm=c['listener'], trials=[u])
    try:
        f.predict(b, u, f.image({'A': b})[1])
    except ValueError as error:
        assert i == 1 and str(error) == 'input test fault'
    else:
        assert i == 3
print('B detected parity fault and returned checksum discrepancy 01')

# Vary WDATA with the original direct OK, WAIT/OK and denial paths.
for t in cards[0]['trials']:
    for word in (0, 1, 0x80000000, 0xffffffff):
        data = word.to_bytes(4, 'little')
        expected = t['expected'][:1] + (data if t['rx'][0] == 4 else b'')
        verified(0, dict(t, tx=data, expected=expected))
print('SWD 20 data and ACK combinations')

# Flip a body or LRC bit. Also flip its parity to isolate LRC checking.
for seq, t in enumerate(cards[1]['trials'][:2]):
    code = 0x81 + 16*seq
    for j in (3, 4, 5):
        origin = 30 + 1200*j
        for bit in range(1, 10):
            bad = flip(f.drive(t), origin+100*bit, 100)
            for preserve in range(1 if bit == 9 else 2):
                peer = flip(bad, origin+900, 100) if preserve else bad
                verified(1, dict(t, input=edges(peer), rx=bytes([code]),
                                 expected=bytes([0, code, 0, code])))
print('T=1 102 body or LRC errors requested retransmission')

# Include exact FFFF, end-around carry and propagation into the high byte.
t = cards[2]['trials'][0]
for hi in (0, 1, 252, 253, 254, 255):
    for lo in (0, 1, 253, 254, 255):
        value = (hi << 8) + lo
        payload = value.to_bytes(2, 'little')
        check = 1 + ((value + 0x200) % 65535)
        packet = bytes([1, 2]) + payload + check.to_bytes(2, 'little')
        verified(2, dict(t, tx=payload, expected=packet))
print('RSP 30 carry boundaries')

def kpacket(seq, kind, data=b''):
    body = bytes([35+len(data), seq+32, kind]) + data
    high, low = divmod(sum(body) & 255, 64)
    return bytes([1]) + body + bytes([32+((high+low) % 64), 13])

for seq in range(64):
    n = 2 + seq % 7
    raw = kpacket(seq, 68, b'ABCDEFGH'[:n])
    for fault in (0, 1):
        b = bytearray(raw)
        b[-2] ^= fault
        bits = [int(v) for x in b for v in '0'+format(x, '08b')[::-1]+'1']
        line = bytes([1])*32 + bytes(v for v in bits for _ in range(104))
        kind = 78 if fault else 89
        verified(3, dict(ticks=21200, input=edges(line), tx=bytes([n, seq]),
                         rx=bytes([n+35, kind]), expected=kpacket(seq, kind)))
print('Kermit 64 sequences with both check outcomes')

t = cards[4]['trials'][1]
for byte in (7, 8, 11, 12):
    for bit in range(8):
        bad = flip(f.drive(t), 32+104*(8*byte+bit), 104)
        verified(4, dict(t, input=edges(bad), rx=b'=', expected=b'='))
print('Bisync 32 text or CRC bit errors produced NAK')
