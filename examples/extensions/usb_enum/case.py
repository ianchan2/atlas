"""Host-selected low-speed addresses. Three boots, identical firmware and loader traffic."""
from pathlib import Path
from itertools import groupby
from hashlib import sha256
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from fixture import Bench, asm, host, receive
import peer

LANES = 'ABCDF'


def addresses(image):
    def eligible(a):
        return 1 <= a <= 122 and a % 4 != 3 and a not in (5, 25, 37, 42, 46, 81, 106)
    for x in sha256(image).digest():
        a = x & 127
        if a & 1 and eligible(a) and eligible(a ^ 127):
            return a, a ^ 127
    raise ValueError('no eligible address pair')


def states(s):
    # A stores the transfer cursor. B stores prefix parities and a pending bit.
    addr = s.value if s.stage == 'assign' else s.address
    b = sum(((addr & ((2 << k)-1)).bit_count() % 2) << (7-k) for k in range(7))
    a = 64 if s.address else 0
    if s.stage == 'assign':
        a = 63
    elif s.configured:
        a = 128 | s.toggle << 6 | (31 if s.stage == 'enable' else 32)
    elif s.stage in ('device', 'config', 'status'):
        base = {8: 3, 18: 5, 9: 10, 25: 16}[s.value]
        a |= base + min(s.offset, s.value-1)//8
        if s.stage == 'status':
            a |= 32
    return a, b | int(s.stage == 'assign')


def receipts(j):
    """Expected POP results. A negative number denotes an execution fault."""
    a, b = states(j.after)
    if j.why:
        a = -{'absent': 1, 'disabled': 4, 'stage': 4, 'PID': 4, 'toggle': 4}.get(j.why, 2)
        if j.why == 'absent' and j.before.offset+len(j.reply.data) == j.before.value and j.before.stage in ('device', 'config'):
            a = states(j.before)[0] | 32
        if j.why in ('address', 'CRC5', 'CRC16'):
            b = -4
        if j.why == 'endpoint':
            b = -2
        if j.before.stage == 'assign' and j.why in ('absent', 'PID'):
            b = a
    dispatch = -1
    if j.reply:
        command = 1 if j.reply.pid == peer.ACK else states(j.before)[0] & 31
        if j.before.configured and j.reply.data:
            command = 28 + j.before.toggle
        dispatch = int(f'{command:05b}'[::-1], 2)
    return [a, b, dispatch, dispatch, dispatch]


def generate():
    image, _ = asm.compile_source((HERE/'boot.asm').read_text())
    assert image[:6] == bytes.fromhex('6ad811111100')
    bench, epochs = Bench(60), []
    for address in (*addresses(image), 81):
        spaced = address == 81
        base = len(bench)
        bench.boot(image)
        rows = peer.plan(address)
        if spaced:
            # A control with frame boundaries, address recovery and two 10 ms polls.
            by = {r['name']: r for r in rows}
            rows = [by[n] for n in ('set-address', 'address-commit', 'set-config',
                                    'config-lost', 'live-report', 'report-0')]
            origin = len(bench)-base + 640
        starts = []
        for i in range(len(rows)):
            if spaced:
                at = origin + (2000, 13320, 140000, 151320, 162640, 762640)[i]
                pad = base + at - 544 - len(bench)
                if pad:
                    bench.tick(pad)
            for lane in LANES:
                bench.cmd(host.transaction(lane, tx=0), snapshot=0x800)
            starts.append(bench.tick(9400) - base + 64)
            for lane in LANES:
                bench.cmd(host.transaction(lane, pop=True))
                bench.cmd(host.service(lane, 9), ack=False)
                bench.cmd(host.transaction(lane, pop=True), snapshot=0x800)
        bench.tick(12, enable=False, rst_n=False)
        rx, windows = peer.paint(rows, starts, len(bench)-base)
        if spaced:
            assert starts[2] - windows[1]['follow'][1] == 122873
            assert starts[5] - starts[4] == 600000
            mark = bytes(80) + b'\1'*40
            for t in range(origin, origin+13*60000, 60000):
                assert all(t+120 <= u-544 or u+10776 <= t for u in starts)
                rx[t:t+120] = mark
        at = base
        for v, g in groupby(rx):
            n = sum(1 for _ in g)
            bench.overlay(at, n, ui_mask=56, ui=v << 3 | (v & 1) << 5,
                          pad_mask=16, outside=(v & 2) << 3)
            at += n
        # Re-read both input copies. Receipt expectations never affect stimuli.
        pins = bench.stim[base:]
        assert rx == bytes(v >> 11 & 3 for v in pins)
        assert rx == bytes((v >> 13 & 1) | (v >> 3 & 2) for v in pins)
        if spaced:
            for t in range(origin, origin+13*60000, 60000):
                assert rx[t:t+120] == mark
                rx[t:t+120] = b'\1'*120
        jobs = peer.inspect(rx, windows)
        for i, j in enumerate(jobs):
            for k, val in enumerate(receipts(j)):
                p = len(bench.calls) - (len(jobs)-i)*20 + 5 + 3*k
                bench.calls[p].update(byte=abs(val), error=val < 0)
                bench.calls[p+1]['ack'] = val < 0
        epochs.append((base, len(bench), address, windows, jobs))
    a = epochs[0][1]
    assert epochs[1][1] == 2*a and len(bench) == 2*a + 971176
    assert all(not ((x ^ y) & ~0x3810) for x, y in zip(bench.stim[:a], bench.stim[a:]))
    return image, bench, epochs


def check(folder, trace, image, bench, epochs):
    assert image == (folder/'image.bin').read_bytes()
    assert json.loads((folder/'calls.json').read_bytes()) == dict(clocks=len(bench), calls=bench.calls)
    stim = [(int(n), int(v,16)) for n, v in map(bytes.split, (folder/'stim.txt').read_bytes().splitlines())]
    assert stim == [(sum(1 for _ in g), v) for v, g in groupby(bench.stim)]
    words = trace.read_bytes().splitlines()
    assert len(words) == len(bench) and all(len(w) == 6 for w in words)
    tx = bytearray(peer.pack(int(w,16)) for w in words)
    enables = bytearray(int(w[2:4],16) for w in words)
    for start, end, addr, windows, jobs in epochs:
        data = tx[start:end]
        oe = enables[start:end]
        peer.drivers(oe, jobs)
        if addr == 81:
            assert [j.why for j in jobs] == ['', '', '', 'absent', '', '']
            _, reports = peer.check(data, jobs, control=True)
            print(addr, 'at', start, '13 keep-alives, recovery 122873, EP1 interval 600000, reports',
                  *[v.hex() for v in reports])
            continue
        desc, reports = peer.check(data, jobs)
        # At the first K a different sink would produce the same resolved wire.
        oe[jobs[0].start] = 0x20
        try:
            peer.drivers(oe, jobs)
        except ValueError as exc:
            assert exc.args == ('sink', 'probe')
        else:
            raise AssertionError('missed swapped driver')
        mutations = peer.mutations(data, jobs, windows)
        print(addr, 'at', start, 'polls', len(jobs), 'silent', sum(j.reply is None for j in jobs),
              'failed handshakes', sum(bool(j.why and j.reply) for j in jobs))
        print('descriptor lengths', *map(len, desc), 'reports', *[v.hex() for v in reports])
        print('mutations rejected', 'sink,', ', '.join(mutations))
    receive(folder, trace)
    print('Three boots, receipts and faults checked')


if __name__ == '__main__':
    mode, path, *extra = sys.argv[1:]
    target = Path(path)
    image, bench, epochs = generate()
    if mode == 'make' and not extra:
        target.mkdir()
        bench.save(target)
        (target/'image.bin').write_bytes(image)
    elif mode == 'check' and len(extra) == 1:
        check(target, Path(extra[0]), image, bench, epochs)
    else:
        raise SystemExit('make NEW_DIR | check DIR TRACE')
