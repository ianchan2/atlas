"""A BBC Micro cassette block on one sliced input, with verified parallel status and serial payload."""
from array import array
from binascii import crc_hqx
from itertools import groupby
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from fixture import Bench, host, join, receive

# Label, source file byte, ticks per quarter-cell, jitter amplitude, POP, fault.
# File contents never enter the host pushes. The verdict is checked separately.
CASES = [
    ('clean',       0x96, 32, 0, 0, False),
    ('slow',        0x00, 33, 2, 0, False),
    ('fast',        0xFF, 31, 2, 0, False),
    ('header',      0x96, 32, 0, 2, False),
    ('data',        0x96, 32, 0, 3, False),
    ('name',        0x96, 32, 0, 1, False),
    ('plus16',      0x37, 32, 0, 0, False),
    ('plus17',      0x37, 32, 0, 2, True),
    ('bad_stop',    0x37, 32, 0, 2, True),
    ('recovered',   0x81, 32, 2, 0, False),
]


def record(part):
    return part + crc_hqx(part, 0).to_bytes(2, 'big')


def present(bench, case):
    label, value, q, jitter, _, _ = case
    name = b'B' if label == 'name' else b'A'
    header = name + bytes.fromhex('00 0019ffff 0019ffff 0000 0100 80 00000000')
    block = bytearray(b'*' + record(header) + record(bytes([value])))
    if label == 'header':
        block[4] ^= 1              # change a load-address bit, retain check bytes
    elif label == 'data':
        block[-3] ^= 0x80          # change a payload bit, retain check bytes
    # Each item specifies only a crossing interval. No synchronizing sideband.
    durations = [q] * 72          # last 36 cycles of carrier
    probe = None
    for i, octet in enumerate(block):
        bits = [0] + [(octet >> n) & 1 for n in range(8)] + [1]
        if label == 'bad_stop' and i == len(block)-1:
            bits[-1] = 0
        for k, bit in enumerate(bits):
            if i == len(block)-3 and k == 1 and label in ('plus16', 'plus17'):
                assert bit
                probe = len(durations)+1
            durations.extend([q]*4 if bit else [2*q]*2)
    # Dither individual crossing times, keeping the total duration constant.
    start = len(bench)
    t = start
    for edge, dt in enumerate(durations, 1):
        t += dt
        delta = jitter * (0, -1, 1, 0, 1, -1, 0)[edge % 7]
        if edge == len(durations):
            delta = 0
        if edge == probe:
            delta = int(label[-2:])
        bench.tick(t + delta - len(bench), ui=0xF4 if edge % 2 else 0xFC)
    return start, len(bench)


def build():
    source, (image, info) = join({'A': (HERE/'A.asm').read_text()})
    assert image[:6].hex() == '6ad811111100'
    b = Bench(60)
    b.boot(image)
    spans = []
    for case in CASES:
        b.cmd(host.transaction('A', tx=0))
        b.tick(48)
        spans.append(present(b, case))
        b.tick(256)
        b.cmd(host.transaction('A', pop=True), byte=case[4], error=case[5])
        if case[5]:
            b.cmd(host.service('A', 9))
    b.tick(12, enable=False, rst_n=False)
    return b, source, image, info['banks']['A']['used'], spans


def remainder(record):
    """Long division of an entire transmitted codeword, including both check bytes."""
    n = int.from_bytes(record, 'big') << 16
    while n.bit_length() >= 17:
        n ^= 0x11021 << (n.bit_length()-17)
    return n


def demodulate(stim, case):
    label, value, q, jitter, _, _ = case
    assert all((s & ~0x800) == 0x3F4FF for s in stim), 'sideband'
    pulses = [(s >> 11 & 1, sum(1 for _ in run)) for s, run in groupby(stim)]
    assert all(pin == (i & 1) for i, (pin, _) in enumerate(pulses))
    periods = [dt for pin, dt in pulses]
    # Integrate successive full cycles until a complete bit cell is reached.
    # Count crossings, independent of the firmware's four point samples.
    bits, i, offsets = [], 0, []
    while i < len(periods):
        j, total = i, 0
        while total < 113:
            total += periods[i]
            i += 1
        assert 120 <= total <= 136 and i-j in (2, 4), 'cell'
        bits.append(int(i-j == 4))
        offsets.extend(dt-4*q//(i-j) for dt in periods[j:i])
    assert bits[:18] == [1]*18 and len(bits) == 268
    if label in ('plus16', 'plus17'):
        e = int(label[-2:])
        assert [d for d in offsets if d] == [e, -e]
    else:
        assert max(map(abs, offsets)) == 2*jitter
    body = bytearray()
    for j in range(18, len(bits), 10):
        frame = bits[j:j+10]
        assert frame[0] == 0 and frame[9] == int(label != 'bad_stop' or j != len(bits)-10)
        body.append(int(''.join(str(b) for b in frame[8:0:-1]), 2))
    assert body[0] == 42 and body[1:3] == (b'B\0' if label == 'name' else b'A\0')
    load = int.from_bytes(body[3:7], 'little')
    assert load == (0xFFFF1800 if label == 'header' else 0xFFFF1900)
    assert int.from_bytes(body[7:11], 'little') == 0xFFFF1900
    assert body[11:20] == bytes([0, 0, 1, 0, 128, 0, 0, 0, 0])
    assert body[22] == value ^ (0x80 if label == 'data' else 0)
    hm, dm = remainder(body[1:22]), remainder(body[22:])
    assert bool(hm) == (label == 'header') and bool(dm) == (label == 'data')
    return body, hm, dm, len(periods), min(periods), max(periods)


def observe(pins, expected):
    """Require one contiguous output strobe and exactly eight rising samples."""
    active = [i for i, x in enumerate(pins) if x & 8]
    assert len(active) == 81 and active == list(range(active[0], active[0]+81)), 'valid'
    clock = [i for i in active if pins[i] & 2 and not pins[i-1] & 2]
    assert clock == list(range(active[0]+5, active[0]+81, 10)), 'clock'
    byte = 0
    for tick in clock:
        byte = 2*byte + ((pins[tick] >> 2) & 1)
    assert byte == expected, 'byte'
    # Also reject glitches, stray enables and late or early data changes.
    want = bytearray([0xF0]*2 + [0xF8]*2)
    for k in range(7, -1, -1):
        low = 0xF8 | ((byte >> k & 1) << 2)
        want.extend([low]*3 + [low+2]*4 + [low]*(3 if k else 2))
    at = active[0]-2
    assert 0 <= at <= 64 and pins == bytes([0xF2])*at + want + bytes([0xF2])*(len(pins)-at-len(want)), 'pulse'
    return clock, byte


def check(folder, trace):
    b, source, image, words, spans = build()
    assert (folder/'boot.asm').read_text() == source and (folder/'image.bin').read_bytes() == image
    assert json.loads((folder/'calls.json').read_bytes()) == dict(clocks=len(b), calls=b.calls)
    original = array('I')
    for line in (folder/'stim.txt').read_text().splitlines():
        n, v = line.split()
        original.extend(array('I', [int(v, 16)])*int(n))
    assert original == b.stim
    raw = array('I', (int(x, 16) for x in trace.read_bytes().splitlines()))
    assert len(raw) == len(b) and all((x & 0xF0FFFF) == 0xF00000 for x in raw)
    states = bytearray(x >> 16 & 0xFE for x in raw)
    replies = receive(folder, trace)
    pops = [r for r in replies if r['rx_granted']]
    assert len(pops) == len(CASES)
    print('case input_start input_end pulses min max block_hex header_residue data_residue POP first_output_clock decoded')
    cursor = 0
    for case, (start, end), result in zip(CASES, spans, pops):
        label = case[0]
        body, hm, dm, pulses, lo, hi = demodulate(original[start:end], case)
        assert all(s == 0xF2 for s in states[cursor:end]), 'premature output'
        when, decoded = '-', '-'
        if not result['error'] and result['byte'] == 0:
            window = states[end:end+256]
            clock, data = observe(window, body[22])
            when, decoded = end+clock[0], f'{data:02X}'
            if label == 'clean':
                damaged = window.copy()
                damaged[clock[0]] ^= 4
                try:
                    observe(damaged, body[22])
                except AssertionError as ex:
                    assert str(ex) == 'byte'
                else:
                    raise AssertionError('accepted changed payload')
            cursor = end+256
        else:
            cursor = end
        status = ('fault' if result['error'] else 'status') + str(result['byte'])
        print(label, start, end, pulses, lo, hi, body.hex(), f'{hm:04X}', f'{dm:04X}', status, when, decoded)
    assert all(s == 0xF2 for s in states[cursor:]), 'stray output'
    print('PASS BBC Micro cassette block, 5 outputs, 5 rejections, output mutation rejected,', words, 'words,', len(b), 'ticks')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'make':
        folder = Path(sys.argv[2])
        b, src, img, count, spans = build()
        folder.mkdir()
        (folder/'boot.asm').write_text(src)
        (folder/'image.bin').write_bytes(img)
        b.save(folder)
        print(count, len(b))
    elif len(sys.argv) == 4 and sys.argv[1] == 'check':
        check(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
