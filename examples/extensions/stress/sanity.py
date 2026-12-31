"""Offline predictions for this workload's instruction subset. No trace files."""
import sys
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import case
from observe import review


def issue(lane, bank, slots, start, payload, stim, pins):
    """Follow one path through the assembled words. Return terminal tick and result."""
    pc = x = rx = tx = crc = 0
    ret = loop = None
    t = start + 2
    deadline = start + 65536
    level, since = 1, start

    def drive(end):
        nonlocal since
        if not level:
            for k in range(since, end):
                pins[k] ^= 0x2000 if lane == 'F' else 0x100000
        since = end

    def sample(pin, tick):
        if lane == 'B':
            assert pin == 0
            return bool(stim[tick - 2] & 0x2000)
        k = tick - 3
        assert pin in (3, 4)
        if pin == 3:
            return bool(stim[k] & 8)
        released = level if k >= since else not pins[k] & 0x2000
        return bool(stim[k] & 32) and released

    def finish(error=0):
        drive(t)
        return t, (error or rx, bool(error))

    while t < deadline:
        hi, lo = bank[2*pc:2*pc+2]
        op, sub, pin, flag = hi >> 4, hi & 15, hi >> 1 & 7, hi & 1
        code = sub * 256 + lo
        pc += 1
        if op == 0:
            return finish()
        if op in (1, 2):                     # PIN / SEND
            drive(t)
            level = flag
            if op == 2:
                level, tx = (tx & 1, tx >> 1) if flag else (tx >> 7, tx * 2 % 256)
            t += lo
        elif op in (3, 4):                   # TAKE / TEST
            v = sample(pin, t)
            if op == 4 and v != flag:
                return finish(2)
            if op == 3:
                rx = rx >> 1 | v << 7 if flag else rx * 2 % 256 + v
            t += lo
        elif op in (5, 15):                  # WAIT / CAP EDGE
            assert op == 5 or lo & 16
            end = t + 64 * (1 + (lo if op == 5 else lo & 15))
            while t < min(end, deadline):
                if sample(pin, t) == flag and (op == 5 or sample(pin, t-1) != flag):
                    break
                t += 1
            if t == deadline:
                return finish(3)
            if t == end:
                return finish(1)
            if op == 15:
                rx = rx * 2 % 256 + sample(lo >> 5, t)
        elif op == 6:
            t += code
        elif op == 8:                        # LOOP
            if loop is None:
                loop, left = (lo, pc - 1), sub
            assert loop == (lo, pc - 1)
            if left:
                pc, left = lo, left - 1
                t += 1
            else:
                loop = None
        elif op == 9:
            assert ret is None
            ret, pc = pc, lo
            t += 1
        elif op == 10:
            pc, ret = ret, None
            t += 1
        elif op == 11:
            if (rx & 1, True, True, rx == 0, x == 0)[sub]:
                if loop and not loop[0] <= lo <= loop[1]:
                    loop = None
                pc = lo
                t += 1
        elif op == 12:
            if code == 0x11: tx = x
            elif code == 0x12: x = rx
            elif code == 0x13: rx = x
            elif code == 0x14: x ^= rx
            elif code == 0x15: x = payload
            elif sub == 1: x = lo
            elif sub == 2: x ^= lo
            elif sub == 3: x &= lo
            elif code == 0x601: crc = x
            elif code == 0x603: x = crc
            elif 0x610 <= code <= 0x617:
                feedback = (crc >> 7) ^ (x >> (lo & 7) & 1)
                crc = (crc << 1 & 255) ^ (7 if feedback else 0)
            elif 0x700 <= code <= 0x707:
                x = slots[lo]
            elif 0x710 <= code <= 0x717:
                slots[lo & 7] = x
                return finish()
            else:
                raise ValueError(hex(code))
        else:
            raise ValueError(t, pc, op)
        t += 1
    t = deadline
    return finish(3)


def pairs(stim, spans):
    """Compare each peer separately. Each pair differs in one sample or one hold."""
    def wire(j, mask):
        lo, hi = spans[j]
        return [v & mask for v in stim[lo:hi]]

    a, b = wire(1, 0x28), wire(3, 0x28)
    a.pop(a.index(0x28, 321) - 1)  # one extra low before first SCL rise
    assert a == b
    for i, j, boundary in ((1, 3, 30), (5, 6, 570)):
        a, b = wire(i, 0x2000), wire(j, 0x2000)
        a, b = a[a.index(0):][:600], b[b.index(0):][:600]
        assert [k for k in range(600) if a[k] != b[k]] == [boundary]


def main():
    b, spans, _, image = case.build()
    pairs(b.stim, spans)
    print('Software predictions only. Host grants and queue launches assumed.')
    pins = array('I', [0xf20000]) * len(b)
    for lane in ('B', 'F'):
        index = case.host.NAMES.index(lane)
        bank = image[6 + 512*index:6 + 512*(index+1)]
        slots = bytearray(8)
        last = 0
        calls = [c for c in b.calls[1:] if c['frame']['lane'] == index]
        for j, (lo, hi) in enumerate(spans):
            end = spans[j+1][0] if j+1 < len(spans) else len(b)
            push = [c for c in calls if last <= c['close'] < lo and c['frame']['rw'] == 2]
            want = [(c['byte'], c['error']) for c in calls
                    if hi <= c['close'] < end and c['byte'] is not None]
            got, t = [], last
            for c in push:
                start = max(t, c['close']) + 1
                t, result = issue(lane, bank, slots, start, c['frame']['payload'], b.stim, pins)
                got.append(result)
                if result[1]:
                    break
            assert t < hi and got == want, (j, lane, t, got, want)
            last = hi
    review(b.stim, pins, spans, list(case.trials()))


if __name__ == '__main__':
    main()
