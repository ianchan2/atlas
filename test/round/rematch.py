# SPDX-License-Identifier: Apache-2.0
"""Eight independent sequences of wire transactions. Times are physical ticks."""

from itertools import accumulate

A, B = 3, 5
_STARTS = (128, 0, 127, 1, 63, 64, 2, 119)


def _ticks(job, count, lo=44, hi=68):
    """Alternate boundary spacings and jitter, including sustained fast bursts."""
    def gap(i):
        if job in (0, 1):
            return (hi, lo)[job]
        if job in (2, 3):
            return (lo, hi)[(job + i) % 2]
        return lo + (i * (13 + job) + i * i + job * 7) % (hi - lo + 1)

    return list(accumulate([_STARTS[job]] + [gap(i) for i in range(count - 1)]))


def _bits(value, width=8):
    return [(value >> shift) & 1 for shift in reversed(range(width))]


def _merge(pulses):
    """Represent each uninterrupted low as one pulse, independently per pin."""
    out = []
    for pin in (A, B):
        for start, length, p in sorted(pulses):
            if p != pin:
                continue
            if out and out[-1][2] == pin and sum(out[-1][:2]) == start:
                t, n, _ = out.pop()
                out.append((t, n + length, pin))
            else:
                out.append((start, length, pin))
    return sorted(out)


def _clocks(job, bits):
    times = _ticks(job, len(bits))
    drive = [(t, 12, A) for t in times]
    drive.extend((t, 12, B) for t, bit in zip(times, bits) if bit == 0)
    return drive, times[-1]


def _byte(start, value):
    return [(start + 16 * i, 16, B) for i, bit in enumerate(_bits(value)) if not bit]


def _crc(value):
    for _ in range(8):
        value = ((value << 1) & 255) ^ (7 if value & 128 else 0)
    return value


def _nibbles():
    for job, value in enumerate((13, 2, 0, 15, 6, 9, 11, 4)):
        times = _ticks(job, 4, 68, 105)
        drive = [(t, 12 + 24 * b, A) for t, b in zip(times, _bits(value, 4))]
        start = times[-1] + drive[-1][1] + 32
        reply = [(start + 32 * i, 8 + 12 * ((value >> i) & 1), A) for i in range(4)]
        yield value, drive, reply


def _groups():
    groups = (
        (0xA6, 0x38, 0x53, 0x5F), (0x03, 0xB9, 0x72, 0x9D), (0xBD, 0xBD), (0xC1, 0x4A, 0x0B),
        (0x53, 0xEC), (0xFF,), (0xFE, 0x7F, 0x80), (0xC3,),
    )
    for job, values in enumerate(groups):
        bits, result = [], 0
        for i, value in enumerate(values):
            bits.extend([int(i + 1 < len(values))] + _bits(value))
            result ^= value
        drive, last = _clocks(job, bits)
        yield result, drive, [(last + 32, 8, A)] + _byte(last + 48, result)


def _storage():
    # A write consists of a proposed byte and an error mask on its check byte.
    ops = (None, (0xD3, 0), (0x2C, 128), None, (0x36, 0), None, (0xAD, 1), None)
    stored = 0
    for job, op in enumerate(ops):
        if op is None:
            drive, last = _clocks(job, [1])
            yield stored, drive, _byte(last + 40, stored)
        else:
            value, error = op
            drive, last = _clocks(job, [0] + _bits(value) + _bits(_crc(value) ^ error))
            if not error:
                stored = value
            yield 0x5A if error else 0xA5, drive, [(last + 40, 8 if error else 24, A)]


def _arbitration():
    for job, loss in enumerate((8, 1, 0, 6, 3, 5, 0, 8)):
        times = _ticks(job, 8, 64, 88)
        drive = [(t, 12, A) for t in times]
        if loss:
            drive.append((times[loss - 1] + 12, 24, B))
        reply = [(t + 16, 24, B) for i, (t, b) in enumerate(zip(times, _bits(0xAD)), 1)
                 if not b and (not loss or i < loss)]
        if not loss:
            reply.append((times[-1] + 48, 12, A))
        yield loss, drive, reply


def _events():
    for job, width in enumerate((10, 40, 11, 39, 24, 31, 40, 10)):
        t = _STARTS[job]
        reply = []
        for i in range(job + 1):
            event = t + width + 48 + 96 * i
            reply.extend([(event, 32, B), (event + 16, 32, A)])
        yield job + 1, [(t, width, A)], reply


def _pairs():
    for job, value in enumerate((0x99, 0x1A, 0x66, 0x79, 0x55, 0xA1, 0xAA, 0x67)):
        times = _ticks(job, 4, 72, 100)
        drive = [(t, 24, A) for t in times]
        valid = True
        bits = _bits(value)
        for i, t in enumerate(times):
            first, second = bits[2 * i:2 * i + 2]
            if not first:
                drive.append((t, 12, B))
            if not second:
                drive.append((t + 12, 24, B))
            valid &= first != second
        reply = [(times[-1] + 96, 16, p) for p in (A, B)] if valid else []
        yield value if valid else 0xFF, drive, reply


def _tokens():
    for job, routes in enumerate(("11111111", "0000000", "1010", "01101", "1", "110", "000011", "01")):
        times = _ticks(job, len(routes), 88, 160)
        drive = [(t, 16, A) for t in times] + [(times[-1], 8, B)]
        drive.extend((t + 8, 8, B) for t, r in zip(times, routes) if r == "0")
        reply = [(t + 36, 16, A if r == "0" else B) for t, r in zip(times, routes)]
        yield routes.count("1"), drive, reply


def _stuffed():
    for job, value in enumerate((0x9F, 0xFF, 0xF0, 0xF8, 0x7E, 0x00, 0xBE, 0xEF)):
        bits = _bits(value)
        drive, last = _clocks(job, bits)
        stream, run = [], 0
        for bit in bits:
            stream.append(bit)
            run = run + 1 if bit else 0
            if run == 5:
                stream.append(0)
                run = 0
        t, level, reply = last + 48, 1, []
        for bit in stream:
            level ^= 1 - bit
            if level == 0:
                reply.append((t, 24, A))
            t += 24
        yield value, drive, reply + [(t, 12, B)]


def cases(index):
    """Return a fresh, ordered list of eight jobs for one specification."""
    builders = (_nibbles, _groups, _storage, _arbitration, _events, _pairs, _tokens, _stuffed)
    if not 0 <= index < len(builders):
        raise ValueError("index must be in 0..7")
    return [dict(tx=0xAD, rx=rx, drive=_merge(drive), reply=_merge(reply))
            for rx, drive, reply in builders[index]()]
