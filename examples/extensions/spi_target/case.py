"""Arm one SPI target, change modes on the wire, and check its external pins."""
from itertools import groupby
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from fixture import Bench, host, join, receive

HALF = 18  # core ticks per half SCLK
VALUES = (0x96, 0x25, 0x93, 0x3C)  # second bit low for the interrupted read


def plan():
    for mode, value in enumerate(VALUES):
        for reason, word, bits in (
            ('enter', 0x0300, 16),
            ('write', 0x0200 | value, 16),
            ('read', 0x0300, 16),
            ('cut-write', 0x02FF ^ value, 11 + mode),
            ('retained', 0x0300, 16),
            ('invalid', 0x82D5, 16),
            ('retained', 0x0300, 16),
            ('wrong-idle', 0x025A, 16),
            ('retained', 0x0300, 16),
            ('short-hold', 0x02AC, 16),
            ('retained', 0x0300, 16),
            ('cut-read', 0x0300, 10),
            ('recovered', 0x0300, 16),
            ('mode', 0x0600 | ((mode+1) % 4), 16),
        ):
            yield mode, reason, word, bits
    yield 0, 'wrap', 0x0300, 16


def generate():
    source, (image, report) = join({'A': (HERE/'A.asm').read_text()}, armed=True)
    assert image[:6] == bytes.fromhex('6ad811111100') and len(image) == 3078
    assert report['banks']['A']['used'] == 123
    b = Bench(90)
    b.boot(image)
    b.cmd(host.arm_listener())
    for mode, reason, word, count in plan():
        idle = 0xE4 | (((mode >> 1) ^ (reason == 'wrong-idle')) << 4)
        active = idle ^ 16
        b.tick(32, idle | 8)
        pad = 0xFF
        phase = mode & 1
        if phase:
            b.tick(HALF, idle)
        for i in range(count):
            bit = 0xFE | ((word >> (15-i)) & 1)
            # CPHA 1 varies MOSI two clocks after launch, well before sample.
            if phase:
                b.tick(2, active, pad)
            else:
                b.tick(HALF, idle, bit)
            pad = bit
            cut = reason == 'cut-read' and i == count-1
            b.tick((9 if cut else HALF) - 2*phase, active, pad)
            if phase and i+1 < count:
                b.tick(HALF, idle, pad)
        if cut:
            b.tick(8, active | 8, pad)  # deselect with SCLK still active
        else:
            b.tick(2 if reason == 'short-hold' else HALF, idle, pad)
        b.tick(8, idle | 8, pad)
    b.tick(12, enable=False, rst_n=False)
    return source, image, b


def make(folder):
    source, image, b = generate()
    folder.mkdir()
    b.save(folder)
    (folder/'boot.asm').write_text(source)
    (folder/'image.bin').write_bytes(image)
    print('SPI target, modes 0-3,', len(b), 'ticks')


def load(folder, trace):
    source, image, b = generate()
    assert (folder/'boot.asm').read_text() == source and (folder/'image.bin').read_bytes() == image
    assert json.loads((folder/'calls.json').read_bytes()) == dict(clocks=len(b), calls=b.calls)
    with (folder/'stim.txt').open() as f:
        for word, rows in groupby(b.stim):
            assert f.readline() == f'{sum(1 for _ in rows)} {word:05x}\n'
        assert not f.read()
    assert trace.stat().st_size == 7*len(b)
    miso = bytearray()
    with trace.open('rb') as f:
        for t, raw in enumerate(f):
            assert re.fullmatch(rb'[a-fA-F0-9]{6}\n', raw), t
            p = int(raw, 16)
            assert p & 0xFCFFFF == 0xF00000, ('unexpected output or drive', t)
            miso.append((p >> 17) & 1)
    answers = receive(folder, trace)
    assert len(answers) == 1 and answers[0]['accepted']
    return bytearray((w >> 8) & 255 for w in b.stim), bytearray(w & 1 for w in b.stim), miso


def wire(miso, a, end, edges, reply, phase, cut):
    """Require correct samples AND exactly one transition per changing bit."""
    launch = edges[::2] if phase else [a] + edges[1::2]
    samples = edges[phase::2]
    got = ''.join(str(miso[t-1]) for t in samples)
    assert got == reply[:len(got)], ('data', a, got, reply)
    windows = []
    level = '1'
    for i, bit in enumerate(reply):
        if bit != level:
            # Allow pipeline delay, but change only after the launch edge
            # and settle at least three ticks before sampling or abort.
            until = samples[i] if i < len(samples) else end
            windows.append((launch[i]+1, until-3))
        level = bit
    if level == '0':
        windows.append((end+2, end+2) if cut else (edges[-1]+2, edges[-1]+6))
    changes = [t for t in range(a, end+8) if miso[t] != miso[t-1]]
    assert len(changes) == len(windows), ('transitions', a, changes, windows)
    for t, (lo, hi) in zip(changes, windows):
        assert lo <= t <= hi, ('phase', a, t, lo, hi)
    return got, changes


def challenge(miso, args, tick, stop, expected):
    bad = bytearray(miso)
    for t in range(tick, stop):
        bad[t] ^= 1
    try:
        wire(bad, *args)
    except AssertionError as err:
        if err.args[0][0] != expected:
            raise
    else:
        raise AssertionError(('accepted mutation', tick))


def check(folder, trace):
    ui, mosi, miso = load(folder, trace)
    starts = [t for t in range(1,len(ui)) if ui[t-1] & 8 and not ui[t] & 8]
    stops = [t for t in range(1,len(ui)) if not ui[t-1] & 8 and ui[t] & 8]
    tasks = list(plan())
    assert len(starts) == len(stops) == len(tasks) == 57
    assert all(u & 7 == 4 for u in ui[starts[0]:])
    cursor = value = mode = rejects = 0
    print('select,release,mode,case,samples,mosi,miso')
    for a, end, (setting, reason, word, width) in zip(starts, stops, tasks):
        assert mode == setting and cursor < a < end and all(miso[cursor:a])
        cpol, phase = mode >> 1, mode & 1
        assert ((ui[a] >> 4) & 1) == (cpol ^ (reason == 'wrong-idle'))
        edges = [t for t in range(a,end) if (ui[t] ^ ui[t-1]) & 16]
        cut = reason == 'cut-read'
        assert edges == [a + 18*i for i in range(1, 2*width+1-int(cut))]
        assert end-edges[-1] == (9 if cut else 2 if reason == 'short-hold' else 18)
        launches = [t+2 for t in edges[::2]] if phase else [a]+edges[1::2]
        assert all(mosi[t-1] == mosi[t] or t in launches for t in range(a,end))
        sent = ''.join(str(mosi[t]) for t in edges[phase::2])
        assert sent == f'{word:016b}'[:width-int(cut and phase)]
        cmd = int(sent[:8], 2)
        reply = ('11111111' + (f'{value:08b}' if cmd == 3 else '11111111'))[:width]
        args = a, end, edges, reply, phase, cut
        got, changes = wire(miso, *args)
        if reason == 'read':
            sample = edges[16+phase]
            challenge(miso, args, sample-4, sample+4, 'data')
            # Move a real transition across its launch edge. Samples still match.
            first = reply.index('0')
            launch = edges[2*first-1+phase]
            challenge(miso, args, launch-1, changes[0], 'phase')
            rejects += 2
        if cut:
            assert reply[-1] == '0' and changes[-1] == end+2
            challenge(miso, args, end+2, end+3, 'phase')
            rejects += 1
        print(a, end, mode, reason, len(got), sent, got, sep=',')
        if len(sent) == 16 and end-edges[-1] >= 18 and ui[a] >> 4 & 1 == cpol:
            if cmd == 2:
                value = int(sent[-8:], 2)
            elif cmd == 6:
                mode = int(sent[-2:], 2)
        cursor = end+8
    assert all(miso[cursor:]) and rejects == 12 and mode == 0 and value == 0x3C
    print('PASS SPI target, modes 0/1/2/3/0, 57 selects, 12 mutations rejected,', len(ui), 'ticks')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'make':
        make(Path(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == 'check':
        check(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
