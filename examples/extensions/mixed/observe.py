"""Decode package pins. No instruction model or internal chip signals."""
from hashlib import sha256

PORTS = 0xfeffff  # [23:16] UO except host, [15:8] UIO enables, [7:0] UIO data
LANES = dict(A=0x0e0101, B=0x101010, C=0x40c0c0, D=0x800404, E=0x200202, F=0x002828)
IDLE = 0xf20000
TIE = 16573


def crc8(x):
    """Long division, independent of the hardware recurrence."""
    r = x << 8
    for j in reversed(range(8)):
        if r & (256 << j):
            r ^= 0x107 << j
    return r


def pack(bits):
    return int("".join(str(x) for x in bits), 2)


def bits(x):
    return [int(v) for v in f"{x:08b}"]


def expected(count, windows):
    """An exact pin mask for every tick, including data under disabled drivers."""
    rows = [IDLE] * count

    def flip(mask, start, stop):
        assert first <= start < stop <= end
        for t in range(start, stop):
            rows[t] ^= mask

    for name, (first, base, end) in windows.items():
        edge = base + TIE
        # A changes its dedicated return only during SCK low. There are
        # 15 ticks of latency on the CRC path, five on subsequent shifts.
        spi_crc = 0xa5 if name == "one_bit" else 0x45
        changes = [edge] + [edge + j * 180 - 10 for j in range(1, 8)]
        changes.append(edge + 8 * 180 - 15 + 90 + 3)
        for j, bit in enumerate(bits(spi_crc)):
            if not bit:
                flip(1 << 17, changes[j], changes[j+1])

        # B only sinks low symbols. Never drive on bad framing or during swap.
        if name in ("control", "one_bit", "fast"):
            baud_ticks, answer = (90, 0x18) if name == "fast" else (180, 0x96)
            for j, bit in enumerate([0, *reversed(bits(answer)), 1]):
                if not bit:
                    flip(1 << 12, edge + j * baud_ticks, edge + (j+1) * baud_ticks)

        # C, including ACK handoffs and STOP.
        start = edge - 9 * 450 - 225
        slots = [*bits(0xa4), 1, *bits(0x39), 1, 0]
        flip(1 << 15, start - 135, start + 45)
        for j, bit in enumerate(slots):
            t = start + j * 450
            flip(1 << 14, t, t + 225)
            if not bit:
                flip(1 << 15, t + 45, t + (360 if j == 18 else 495))

        # D exposes the direction after the sample and a conditional branch.
        # E sends each bit and its complement, MSB first.
        origin = edge - 1685
        marks = [origin + j * 480 + (126 if v else 245) for j, v in enumerate(bits(0xa5))]
        for j, v in enumerate(bits(0xa5)):
            if not v:
                flip(1 << 23, marks[j], marks[j+1])
        for j, v in enumerate(bits(0x43)):
            lo = edge + (j - 4) * 360 + 180 * v
            flip(1 << 21, lo, lo + 180)

        # F presets the high clock before enabling and clears its latch one
        # tick after releasing. On MDIO the chip drives only zero header bits.
        start = edge - 48 * 90 - 45
        flip(1 << 3, start - 9, start)
        flip(1 << 11, start - 8, start + 64 * 90)
        for j in range(64):
            t = start + 90 * j
            flip(1 << 3, t + 45, t + 90)
        flip(1 << 3, start + 64 * 90, start + 64 * 90 + 1)
        for j, v in enumerate("01100000100010", start=32):
            if v == "0":
                t = start + j * 90
                flip(1 << 13, t + 15, t + 105)
    return rows


def check_pins(data, golden):
    for t, (obs, want) in enumerate(zip(data, golden)):
        if obs != want:
            bad = "".join(lane for lane, mask in LANES.items() if (obs ^ want) & mask)
            raise ValueError("pin discrepancy", bad, t, f"{obs:06x}", f"{want:06x}")


def decode(name, span, stim, data):
    first, base, end = span
    tick = base + TIE

    def ui(t, k):
        return stim[t] >> (8 + k) & 1

    def uo(t, k):
        return data[t] >> (16 + k) & 1

    def pin(t, k):
        word = data[t]
        return ((word | ~(word >> 8)) & stim[t]) >> k & 1

    def edges(fn, k, rising=1):
        return [t for t in range(first, end) if fn(t, k) == rising and fn(t-1, k) != rising]

    # Read SPI on rising SCK under low select. A one-bit change in the
    # command must change the reply within this same select.
    sample = [t for t in edges(ui, 4) if ui(t, 3) == 0]
    assert len(sample) == 16 and all(b - a == 180 for a, b in zip(sample, sample[1:]))
    mosi = pack(pin(t, 0) for t in sample)
    miso = pack(uo(t-1, 1) for t in sample)
    assert mosi & 255 == 0 and miso == 0xff00 | crc8(mosi >> 8)

    def read_uart(line, start, width, stop=1):
        frame = [line(start + j * width + width // 2) for j in range(10)]
        assert frame[0] == 0 and frame[-1] == stop
        return pack(reversed(frame[1:9]))

    uart = None
    if name not in ("quiet", "swap"):
        width = 90 if name == "fast" else 180
        rx = read_uart(lambda t: ui(t, 5), edges(ui, 5, 0)[0], width, int(name != "bad_stop"))
        assert rx == 0x69
        start = edges(pin, 4, 0)
        if name == "bad_stop":
            assert not start
            uart = "bad stop, silent"
        else:
            tx = read_uart(lambda t: pin(t, 4), start[0], width)
            assert start[0] == tick and tx == (crc8(rx) if name == "fast" else rx ^ 255)
            uart = f"{rx:02X}/{tx:02X} at {width} clocks/bit"

    scl = edges(pin, 6)
    assert len(scl) == 19 and scl[9] == tick
    sda = [pin(t, 7) for t in scl]
    assert (pack(sda[:8]), sda[8], pack(sda[9:17]), sda[17:]) == (0xa4, 0, 0x39, [0, 0])
    assert all(stim[t] & 128 == 0 and data[t] & 0x8000 == 0 for t in (scl[8], scl[17]))
    assert [t for t in edges(pin, 7, 0) if pin(t, 6)] == [scl[0] - 360]
    assert [t for t in edges(pin, 7) if pin(t, 6)] == [scl[-1] + 135]

    falls = edges(ui, 6, 0)
    direction = pack(pin(t, 2) for t in falls)
    assert len(falls) == 8 and direction == 0xa5
    assert all(uo(t+6, 7) == pin(t, 2) for t in falls)
    halves = [uo(tick - 1440 + 90 + 180*j, 5) for j in range(16)]
    assert all(a != b for a, b in zip(halves[::2], halves[1::2]))
    assert pack(halves[::2]) == 0x43

    mdc = edges(pin, 3)
    assert len(mdc) == 64 and mdc[48] == tick
    assert all(b - a == 90 for a, b in zip(mdc, mdc[1:]))
    word = [pin(t, 5) for t in mdc]
    assert word[:32] == [1]*32 and pack(word[32:36]) == 6
    assert pack(word[36:41]) == 1 and pack(word[41:46]) == 2
    assert word[46:48] == [1, 0] and pack(word[48:]) == 0xbeef
    assert all(not data[t] & 0x2000 for t in mdc[46:])

    changed = data[tick-1] ^ data[tick]
    lanes = "".join(lane for lane, mask in LANES.items() if changed & mask)
    assert lanes == {"control": "ABCDEF", "fast": "ABCDEF", "one_bit": "BCDEF"}.get(name, "ACDEF")
    result = dict(tick=tick, lanes=lanes, before=f"{data[tick-1]:06x}", after=f"{data[tick]:06x}",
                  spi=f"{mosi:04X}/{miso:04X}", uart=uart, scl=scl[9], mdc=mdc[48])
    if name == "control":
        result["decoded"] = dict(i2c=f"{pack(sda[:8]):02X}/{pack(sda[9:17]):02X}",
                                 quadrature=f"{direction:02X}", manchester=f"{pack(halves[::2]):02X}",
                                 mdio=f"{pack(word[48:]):04X}")
        # Inclusive offsets. First entry sets the level at -360. Subsequent
        # offsets toggle it. These are resolved digital wires, not OE bits.
        traces = {}
        for key, read, k in (("A UO1 MISO", uo, 1), ("B UIO4 TX", pin, 4),
                             ("C UIO6 SCL", pin, 6), ("D UO7 DIR", uo, 7),
                             ("E UO5 Manchester", uo, 5), ("F UIO3 MDC", pin, 3)):
            flips = [j for j in range(-359, 361) if read(tick+j, k) != read(tick+j-1, k)]
            assert 0 in flips
            traces[key] = dict(initial=read(tick-360, k), flips=flips)
        result["resolved_360_each_side"] = traces
    return result


def compare(windows, stim, data, a, b, allowed_inputs, mask):
    x, _, last = windows[a]
    y, _, stop = windows[b]
    n = last - x
    assert stop - y == n
    diffs = [stim[x+j] ^ stim[y+j] for j in range(n)]
    assert all((diff & ~allowed_inputs) == 0 for diff in diffs)
    if b == "bad_stop":
        assert diffs.count(1 << 13) == 180
    if b == "one_bit":
        assert diffs.count(1) == 180
    if b == "swap":
        assert all((stim[t] & 0x700) == 0x400 for t in range(x + 672, last))
        assert sum(bool(diff & 0x100) for diff in diffs) == 8226 * 2

    def stream(start):
        return b"".join((row & mask).to_bytes(3, "big") for row in data[start:start+n])

    control, experiment = stream(x), stream(y)
    assert control == experiment, (a, b, "isolation")
    return dict(pair=[a, b], starts=[x, y], ticks=n, mask=f"{mask:06x}",
                bytes=len(control), sha256=sha256(control).hexdigest())


def inspect(b, windows, path, answers):
    raw = path.read_bytes()
    rows = raw.splitlines()
    assert len(rows) == len(b) and len(raw) == 7 * len(b)
    assert all(len(x) == 6 and x.isalnum() for x in rows)
    data = [int(row, 16) & PORTS for row in rows]
    assert sum(LANES.values()) == PORTS
    assert not any((w >> 8) & ~s & 255 for w, s in zip(data, b.stim)), "dual drive"
    golden = expected(len(b), windows)
    check_pins(data, golden)
    results = {name: decode(name, span, b.stim, data) for name, span in windows.items()}
    isolation = [compare(windows, b.stim, data, *pair) for pair in (
        ("control", "bad_stop", 0x2000, PORTS ^ LANES["B"]),
        ("control", "one_bit", 1, PORTS ^ LANES["A"]),
        ("quiet", "swap", 0x700, PORTS))]
    # Glitches leave host words untouched. C forces a dual-low ACK. F
    # drops its clock enable when the pull-up hides the difference.
    rejected = {}
    for lane, name, offset, bit in (("A", "control", 75, 17), ("B", "bad_stop", 0, 12),
                                    ("C", "control", -450, 15), ("D", "bad_stop", 1, 23),
                                    ("E", "fast", 4, 21), ("F", "swap", 0, 11)):
        t = results[name]["tick"] + offset
        data[t] ^= 1 << bit
        try:
            check_pins(data, golden)
        except ValueError as e:
            assert e.args[:3] == ("pin discrepancy", lane, t)
            rejected[lane] = t
        else:
            raise AssertionError(("undetected glitch", lane))
        data[t] ^= 1 << bit

    rec = [a for a in answers if a["rx_granted"]]
    assert len(rec) == 40 and [a["byte"] for a in rec if a["error"]] == [2]
    swap = next(c for c in b.calls if c["op"] == "swap")
    return dict(clocks=len(data), mhz=90, mask_order="UO & FE, UIO_OE, UIO_OUT",
                windows=results, isolation=isolation, responses=len(rec),
                fault_pop=next(a["tick"] for a in rec if a["error"]),
                swap_first_echo=swap["first"] + 4 * 4114, swap_ack=swap["close"],
                rejected_glitch_ticks=rejected)
