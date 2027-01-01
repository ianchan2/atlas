"""Curtain Call. Independent 60 MHz digital peers and pin-time oracle."""
import json
from itertools import groupby
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from fixture import Bench, host, asm, receive


def schedule(image):
    assert image[5] == 0
    b = Bench(60)
    b.boot(image)
    b.cmd(host.arm_listener())
    b.overlay(0, len(b), ui_mask=0x30)  # UI5 blocked, clock low even during setup
    idle = 0xcc                        # CS high on both console and host

    def cue(value, damage=0, n=24, gap=87):
        # Polynomial division, leading term included.
        remainder = value << 8
        for i in reversed(range(8)):
            if remainder & (0x100 << i):
                remainder ^= 0x107 << i
        bits = f'{value:08b}{remainder ^ damage:08b}00000000'
        b.tick(gap, idle)
        for k, bit in enumerate(bits[:n]):
            data = 0xfe | int(bit)
            b.tick({0: 32, 16: 80}.get(k, 16), idle - 8, data)
            b.tick(16, idle + 8, data)
        if n == 24:
            b.tick(32, idle - 8, 0xfe)

    cue(0x92)
    cue(0x37, gap=64)
    cue(0xd6)                   # full
    cue(0x5b, damage=0x80)      # CRC outranks full
    b.tick(171, idle)
    grant = len(b)
    b.tick(310, idle | 32)      # start in [0,96], end in [4800,4896]
    cue(0xa9, n=20, gap=145)    # space now available
    cue(0xd6, damage=1)
    cue(0xd6)                   # retry while first cue still in flight
    cue(0x5b)
    b.tick(grant + 6016 - len(b), idle)
    idle |= 32
    b.tick(14880, idle)         # two starts + two transfers + >5000 quiet
    cue(0x5b)
    cue(0x5b)                   # repeated while first copy in flight
    b.tick(10500, idle)
    for n in range(4, 20):
        cue((91 * n + 17) % 256, n=n, gap=64)
    cue(0, gap=64)
    cue(255)
    b.tick(15360, idle)
    assert len(b) <= 500000
    return b


def windows(bits, level=1):
    t = 0
    for bit, run in groupby(bits):
        end = t + sum(1 for _ in run)
        if bit == level:
            yield t, end
        t = end


def console(b):
    # Re-read the actual input pins, without using cue arguments or expected replies.
    select = bytes((v >> 11) & 1 for v in b.stim)
    frames = []
    for a, z in windows(select, 0):
        rises = [t for t in range(a, z) if b.stim[t] & 4096 and not b.stim[t-1] & 4096]
        assert rises == [a + 32 + 32*i + 64*(i >= 16) for i in range(len(rises))]
        assert z == rises[-1] + (48 if len(rises) == 24 else 16)
        wire = ''.join(str(b.stim[t] & 1) for t in rises)
        frames.append((a, z, rises, wire))
    return frames


def verify(pads, frames, grants):
    uo, oe, data = pads
    assert not any(data) and set(oe) <= {0, 16}, 'drive'
    assert all(v & 0xec == 0xe0 for v in uo), 'unused'
    reply = bytes(v >> 1 & 1 for v in uo)
    tx = bytes(v >> 4 & 1 for v in uo)
    busy = list(windows(oe, 16))
    sign, end = [], 0
    for on, off in busy:
        start = tx.find(b'\0', end)
        assert 4 <= start-on <= 32 and 0 <= off-start-4800 <= 32, 'busy'
        assert not sign or on >= sign[-1][3] + 4, 'gap'
        end = start + 4800
        cells = tx[start:end:240]
        assert tx[start:end] == b''.join(bytes([c])*240 for c in cells), 'cell'
        assert cells[::10] == b'\0\0' and cells[9::10] == b'\1\1', '8N1'
        x, y = (sum(c << k for k, c in enumerate(cells[i:i+8])) for i in (1, 11))
        assert x ^ y == 255, 'inverse'
        sign.append((x, start, on, off))
    assert end and 0 not in tx[end:] and len(tx)-busy[-1][1] >= 5000, 'quiet'

    accepted, answers, prev = [], [], 0
    for a, z, rises, wire in frames:
        assert 0 not in reply[prev:a], 'idle'
        prev = z + 16
        if len(rises) <= 16:
            continue
        x = int(wire[:8], 2)
        crc = x
        for _ in range(8):
            crc = ((crc << 1) & 255) ^ (7 if crc >= 128 else 0)
        waiting = len(accepted) - sum(start < a for _, start, _, _ in sign)
        assert 0 <= waiting <= 2 and int(wire[16:], 2) == 0, 'queue'
        received = int(wire[8:16], 2)
        expect = 0xe1 if crc != received else 0xe2 if waiting == 2 else 0xac
        actual = 0
        for t in rises[16:]:
            assert len(set(reply[t-4:t+5])) == 1, 'margin'
            actual = (actual << 1) | reply[t]
        if len(rises) < 24:
            # Provisional prefix only. A cut must never enqueue the cue.
            assert actual == expect >> (24-len(rises)), 'prefix'
            continue
        assert actual == expect, ('answer', a, actual, expect)
        answers.append(f'{x:02x}/{received:02x}>{actual:02x}')
        if actual == 0xac:
            accepted.append((x, z-32, z))
    assert 0 not in reply[prev:], 'idle'
    assert [s[0] for s in sign] == [c[0] for c in accepted], 'order'

    # A grant causing a start may precede that start by <64 ticks. Protect all
    # other boundaries, including withdrawal during the first transfer.
    changes = [t for pair in grants for t in pair if t < len(uo)]
    last = 0
    for (_, start, _, _), (_, fall, close) in zip(sign, accepted):
        ready = max(last, fall)
        rise, drop = next((a, z) for a, z in grants if z > ready)
        ready = max(ready, rise)
        last = start + 4800
        assert ready <= start <= max(close, ready) + 96 and start < drop, 'deadline'
        for edge in changes:
            assert abs(edge-last) >= 64 and (edge == ready or abs(edge-start) >= 64), 'clearance'
    return answers, sign


def check(folder, trace):
    b = schedule((folder / 'image.bin').read_bytes())
    assert json.loads((folder/'calls.json').read_bytes()) == dict(clocks=len(b), calls=b.calls)
    runs = [(int(n), int(v,16)) for n,v in (s.split() for s in (folder/'stim.txt').read_text().splitlines())]
    assert runs == [(sum(1 for _ in r), v) for v,r in groupby(b.stim)]
    receive(folder, trace)
    rows = trace.read_bytes().splitlines()
    assert all(len(row) == 6 for row in rows)
    raw = bytes.fromhex(b''.join(rows).decode('ascii'))
    assert len(raw) == 3 * len(b)
    pads = [raw[i::3] for i in range(3)]
    frames = console(b)
    grants = list(windows(bytes(v >> 13 & 1 for v in b.stim)))
    for a, z, *_ in frames:
        assert all(t <= a-64 or t >= z+64 for pair in grants for t in pair)
    answers, sign = verify(pads, frames, grants)

    # Change the observed pins only. Each mutation must trip its named check.
    def reject(why, action):
        copy = [bytearray(p) for p in pads]
        action(*copy)
        try:
            verify(copy, frames, grants)
        except AssertionError as error:
            assert error.args == (why,), (why, error)
        else:
            raise AssertionError(('escaped', why))

    def flip(pin, t, mask, width=1):
        def edit(*columns):
            for k in range(t, t+width):
                columns[pin][k] ^= mask
        return edit

    _, first, on, _ = sign[0]
    reject('drive', flip(1, on, 1))
    reject('drive', flip(2, on, 16))
    reject('cell', flip(0, first+117, 16))
    reject('busy', flip(1, first+117, 16))
    reject('idle', flip(0, frames[0][1]+16, 2))
    reject('margin', flip(0, frames[3][2][-1]+4, 2))

    cut = next(r for _, _, r, _ in frames if len(r) == 20)
    reject('margin', flip(0, cut[17], 2))
    reject('prefix', flip(0, cut[17]-4, 2, 9))

    def full_over_crc(*pins):
        for t in frames[3][2][-2:]:
            flip(0, t-4, 2, 9)(*pins)
    reject(('answer', frames[3][0], 0xe2, 0xe1), full_over_crc)

    def altered_pair(*pins):
        for k in (1, 11):
            flip(0, first+k*240, 16, 240)(*pins)
    reject('order', altered_pair)

    def late(uo, oe, data):
        t = sign[-1][2]
        oe[t:] = bytes(128) + oe[t:-128]
        for i in reversed(range(t, len(uo))):
            bit = uo[i-128] & 16 if i >= t+128 else 16
            uo[i] = (uo[i] & ~16) | bit
    reject('deadline', late)
    print(len(b), 'ticks', len(frames)-len(answers), 'cuts', ' '.join(answers))
    print('sign hex@tick(lead,trail)', ' '.join(f'{x:02x}@{t}({t-a},{z-t-4800})' for x,t,a,z in sign))
    print('11 pin mutations rejected')


if __name__ == '__main__':
    mode, target, *extra = sys.argv[1:]
    folder = Path(target)
    if mode == 'make' and not extra:
        image, _ = asm.compile_source(Path(__file__).with_name('boot.asm').read_text(), armed=True)
        folder.mkdir()
        (folder/'image.bin').write_bytes(image)
        schedule(image).save(folder)
    elif mode == 'check' and len(extra) == 1:
        check(folder, Path(extra[0]))
    else:
        raise SystemExit('make NEW_DIR | check DIR TRACE')
