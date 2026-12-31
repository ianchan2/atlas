"""Instruction predictions for the first lane A answer. Run with python3 -IB."""
from pathlib import Path
import sys, json
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parents[2]))
import fixture

_, (image, report) = fixture.join({"A": (here/"A.asm").read_text()})
program = report["banks"]["A"]["rows"]


def crc(data):
    # Direct polynomial division, independent of the lane's bit updates.
    n = int.from_bytes(data, "big") << 8
    while n > 255:
        n ^= 0x107 << (n.bit_length() - 9)
    return n


def predict(data, period, bad, receipt):
    # Time relative to the synchronized trigger. A's first word issues at +4.
    pc = rx = x = reg = tx = 0
    t = 4
    ret = None
    changes = []

    def wire(t):
        i, pos = divmod(t - 64, 12 * period)
        if not 0 <= i < len(data):
            return 1
        k = pos // period
        if 1 <= k <= 8:
            return (data[i] >> (k-1)) & 1
        return int(k > 0 and not (k == 9 and i == bad))

    for _ in range(512):
        row = program[pc]
        op, args = row["op"], row["operands"]
        pc += 1
        dt = row["ticks_min"]
        if op == "HALT":
            return changes, receipt, t+2
        elif op == "PSTORE":
            assert args == (0,)
            return changes, x, t+2
        elif op == "PLOAD":
            assert args == (0,)
            x = receipt
        elif op == "CALL":
            assert ret is None
            ret, pc, dt = pc, args[0], 2
        elif op == "RET":
            assert ret is not None
            pc, ret, dt = ret, None, 2
        elif op in ("JMP", "J1", "JXZ"):
            if {"JMP": 1, "J1": rx & 1, "JXZ": x == 0}[op]:
                pc, dt = args[0], 2
        elif op == "WAIT":
            assert args[:2] == (1, 0)
            while wire(t):
                t += 1
                dt += 1
                assert dt <= args[2]*64
            dt = 1
        elif op == "TAKE":
            assert args[0] == 1
            rx = ((rx >> 1) | wire(t) << 7) if args[1] else ((rx << 1) & 255) | wire(t)
        elif op in ("PIN", "SEND"):
            assert args[0] == 3
            if op == "PIN":
                bit = args[1]
            else:
                assert args[1] == 1
                bit, tx = tx & 1, tx >> 1
            changes.append((t+2, bit))
        elif op == "X_RX": x = rx
        elif op == "RX_X": rx = x
        elif op == "TX_X": tx = x
        elif op == "ADDI": x = (x + args[0]) & 255
        elif op == "XORI": x ^= args[0]
        elif op == "ANDI": x &= args[0]
        elif op == "X_XOR_RX": x ^= rx
        elif op == "X_CRC_LO": x = reg
        elif op == "RESET_CODEC": reg = 0
        elif op == "CRC8":
            fb = ((reg >> 7) ^ (x >> args[0])) & 1
            reg = ((reg << 1) & 255) ^ (7 * fb)
        else:
            assert op == "DELAY"
        t += dt
    raise AssertionError("unterminated prediction")


def check(data, period, bad, last):
    steps, stored, terminal = predict(data, period, bad, last)
    reply = []
    new = last
    if (bad == -1 and 1 <= data[0] <= 4 and len(data) == 3 + data[0]
            and data[-2] in (0, 1) and crc(data[:-1]) == data[-1]):
        if last >> 7 != data[-2]:
            new = (data[-2] << 7) | ((last ^ data[-1]) & 127)
        reply = [new, crc(bytes([new]))]
    expected = []
    for j, value in enumerate(reply):
        start = 64 + 12 * period * (len(data)-1) + 374 + 352 * j
        bits = [0, *[(value >> i) & 1 for i in range(8)], 1]
        expected.extend((start + k*32, bit) for k, bit in enumerate(bits))
    assert steps == expected and stored == new and terminal < 4608, (data, steps, expected)
    return stored, bytes(reply).hex() or "-", terminal


if __name__ == "__main__":
    assert crc(b"123456789") == 0xf4
    last = 0
    for row in json.loads((here/"vectors.json").read_bytes()):
        last, reply, end = check(bytes.fromhex(row["wire_hex"]), row["bit_ticks"],
                                 row["bad_stop_byte"], last)
        print(row["id"], reply, end)
    count = 0
    for n in range(1,5):
        for period in (31,32,33):
            for seq in (0,1):
                payload = bytes([n, *[0x00,0xff,0x55,0xaa][:n], seq])
                request = payload + bytes([crc(payload)])
                for old in (0x29,0xa9):
                    for bad in range(-1,len(request)):
                        check(request, period, bad, old)
                        count += 1
                    check(payload + bytes([crc(payload)^128]), period, -1, old)
                    count += 1
    print(count, "extra programmer-side predictions")
