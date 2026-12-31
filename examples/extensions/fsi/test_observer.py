"""Synthetic pin controls. Run with python3 -B test_observer.py."""
import json
from itertools import cycle
from pathlib import Path
import unittest

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from observer import observe

TRIALS = json.loads((Path(__file__).resolve().parent / 'vectors.json')
                    .read_text())['trials']


def synth(row, latency=25, lead=7, answer=None):
    _, t, gaps, tag, flip, count = row
    frame = f"1111 1001 0000 {tag:04b} 0110 1111".replace(" ", "")
    s, p = [0x1801] * 1200, [0x20000] * 1200
    for i, gap in zip(range(count), cycle(gaps)):
        end = t + gap - 7 if i + 1 < count else t + 7
        bit = int(frame[i]) ^ (i == flip)
        for j in range(t - 7, end):
            if not bit:
                s[j] &= ~0x1000
        if i % 2 == 0:
            for j in range(t, t + gap):
                s[j] &= ~0x0800
        last = t
        t += gap
    if answer is None:
        answer = count == 24 and flip is None
    if answer:
        for i, b in enumerate(frame):
            edge = last + latency + 16 * i
            for j in range(16):
                if i % 2 == 0:
                    p[edge + j] ^= 0x20000
                if b == '0':
                    p[edge + j - lead] |= 0x100
    return s, p


class Controls(unittest.TestCase):
    def test_sealed(self):
        for row in TRIALS:
            s, p = synth(row)
            got = observe(row, s, p)
            good = row[4] is None and row[5] == 24
            self.assertEqual(got['tag'], row[3] if good else None)
            self.assertEqual(len(got['edges']), 24 if good else 0)
            if not good:
                self.assertRaises(AssertionError, observe, row, *synth(row, answer=True))

    def test_boundaries(self):
        for tag in range(16):
            row = TRIALS[0].copy()
            row[3] = tag
            for latency, lead in [(1, 4), (64, 11)]:
                got = observe(row, *synth(row, latency, lead))
                self.assertEqual((got['latency'], got['min_setup'], got['min_hold']),
                                 (latency, lead, 15 - lead))
            for latency, lead in [(0, 7), (65, 7), (32, 3), (32, 12)]:
                self.assertRaises(AssertionError, observe, row, *synth(row, latency, lead))

    def test_complete_symbols(self):
        row = TRIALS[0]
        for i in range(24):
            # Replace a whole bit, with good margins and unmodified clocks.
            s, p = synth(row)
            first = 64 + 23 * 16 + 25 + i * 16 - 7
            for t in range(first, first + 16):
                p[t] ^= 0x100
            self.assertRaises(AssertionError, observe, row, s, p)
            if i not in range(12, 16):
                bad = row.copy()
                bad[4] = i
                self.assertIsNone(observe(bad, *synth(bad))['tag'])
                self.assertRaises(AssertionError, observe, bad, *synth(bad, answer=True))

    def test_corruption(self):
        row = TRIALS[0]
        s, p = synth(row)
        # Echo of a different intact tag, missing reply, one short clock interval.
        self.assertRaises(AssertionError, observe, row, s, synth(TRIALS[1])[1])
        self.assertRaises(AssertionError, observe, row, s, synth(row, answer=False)[1])
        for bad, samples, mask, ticks in [
            (row, 0, 1, [0, 300, 1199]), (row, 0, 0x800, [63, 64, 1199]),
            (row, 0, 0x1000, [136, 137, 144, 1199]), (row, 1, 1, [0, 535]),
            (row, 1, 0x100, [0, 465, 537, 558, 1199]),
            (row, 1, 0x20000, [0, 457, 516, 1199]),
            (row, 1, 0x40000, [815]), (row, 1, 0x80000, [40]),
            (TRIALS[2], 1, 0x100, [345]), (TRIALS[8], 1, 0x20000, [874])]:
            for tick in ticks:
                signals = synth(bad)
                signals[samples][tick] ^= mask
                self.assertRaises(AssertionError, observe, bad, *signals)
        self.assertRaises(AssertionError, observe, row, s, p[:-1])
        self.assertRaises(AssertionError, observe, row, s[1:], p)
        self.assertEqual(observe(row, s, p),
                         observe(row, [x ^ 0xe7fe for x in s], [x ^ 0xf1fefe for x in p]))


if __name__ == "__main__":
    unittest.main()
