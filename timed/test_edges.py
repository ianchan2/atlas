"""Small synthetic, offline checks. Run with python3 -IB test_edges.py."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from edges import inspect, _compare, late_reference

START = b'000000\n' * 11
GOLD = START + b'800101\n800101\n000000\n'
EDGES = (b'11 2 000001\n11 2 000001\n11 2 000101\n11 21 800101\n'
         b'13 99 000000\n')


class Edges(unittest.TestCase):
    def test_count(self):
        d = inspect(EDGES, GOLD, 90)
        for key, value in dict(checked_ticks=3, changed_ticks=2, multi_bit_ticks=2,
                               skewed_ticks=1, max_vector_skew_ps=19, bit_transitions=6,
                               vector_updates=4, distinct_instants=3, duplicate_records=1,
                               min_hold_ps=2, latest_delta_ps=99).items():
            self.assertEqual(d[key], value)
        self.assertEqual(d['transitions_by_pin']['uo_out[7]'], 2)
        self.assertEqual(d['transitions_by_pin']['uio_oe[0]'], 2)
        self.assertEqual(d['transitions_by_pin']['uio_out[0]'], 2)

    def test_reject(self):
        for bad in (
            EDGES[:-1].rsplit(b'\n', 1)[0],                       # omitted final changes
            EDGES.replace(b'13 99', b'14 99'),                    # moved change
            EDGES.replace(b'11 21', b'11 1'),                     # unordered
            EDGES.replace(b'11 2', b'11 0'),                      # on posedge
            EDGES.replace(b'13 99', b'13 9000'),                  # after falling
            EDGES.replace(b'000001', b'00000x'),
            EDGES.replace(b'000001', b'00000Z'),
            EDGES.replace(b'000001', b'000003'),                  # wrong pin
            EDGES.replace(b'11 21', b'11 2 000001\n11 21'),      # same-ps pulse
            EDGES.replace(b'13 99', b'12 4 800100\n12 6 800101\n13 99'),
            EDGES + b'14 90 000001\n', b'10 1 000001\n' + EDGES,
            EDGES.replace(b'11 21', b'11 3 000101\n11 21'),      # no change at new time
        ):
            with self.subTest(edges=bad), self.assertRaises(ValueError):
                inspect(bad, GOLD, 90)
        with self.assertRaises(ValueError):
            inspect(EDGES, b'xxxxxx\n' + GOLD[7:], 90)

    def test_clear(self):
        gold = b'f30000\n'*12 + b'f20000\n'*12
        tick, expected = late_reference(gold, b'10 0fcff\n2 3fcff\n12 0fcff\n')
        self.assertEqual((tick, expected), (11, b'f30000\n'*11 + b'f20000\n'*13))
        edge = b'11 10766 f20000\n'
        self.assertEqual(inspect(edge, gold, 60, tick)['bit_transitions'], 1)
        for bad in (b'',edge*2,edge.replace(b'10766',b'8000'),edge.replace(b'10766',b'16550'),
                    edge.replace(b'11 ',b'12 '), edge.replace(b'f2',b'f1'),edge+b'11 11111 f30000\n'):
            with self.assertRaises(ValueError):
                inspect(bad, gold, 60, tick)

    def test_fall(self):
        # Independent half-step carry model tests both high lengths.
        for mhz in (90, 60):
            carry = mhz // 2
            for tick in range(21):
                _, carry = divmod(carry + 500000, mhz)
                high, carry = divmod(carry + 500000, mhz)
                if tick < 11:
                    continue
                ref = b'000000\n' * tick + b'010000\n'
                d = inspect(f'{tick} {high-1} 010000\n'.encode(), ref, mhz)
                self.assertEqual(d['min_before_fall_ps'], 1)
                with self.assertRaises(ValueError):
                    inspect(f'{tick} {high} 010000\n'.encode(), ref, mhz)

    def test_windows(self):
        ref = START + b'000100\n000000\n010100\n010000\n'
        events = (b'11 22 000100\n12 33 000000\n'
                  b'13 1 010000\n13 27 010100\n14 33 010000\n')
        inspect(events, ref, 60)
        d = _compare(events, ref, 11, 13, 2)
        self.assertEqual(d['bit_transitions_per_window'], 2)
        self.assertEqual(d['different_delta_count'], 1)
        self.assertEqual(d['max_abs_skew_ps'], 5)
        with self.assertRaises(ValueError):
            _compare(events, ref.replace(b'010100', b'010200'), 11, 13, 2)


if __name__ == '__main__':
    unittest.main()
