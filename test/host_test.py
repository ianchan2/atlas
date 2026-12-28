# SPDX-License-Identifier: Apache-2.0
"""Standalone A636 host checks, including the ordinary link_tb.sv vectors."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.host import (Echo, Host, Reply, Result, command, configure, decode,
                        decode_echo, valid_command)

UNKNOWN = Result("unknown", None, None, None)


class HostTest(unittest.TestCase):
    def test_image_guard(self):
        from tools import programs, isa
        code = (programs.rate_spi(),) + programs.banks()[1:]
        image = isa.image(code, programs.COUNTS)
        for bad in (image[:-1], b"\xa6\x26" + image[2:], image[:2] + b"\x09\x10" + image[4:]):
            with self.assertRaises(ValueError):
                Host.from_image(bad)
        h = Host.from_image(image)
        with self.assertRaises(RuntimeError):
            h.send(0, push=0)
        h.configure(0, 29)
        h.receive(0, 1)
        h.probe(same_session=True)
        self.assertEqual(h.receive(0x203b, 1).status, "configured")
        self.assertEqual(h.send(0, push=0), command(0, push=0))
        fresh = Host.from_image(image)
        self.assertEqual(fresh.send(1, push=0), command(1, push=0))

    def test_config_encoding(self):
        for lane, setting, word, echo in ((0, 0, 0x0801, 0x2001),
                                          (1, 256, 0x4c01, 0x2601),
                                          (2, 511, 0x8dff, 0x2bff)):
            self.assertEqual(configure(lane, setting), word)
            self.assertEqual(decode_echo(echo), Echo(1, lane, setting))
            with self.assertRaises(ValueError):
                decode(echo)
        for lane in range(3):
            for setting in range(512):
                word = configure(lane, setting)
                self.assertTrue(valid_command(word))
                self.assertEqual(word >> 11, (lane << 3) | 1)
                self.assertEqual((word >> 10) & 1, setting >> 8)
                self.assertEqual((word >> 1) & 255, setting & 255)
                for bit in range(16):
                    self.assertFalse(valid_command(word ^ (1 << bit)))
        for args in ((True, 0), (3, 0), (0, -1), (0, 512), (1, False)):
            with self.assertRaises(ValueError):
                configure(*args)
        for word in (0x0000, 0x1c01, 0x4001, 0x2000, None):
            with self.assertRaises(ValueError):
                decode_echo(word)

    def test_config_must_verify(self):
        h = Host()
        self.assertEqual(h.configure(0, 29), 0x083b)
        self.assertEqual(h.receive(0, 1).status, "verify")
        self.assertEqual(h.phase, 0)
        with self.assertRaises(RuntimeError):
            h.send(2, push=1)
        with self.assertRaises(RuntimeError):
            h.configure(0, 29)
        self.assertEqual(h.probe(same_session=True), 0x0201)
        self.assertEqual(h.receive(0x203b, 1),
                         Result("configured", False, False, Echo(1, 0, 29)))
        # The previous identical echo is valid on the direct response only.
        h.configure(0, 29)
        self.assertEqual(h.receive(0x203b, 1).status, "verify")
        h.probe(same_session=True)
        self.assertEqual(h.receive(0x103b, 1).status, "configured")
        h.send(1, push=0)
        self.assertEqual(h.receive(0x1800, 1).status, "accepted")

    def test_stale_or_wrong_config_locks(self):
        # All words have even parity. Reject old phase, lane B, setting 30,
        # or an ordinary status instead of the tagged echo.
        for wrong in (0x103b, 0x343b, 0x203d, 0x3000):
            h = Host()
            h.configure(0, 29)
            h.receive(0, 1)
            h.probe(same_session=True)
            self.assertEqual(h.receive(None, None), UNKNOWN)
            h.probe(same_session=True)
            self.assertEqual(h.receive(wrong, 1), UNKNOWN)
            with self.assertRaises(RuntimeError):
                h.probe(same_session=True)
            with self.assertRaises(RuntimeError):
                h.send(0, push=0)
        h = Host()
        h.send(0, push=0)
        self.assertEqual(h.receive(0x103b, 1), UNKNOWN)

    def test_config_loss_or_busy(self):
        for ack in (0, None):
            h = Host()
            h.configure(2, 511)
            self.assertEqual(h.receive(0, ack), UNKNOWN)
            h.probe(same_session=True)
            self.assertEqual(h.receive(0, 1).status, "not_committed")
            self.assertEqual(h.phase, 0)
            h.configure(1, 256)
            h.receive(None, ack)
            h.probe(same_session=True)
            self.assertEqual(h.receive(0x2601, 1).status, "configured")
            # A dropped ordinary operation can see the previous tagged cache.
            h.send(1, pop=True)
            h.receive(None, None)
            h.probe(same_session=True)
            self.assertEqual(h.receive(0x2601, 1).status, "not_committed")
            h.configure(1, 1)
            h.receive(0x2601, 1)
            with self.assertRaises(RuntimeError):
                h.probe(same_session=False)
            with self.assertRaises(RuntimeError):
                h.configure(2, 0)

    def test_echo_corruption(self):
        for bit in range(16):
            h = Host()
            h.configure(0, 29)
            self.assertEqual(h.receive(1 << bit, 1), UNKNOWN)
            h.probe(same_session=True)
            self.assertEqual(h.receive(0x203b ^ (1 << bit), 1), UNKNOWN)
            with self.assertRaises(RuntimeError):
                h.send(0, push=1)
            h.probe(same_session=True)
            self.assertEqual(h.receive(0x203b, 1).status, "configured")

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
