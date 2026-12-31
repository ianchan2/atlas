"""Single key frames at a demodulator output. No IR emitter or carrier model.

Each sample is 1 us. Zero means a burst. The host packs bits in wire order,
MSB first, right justified in the queue (zero pad the first partial byte).
That includes address, checksums and any toggle. The lane chooses the timing
of each symbol from live payload bits. The receivers return semantic fields
in the order given next to each case. No receiver reads the queue or code.
"""
from itertools import groupby


def _emit(bits, leader, alphabet, stop=0, trailer=False):
    """Assemble a timed symbol loop. Durations include all intervening issues."""
    quad = len(alphabet) == 4
    # From the end of one physical symbol to the next PIN, reserve ticks
    # for RET, optional quaternary join, inter-symbol slot and selector.
    selector = 10 if quad else 6
    debt = 2 + (2 if quad else 0) + 4 + selector
    code = ["JMP beginning"]

    def segment(level, ticks):
        if ticks < 1:
            raise ValueError("interval too short for control flow")
        n = min(ticks, 256)
        code.append(f"PIN OUT {'HIGH' if level else 'LOW'} {n}")
        ticks -= n
        while ticks:
            code.append(f"DELAY {min(4096, ticks)}")
            ticks -= min(4096, ticks)

    def dispatch(tag, pair, scale=1):
        # A taken JXZ costs two ticks. Equalize the other arm with DELAY.
        code.extend([tag + ":", f"JXZ {tag}_zero", "DELAY 1"])
        for bit in (1, 0):
            if not bit:
                code.append(tag + "_zero:")
            level, first, last = pair[bit]
            segment(level, scale * first)
            segment(1 - level, scale * last - debt)
            code.append("RET")

    dispatch("symbol", alphabet[:2])
    if trailer:
        dispatch("toggle", alphabet[:2], 2)
    if quad:
        dispatch("upper", alphabet[2:])
    code.append("beginning:")
    if leader:
        segment(0, leader[0])
        segment(1, leader[1] - selector)

    # Four ticks between selectors, either padding or a byte transition.
    for i in range(bits % 8 - 1, -1, -1):
        code.extend(["X_PAYLOAD", f"ANDI {1 << i}",
                     "CALL toggle" if trailer and i == 0 else "CALL symbol"])
        code.extend(["NEXT", "DELAY 3"] if i == 0 else ["DELAY 4"])
    code.append("octet:")
    for i in range(7, -1, -2 if quad else -1):
        if i != 7:
            code.append("DELAY 4")
        code.extend(["X_PAYLOAD", f"ANDI {1 << i}"])
        if quad:
            # Select one of two pairs, then the low bit selects its member.
            sub = ["X_PAYLOAD", f"ANDI {1 << (i - 1)}"]
            code.extend([f"JXZ lo{i}", "DELAY 1", *sub, "CALL upper",
                         f"JMP next{i}", f"lo{i}:", *sub, "CALL symbol",
                         "DELAY 2", f"next{i}:"])
        else:
            code.append("CALL symbol")
    code.extend(["JLAST finish", "NEXT", "JMP octet", "finish:",
                 f"DELAY {selector + 2}"])
    if stop:
        segment(0, stop)
    code.append("HALT")
    return "\n".join(code) + "\n"


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _pulses(count, leader, widths, end, unpack):
    """Recover an integer from measured burst and idle lengths at 1 MHz."""
    def decode(out, clk, aux):
        runs = [(level, len(list(group))) for level, group in groupby(out)]
        _require(runs and runs[0][0] == 1 and runs[-1][0] == 1, "idle")
        runs = runs[1:]  # idle before the first burst
        _require(len(runs) == 2 * (count + bool(leader) + bool(end)), "edge count")
        marks = []
        for low, high in zip(runs[::2], runs[1::2]):
            _require(low[0] == 0 and high[0] == 1, "polarity")
            marks.append((low[1], high[1]))
        if leader:
            _require(marks.pop(0) == leader, "leader")
        if end:
            mark, gap = marks.pop()
            _require(mark == end[0] and gap >= end[1], "stop mark or idle")
        else:
            # SIRC has no stop mark. Its last space merges with the idle.
            mark, gap = marks[-1]
            _require(gap >= 600, "SIRC terminal gap")
            marks[-1] = mark, 600
        number = 0
        for pulse in marks:
            _require(pulse in widths, "invalid symbol duration")
            number = len(widths) * number + widths.index(pulse)
        return unpack(number)
    return decode


def _biphase(mode6):
    """Check every half-bit, including cells merged across bit boundaries."""
    def decode(out, clk, aux):
        first = out.find(b'\x00')
        _require(first > 0 and all(x == 1 for x in out[:first]), "idle")
        cursor = first if mode6 else first - 889

        def slot(n):
            nonlocal cursor
            _require(0 <= cursor <= len(out) - n, "truncated phase")
            value = out[cursor]
            _require(value in (0, 1) and out.count(value, cursor, cursor+n) == n,
                     "transition inside phase")
            cursor += n
            return value

        if mode6:
            _require(slot(2664) == 0 and slot(888) == 1, "RC6 leader")
        data = 0
        for i in range(21 if mode6 else 14):
            half = (888 if i == 4 else 444) if mode6 else 889
            a, b = slot(half), slot(half)
            _require(a != b, "missing mid-bit transition")
            data = (data << 1) | (b if mode6 else a)
        _require(len(out) - cursor >= (2664 if mode6 else 889)
                 and all(x == 1 for x in out[cursor:]), "final idle")
        if mode6:
            _require(data >> 17 == 8, "start or mode")
            return bytes((data >> 16 & 1, data >> 8 & 255, data & 255))
        _require(data >> 12 == 3, "RC5 start bits")
        return bytes((data >> 11 & 1, data >> 6 & 31, data & 63))
    return decode


def _reverse(x, width=8):
    answer = 0
    for _ in range(width):
        answer = 2 * answer + (x & 1)
        x >>= 1
    return answer


def _nec(n):
    d, s, f, inv = (_reverse(x) for x in n.to_bytes(4, 'big'))
    _require(f ^ inv == 255, "NEC command complement")
    return bytes((d, s, f))


def _panasonic(n):
    low, high, d, s, f, check = (_reverse(x) for x in n.to_bytes(6, 'big'))
    _require((low, high) == (2, 32) and not (d ^ s ^ f ^ check), "vendor or XOR")
    return bytes((d, s, f))


def _sharp(n):
    _require(n & 3 == 2, "Sharp first-half flags")
    return bytes((_reverse(n >> 10, 5), _reverse(n >> 2)))


def _rca(n):
    _require((n >> 12) ^ (n & 4095) == 4095, "RCA inverted fields")
    return bytes((n >> 20, n >> 12 & 255))


def _gxb(n):
    key = n >> 1 & 255
    _require(bin(n & 511).count("1") % 2, "GXB key parity")
    return bytes((n >> 9, key))


def _directv(n):
    key = n >> 4 & 255
    # Weight successive dibits by 1, 3, 5 and 7, starting at the low end.
    checksum = sum((2*i + 1) * ((key >> (2*i)) & 3) for i in range(4))
    _require(checksum & 15 == n & 15, "DirecTV check nibble")
    return bytes((n >> 12, key))


def _mark(*pairs):
    return [(0, duration, space) for duration, space in pairs]


# Timing and field definitions in the HarcToolbox IRP protocol database.
# All public links use immutable line references. A period of 1p in Nokia
# means one 36 kHz carrier period, rounded to the nearest us per interval.
_SOURCE = ("https://github.com/bengtmartensson/IrpTransmogrifier/blob/"
           "c945e7638355ca5697f458d33338ee1bfd4d1640/src/main/resources/IrpProtocols.xml#L")


def _case(name, family, ref, scope, asm, decode, ticks, messages, damage=100):
    return dict(name=name, family="IR " + family, clock=1,
                scope="For one active-low demodulated frame at 1 MHz, " + scope +
                      ", excluding carrier, repeats and optics.",
                url=_SOURCE + str(ref), asm=asm, decode=decode,
                trials=[dict(tx=bytes.fromhex(tx), expected=bytes.fromhex(fields),
                             ticks=ticks, damage=('out', damage))
                        for tx, fields in messages])


# NEC costs 50200 + 1128 * popcount ticks including start through HALT.
# Eight ones in the command pair leave room for five address ones.
# Panasonic costs 47092 + 864 * popcount. The XOR makes the weight even,
# so 20 is the largest legal weight below the hardware watchdog.
# Enforce those bounds in the host when extending the supplied vectors.
CASES = [
    _case("NEC extended", "pulse distance", 1464,
          "send two address bytes and a complemented function pair with at most five address ones",
          _emit(32, (16*564, 8*564), _mark((564, 564), (564, 3*564)), 564),
          _pulses(32, (9024, 4512), [(564, 564), (564, 1692)], (564, 1), _nec),
          65000, [("2080a55a", "0401a5"), ("4804dc23", "12203b"), ("f800a55a", "1f00a5")]),

    _case("Sony SIRC", "pulse width", 2579,
          "send a seven-bit command followed by a five-bit device field",
          _emit(12, (4*600, 600), _mark((600, 600), (1200, 600))),
          _pulses(12, (2400, 600), [(600, 600), (1200, 600)], None,
                  lambda n: bytes((_reverse(n >> 5, 7), _reverse(n, 5)))),
          27000, [("0a90", "1501"), ("0479", "6213")]),

    _case("JVC", "pulse distance", 1205,
          "transmit the initial leader and LSB-first device and command bytes",
          _emit(16, (16*527, 8*527), _mark((527, 527), (527, 3*527)), 527),
          _pulses(16, (8432, 4216), [(527, 527), (527, 1581)], (527, 1),
                  lambda n: bytes((_reverse(n >> 8), _reverse(n)))),
          59500, [("22dc", "443b"), ("a007", "05e0")]),

    _case("Sharp", "pulse distance", 2459,
          "send only the first half with address, key and expansion/check flags, omitting its inverted partner",
          _emit(15, (), _mark((264, 3*264), (264, 7*264)), 264),
          _pulses(15, (), [(264, 792), (264, 1848)], (264, 1), _sharp),
          33000, [("42a2", "0115"), ("651a", "1362")]),

    _case("Panasonic Kaseikyo", "pulse distance", 1958,
          "send vendor 2002h, device, subdevice, command and XOR with at most 20 set bits per 48-bit word",
          _emit(48, (8*432, 4*432), _mark((432, 432), (432, 3*432)), 432),
          _pulses(48, (3456, 1728), [(432, 432), (432, 1296)], (432, 1), _panasonic),
          65400, [("400408005c54", "10003a"), ("40040410c3d7", "2008c3"),
                  ("40040ffff808", "f0ff1f")]),

    _case("Philips RC5", "Manchester", 2101,
          "send two start bits, a host toggle, five address and six command bits",
          _emit(14, (), [(0, 889, 889), (1, 889, 889)]),
          _biphase(False), 26500, [("3155", "000515"), ("3cb9", "011239")], damage=1200),

    _case("Philips RC6", "Manchester", 2143,
          "send mode zero with a double-width toggle, address and command",
          _emit(21, (6*444, 2*444), [(1, 444, 444), (0, 444, 444)], trailer=True),
          _biphase(True), 26500, [("100515", "000515"), ("111239", "011239")]),

    _case("DISH Network", "pulse distance", 747,
          "send a six-bit MSB-first function and LSB-first five-bit subdevice and device fields",
          _emit(16, (406, 15*406), _mark((406, 7*406), (406, 4*406)), 406),
          _pulses(16, (406, 6090), [(406, 2842), (406, 1624)], (406, 6090),
                  lambda n: bytes((n >> 10, _reverse(n >> 5, 5), _reverse(n, 5)))),
          65200, [("6950", "1a0a01"), ("9e3e", "27110f")]),

    _case("RCA", "pulse distance", 2231,
          "send an MSB-first four-bit address and eight-bit function followed by both complements",
          _emit(24, (8*460, 8*460), _mark((460, 920), (460, 1840)), 460),
          _pulses(24, (3680, 3680), [(460, 920), (460, 1840)], (460, 7360), _rca),
          60000, [("a315ce", "0a31"), ("9c563a", "09c5")]),

    _case("GXB", "pulse width", 1159,
          "send the third-party Xbox format with device nibble, key and odd key parity",
          _emit(13, (520, 520), _mark((520, 3*520), (3*520, 520)), 520),
          _pulses(13, (520, 520), [(520, 1560), (1560, 520)], (520, 1), _gxb),
          30000, [("1462", "0a31"), ("138d", "09c6")]),

    _case("DirecTV P0", "four-symbol", 578,
          "send device, key and weighted check nibble using paired variable marks and spaces",
          _emit(16, (6000, 1200), _mark((600, 600), (600, 1200), (1200, 600), (1200, 1200)), 600),
          _pulses(8, (6000, 1200), [(600, 600), (600, 1200), (1200, 600), (1200, 1200)],
                  (600, 9000), _directv),
          37000, [("7396", "0739"), ("cc6a", "0cc6")]),

    _case("Nokia RC-MM", "four-symbol", 1825,
          "send 24 bits of device, subdevice and key using rounded 36 kHz period counts",
          _emit(24, (417, 278), _mark(*[(167, round(cycles*1000/36))
                                        for cycles in (10, 16, 22, 28)]), 167),
          _pulses(12, (417, 278), [(167, 278), (167, 444), (167, 611), (167, 778)],
                  (167, 1), lambda n: n.to_bytes(3, 'big')),
          13000, [("1b6792", "1b6792"), ("381be4", "381be4")]),
]
