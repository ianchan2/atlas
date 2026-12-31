"""Deterministic external peers. No pin or host result feeds back into the schedule."""
import json
import re
import sys
from array import array
from itertools import groupby
from pathlib import Path
from random import Random

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from fixture import Bench, host, join, receive

SEED = 0xA452B8
LONG = 45


def trials():
    r = Random(SEED)

    def data(n):
        return bytes(r.getrandbits(8) for _ in range(n))

    # Operation, pointer, controller payload or requested length, UART fault.
    # The two CAP probes repeat the entire write even if A4 gets no ACK.
    twin = data(2)
    yield 'read', 0, 2, '-'
    yield 'miss', 1, twin, 'short'
    yield 'read', 0, 3, '-'
    yield 'edge', 1, twin, 'just'
    yield 'read', 1, 3, '-'
    yield 'partial', 0, data(1), 'stop+1'
    yield 'read', 1, 3, 'stop'
    yield 'write', 1, data(3), '-'
    yield 'cut', 0, data(1), '-'
    yield 'read', 0, 4, '-'
    yield 'badSr', 1, 0, '-'
    yield 'over', 0, data(3) + b'\x80', '-'
    yield 'read', 1, 2, '-'
    yield 'over', 1, data(3) + b'\x00', 'short'
    yield 'read', 0, 3, '-'
    yield 'write', 0, data(2), '-'
    yield 'late', 1, data(3), '-'
    yield 'read', 0, 4, '-'
    # Both leading bits are zero, so the next read bit must sink SDA.
    yield 'write', 1, bytes(v & 127 for v in data(2)), '-'
    yield 'watch', 0, LONG, '-'
    yield 'read', 1, 3, '-'
    yield 'write', 0, data(3), '-'
    yield 'read', 0, 4, '-'


def controller(b, r, op, ptr, arg):
    level = 1
    freeze = None

    def line(n, scl, sda):
        nonlocal level
        level = sda
        return b.tick(n, outside=0xd7 | scl << 3 | sda << 5)

    def bit(v, width=None, low=None):
        # Release 1..3 clocks after a fall for a turnaround. Hold outgoing
        # data longer where a zero follows an ACK from the other party.
        delay = r.randint(1, 3) if v is None else r.randint(21, 51)
        low = low or r.randint(82, 100)
        line(delay, 0, level)
        line(low - delay, 0, 1 if v is None else v)
        return line((width or r.randint(150, 161)) - low, 1, level)

    def send(v, probe=False):
        for k in reversed(range(8)):
            if probe and k == 7:
                bit(1, 1027 + (op == 'miss'), 967 + (op == 'miss'))
            else:
                rise = bit(v >> k & 1)
        bit(None)
        return rise

    probe = op in ('edge', 'miss')
    line(60 if probe else r.randint(42, 73), 1, 0)
    send(0xa4, probe)
    last = send(ptr)
    if op in ('read', 'watch', 'badSr'):
        bit(1)                            # Prepare Sr with SCL high
        line(r.randint(42, 73), 1, 0)
        send(0xa7 if op == 'badSr' else 0xa5)
        if op == 'watch':
            # ptr=0 ends the header at its eighth data rise +10. Job 1
            # starts one tick later. Land the final ACK fall at D-128.
            freeze = last + 11 + 65536
        for i in range(9 * arg):
            width = None
            if freeze:
                width = (freeze - 128 - len(b)) // (9 * arg - i)
                assert 150 <= width <= 161
            bit(None if i % 9 != 8 else int(i == 9 * arg - 1 and not freeze), width)
        if freeze:
            assert len(b) == freeze - 128
            bit(None, 260, 200)           # stall low through watchdog, orphan 1
    else:
        for v in arg:
            send(v)
        if op == 'cut':
            for v in (1, 0, 1):
                bit(v)                    # abort inside the second data octet
    bit(0, 1590 if op == 'late' else 150, 90)
    b.tick(1250 if op in ('partial', 'cut') else 360)
    return freeze


def uart(b, at, r, mode):
    # Each twin changes just one sample. Data bit 0 is high and bit 7 low.
    x = r.getrandbits(8) if mode == '-' else 0x53
    levels = [0] + [x >> i & 1 for i in range(8)] + [1]
    edge = at
    for i, v in enumerate(levels):
        end = at + (i + 1) * 60
        if mode == '-':
            end += r.randint(-4, 4)
        elif i == 0 and mode in ('short', 'just'):
            end = at + 30 + (mode == 'just')
        elif i == 8 and mode in ('stop', 'stop+1'):
            end = at + 570 + (mode == 'stop+1')
        if not v:
            b.overlay(edge, end - edge, ui_mask=1 << 5)
        edge = end
    return x


def drain(b, lane, results, fault):
    def diag(code):
        b.cmd(host.diagnostic(lane))
        b.cmd(host.transaction(lane), snapshot=(code << 10) | host.NAMES.index(lane))

    if fault:
        diag(fault)
        b.cmd(host.service(lane, 10), ack=False)  # unread results
    for value in results:
        b.cmd(host.transaction(lane, pop=True), byte=value,
              snapshot=(0x400 if fault else 0xc00) | value << 1)
    if fault:
        b.cmd(host.transaction(lane, pop=True), byte=fault, error=True,
              snapshot=0x600 | fault << 1)
        b.cmd(host.transaction(lane, pop=True), snapshot=0)
        if lane == 'F' and len(results) < 4:
            b.cmd(host.service(lane, 9), ack=False)  # queued work
        b.cmd(host.service(lane, 10))
        diag(fault)
        b.cmd(host.service(lane, 9))
        diag(0)
    b.cmd(host.transaction(lane, pop=True), snapshot=0x800)


def build():
    source, (image, _) = join({'B': (HERE / 'B.asm').read_text(),
                               'F': (HERE.parent / 'eeprom/F.asm').read_text()})
    b = Bench(60)
    b.boot(image)
    spans = []
    bank = 0
    for j, (op, ptr, arg, mode) in enumerate(trials()):
        r = Random(SEED + (1 if op in ('miss', 'edge') else j) + 100)
        count = 7 if op == 'watch' else 1
        for _ in range(count):
            b.cmd(host.transaction('B', 0), snapshot=0x800)
        for job in range(5):
            b.cmd(host.transaction('F', job), snapshot=0x800)
        start = b.tick(320)
        freeze = controller(b, r, op, ptr, arg)
        times = ([start + 1200 + i * 11000 for i in range(6)] + [freeze - 662]
                 if freeze else [start + r.randrange(450, 2800)])
        if freeze:
            b.tick(600)
        assert times[-1] + 1262 <= len(b)
        challenges = [uart(b, t, r, mode) for t in times]
        spans.append((start, len(b)))
        bad = mode in ('short', 'stop+1')
        drain(b, 'B', [] if bad else challenges, 2 if bad else 0)
        fault = dict(miss=1, partial=1, cut=1, over=2, late=1, watch=3).get(op, 0)
        if op in ('read', 'badSr'):
            results = [ptr, 255, 0, 0, 0]
        elif op in ('edge', 'write'):
            bank ^= 1
            results = [ptr, *arg, *([254] if len(arg) == 2 else []), bank]
        elif op == 'watch':
            results = [ptr]
        elif op == 'miss':
            results = []
        else:
            results = [ptr, *arg[:3]]
        drain(b, 'F', results, fault)
    b.tick(12, enable=False, rst_n=False)
    assert len(b) < 520000
    return b, spans, source, image


def check_controls(calls, pins):
    """Check the cached DOUT even on refused service writes."""
    cache = 0
    for j, c in enumerate(calls[1:], 1):  # one cold boot
        f = host.Frame(**c['frame'])
        word = 0
        for k in range(18):
            word = (word << 1) | (pins[c['first'] + 4 * k] >> 16 & 1)
        assert word < 1 << 15 and (word & 8191) == (c['snapshot'] if f.rw else cache), j
        if c['ack'] and f.updates_phase:
            if f.rw:
                cache = c['snapshot']
            elif f.lane == 7:
                cache = calls[j + 1]['snapshot']  # paired diagnostic read
            else:
                cache = (f.lane << 10) | (f.op << 8) | f.payload


def main():
    if (len(sys.argv), sys.argv[1:2]) not in ((3, ['make']), (4, ['check'])):
        raise SystemExit('case.py make NEW_DIR | case.py check DIR TRACE')
    b, spans, source, _ = build()
    folder = Path(sys.argv[2])
    if sys.argv[1] == 'make':
        folder.mkdir()
        (folder / 'boot.asm').write_text(source)
        b.save(folder)
        print(len(b), 'ticks', len(spans), 'windows', hex(SEED))
        return
    assert (folder / 'boot.asm').read_text() == source
    assert json.loads((folder / 'calls.json').read_bytes()) == dict(clocks=len(b), calls=b.calls)
    expected = ''.join(f'{sum(1 for _ in g)} {v:05x}\n' for v, g in groupby(b.stim))
    assert (folder / 'stim.txt').read_text() == expected
    trace = Path(sys.argv[3])
    raw = trace.read_bytes()
    assert len(raw) == 7 * len(b) and raw[6::7] == b'\n' * len(b)
    assert raw.count(b'\n') == len(b) and not re.search(rb'[^0-9a-fA-F\n]', raw)
    pins = array('I', (int(x, 16) for x in raw.splitlines()))
    receive(folder, trace)
    check_controls(b.calls, pins)
    from observe import review
    print(f'60 MHz, seed {SEED:#x}, {len(b)} clocks')
    review(b.stim, pins, spans, list(trials()))


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Assertions required')
    main()
