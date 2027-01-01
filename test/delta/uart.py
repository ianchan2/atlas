"""Independent pin-only 8N1 decoder. One UO, OE, DATA triple per 60 MHz tick."""

# Lane to (TX output bit, active-low driver enable on open-drain pad, bit ticks).
PORTS = {"A": (1, 0, 3125), "B": (4, 4, 3000), "C": (6, 6, 2500),
         "D": (7, 2, 3750), "E": (5, 1, 2400)}


def _bit(column, bit):
    return column.translate(bytes((x >> bit) & 1 for x in range(256)))


def _steady(line, start, end, level, name):
    bad = line.find(1 - level, start, end)
    if bad >= 0:
        raise ValueError(f"{name} tick {bad}: expected {level}")


def check(trace, packets, first):
    """Check three bytes per lane, including all idle ticks and the final release.

    first gives the zero-based start-bit ticks. Include at least one tick before
    and after transmission. Gaps count ticks from stop end to the next start.
    UO0 and UIO3/5 are outside this decoder's scope.
    """
    trace = bytes(trace)
    if len(trace) % 3 or set(packets) != set(PORTS) or set(first) != set(PORTS):
        raise ValueError("expected complete pin triples and lanes A through E")
    uo, oe, data = (trace[i::3] for i in range(3))
    n = len(uo)
    for column, name, bits in [(uo, "UO", (2, 3)), (oe, "OE", (7,)),
                               (data, "DATA", (0, 1, 2, 4, 6, 7))]:
        for bit in bits:
            _steady(_bit(column, bit), 0, n, 0, f"{name}{bit}")
    result = {}
    for lane, (out, pad, width) in PORTS.items():
        tx, en = _bit(uo, out), _bit(oe, pad)
        starts, gaps, decoded = [], [], bytearray()
        end = 0
        for _ in range(3):
            start = tx.find(0, end)
            if start < 1 or start + 10 * width >= n:
                raise ValueError(f"{lane} missing or truncated frame at {start}")
            if not starts and start != first[lane]:
                raise ValueError(f"{lane} first start {start}, expected {first[lane]}")
            if starts:
                gaps.append(start - end)
                if not 1 <= gaps[-1] <= 30:
                    raise ValueError(f"{lane} idle gap {gaps[-1]} at {end}")
            starts.append(start)
            _steady(en, end, start - 1, 0, f"{lane} idle OE")
            end = start + 10 * width
            _steady(en, start - 1, end, 1, f"{lane} active OE")
            # Sample the data from TX, then check every tick of every cell.
            bits = [tx[start + i * width + width // 2] for i in range(1, 9)]
            for i, level in enumerate([0, *bits, 1]):
                t = start + i * width
                _steady(tx, t, t + width, level, f"{lane} cell {i}")
            decoded.append(sum(b << i for i, b in enumerate(bits)))
        _steady(tx, end, n, 1, f"{lane} idle TX")
        _steady(en, end, n, 0, f"{lane} idle OE")
        if decoded != bytes(packets[lane]):
            raise ValueError(f"{lane} payload {decoded.hex()}, expected {bytes(packets[lane]).hex()}")
        result[lane] = dict(hex=decoded.hex(), starts=starts, gaps=gaps)
    return result


if __name__ == "__main__":
    # Synthetic wires only. Drive the ignored bits throughout.
    raw = bytearray(b"\xf3\x28\x28" * 113000)
    first = dict(A=20, B=22, C=30, D=38, E=40)
    packets = {k: bytes([0x55, 0xff, i]) for i, k in enumerate(PORTS)}
    for k, (out, pad, w) in PORTS.items():
        t = first[k]
        for byte, pause in zip(packets[k], (1, 30, 0)):
            raw[3 * (t - 1) + 1] |= 1 << pad
            for j in range(10 * w):
                if j < 9 * w and not (byte << 1) & (1 << (j // w)):
                    raw[3 * (t + j)] &= ~(1 << out)
                raw[3 * (t + j) + 1] |= 1 << pad
            t += 10 * w + pause
    good = check(raw, packets, first)
    if any(r["gaps"] != [1, 30] for r in good.values()):
        raise RuntimeError("gap measurement")
    print(good)
    for label, tick, length, column, bit, reason in [
        ("OE dropout during low TX", 21, 1, 1, 0, "A active OE"),
        ("valid different byte", 3022, 3000, 0, 4, "B payload"),
        ("one tick late edge", 2530, 1, 0, 6, "C cell 1"),
    ]:
        bad = raw.copy()
        for t in range(tick, tick + length):
            bad[3 * t + column] ^= 1 << bit
        try:
            check(bad, packets, first)
        except ValueError as exc:
            if reason not in str(exc):
                raise
            print(label, "rejected:", exc)
        else:
            raise RuntimeError("accepted " + label)
