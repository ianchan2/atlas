"""Software only. Run from the repository root with python3 -IB test/test_first_program.py."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "breadth")]
import atlas_asm as asm
import atlas_host as host
import firmware
from first_program import predict, save_boot


def example(chapter):
    text = (ROOT / "docs" / chapter).read_text(encoding="utf-8")
    return text.split("```asm\n", 1)[1].split("```", 1)[0]


PULSE = example("pulse.md")
CAPTURE = example("lanes.md")
WIDE = dict(wide=True)
JOB = dict(tx=b"\xaa", rx=b"\xaa", ticks=16)


class FirstProgram(unittest.TestCase):
    def test_capture_selectors(self):
        # UI3 rises at input index 254. First issue at +2 and UI sync
        # latency of two clocks put the match at START + 258 (0x0102).
        job = dict(tx=bytes(3), ticks=280, input=[(0, 0), (254, 1)])
        high = dict(job, rx=bytes([1, 2, 1]))
        low = dict(job, rx=bytes([0, 2, 1]))
        image = asm.assemble(CAPTURE)
        for trial in (high, low):
            with self.assertRaisesRegex(ValueError, r"A\[0\] CAP needs UI3.*0 and 1"):
                predict(WIDE, trial, image)
        same = asm.assemble(CAPTURE.replace("HIGH DATA", "HIGH CLOCK"))
        self.assertEqual(predict(WIDE, high, same), (b"\1" * 280, bytes(280), bytes(280)))
        with self.assertRaisesRegex(ValueError, "result"):
            predict(WIDE, low, same)
        with self.assertRaisesRegex(ValueError, "poll timeout"):
            predict(WIDE, dict(high, ticks=1040, input=[(0, 0)]), same)

    def test_capture_scope(self):
        # Check the rest of bank A, even beyond a HALT and padding.
        for operands in ("0 HIGH 1 LEVEL", "1 LOW 0 EDGE", "1 HIGH 1 EDGE",
                         "UIO0 HIGH UIO0 LEVEL"):
            extra = f".page 3\nCAP {operands} 1\nHALT\n"
            image = asm.assemble(PULSE.replace(".lane B", extra + ".lane B"))
            with self.assertRaisesRegex(ValueError, r"A\[192\] CAP needs UI3"):
                predict(WIDE, JOB, image)
        # A different lane can use its own selectors without affecting A.
        other = PULSE.replace(".lane B", ".lane B\nCAP UIO4 HIGH UIO4 LEVEL 1")
        self.assertEqual(predict(WIDE, JOB, asm.assemble(other)),
                         predict(WIDE, JOB, asm.assemble(PULSE)))

    def test_pulse_edits(self):
        slip = PULSE.replace("HIGH 9", "HIGH 10")
        with self.assertRaisesRegex(ValueError, "finish at 15 misses deadline 14"):
            asm.assemble(slip)
        for source, width, tag in ((PULSE, 9, "0218"),
                                   (slip.replace("deadline 14", "deadline 15"), 10, "23f7")):
            image, report = asm.compile_source(source)
            self.assertEqual(report["banks"]["A"]["entries"][0]["exact_ticks"], width + 5)
            self.assertEqual(host.boot_stream(image)[-2:].hex(), tag)
            for label in (b"\xaa", b"\xa5"):
                _, pulse, _ = predict(WIDE, dict(JOB, tx=label, rx=label), image)
                self.assertEqual(pulse, b"\1" * width + bytes(16 - width))
            with self.assertRaisesRegex(ValueError, "result"):
                predict(WIDE, dict(JOB, rx=b"\xa5"), image)

    def test_boot_file(self):
        image = asm.assemble(PULSE)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pulse.boot"
            boot = save_boot(image, path)
            self.assertEqual((len(image), len(boot)), (3078, 6158))
            self.assertEqual(boot, image + bytes(255 - b for b in image) + bytes.fromhex("0218"))
            with self.assertRaises(FileExistsError):
                save_boot(asm.assemble(CAPTURE), path)
            self.assertEqual(path.read_bytes(), boot)
            with patch.object(Path, "read_bytes", return_value=boot[:-1] + b"\0"):
                with self.assertRaisesRegex(OSError, "verification failed"):
                    save_boot(image, Path(tmp) / "bad.boot")
            with self.assertRaisesRegex(ValueError, "assembler image"):
                predict(WIDE, JOB, boot)

    def test_constructed_replies(self):
        push, pop = host.transaction("A", tx=0xAA), host.transaction("A", pop=True)
        self.assertEqual((push.pack(), pop.pack()), (0x04155, 0x02001))
        for reply, byte in ((0x6D54, 0xAA), (0x4C02, 1)):
            session = host.Session()
            sent = session.receive(push, 0x2800, 1)
            self.assertTrue(sent.accepted and sent.tx_granted)
            got = session.receive(pop, reply, 1)
            self.assertTrue(got.accepted and got.rx_granted and not got.error)
            self.assertEqual(got.byte, byte)

    def test_existing_trials(self):
        cards = firmware.programs()
        cards.extend(firmware.programs(sorted((ROOT / "examples/packets").glob("*.py"))))
        for card in cards:
            with self.subTest(program=card["name"]):
                _, image = firmware.image({"A": card})
                for trial in card["trials"]:
                    self.assertEqual(predict(card, trial, image), firmware.predict(card, trial, image))


if __name__ == "__main__":
    unittest.main()
