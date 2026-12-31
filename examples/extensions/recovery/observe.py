"""Pin oracle for the fixed trials, independent of the instruction interpreter."""
from itertools import groupby
import re


def pulses(line, bit):
    cursor = 0
    result = []
    for level, run in groupby(bool(v & (1 << bit)) for v in line):
        end = cursor + sum(1 for _ in run)
        if not level:
            result.append((cursor, end))
        cursor = end
    return result


def octets(data):
    return "".join(f"{x:08b}" for x in bytes.fromhex(data))


def reply(phase, value):
    return f"000{phase}{(phase + value.bit_count()) % 2}{value:013b}"


def predict(b):
    calls = b.calls
    named = {c["name"]: c for c in calls if c["op"] == "frame"}
    boot, reload = [c for c in calls if c["op"] == "cold"]
    swap, = [c for c in calls if c["op"] == "swap"]
    start, end = swap["first"] - 10, swap["close"] + 11
    assert end - start == 32928 and swap["n"] == 8226
    ui = bytearray((v >> 8) & 255 for v in b.stim)
    falls = pulses(ui, 3)
    assert falls == pulses(ui, 5) == [(start+300+i*1601, start+324+i*1601) for i in range(20)]
    trials = [named[name]["close"] for name in ("trigger", "fault_step", "reject")]
    assert pulses(ui, 6) == [(t-4, t+11) for t in trials]
    # UI synchronizer takes two clocks. The epoch starts one tick after GO.
    stamps = [(lo + 2 - (reload["close"] + 1)) % 256 for lo, _ in falls]
    assert len(set(stamps)) == 20

    uo = bytearray([0xF2]) * len(b)
    e = named["run_E"]["close"]
    runs = {5: [(e+3, e+131), (e+259, e+389)]}
    # First issue after the edge at +6. HALT releases after 7 + 1 + 1 ticks.
    runs[4] = [(lo+6, lo+15) for lo, _ in falls]
    runs[1] = runs[4][:8]
    for i in range(1, 10):
        t = named[f"drain_{i}"]["close"]
        runs[1].append((t+3, t+12))
    for bit, intervals in runs.items():
        for lo, hi in intervals:
            for t in range(lo, hi):
                uo[t] ^= 1 << bit

    # Model only the public link. A refused frame still shifts a real reply.
    # Its pre-close word retains parity and phase, but cannot update the cache.
    phase = cache = 0
    for j, c in enumerate(calls):
        first, close, n = c["first"], c["close"], c["n"]
        ack = c.get("ack", True)
        if c["op"] == "cold":
            phase = cache = 0
            bits = "0"*24624 + octets(c["image"]) + "0"*16
        elif c["op"] == "swap":
            bits = reply(phase, cache) + "0"*4096 + octets(c["bank"]) + "0"*16
            phase ^= 1
            cache = 0x1AD5
        else:
            name, f = c["name"], c["frame"]
            if name.startswith("drain_"):
                i = int(name[6:]) - 1
                # Initially both FIFOs are full. The first vacancy admits the
                # pending event. Only the second launch leaves enduring TX room.
                value = (0x400 if i < 2 else 0xC00) | (stamps[i] << 1)
            elif f["rw"]:
                value = c["snapshot"]
            else:
                value = cache
                if c["snapshot"] is not None:
                    assert value == c["snapshot"], name
            bits = reply(phase, value)
            if ack and (f["rw"] or f["ext"]):
                phase ^= 1
                if f["rw"]:
                    cache = value
                elif name.endswith("_query"):
                    cache = calls[j+1]["snapshot"]
                    assert cache & 7 == f["payload"] - 0xD0
                else:
                    cache = (f["lane"] << 10) | (f["op"] << 8) | f["payload"]
        assert len(bits) == n and close - first == 4*n + 3
        for i, bit in enumerate(bits):
            if bit == "1":
                t = first + 4*i
                for k in range(t, t + (7 if i == n-1 else 4)):
                    uo[k] |= 1
        # ACK persists up to the next synchronized STB rise or global reset.
        if ack:
            stop = close + 11
            if j+1 < len(calls) and calls[j+1]["op"] != "cold":
                stop = calls[j+1]["first"]
            for t in range(close, stop):
                uo[t] |= 1
    return uo, named, swap, runs, stamps


def read_trace(trace, clocks):
    assert trace.stat().st_size == 7 * clocks, "capture length"
    row = re.compile(rb"([0-9a-fA-F]{2})0000\n")
    # No job owns a bidirectional output. Even disabled data must stay zero.
    uo = bytearray()
    with trace.open("rb") as stream:
        for tick, raw in enumerate(stream):
            m = row.fullmatch(raw)
            assert m, ("format or UIO", tick, raw)
            uo.append(int(m[1], 16))
    assert len(uo) == clocks
    return uo


def compare(actual, want):
    if actual != want:
        t = next(i for i, (got, expected) in enumerate(zip(actual, want)) if got != expected)
        raise ValueError(f"UO tick {t}, got {actual[t]:02X}, expected {want[t]:02X}")


def word(pins, call):
    first = call["first"]
    return sum((pins[first+4*i] & 1) << (17-i) for i in range(18))


def challenges(pins, want, named, swap, runs):
    # Flip *whole* bit cells, including parity, for plausible incorrect replies.
    def cells(label, *positions):
        start = named[label]["first"]
        return [(start + 4*(17-i), 4, 1) for i in positions]

    tests = [
        cells("fault", 9, 11),                   # fault becomes ordinary status
        cells("ordinary_02", 9, 11),             # ordinary status becomes a fault
        cells("backlog_17", 11, 13),             # invented TX grant
        cells("overrun", 9, 13),                 # lost overrun
        cells("local", 9, 13),                   # false overrun
        cells("drain_17", 1, 13),                # wrong pending byte
        [(swap["first"] + 4114*4, 4, 1)],        # wrong F echo
        [(runs[4][-1][0], 9, 16)],               # missing final sink pulse
        [(runs[1][8][0]-1, 1, 2)],               # premature restart
        [(named["run_E"]["close"]+4, 1, 32)],   # single-clock glitch
    ]
    for key in ("detach_blocked", "clear_blocked", "purge_blocked", "detach", "clear", "discard"):
        tests.append([(named[key]["close"], 21, 1)])
    for test in tests:
        altered = pins.copy()
        for start, duration, mask in test:
            for t in range(start, start+duration):
                altered[t] ^= mask
        try:
            compare(altered, want)
        except ValueError:
            continue
        raise AssertionError(("undetected trace mutation", test))
    return len(tests)


def inspect(b, trace):
    want, named, swap, runs, stamps = predict(b)
    pins = read_trace(trace, len(b))
    compare(pins, want)
    for bit, expected in runs.items():
        assert pulses(pins, bit) == expected
    print("trial,close_tick,DIN,DOUT,ACK")
    probes = []
    for name, c in named.items():
        start = c["first"] - 3  # first STB rise at the package
        din = sum(((b.stim[start+4*i] >> 9) & 1) << (17-i) for i in range(18))
        ack = pins[c["close"]] & 1
        probes.append(din)
        print(f"{name},{c['close']},{din:05X},{word(pins,c):04X},{ack}")
    assert probes[:6] == [0x19405, 0x14201, 0x1A001, 0x1940F, 0x19C13, 0x19C15]
    print("F update ticks", swap["first"]-10, "through", swap["close"]+10,
          "inclusive, 32928 clocks, 512 echo bytes, ACK", pins[swap["close"]] & 1)
    print("20 edges each, A 8 jobs during update + 9 after, B 20 during update")
    print("A delivered", " ".join(f"{(word(pins,named[f'drain_{i}'])>>1)&255:02X}" for i in range(1,18)))
    print("A lost by schedule", " ".join(f"{v:02X}" for v in stamps[17:]))
    print("PASS", len(b), "clocks,", challenges(pins, want, named, swap, runs), "trace mutations rejected")
