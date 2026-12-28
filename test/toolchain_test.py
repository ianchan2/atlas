# SPDX-License-Identifier: Apache-2.0
"""Standalone toolchain regression. No simulator or third-party packages."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import isa, programs
from m2_examples import BANKS


class Toolchain(unittest.TestCase):
    def test_examples_and_boot(self):
        expected = BANKS
        self.assertEqual(programs.banks(), expected)
        self.assertEqual(programs.COUNTS, (8, 1, 1))
        source = bytes.fromhex("A636 8110") + b"".join(
            struct.pack(f">{len(bank)}H", *bank).ljust(128, b"\xff") for bank in expected)
        self.assertEqual(len(source), 388)
        self.assertEqual(isa.image(programs.banks(), programs.COUNTS), source)
        inverted = bytes(255 - b for b in source)
        self.assertEqual(isa.boot(programs.banks(), programs.COUNTS),
                         source + inverted + bytes.fromhex("5AD0"))
        self.assertEqual(isa.image(((0,) * 64, (0,), (0,)), (1, 2, 8))[:4],
                         bytes.fromhex("A636 1280"))

    def test_rate_plan(self):
        self.assertEqual(len(programs.rate_spi()), 23)
        for hz, setting, ticks in ((100000, 290, 38723), (500000, 50, 7763),
                                    (837000, 26, 4667), (1000000, 20, 3893)):
            self.assertEqual(programs.spi_setting(hz, 8), setting)
            self.assertEqual(programs.spi_ticks(setting, 8), ticks)
        self.assertEqual(programs.spi_ticks(497, 8), 65426)
        self.assertEqual(programs.spi_ticks(511, 1), 8880)
        for hz, count in ((59056, 8), (57580, 1), (0, 1), (True, 1), (500000, 0)):
            with self.assertRaises(ValueError):
                programs.spi_setting(hz, count)
        good = 0
        for n in range(1, 9):
            for k in range(512):
                try:
                    duration = programs.spi_ticks(k, n)
                except ValueError:
                    self.assertTrue(n == 8 and k >= 498)
                else:
                    self.assertLess(duration, 65536)
                    good += 1
        self.assertEqual(good, 4082)

    def test_round_trip(self):
        # Counts by high nibble from field cardinalities, before lane checks.
        counts = [0] * 16
        for word in range(65536):
            try:
                row = isa.decode(word)
            except ValueError:
                continue
            self.assertEqual(isa.encode(*row), word)
            counts[word >> 12] += 1
        self.assertEqual(counts, [1] + [7*512]*5 + [
            4096, 256, 15*64, 64, 1, 5*64, 8+4*256, 4*4, (26+80)*8, 25*64])

    def test_labels_and_lane_limits(self):
        self.assertEqual(isa.assemble(["bit:", ("SEND", 2, 0, 21), ("LOOP", 8, "bit"),
                                       ("JMP", "end"), "end:", ("HALT",)], "A"),
                         (0x2414, 0x8700, 0xb103, 0))
        for rows in ([], [("HALT",)]*65, [("JMP", "missing")],
                     ["a:", "a:", ("HALT",)], [("JMP", "end"), "end:"],
                     [("JMP", 1)], [("LOOP", 2, 0)], [("HALT",)]*63 + [("CALL", 0)]):
            with self.assertRaises(ValueError, msg=str(rows)):
                isa.assemble(rows, "A")
        for lane, row in (("D", ("HALT",)), ("A", ("TAKE", 2, 0, 1)),
                          ("B", ("SEND", 2, 1, 1)), ("C", ("CAP", 0, 1, 1, 1, 1)),
                          ("B", ("MODE", 5, "OD")), ("C", ("MASK", 0, 2, 2, 1)),
                          ("C", ("MASK", 1, 4, 4, 1))):
            with self.assertRaises(ValueError, msg=str(row)):
                isa.assemble([row], lane)

    def test_unencodable(self):
        for row in (("HALT", 1), ("BYTE",), ("BYTE", True), ("BYTE", 256),
                    ("SEND", 0, 0, 0), ("WAIT", 1, 1, 257), ("DELAY", 4097),
                    ("CAP", 0, 1, 3, 0, 1), ("CAP", 0, 1, 0, 0, 17),
                    ("LOOP", 1, 0), ("MASK", 1, 4, 2, 1), ("MODE", 3, "PP"),
                    ("MODE", "3", "OD"), ("TAKE2",)):
            with self.assertRaises(ValueError, msg=str(row)):
                isa.encode(*row)
        self.assertEqual(isa.assemble([("DLYREG",)]), (0xc0d0,))
        for w in (-1, True, 65536, 0xffff, 0xc0cf, 0xc0d1):
            with self.assertRaises(ValueError):
                isa.decode(w)
        for bank in ((), (0,)*65, (False,), (-1,), (65536,)):
            with self.assertRaises(ValueError):
                isa.image((bank, (0,), (0,)), (1, 1, 1))
        for counts in ((1, 1), (1, 1, 1, 0), (0, 1, 1), (1, 9, 1), (1, 1, True)):
            with self.assertRaises(ValueError):
                isa.image(programs.banks(), counts)
        with self.assertRaises(ValueError):
            isa.image(programs.banks()[:2], (1, 1, 1))


if __name__ == "__main__":
    unittest.main()
