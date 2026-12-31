"""Synthetic environmental telemetry. The only inputs are the queued test bytes.

One ideal 1 MHz clock, demodulated digital signals only. OUT idles high.
The host supplies all variable fields and check bytes. The lane times each
symbol and inserts the fixed framing. OOK marks are active low. FSK streams
use logical levels after slicing. No receiver hardware or live data is used.

Returned temperatures are signed big-endian tenths (C or F as labelled),
then unsigned %RH. WH25 appends tenths hPa. Inkbird uses tenths %RH.
Rain examples return unsigned counts. No station identifiers are returned.
"""
from functools import reduce
from itertools import groupby
from operator import xor
from struct import pack


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _pulse_code(bits, symbols, before=(), after=()):
    """Read MSB first from right-justified queue data, timing both branch arms."""
    code = ["JMP start", "bit:", "JXZ zero", "DELAY 1"]

    def pin(level, period):
        n = min(256, period)
        code.append(f"PIN OUT {'HIGH' if level else 'LOW'} {n}")
        if period > n:
            code.append(f"DELAY {period-n}")

    def pulse(shape, reserve=0):
        first, a, b = shape
        pin(first, a)
        pin(1-first, b-reserve)

    # From the last hold to the following PIN reserve two clocks for RET,
    # four between bits, two to mask the data, two to call, two to select.
    pulse(symbols[1], 12)
    code.extend(["RET", "zero:"])
    pulse(symbols[0], 12)
    code.extend(["RET", "start:"])
    for i, shape in enumerate(before):
        pulse(shape, 6 if i == len(before)-1 else 0)
    for pos in range(bits % 8 - 1, -1, -1):
        code.extend(["X_PAYLOAD", f"ANDI {1<<pos}", "CALL bit"])
        code.extend(["NEXT", "DELAY 3"] if pos == 0 else ["DELAY 4"])
    code.append("octet:")
    for pos in range(7, -1, -1):
        if pos < 7:
            code.append("DELAY 4")
        code.extend(["X_PAYLOAD", f"ANDI {1<<pos}", "CALL bit"])
    code.extend(["JLAST end", "NEXT", "JMP octet", "end:", "DELAY 8"])
    for shape in after:
        pulse(shape)
    return "\n".join(code + ["HALT"]) + "\n"


def _pcm_code(period, layout):
    """Direct SEND. A dash is a runtime octet. Literal hex bytes are framing."""
    loads = []
    seen = False
    for token in layout.split():
        if token == "-":
            loads.append(["NEXT", "PAYLOAD"] if seen else ["PAYLOAD"])
            seen = True
        else:
            loads.append([f"BYTE {int(token, 16)}"])
    lines = []
    for i, load in enumerate(loads):
        following = len(loads[i+1]) if i+1 < len(loads) else 0
        lines.extend(load)
        lines.extend([f"SEND OUT MSB {period}"] * 7)
        lines.append(f"SEND OUT MSB {period-following}")
    return "\n".join(lines + ["HALT"]) + "\n"


def _bursts(bits, zero, one, fields, sync=None, stop=None):
    """Slice pulse widths or gaps. The last high can extend into idle."""
    def decode(out, clk, aux):
        runs = [(level, sum(1 for _ in group)) for level, group in groupby(out)]
        _check(runs and runs[0][0] == runs[-1][0] == 1, "idle")
        bursts = [(a[1], b[1]) for a, b in zip(runs[1::2], runs[2::2])]
        _check(all(a == i % 2 for i, (a, _) in enumerate(runs[1:])), "polarity")
        if sync:
            count, mark, gap = sync
            _check(bursts[:count] == [(mark, gap)]*count, "sync")
            bursts = bursts[count:]
        _check(len(bursts) == bits + bool(stop), "burst count")
        if stop:
            mark, gap = bursts.pop()
            _check(mark == stop[0] and gap >= stop[1], "end delimiter")
        value = 0
        for i, (mark, gap) in enumerate(bursts):
            last = i == bits-1 and not stop
            allowed = [v for v, (m, g) in enumerate((zero, one))
                       if m == mark and (gap >= g if last else gap == g)]
            _check(len(allowed) == 1, "pulse timing")
            value = 2*value + allowed[0]
        return fields(value.to_bytes((bits+7)//8, 'big'))
    return decode


def _slots(width, prefix, octets, fields, manchester=False):
    """Acquire on the first low. Check every clock of every symbol."""
    def decode(out, clk, aux):
        first = out.find(b'\x00')
        start = first if manchester else first - prefix.index("0") * width
        _check(start >= 0 and out.count(1, 0, start) == start, "start")
        count = len(prefix) + 8*octets
        end = start + count*width*(2 if manchester else 1)
        _check(end < len(out) and out.count(1, end) == len(out)-end, "trailing idle")
        units = []
        for t in range(start, end, width):
            _check(out[t] in (0, 1) and out.count(out[t], t, t+width) == width,
                   "transition inside symbol")
            units.append(out[t])
        if manchester:
            _check(all(a != b for a, b in zip(units[::2], units[1::2])), "Manchester")
            units = units[1::2]  # low to high at the midpoint denotes one
        stream = ''.join(map(str, units))
        _check(stream.startswith(prefix), "training or sync")
        return fields(int(stream[len(prefix):], 2).to_bytes(octets, "big"))
    return decode


def _measure(temp, humidity):
    _check(0 <= humidity <= 100, "humidity")
    return pack(">hB", temp, humidity)


def _digest(buf, tap, initial, bias=0):
    """Eight-bit weighted XOR check. The left-shift profile visits low bits first."""
    check = bias
    weight = initial
    for octet in buf:
        for i in range(8):
            if tap == 0x31:
                if octet & (1 << i):
                    check ^= weight
                weight = (weight * 2 & 255) ^ (tap if weight >= 128 else 0)
            else:
                if octet & (128 >> i):
                    check ^= weight
                weight = (weight >> 1) ^ (tap if weight & 1 else 0)
    return check


def _lacrosse(b):
    _check(_digest(b[:4][::-1], 0x31, 0xf4) == b[4], "TX141 check byte")
    c = int.from_bytes(b[1:3], "big") % 4096 - 500
    _check(-400 <= c <= 600 and b[1] & 0x30 != 0x30, "TX141 fields")
    return _measure(c, b[3])


def _bresser(b):
    _check(sum(b[:4]) % 256 == b[4] and b[1] & 0x30, "3CH sum or channel")
    f = int.from_bytes(b[1:3], "big") % 4096 - 900
    _check(-200 <= f <= 1600, "3CH temperature")
    return _measure(f, b[3])


def _tower(b):
    _check(b[0] >> 6 != 1 and b[2] & 63 == 4, "tower channel or type")
    _check(sum(b[:6]) % 256 == b[6], "tower sum")
    _check(all(bin(x).count("1") % 2 == 0 for x in b[2:6]), "even parity")
    c = 128*(b[4] & 127) + (b[5] & 127) - 1000
    _check(-400 <= c <= 700, "tower temperature")
    return _measure(c, b[3] & 127)


def _baldr(b):
    value = int.from_bytes(b, "big")
    _check(value >> 20 & 15 == 0, "fixture profile expects clear flags")
    return (value & 0xfffff).to_bytes(3, "big")


def _ws7000(b):
    # Ten zeros, start one, seven little-endian 4+1 groups.
    text = format(int.from_bytes(b, "big"), "046b")
    _check(text[:11] == "00000000001" and text[15::5] == "1111111", "WS start/stop")
    nums = [int(text[k:k+4][::-1], 2) for k in range(11, 46, 5)]
    _check(nums[0] == 0 and max(nums[2:5]) < 10, "type or BCD")
    _check(reduce(xor, nums[:-1]) == 0 and (sum(nums[:-1])+5) % 16 == nums[-1],
           "nibble checks")
    temp = nums[2] + 10*nums[3] + 100*nums[4]
    return pack(">h", -temp if nums[1] & 8 else temp)


def _drop(b):
    # Four bits beyond the host's 64-bit payload are a fixed tail in this example.
    value = int.from_bytes(b, 'big')
    _check(value & 15 == 11, "tail")
    data = (value >> 4).to_bytes(8, 'big')
    _check(data[0] >> 4 == 3 and data[5] == 0xaa and not data[3] & 1,
           "prefix, spacer or sequence")
    _check(_digest(data[:7][::-1], 0x31, 0xf4) == data[7], "Drop check byte")
    return pack(">H", (data[6]*256 + data[4] + 10) % 65536)


def _ambient(b):
    _check(b[0] == 0x45 and _digest(b[:5], 0x98, 0x3e, 0x64) == b[5],
           "F007TH type or check byte")
    temp = (b[2] & 15)*256 + b[3] - 400
    _check(-400 <= temp <= 1400 and 10 <= b[4] <= 99, "F007TH range")
    return _measure(temp, b[4])


def _itplus(b):
    # Divide the complete message by x^8+x^5+x^4+1, expecting zero residue.
    residue = int.from_bytes(b, 'big')
    while residue.bit_length() > 8:
        residue ^= 0x131 << (residue.bit_length()-9)
    digits = b[1] & 15, b[2] >> 4, b[2] & 15
    _check(not residue and b[0] >> 4 == 9 and max(digits) < 10, "CRC, type or BCD")
    return _measure(100*digits[0] + 10*digits[1] + digits[2] - 400, b[3] & 127)


def _wh25(b):
    _check(b[0] >> 4 == 14 and not b[1] & 4, "WH25 type or reading flag")
    _check(sum(b[:6]) % 256 == b[6], "WH25 sum")
    _check(reduce(xor, b[:6]) == (b[7] >> 4 | (b[7] & 15) << 4), "swapped XOR")
    return _measure(256*(b[1] & 3) + b[2] - 400, b[3]) + b[4:6]


def _tx7(b):
    _check(b[1] & 15 == 0 and b[1] & 0x30 != 0x30, "TX7 flags")
    _check(b[5:8] == b'\xaa\x55\xaa' and not b[3] & 15, "TX7 pad")
    _check(_digest(b[:8][::-1], 0x98, 0x25) == b[8], "TX7 check byte")
    return _measure(b[2]*16 + (b[3] >> 4) - 400, b[4])


def _inkbird(b):
    _check(b[:5] == b'\xd3\x91\x0f\x00\x01' and b[7] <= 100, "single probe")
    _check(b[12:14] == b'\x05\x14', "external probe flag")
    remainder = 0x86f4
    for byte in b:
        remainder ^= byte
        for _ in range(8):
            remainder = (remainder >> 1) ^ (0xa001 if remainder & 1 else 0)
    _check(remainder == 0, "reflected CRC-16")
    t = int.from_bytes(b[10:12], 'little', signed=True)
    rh = int.from_bytes(b[14:16], 'little')
    _check(rh <= 1000, "relative humidity")
    return pack(">hH", t, rh)

_SOURCE = ("https://github.com/merbanan/rtl_433/blob/"
           "c0db48eb3ea6ee58c41a312520aeb40193ebb438/src/devices/")


def _example(name, family, reference, scope, asm, decode, ticks, fmt, vectors):
    url = reference if reference.startswith("https:") else _SOURCE + reference
    trials = []
    for raw, *reading in vectors:
        expected = pack(">" + fmt, *reading) if fmt else reading[0].to_bytes(3, 'big')
        trials.append(dict(tx=bytes.fromhex(raw), expected=expected, ticks=ticks,
                           damage=("out", ticks // 3)))
    levels = "logical FSK slicer" if family == "NRZ" else "active-low OOK"
    return dict(name=name, family="Telemetry " + family, url=url, clock=1,
                scope=f"At 1 MHz {levels} output, {scope}, excluding RF and repeats.",
                asm=asm, trials=trials, decode=decode)


# Pulse data. The four training pairs below are independent of the field data.
# WS7000 polarity reference https://www.f6fbb.org/domo/sensors/ws_signals.php
# The Baldr test restricts the 36-bit word to at most six ones, keeping the
# delimiter and at least 4 ms idle inside 65 ms. This format has no check byte.
CASES = [
    _example("LaCrosse TX141TH-Bv2", "PWM", "lacrosse_tx141x.c#L31-L66",
             "send one 40-bit temperature (C) and humidity packet with a reflected check byte",
             _pulse_code(40, [(0,208,417), (0,417,208)], [(0,833,833)]*4),
             _bursts(40, (208,417), (417,208), _lacrosse, (4,833,833)),
             33000, "hB", [("2702d43391",224,51), ("2811bb4e11",-57,78)]),

    _example("Bresser 3CH", "PWM", "bresser_3ch.c#L13-L37",
             "send one channelled temperature (F) and humidity packet with additive checksum",
             _pulse_code(40, [(0,250,500), (0,500,250)], [(0,750,750)]*4),
             _bursts(40, (250,500), (500,250), _bresser, (4,750,750)),
             37000, "hB", [("41164d33d7",713,51), ("42245d4e11",217,78)]),

    _example("AcuRite 592TXR", "PWM", "acurite.c#L916-L943",
             "send four sync pulses plus a tower record with even parity, temperature (C), humidity and sum",
             _pulse_code(56, [(0,220,392), (0,408,204)], [(0,620,596)]*4),
             _bursts(56, (220,392), (408,204), _tower, (4,620,596)),
             42000, "hB", [("c04244330948ca",224,51), ("c043444e87afcb",-57,78)]),

    _example("Baldr rain gauge", "pulse position", "baldr_rain.c#L15-L44",
             "send one clear-flag 36-bit rain report with at most six ones and a 20-bit thousandths-inch count",
             _pulse_code(36, [(0,500,1000), (0,500,2000)], after=[(0,500,4000)]),
             _bursts(36, (500,1000), (500,2000), _baldr, stop=(500,4000)),
             65000, "", [("0101000010",16), ("0204000041",65)]),

    _example("ELV WS7000", "PWM", "lacrosse_ws7000.c#L13-L40",
             "send a type-zero temperature (C) report with LSB-first BCD nibbles, separators, XOR and sum",
             _pulse_code(35, [(0,800,400), (0,400,800)], [(0,800,400)]*10 + [(0,400,800)]),
             _bursts(46, (800,400), (400,800), _ws7000),
             56500, "h", [("006254a6b9",224), ("0057da8479",-57)]),

    _example("TFA Drop", "PWM", "tfa_drop_30.3233.c#L26-L101",
             "send the 68-bit rain body with tail 1011 and wrapped tip count, omitting sync",
             _pulse_code(64, [(0,250,500), (0,500,250)],
                         after=[(0,500,250), (0,250,500), (0,500,250), (0,500,250)]),
             _bursts(68, (250,500), (500,250), _drop),
             52000, "H", [("31122002f6aaffd6",0), ("3112210415aa02ac",543)]),

    # 1/(2*1024) s rounds to 488 us. Bit rate is 1024.59 Hz, +0.058%.
    _example("Ambient F007TH", "Manchester",
             "https://www.osengr.org/WxShield/Downloads/Weather-Sensor-RF-Protocols.pdf#page=13",
             "send 13 training bits and six checked temperature (F) and humidity bytes with rounded 488 us half-cells",
             _pulse_code(48, [(1,488,488), (0,488,488)],
                         [(0,488,488)]*11 + [(1,488,488), (0,488,488)]),
             _slots(488, "1111111111101", 6, _ambient, True),
             61000, "hB", [("453524593341",713,51), ("453632694ee5",217,78)]),

    _example("LaCrosse TX35DTH-IT", "NRZ", "lacrosse_tx35.c#L20-L69",
             "send the short AA preamble and 2DD4 sync followed by BCD temperature (C), humidity and CRC-8",
             _pcm_code(105, "aa 2d d4 - - - - -"),
             _slots(105, f"{0xaa2dd4:024b}", 5, _itplus),
             7400, "hB", [("9a062433be",224,51), ("9b03434e05",-57,78)]),

    _example("Fine Offset WH25", "NRZ", "fineoffset.c#L617-L642",
             "send the final AA through the dual-checked pressure, temperature (C) and humidity record, omitting extended training",
             _pcm_code(58, "aa 2d d4 - - - - - - - -"),
             _slots(58, f"{0xaa2dd4:024b}", 8, _wh25),
             5600, "hBH", [("e342703327948315",224,51,10132), ("e351574e2658575d",-57,78,9816)]),

    _example("ThermoPro TX7B", "NRZ", "thermopro_tx7b.c#L15-L48",
             "send D2552DD4 through packed temperature (C), humidity, spacer and check byte, omitting the trailing pattern",
             _pcm_code(108, "d2 55 2d d4 - - - - - aa 55 aa -"),
             _slots(108, f"{0xd2552dd4:032b}", 9, _tx7),
             11900, "hB", [("420027003355",224,51), ("431015704e27",-57,78)]),

    _example("Inkbird ITH-20R", "NRZ", "inkbird_ith20r.c#L13-L43",
             "send sync through reflected CRC-16 on single-probe temperature (C) and humidity, omitting long training and three tail bits",
             _pcm_code(100, "2d d4 d3 91 0f 00 01 03 01 52 01 02 - - - - - - - -"),
             _slots(100, f"{0x2dd4:016b}", 18, _inkbird),
             16600, "hH", [("e0000514fe0170ce",224,510), ("c7ff05140c03a6ac",-57,780)]),
]
