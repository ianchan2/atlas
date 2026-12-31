"""Small instruction accounting check for the ID exchange. No hardware models."""
import hashlib
from pathlib import Path
import struct
import sys

if not __debug__:
    raise SystemExit("Enable assertions")
root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(root / "tools"))
import atlas_asm as asm
import atlas_host as host
six = (root / "examples/extensions/mixed/six.asm").read_text()
joy = Path(__file__).with_name("joy.asm").read_text()
orig = asm.assemble(six)
new, listing = asm.compile_source(six[:six.index(".lane B")] + joy + six[six.index(".lane C"):])
bank = host.extract_bank("B", orig, new)
assert orig[:518] == new[:518] and orig[1030:] == new[1030:]
assert new[:6].hex() == "6ad811111200"
assert asm.assemble(asm.disassemble(new)) == new
words = struct.unpack(">256H", bank)
print(listing["banks"]["B"]["used"], "words", hashlib.sha256(bank).hexdigest())

def examine(cmd, payload, stop=112):
    """Time origin at the first matched sample. Outputs relative to that match."""
    widths = [112 if cmd >> j & 1 else 338 for j in reversed(range(8))] + [stop]
    pc = t = loop = tx = x = rx = 0
    last = 1
    edges, tests = [], []
    for _ in range(200):
        op, *a = asm.decode(words[pc])
        pc += 1
        n = 1
        if op in ("WAIT", "TEST", "PIN", "SEND"):
            pin, value, n = a
            assert pin == 3
            if op == "WAIT":
                assert t == 0 and value == 0 and n == 256
                n = 1  # First match at t=0
            elif op == "TEST":
                tests.append(t)
                if (t % 450 >= widths[t // 450]) != value:
                    return 2, t, edges, tests
            else:
                if op == "SEND":
                    assert value == 0
                    value, tx = tx >> 7, tx << 1 & 255
                if value != last:
                    edges.append(t)
                    last = value
        elif op == "LOOP":
            loop = (loop or a[0]) - 1
            if loop:
                pc, n = a[1], 2
        elif op == "DELAY":
            n, = a
        elif op == "BYTE":
            tx, = a
        elif op == "PAYLOAD":
            tx = payload
        elif op == "X_PAYLOAD":
            x = payload
        elif op == "RX_X":
            rx = x
        elif op == "HALT":
            assert last == 1
            return rx, t, edges, tests
        else:
            raise AssertionError(op)
        t += n
    raise AssertionError("missing terminal")

for status in range(256):
    value, t, edges, tests = examine(0, status)
    assert tests == [450*i+j for i in range(9) for j in (56,225,393)]
    assert (value, t) == (status, 13050)
    bits = f"0000100100000000{status:08b}1"
    starts = [4050 + 360*i for i in range(len(bits))]
    assert edges[::2] == starts
    assert edges[1::2] == [s + (90 if bit == "1" else 270) for s, bit in zip(starts, bits)]
for cmd in range(1, 256):
    assert examine(cmd, 3)[:3] == (2, 450*(8-cmd.bit_length()) + 225, [])
for stop, sample in [(0, 56), (338, 225)]:
    assert examine(0, 3, stop)[:3] == (2, 3600 + sample, [])
print("Word model passed 256 status bytes, 255 non-ID opcodes and two damaged stops.")
