# SPDX-License-Identifier: Apache-2.0
"""Offline two-board output checker. No firmware, fixture or run imports.

Rows are {uo_out, uio_oe, uio_out} sampled on the falling edge. The pin
changes reflect the preceding rising edge in these functional models.
The fault occurs on an input. Outputs can show its downstream effect only.
"""
import re

# Period and phase in ps, then clocks per bit.
CLOCK = ((16668, 0, 48), (19998, 527, 40))
LINK_PS = 1800
DURATION_PS = 9_000_000_000
PINS = {"uart": (4, 4), "pwm": (7, 2), "manchester": (5, 1)}
ROUTE = ("uart", "pwm", "manchester")
LOW, HIGH = b"\x00", b"\x01"


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def read(raw, side):
    n = DURATION_PS // CLOCK[side][0]
    require(len(raw) == 7*n and raw[6::7] == b"\n"*n, f"board {side}: expected {n} rows")
    data = bytes.fromhex(raw.decode("ascii"))
    require(len(data) == 3*n, f"board {side}: expected six hex digits per row")
    outputs, enables, drives = data[0::3], data[1::3], data[2::3]
    require(not any(drives) and not any(x & 0xe9 for x in enables),
            f"board {side}: unexpected UIO drive")
    return outputs, enables


def decode(side, kind, outputs, enables):
    """Consume every clock, including idle. Match whole cells to legal levels."""
    width = CLOCK[side][2]
    strobe, pad = PINS[kind]
    flag = outputs.translate(bytes((x >> strobe) & 1 for x in range(256)))
    line = enables.translate(bytes(1 - ((x >> pad) & 1) for x in range(256)))
    q = width // 4
    cells = {
        "uart": (LOW*width, HIGH*width),
        "pwm": (LOW*(3*q) + HIGH*q, LOW*q + HIGH*(3*q)),
        "manchester": (LOW*(2*q) + HIGH*(2*q), HIGH*(2*q) + LOW*(2*q)),
    }[kind]
    uart = kind == "uart"
    cursor = 0
    for pulse in re.finditer(LOW + b"+", flag):
        start = pulse.start()
        label = f"board {side} {kind} clock {start}"
        require(pulse.end() == start + width, f"{label}: wrong strobe width")
        require(start >= cursor, f"{label}: overlapping frame")
        pos = start + 2*width
        require(LOW not in line[cursor:pos], f"{label}: data outside frame")
        pair = []
        for _ in range(2):
            if uart:
                require(line[pos:pos+width] == LOW*width, f"{label}: UART start")
                pos += width
            value = 0
            for bit in range(8):
                cell = line[pos:pos+width]
                require(cell in cells, f"{label}: illegal cell at {pos}")
                value |= cells.index(cell) << (bit if uart else 7-bit)
                pos += width
            if uart:
                require(line[pos:pos+width] == HIGH*width, f"{label}: UART stop")
                pos += width
            pair.append(value)
        require((pair[0] ^ pair[1]) == 255, f"{label}: bad complement {pair}")
        yield start, pair[0]
        cursor = pos
    require(LOW not in line[cursor:], f"board {side} {kind}: stray data after clock {cursor}")


def arrival(side, start):
    """Index of first peer clock at or after the delayed strobe goes low."""
    period, phase, _ = CLOCK[side]
    peer, offset, _ = CLOCK[1-side]
    t = phase + start*period + period//2 + LINK_PS
    return (t - offset - peer//2 + peer - 1) // peer


def latency(side, outgoing):
    # Nominal last sample is at 17.25 bit times for Manchester input,
    # 20.5 for UART and 17.5 for PWM. The extra 18 or 19 local clocks
    # were measured on a preliminary clean RTL run and frozen here.
    # These are regression checks for these programs and clocks.
    w = CLOCK[side][2]
    return {"uart": 69*w//4 + 18, "pwm": 41*w//2 + 18,
            "manchester": 35*w//2 + 19}[outgoing]


def check(left, right, *, flip=True):
    """Check this schedule against two raw ASCII trace paths. Return a receipt."""
    return _check((left.read_bytes(), right.read_bytes()), flip)


def _check(traces, flip):
    frames, counts = {}, []
    for side, raw in enumerate(traces):
        outputs, enables = read(raw, side)
        counts.append({})
        for kind in ROUTE:
            events = list(decode(side, kind, outputs, enables))
            counts[side][kind] = len(events)
            for start, value in events:
                frames[side, kind, start] = value

    total = len(frames)
    payloads = len(set(frames.values()))
    hops = []
    seeds = ((4_050_000, 0, 37, False), (4_050_000, 1, 73, False),
             (8_550_000, 0, 253, flip), (8_800_000, 0, 253, False))
    for ns, side, seed, fault in seeds:
        # Seeds arrive on local stimulus boundaries. After that, use the
        # delayed peer edge, never the observed time of the next output.
        tick = ns*1000 // CLOCK[side][0]
        sent = 0
        value = seed
        while value:
            value = (value + 37) % 256
            if not value:
                break
            kind = ROUTE[sent % 3]
            start = tick + latency(side, kind)
            got = frames.pop((side, kind, start), None)
            require(got == value, f"board {side} {kind} clock {start}: expected {value}, got {got}")
            sent += 1
            if fault:
                break  # Only this UART transmission may appear for this seed.
            tick = arrival(side, start)
            side = 1-side
        hops.append(sent)
    if frames:
        raise ValueError(f"unexpected transmission at {min(frames)}")
    return dict(frames=total, distinct_payloads=payloads, by_board=counts, hops=hops)


def controls(left, right):
    """Deliberately break copies of the fault-run traces in memory."""
    traces = (left.read_bytes(), right.read_bytes())
    _check(traces, True)
    rejected = {}

    def challenge(name, side, edits, expected):
        # Each edit is (first tick, duration, bit mask, replacement start).
        # None inverts the selected bits. Copies read from the original.
        src = traces[side]
        changed = bytearray(src)
        for tick, count, mask, other in edits:
            for d in range(count):
                i = (tick+d)*7
                x = int(src[i:i+6], 16)
                if other is None:
                    y = ~x
                else:
                    j = (other+d)*7
                    y = int(src[j:j+6], 16)
                changed[i:i+6] = b"%06x" % (x ^ ((x ^ y) & mask))
        pair = list(traces)
        pair[side] = bytes(changed)
        try:
            _check(pair, True)
        except ValueError as exc:
            if expected not in str(exc):
                raise
            rejected[name] = str(exc)
        else:
            raise ValueError(f"missed mutation: {name}")

    # Fixed clocks for this schedule. Alter one pair at a time.
    bit0 = (243826+3*48, 48, 0x001000, None)
    inv0 = (243826+13*48, 48, 0x001000, None)
    challenge("bad complement", 0, [bit0], "bad complement")
    challenge("valid pair, wrong payload", 0, [bit0, inv0], "expected 74, got 75")
    challenge("short UART stop", 1, [(203228+12*40-1, 1, 0x001000, None)], "UART stop")
    challenge("short strobe", 1, [(204063, 1, 0x800000, None)], "strobe width")
    challenge("PWM edge", 1, [(204063+2*40+29, 1, 0x000400, None)], "illegal cell")
    challenge("short Manchester tail", 0, [(245691+18*48-3, 3, 0x000200, None)], "illegal cell")
    challenge("one-clock relay delay", 1, [(441587, 18*40+1, 0x800400, 441586)], "expected 71, got None")
    challenge("forward on fault", 1, [(429086, 18*40, 0x800400, 441587)], "unexpected transmission")
    challenge("missing recovery", 1, [(444567, 18*40, 0x200200, 445500)], "expected 219, got None")
    challenge("stray idle drive", 0, [(539955, 1, 0x000200, None)], "stray data")
    return rejected
