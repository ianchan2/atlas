"""Synthetic controls and mutations of sampled replies. Usage: python3 -IB test_monitor.py"""
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from monitor import SLOT, check, crc

VECTORS = json.loads((HERE / "vectors.json").read_text())
# A literal transcript oracle, independent of the monitor at run time.
REPLIES = "dc1a dc1a - dc1a - 2fcd 2fcd - - - - - ba2f - 6229 be33 be33 7057".split()


def send(words, pos, data, period, gap, mask, bad=-1):
    for j, b in enumerate(data):
        for bit in "0" + format(b, "08b")[::-1] + str(int(j != bad)) + "1" * gap:
            if bit == "0":
                for i in range(pos, pos + period):
                    words[i] ^= mask
            pos += period


def trace(slot, latency=401, reply=None, rate=32):
    v = VECTORS[slot]
    data = bytes.fromhex(v["wire_hex"])
    stim = [0x7F4FF] * 24 + [0x7FCFF] * (SLOT - 24)
    pins = [0xF20000] * SLOT
    send(stim, 64, data, v["bit_ticks"], 2, 0x1000, v["bad_stop_byte"])
    out = REPLIES[slot] if reply is None else reply
    if out != "-":
        at = 64 + 12 * (len(data) - 1) * v["bit_ticks"] + latency
        send(pins, at, bytes.fromhex(out), rate, 1, 0x100)
    return stim, pins


class Controls(unittest.TestCase):
    def setUp(self):
        self.stim, self.pins = [], []
        for j in range(len(VECTORS)):
            s, p = trace(j, latency=(340, 480)[j % 2])
            self.stim.extend(s)
            self.pins.extend(p)

    def test_known(self):
        self.assertEqual(crc(b"123456789"), 0xF4)
        rows = check(VECTORS, self.stim, self.pins)
        self.assertEqual([r["decision"][0] if r["decision"] != "reject" else "-"
                          for r in rows], list("nr-r-nr-----n-nnrn"))
        self.assertEqual([r["retry_of"] for r in rows if r["retry_of"]], ["a", "f"])
        self.assertEqual([r["rejection"] for r in rows if r["rejection"]],
                         "crc crc length length sequence stop stop crc".split())
        self.assertEqual([r["latency"] for r in rows[:2]], [340, 480])
        # Non-A toggles and released data cannot serve as evidence of a failure.
        check(VECTORS, [s ^ 0xA0FE for s in self.stim],
              [p ^ 0x20AE20 ^ int(not (p & 256)) for p in self.pins])

    def test_bad_replies(self):
        for slot, change in [(0, dict(latency=339)), (1, dict(latency=481)),
                             (0, dict(reply="-")), (1, dict(reply="-")),
                             (2, dict(reply="dc1a")), (5, dict(reply="dc1a")),
                             (3, dict(reply="dc1b")), (1, dict(rate=33))]:
            with self.subTest(slot=slot, change=change):
                altered = self.pins[:]
                altered[slot*SLOT:(slot+1)*SLOT] = trace(slot, **change)[1]
                with self.assertRaisesRegex(AssertionError, "^" + VECTORS[slot]["id"] + " tick"):
                    check(VECTORS, self.stim, altered)

    def test_glitches(self):
        for words, ix, mask in [(self.stim, 5, 0x800), (self.stim, 300, 0x1000),
                                (self.stim, 40, 0x400), (self.stim, 39, 1),
                                (self.pins, 5, 0x40000), (self.pins, 1520, 1),
                                (self.pins, 1540, 0x100), (self.pins, SLOT-1, 0x100)]:
            with self.subTest(ix=ix, mask=mask):
                words[ix] ^= mask
                with self.assertRaisesRegex(AssertionError, f"^a tick {ix},"):
                    check(VECTORS, self.stim, self.pins)
                words[ix] ^= mask

    def test_fake_retry(self):
        # d has the same sequence and emits the same bytes as b, but changed data.
        s, p = trace(3)
        with self.assertRaisesRegex(AssertionError, "missing exact retry"):
            check([VECTORS[0], VECTORS[3]], self.stim[:SLOT] + s, self.pins[:SLOT] + p)


    def test_recorded_replies(self):
        # Inject a wrong reply with a correct CRC into each recorded probe.
        from case import PROBES, STORES, schedule
        import gzip
        answers = gzip.decompress((HERE / 'capture/pins.hex.gz').read_bytes()).splitlines()
        b, starts = schedule()
        early = {'after-e':'f4c2', 'after-k':'49f8', 'after-l':'49f8'}
        lost = {'store-1-d':'db0f', 'store-3-o':'041c', 'store-5-a':'f3d7',
                'store-7-r':'744b', 'store-9-d':'b926', 'store-11-o':'6635'}
        for session, rows, faults in ((3, PROBES, early), (4, STORES, lost)):
            base = starts[session]
            end = base + len(rows)*SLOT
            pins = [int(word, 16) for word in answers[base:end]]
            stim = b.stim[base:end]
            check(rows, stim, pins)
            for label, stale in faults.items():
                slot = next(i for i, v in enumerate(rows) if v['id'] == label)
                self.assertEqual(crc(bytes.fromhex(stale)), 0)
                start = slot*SLOT
                changed = pins[:]
                first = next(t for t in range(start, start+SLOT) if pins[t] & 0x100)
                for t in range(first, first + 704):
                    changed[t] &= ~0x100
                send(changed, first, bytes.fromhex(stale), 32, 1, 0x100)
                with self.assertRaisesRegex(AssertionError, "^" + label + " tick"):
                    check(rows, stim, changed)


if __name__ == "__main__":
    unittest.main()
