# SPDX-License-Identifier: Apache-2.0
"""Physical peer for the eight challenges. All times are 60 MHz ticks."""

from itertools import accumulate
from operator import xor
from random import Random

A, B = 3, 5
ARM = 0xAD
IDLE = (37, 0, 114, 51, 128, 8, 79, 96)


def bits(value, width=8):
    return [int(digit) for digit in f"{value:0{width}b}"]


def crc(data):
    # Long division of the augmented message by x^8 + x^2 + x + 1.
    remainder = data << 8
    for shift in reversed(range(8)):
        if remainder & (256 << shift):
            remainder ^= 0x107 << shift
    return remainder


def runs(pulses):
    """Coalesce touching low intervals, retaining simultaneous events."""
    edges = []
    for pin in (A, B):
        for start, length, _ in sorted(p for p in pulses if p[2] == pin):
            if edges and edges[-1][2] == pin:
                prev, size, _ = edges[-1]
                assert start >= prev + size
                if start == prev + size:
                    edges[-1] = (prev, size + length, pin)
                    continue
            edges.append((start, length, pin))
    return sorted(edges)


def levels(out, pin, start, period, values):
    for i, bit in enumerate(values):
        if not bit:
            out.append((start + period * i, period, pin))


def job(index, number):
    rng = Random(83195 + 8 * index + number)
    origin = IDLE[(number + 3 * index) % 8]
    drive, reply = [], []

    def times(count, lo, hi):
        gaps = (rng.randint(lo, hi) for _ in range(count - 1))
        return list(accumulate(gaps, initial=origin))

    def clocks(data):
        for tick, bit in zip(times(len(data), 44, 68), data):
            drive.append((tick, 12, A))
            if not bit:
                drive.append((tick, 12, B))
        return tick

    if index == 0:
        result = (9, 0, 14, 5, 2, 15, 7, 8)[number]
        for t, bit in zip(times(4, 68, 105), bits(result, 4)):
            width = 12 + 24 * bit
            drive.append((t, width, A))
        for k in range(4):
            length = 20 if result & (1 << k) else 8
            reply.append((t + width + 32 * (k + 1), length, A))

    elif index == 1:
        frame = (
            (0x81, 0xDE), (0x00,), (0xF3, 0x69, 0xAA, 0x32),
            (0xDE, 0xDE), (0xE8, 0x76, 0x4F), (0x3B,),
            (0xF7, 0x68, 0x89), (0x73, 0x20, 0xDC, 0xE1),
        )[number]
        stream = []
        result = 0
        for i, value in enumerate(frame):
            stream += [int(i + 1 < len(frame))] + bits(value)
            result ^= value
        t = clocks(stream)
        reply.append((t + 32, 8, A))
        levels(reply, B, t + 48, 16, bits(result))

    elif index == 2:
        # None reads. For writes, inject the given error mask in the check byte.
        actions = (None, (0xDA, 0x80), None, (0x96, 0),
                   (0x6B, 1), None, (0x2D, 0), None)
        memory = 0
        for past in actions[:number]:
            if past is not None and past[1] == 0:
                memory = past[0]
        action = actions[number]
        if action is None:
            t = clocks([1])
            result = memory
            levels(reply, B, t + 40, 16, bits(memory))
        else:
            value, error = action
            t = clocks([0] + bits(value) + bits(crc(value) ^ error))
            result = 0x5A if error else 0xA5
            reply.append((t + 40, 8 if error else 24, A))

    elif index == 3:
        competitors = ((3, 8), (), (1, 5, 6), (8,), (5, 6), (6,), (), (1,))[number]
        result = 0
        for i, (t, bit) in enumerate(zip(times(8, 64, 88), bits(ARM)), 1):
            drive.append((t, 12, A))
            if i in competitors:
                assert bit
                drive.append((t + 12, 24, B))
                result = result or i
            if not result and not bit:
                reply.append((t + 16, 24, B))
        if not result:
            reply.append((t + 48, 12, A))

    elif index == 4:
        width = (30, 11, 40, 16, 10, 39, 18, 23)[number]
        drive.append((origin, width, A))
        result = number + 1
        for i in range(result):
            t = origin + width + 48 + i * 96
            reply += [(t, 32, B), (t + 16, 32, A)]

    elif index == 5:
        pairs = ("01101001", "00011001", "10100111", "10010110",
                 "01110110", "01010101", "10010010", "10101010")[number]
        valid = True
        for i, t in enumerate(times(4, 72, 100)):
            first, second = pairs[2*i:2*i+2]
            drive.append((t, 24, A))
            if first == "0":
                drive.append((t, 12, B))
            if second == "0":
                drive.append((t + 12, 24, B))
            valid &= first != second
        result = int(pairs, 2) if valid else 0xFF
        if valid:
            reply += [(t + 96, 16, A), (t + 96, 16, B)]

    elif index == 6:
        routes = ("01011", "1", "11000101", "000", "1100", "01",
                  "1000100", "111111")[number]
        result = routes.count("1")
        for i, t in enumerate(times(len(routes), 88, 160)):
            drive.append((t, 16, A))
            if i + 1 == len(routes):
                drive.append((t, 8, B))
            if routes[i] == "0":
                drive.append((t + 8, 8, B))
            reply.append((t + 36, 16, B if routes[i] == "1" else A))

    elif index == 7:
        result = (0xFF, 0x55, 0x1F, 0xBE, 0x00, 0x7D, 0xFA, 0xE7)[number]
        t = clocks(bits(result))
        stuffed = f"{result:08b}".replace("11111", "111110")
        nrzi = list(accumulate((int(c == "0") for c in stuffed), xor, initial=1))[1:]
        levels(reply, A, t + 48, 24, nrzi)
        reply.append((t + 48 + 24 * len(stuffed), 12, B))

    else:
        raise ValueError("Expected problem index 0..7")
    return dict(tx=ARM, rx=result, drive=runs(drive), reply=runs(reply))


def cases(index):
    """Return eight independent dictionaries in required execution order."""
    return [job(index, number) for number in range(8)]
