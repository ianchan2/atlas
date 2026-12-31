"""Synthetic wire tests independent of the device and fixture generators."""
import json
import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from decode_b import decode


def wires(mode, status=None, gap=5):
    stim, pins = [], []

    def run(n, ui=1, peer=1, oe=0):
        stim.extend([0x7dfef | ui << 13 | peer << 4] * n)
        pins.extend([0xa50280 | oe << 12] * n)  # Other lanes may toggle.

    run(7)
    if mode == 'uart':
        for bit in '0100101101':
            run(180, ui=int(bit))
        run(gap)
        for bit in '0011010011':
            run(180, oe=1-int(bit))
    if mode in ('id', 'bad'):
        for bit in ('000000001' if mode == 'id' else '000000011'):
            low = 112 if bit == '1' else 338
            run(low, peer=0)
            run(450-low)
        if mode == 'id':
            run(gap)
            for bit in '0000100100000000' + ('00000011' if status == 3 else '00100011') + '1':
                run(90 if bit == '1' else 270, oe=1)
                run(270 if bit == '1' else 90)
    run(910)
    return stim, pins, mode, status


class Observer(unittest.TestCase):
    def test_valid(self):
        for mode, status, gap in [('quiet', None, 5), ('bad', None, 5),
                                  ('uart', None, 182), ('id', 3, 0), ('id', 35, 900)]:
            decoded = decode(*wires(mode, status, gap))
            json.dumps(decoded)
            if mode in ('id', 'uart'):
                self.assertEqual(decoded['request']['start'], 7)
                self.assertEqual(decoded['gap_ticks'], gap)

    def test_faults(self):
        for mode, status, line, tick, mask in [
            ('quiet', None, 0, 2, 0x2000), ('quiet', None, 1, 0, 16),
            ('bad', None, 1, -1, 4096), ('uart', None, 0, 102, 8192),
            ('uart', None, 1, 1830, 4096), ('id', 3, 1, 8, 4096),
            ('id', 35, 0, 345, 16), ('id', 35, 1, 4332, 4096),
            ('id', 3, 1, 4063, 16), ('id', 3, 0, 4063, 16),
        ]:
            trace = wires(mode, status)
            trace[line][tick] ^= mask
            with self.assertRaises(ValueError):
                decode(*trace)

    def test_frames(self):
        stim, pins, _, _ = wires('id', 3)
        for trace in [(stim, pins, 'id', 35), wires('id', 35, 901),
                      wires('uart', None, 361), (stim[:-911], pins[:-911], 'id', 3)]:
            with self.assertRaises(ValueError):
                decode(*trace)
        # Full-length reply starts during the high tail of the stop cell.
        with self.assertRaises(ValueError):
            decode(stim, pins[6:] + pins[:6], 'id', 3)
        # Split a low pulse but preserve low count.
        pins[4100], pins[4332] = pins[4332], pins[4100]
        with self.assertRaises(ValueError):
            decode(stim, pins, 'id', 3)
        pins[4100], pins[4332] = pins[4332], pins[4100]
        # Displace the first response pulse by one tick but preserve low count.
        pins[4062], pins[4332] = pins[4332], pins[4062]
        with self.assertRaises(ValueError):
            decode(stim, pins, 'id', 3)


if __name__ == '__main__':
    unittest.main()
