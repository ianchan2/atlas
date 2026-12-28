# SPDX-License-Identifier: Apache-2.0
"""Standalone A626 host checks. Literal wire vectors come from link_tb.sv."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.host import Host, Reply, Result, command, decode, valid_command

UNKNOWN = Result("unknown", None, None, None)


class HostTest(unittest.TestCase):
    def test_wire_vectors(self):
        h = Host()
        self.assertEqual(command(), 0x0201)
        self.assertEqual(h.send(2, push=0x55, pop=True), 0xb0ab)
        self.assertEqual(h.receive(0x0d54, 1),
                         Result("accepted", True, True, Reply(0, True, True, False, 0xaa)))
        self.assertEqual(h.send(1, push=0), 0x6201)
        self.assertEqual(h.receive(0x3000, 1),
                         Result("refused", False, False, Reply(1, False, False, False, 0)))
        self.assertEqual(h.phase, 0)
        self.assertEqual(h.send(0, pop=True), 0x1001)
        self.assertEqual(h.receive(0x1608, 1),
                         Result("accepted", False, True, Reply(0, False, True, True, 4)))
        self.assertEqual(h.send(2, push=0x56, pop=True), 0xb0ad)
        self.assertEqual(h.receive(0x2800, 1)[:3], ("partial", True, False))
        h.send(2, push=0x55, pop=True)
        self.assertEqual(h.receive(0x1608, 1)[:3], ("partial", False, True))

    def test_single_bit_faults_and_parity_limit(self):
        commands = {command(lane, push=value, pop=pop) for lane in range(3)
                    for value in [None] + list(range(256)) for pop in (False, True)}
        self.assertEqual(len(commands), 3 * 257 * 2)
        for word in commands:
            self.assertTrue(valid_command(word))
            for i in range(16):
                self.assertFalse(valid_command(word ^ (1 << i)))
        for i in range(16):
            h = Host()
            h.send(2, push=0x55, pop=True)
            self.assertEqual(h.receive(0x0d54 ^ (1 << i), 1), UNKNOWN)
            self.assertEqual(h.phase, 0)
            with self.assertRaises(RuntimeError):
                h.send(2, push=0x55, pop=True)
        self.assertTrue(valid_command(0xb0ab ^ 6))  # 55 -> 56 escapes
        self.assertEqual(decode(0x0d54 ^ 6).data, 0xa9)

    def test_invalid_inputs(self):
        for word in (0xf2ab, 0xbcab, 0xb2aa, -1, 65536, True):
            self.assertFalse(valid_command(word))
        for word in (0x5000, 0x1001, 0x1002, 0x1200, -1, 65536, False, None):
            with self.assertRaises(ValueError):
                decode(word)
        for kwargs in (dict(lane=3), dict(lane=True), dict(push=True), dict(push=256),
                       dict(push=-1), dict(pop=1)):
            with self.assertRaises(ValueError):
                command(**kwargs)
        h = Host()
        with self.assertRaises(ValueError):
            h.send(0)
        with self.assertRaises(RuntimeError):
            h.receive(0, 1)

    def test_missing_receipt_and_same_session_probe(self):
        for ack in (None, 0, 2, "1"):
            h = Host()
            h.send(2, push=0x55, pop=True)
            self.assertEqual(h.receive(0x0d54, ack), UNKNOWN)
            self.assertEqual(h.probe(same_session=True), 0x0201)
            self.assertEqual(h.receive(0x3d54, 1),
                             Result("accepted", True, True, Reply(1, True, True, False, 0xaa)))
            self.assertEqual(h.phase, 1)
            h.send(1, push=0)
            self.assertEqual(h.receive(None, None), UNKNOWN)
            h.probe(same_session=True)
            # Phase stayed at 1. Discard the old operation's perfectly valid cache.
            self.assertEqual(h.receive(0x3d54, 1), Result("not_committed", False, False, None))
            self.assertEqual(h.phase, 1)

    def test_refusal_from_probe_and_lost_session(self):
        h = Host()
        h.send(1, push=0)
        self.assertEqual(h.receive(None, None), UNKNOWN)
        h.probe(same_session=True)
        self.assertEqual(h.receive(0x3000, 1).status, "refused")
        h.send(0, pop=True)
        self.assertEqual(h.lost_session(), UNKNOWN)
        with self.assertRaises(RuntimeError):
            h.receive(0x2608, 1)
        with self.assertRaises(RuntimeError):
            h.probe(same_session=True)
        with self.assertRaises(RuntimeError):
            h.send(0, pop=True)

    def test_bad_phase_and_failed_probe(self):
        h = Host()
        h.send(2, push=0x55)
        self.assertEqual(h.receive(0x3d54, 1), UNKNOWN)
        with self.assertRaises(RuntimeError):
            h.send(2, push=0x55)
        h = Host()
        h.send(2, push=0x55)
        h.receive(None, None)
        h.probe(same_session=True)
        self.assertEqual(h.receive(0x3d54, 0), UNKNOWN)
        with self.assertRaises(RuntimeError):
            h.probe(same_session=False)
        with self.assertRaises(RuntimeError):
            h.send(2, push=0x55)


if __name__ == "__main__":
    unittest.main()
