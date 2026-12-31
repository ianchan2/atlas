"""One 6AD8 cold load, four SPI controller pages, independent pin decoder."""
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fixture import Bench, host, join, receive

# Controller TX, peer TX. Two independent full-duplex jobs per page.
VECTORS = (
    ((0xA6, 0x39), (0x53, 0x81)),
    ((0xB5, 0xD2), (0x48, 0x27)),
    ((0x92, 0x6D), (0x67, 0xC6)),
    ((0xD3, 0xA5), (0x2C, 0x5A)),
)
HALF = 12


def need(ok, *reason):
    if not ok:
        raise ValueError(*reason)


def controller():
    lines = ['.lane A 1', '.pin CS UO1', '.pin SCK UO2', '.pin MOSI UO3', '.pin MISO UIO0']
    for mode in range(4):
        idle, active = ('HIGH', 'LOW') if mode & 2 else ('LOW', 'HIGH')
        lines += [f'.page {mode}', '.deadline 231', 'PAYLOAD', f'PIN SCK {idle} {HALF}']
        # SEND follows a launch by one tick. TAKE sees the pad three ticks earlier.
        send = f'SEND MOSI MSB {HALF-1}'
        take = f'TAKE MISO MSB {HALF-3}'
        if mode & 1:
            lines.append(f'PIN CS LOW {HALF}')
            for bit in range(8):
                lines += [f'PIN SCK {active} 1', send, f'PIN SCK {idle} 3', take]
        else:
            lines += ['PIN CS LOW 1', send]
            for bit in range(8):
                lines += [f'PIN SCK {active} 3', take, f'PIN SCK {idle} 1',
                          send if bit != 7 else f'DELAY {HALF-1}']
        lines += [f'PIN CS HIGH {HALF}', 'HALT']
    return '\n'.join(lines)


def generate():
    src, (image, report) = join({'A': controller()})
    need(len(image) == 3078 and image[:6] == bytes.fromhex('6ad811111100'), 'cold header')
    entries = report['banks']['A']['entries']
    need([entries[i]['exact_ticks'] for i in range(4)] == [231]*4, 'page timing')
    b = Bench(60)
    b.boot(image)
    for mode, jobs in enumerate(VECTORS):
        b.cmd(host.page('A', mode))
        for tx, rx in jobs:
            close = b.cmd(host.transaction('A', tx=tx), snapshot=0x800)
            b.tick(250)
            select = close + 4 + HALF
            release = select + 17*HALF
            for i in range(8):
                # Target updates on the falling core edge before launch + 2.
                first = select + (2*i + (mode & 1))*HALF + 2
                b.overlay(first, release-first if i == 7 else 2*HALF,
                          pad_mask=1, outside=(rx >> (7-i)) & 1)
            b.cmd(host.transaction('A', pop=True), snapshot=0xC00 | (rx << 1), byte=rx)
    b.tick(12, enable=False, rst_n=False)
    return src, image, b


def make(folder):
    src, image, b = generate()
    folder.mkdir()
    b.save(folder)
    (folder/'boot.asm').write_text(src)
    (folder/'image.bin').write_bytes(image)
    print('SPI modes 0-3, 60 MHz core,', len(b), 'ticks, image SHA256', sha256(image).hexdigest())


def recorded(folder):
    src, image, b = generate()
    need((folder/'image.bin').read_bytes() == image and (folder/'boot.asm').read_text() == src,
         'changed firmware')
    need(json.loads((folder/'calls.json').read_bytes()) == dict(calls=b.calls, clocks=len(b)),
         'changed host calls')
    miso = bytearray()
    with (folder/'stim.txt').open() as f:
        for word, g in groupby(b.stim):
            count = sum(1 for _ in g)
            need(f.readline() == f'{count} {word:05x}\n', 'unexpected stimulus', len(miso))
            miso.extend(bytes([word & 1])*count)
        need(not f.read(), 'trailing stimulus')
    return miso, [c['close'] for c in b.calls if c.get('frame', {}).get('rw') == 2]


def decode(pins, miso, pushes):
    # Only endpoint data. pins[t] bits 2:0 = MOSI, SCK, CS_n. Samples
    # precede SCK transitions on the receiver side of the ideal link.
    need(len(pins) == len(miso) and pins[0] == pins[-1] == 1, 'incomplete trace')
    spans = [(m.start(), m.end()) for m in re.finditer(b'\x00+', bytes(x & 1 for x in pins))]
    expected = [(mode, tx, rx) for mode, jobs in enumerate(VECTORS) for tx, rx in jobs]
    need(len(spans) == len(expected) == len(pushes), 'select count', spans)
    rows = []
    prev = 0
    for j, ((a, b), (mode, mosi_byte, miso_byte)) in enumerate(zip(spans, expected)):
        cpol, cpha = divmod(mode, 2)
        need(a == pushes[j]+16 and b-a == 204 and a-12 >= prev and b+12 < len(pins),
             'CS timing', j, a, b)
        need(pins[prev:a-12] == b'\x01'*(a-12-prev), 'park before', j)
        need(pins[a-12:a] == bytes([1 | (cpol << 1)])*12, 'clock setup', j)
        edges = [t for t in range(a, b+1) if (pins[t] ^ pins[t-1]) & 2]
        need(edges == list(range(a+12, b, 12)), 'SCK cadence', j, edges)
        need(all((pins[t] >> 1 & 1) != cpol for t in edges[::2]), 'leading polarity', j)
        samples = edges[cpha::2]
        launches = edges[::2] if cpha else [a] + edges[1:-1:2]
        tx = rx = 0
        for t in samples:
            tx = tx*2 + (pins[t-1] >> 2)
            rx = rx*2 + miso[t]
        need((tx, rx) == (mosi_byte, miso_byte), 'SPI data', j, hex(tx), hex(rx))
        need(all(not ((pins[t] ^ pins[t-1]) & 4) or t-1 in launches for t in range(a, b)),
             'off-launch MOSI', j)
        need(all(miso[t] == miso[t-1] or t-2 in launches for t in range(a, b)), 'off-launch MISO', j)
        tail = 1 | (cpol << 1) | (pins[b-1] & 4)
        need(pins[b:b+12] == bytes([tail])*12, 'release hold', j)
        prev = b+12
        rows.append((mode, a, b, f'{tx:02X}', f'{rx:02X}'))
    need(pins[prev:] == b'\x01'*(len(pins)-prev), 'final park')
    return rows


def check(folder, trace):
    miso, pushes = recorded(folder)
    need(trace.stat().st_size == 7*len(miso), 'trace length')
    pins = bytearray()
    with trace.open('rb') as f:
        for i, line in enumerate(f):
            need(re.fullmatch(rb'[0-9a-fA-F]{6}\n', line), 'trace syntax', i)
            value = int(line, 16)
            need(value & 0xf0ffff == 0xf00000, 'unexpected UO, OE or UIO output', i)
            pins.append((value >> 17) & 7)
    answers = receive(folder, trace)
    need(len(answers) == 20 and all(a['accepted'] for a in answers), 'host receipts')
    rows = decode(pins, miso, pushes)
    # Invert one complete mode-3 bit while preserving all launch timings.
    bad = bytearray(pins)
    start = rows[6][1]+13
    for i in range(start, start+24):
        bad[i] ^= 4
    try:
        decode(bad, miso, pushes)
    except ValueError as exc:
        if exc.args[:2] != ('SPI data', 6):
            raise
    else:
        raise ValueError('corrupt MOSI accepted')
    print('mode,select_tick,release_tick,mosi_hex,miso_hex')
    for row in rows:
        print(*row, sep=',')
    print('PASS SPI modes 0-3, 8 transfers,', len(pins), 'ticks, corrupt MOSI rejected')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'make':
        make(Path(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == 'check':
        check(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
