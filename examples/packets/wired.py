"""Interactive wire examples. All timing is digital, all peers are fixtures."""
from itertools import groupby

CASES = []


def check(ok, why):
    if not ok:
        raise ValueError(why)


def runs(line, level):
    """Half-open active intervals, including any partial interval at a boundary."""
    intervals = []
    i = 0
    for state, group in groupby(line):
        j = i + sum(1 for _ in group)
        if state == level:
            intervals.append((i, j))
        i = j
    return intervals


def stable(line, a, b):
    check(0 <= a < b <= len(line), "clipped cell")
    check(line.count(line[a], a, b) == b - a, "unstable cell")
    return line[a]


def vector(tx, response, payload, ticks, schedule, flip):
    return dict(tx=bytes(tx), rx=bytes(response), expected=bytes(payload),
                ticks=ticks, input=schedule, damage=flip)


def card(name, family, mhz, link, scope, source, trials, decoder, **other):
    CASES.append(dict(name=name, family=family, clock=mhz, url=link, scope=scope,
                      asm="\n".join(source), trials=trials, decode=decoder, **other))


def selected_hall():
    """A represents four selectable IDs. A valid master pulse picks the status."""
    # ID thresholds at 12 clocks per nominal 3 us unit. Probe just before
    # each legal minimum and at its maximum. Invalid in-between widths fault.
    code = ["RESET_CODEC", "LDX 208", "POLY_HI_X", "LDX 80", "CRC_HI_X",
            "WAIT IN LOW 32"]
    at = 1
    pads = []
    for n, (lo, hi) in enumerate(((108, 144), (228, 276), (426, 486), (738, 810))):
        code += [f"DELAY {lo-1-at}", f"TEST IN LOW {hi-lo+1}"]
        if n < 3:
            code += ["TAKE IN MSB 1", f"J1 id{n}"]
            at = hi + 2
            pads.append((n, hi + 3))
        else:
            code += ["TEST IN HIGH 1"]
            pads.append((n, hi + 1))
    # Synchronizer takes two ticks. Use a 90-unit trigger plus a modeled
    # 6 us input delay, measured from the external falling edge.
    for n, t in reversed(pads):
        code += [f"id{n}:", f"LDX {n}", f"DELAY {1102-t-3}", "JMP sync"]
    code += ["sync:", "PIN OUT LOW 36", "PIN OUT HIGH 256", "DELAY 377",
             "RX_X", "CALL symbol"]
    code += ["NEXT", "X_PAYLOAD", "RX_X", "DELAY 1", "CALL symbol"] * 3
    code += ["NEXT", "X_CRC_HI", "RX_X", "DELAY 1", "CALL checksum",
             "DELAY 4", "PIN OUT LOW 36", "PIN OUT HIGH 240", "JMP end"]
    for label, shift, high in (("symbol", 0, 84), ("checksum", 4, 86)):
        code += [label + ":", "PIN OUT LOW 36" if shift else "PIN OUT LOW 32"]
        if not shift:
            code += [f"CRCP {i}" for i in (3, 2, 1, 0)]
        code += [f"PIN OUT HIGH {high}"]
        # A selected bit adds 12, 24, 48 or 96 clocks to the 12-unit base.
        for i in range(4):
            tag = f"{label}{i}"
            code += ["X_RX", f"ANDI {1 << (shift+i)}", f"JXZ {tag}",
                     f"DELAY {1+(12<<i)}", tag + ":"]
        code += ["RET"]
    code += ["end:", "HALT"]

    # A separate B program sees only the response. Find sync, then test
    # four ticks into each possible next low. Each high adds one unit.
    listener = [
        "WAIT IN LOW 64", "DELAY 661", "TEST IN HIGH 1", "WAIT IN LOW 1",
        "LDX 0", "DELAY 146", "poll:", "TAKE IN MSB 1", "J1 high", "JMP low",
        "high:", "ADDI 1", "ANDI 15", "JXZ overflow", "DELAY 4", "JMP poll",
        "overflow:", "TEST IN LOW 1",
        "low:", "RX_X", "JLAST final", "NEXT", "LDX 0", "DELAY 134", "JMP poll",
        "final:", "TEST IN LOW 1", "WAIT IN HIGH 1", "HALT"]

    def decode(out, clk, aux):
        z = runs(out, 0)
        check(len(z) == 7 and z[0][0] >= 1104, "trigger or pulse count")
        check(all(b-a == 36 for a, b in z), "SPC low width")
        check(z[1][0] - z[0][0] == 672 and len(out)-z[-1][0] >= 360, "sync or recovery")
        fields = bytearray()
        for (a, _), (b, _) in zip(z[1:], z[2:]):
            units, rem = divmod(b-a, 12)
            check(not rem and 12 <= units <= 27, "nibble spacing")
            fields.append(units-12)
        check(fields[0] < 4, "unexpected state")
        # Long division of the entire received word, including the CRC.
        polynomial = 5 << 16
        for j, nibble in enumerate(fields):
            polynomial ^= nibble << (16 - 4*j)
        for j in range(15, -1, -1):
            if polynomial & (16 << j):
                polynomial ^= 0x1d << j
        check(not polynomial, "SPC checksum")
        return bytes(fields)

    trials = []
    for ident, width, reading in [(0, 126, 0x591), (1, 252, 0x591),
                                  (2, 456, 0x08f), (3, 774, 0xf00)]:
        data = [reading >> 8, (reading >> 4) & 15, reading & 15]
        crc = 5
        for x in [ident] + data:
            crc ^= x
            for _ in range(4):
                crc = (crc << 1) ^ (29 if crc & 8 else 0)
        trials.append(vector([0]+data+[0], [ident]+data+[crc << 4], [ident]+data+[crc],
                             4000, [(32, 0), (32+width, 1)], ("out", 1818)))
    card("SPC addressed Hall response", "Triggered pulse code", 4,
         "https://www.infineon.com/assets/row/public/documents/30/49/infineon-tle4998c8d-datasheet-en.pdf#page=14",
         "Classify a master pulse on IN as one of four TLE4998C8 IDs and reply on OUT with a 3 µs unit, status, 12-bit sample and lane CRC, assuming an external open-drain interface and ideal timing.",
         code, trials, decode, listener="\n".join(listener), listen_expect=lambda t: t["expected"],
         listen_scope="B counts nominal pulse spacings for the status, Hall nibbles and CRC after sync, with CRC validation in the independent pin decoder.")


selected_hall()

def delay_bus():
    """Time four independent devices on one externally pulled-up line."""
    code = ["TEST IN HIGH 16", "PIN OUT LOW 16", "PIN OUT HIGH 4", "TEST IN HIGH 1"]
    for j in range(4):
        if j:
            code += ["NEXT"]
        if j == 3:
            # Over 253..360 K the final idle gap is 4040..17415 us.
            code += ["DELAY 2048"]
        code += ["WAIT IN LOW 256", "STAMP", "PIN CLK HIGH 1", "X_TLO", "RX_X",
                 "NEXT", "X_THI", "RX_X", "WAIT IN HIGH 32", "DELAY 1", "PIN CLK LOW 1"]
    code += ["HALT"]

    def decode(out, clk, aux):
        trigger = runs(out, 0)
        check(len(trigger) == 1 and not any(aux), "one start pulse")
        a, b = trigger[0]
        check(a >= 10 and 3 <= b-a <= 1000, "start timing")
        pulses = runs(clk, 1)
        check(len(pulses) == 4, "incomplete bus")
        result = bytearray()
        for (start, end), factor in zip(pulses, (5, 20, 40, 80)):
            # The CLK diagnostic trails both synchronized edges equally.
            kelvins, remainder = divmod(start-4-a, factor)
            check(not remainder and 253 <= kelvins <= 360, "slot temperature")
            check(end-start == 5*kelvins, "temperature vs pulse width")
            result += kelvins.to_bytes(2, "big")
        return bytes(result)

    trials = []
    for values in ((298, 298, 298, 298), (253, 360, 253, 360), (360, 253, 360, 253)):
        inp = [(16, 0), (32, 1)]
        rx = bytearray()
        for degrees, scale in zip(values, (5, 20, 40, 80)):
            falling = 16 + scale*degrees
            inp += [(falling, 0), (falling + 5*degrees, 1)]
            rx += (falling+4).to_bytes(2, "little")
        report = b"".join(v.to_bytes(2, "big") for v in values)
        trials.append(vector(bytes(8), rx, report, inp[-1][0]+64, inp, ("clk", inp[2][0]+120)))
    card("MAX6575L four-drop thermometry", "Time-coded single wire", 1,
         "https://www.analog.com/media/en/technical-documentation/data-sheets/MAX6575-MAX6575L.pdf#page=4",
         "Trigger four ready sensors on OUT through an external open-drain buffer, timestamp their pulses on IN and mirror them inverted on CLK at 1 MHz for ideal 253–360 K integer fixtures, excluding rearm and analog errors.",
         code, trials, decode, wide=True)


delay_bus()

def drive(events):
    """Collapse repeated peer assignments into wire transitions from idle high."""
    previous = 1
    result = []
    for tick, state in events:
        if state != previous:
            result.append((tick, state))
            previous = state
    return result


def bridge():
    """Keep the raw word in all cases. Only a clean status earns a valid pulse."""
    code = ["WAIT IN LOW 64", "DELAY 5"]
    for i in range(4):
        if i:
            code += ["NEXT"]
        code += [f"byte{i}:", "PIN OUT LOW 8", "TAKE IN MSB 1", f"J1 bit{i}",
                 "DELAY 1", "PIN CLK LOW 1", f"JMP next{i}", f"bit{i}:",
                 "PIN CLK HIGH 3", f"next{i}:", "PIN OUT HIGH 5", f"LOOP 8 byte{i}"]
    code += ["PIN CLK LOW 1", "TEST IN HIGH 1", "X_RX", "ANDI 187", "XORI 9",
             "JXZ clean", "JMP finish", "clean:", "PIN AUX HIGH 16", "PIN AUX LOW 1",
             "finish:", "HALT"]

    def decode(out, clk, aux):
        clocks = runs(out, 0)
        check(len(clocks) == 32, "conversion and entire status byte")
        first = clocks[0][0]
        end = clocks[-1][0]+20
        check(first >= 8 and not any(clk[:first+11]) and not any(clk[end:]), "monitor idle")
        word = 0
        for j, (a, b) in enumerate(clocks):
            check(b-a == 14 and a-first == j*21, "SCLK duty or period")
            word = 2*word + stable(clk, a+11, min(end, b+18))
        ready, error = (word >> 7) & 1, (word >> 5) & 1
        good = not (ready or error) and (word >> 3) & 3 == 1 and word & 3 == 1
        expected = [(end+7, end+23)] if good else []
        check(runs(aux, 1) == expected, "validity vs data status")
        return word.to_bytes(4, "big") + bytes([good])

    trials = []
    for ready, string, valid in [(32, "80000109", 1), (570, "779aad4d", 1),
                                 (32, "ffffff29", 0), (32, "80000108", 0)]:
        word = bytes.fromhex(string)
        first = ready+8
        events = [(ready, 0)] + [(first+21*j+1, word[j//8] >> (7-j%8) & 1)
                                 for j in range(32)]
        events.append((first+31*21+16, 1))
        trials.append(vector(bytes(4), word, word + bytes([valid]), 1380,
                             drive(events), ("clk", first+14+21*31)))
    card("AD7780 bridge status gate", "Conversion monitor", 16,
         "https://www.analog.com/media/en/technical-documentation/data-sheets/ad7780.pdf#page=13",
         "Wait for DOUT/RDY on IN, drive 32 falling SCLK edges on OUT and copy the sample and status to CLK, pulsing AUX only for correct RDY, ERR, ID and pattern bits at 16 MHz with conversion already underway.",
         code, trials, decode, wide=True)


bridge()

def spi_byte(label, fold=False):
    """Mode 0 at 48 MHz / 24. TAKE observes UI as it stood on the rising edge."""
    result = [label + ":"]
    for i in range(8):
        result += ["SEND AUX MSB 5", "PIN CLK HIGH 2"]
        result += ["TAKE IN MSB 8", "X_RX", "CRCP 0"] if fold else ["TAKE IN MSB 10"]
        result += [f"PIN CLK LOW {1 if i == 7 else 7}"]
    return result + ["RET"]


def serial_reply(first, data, lead=11):
    """SO is visible by the first sampled tick after select (or ready) and each fall."""
    return [(first-lead if j == 0 else first+24*j-11, data[j//8] >> (7-j%8) & 1)
            for j in range(8*len(data))]


def transactions(cs, clock, data, octets):
    """Find frames by select, sampling SI only within full setup/hold windows."""
    edges = runs(clock, 1)
    count = octets*8
    cursor = 0
    for start, end in runs(cs, 0):
        rises = [a for a, b in edges if start < a < b < end]
        check(len(rises) == count and rises[0]-start >= 5, "CS setup or clock count")
        check(end-rises[-1] == 19, "CS release")
        check(not any(data[cursor:rises[0]-5]), "SI outside transfer")
        word = 0
        for j, a in enumerate(rises):
            check((a, a+12) in edges, "SCLK high")
            if j:
                check(a-rises[j-1] == 24, "SCLK period")
            word = 2*word + stable(data, a-5, a+(15 if j == count-1 else 19))
        cursor = end
        check(not any(data[rises[-1]+15:end]), "SI release")
        yield start, end, word.to_bytes(octets, "big")
    check(not any(data[cursor:]) and len(edges) == count * len(runs(cs, 0)), "stray edge")


def identify():
    """Poll SO each time CSn falls. A wrong part suppresses the second read."""
    def read(command):
        return [f"BYTE {command}", "PIN OUT LOW 1", "WAIT IN LOW 256",
                "CALL octet", "NEXT", "BYTE 0", "CALL octet",
                "PIN AUX LOW 4", "PIN OUT HIGH 24"]

    code = ["DELAY 12"] + read(0xf0)
    code += ["JRXZ version", "NEXT", "LDX 255", "RX_X", "NEXT", "RX_X", "JMP done",
             "version:", "NEXT"] + read(0xf1)
    code += ["JMP done"] + spi_byte("octet") + ["done:", "HALT"]

    def decode(out, clk, aux):
        events = list(transactions(out, clk, aux, 2))
        check(1 <= len(events) <= 2 and events[0][2] == b"\xf0\x00", "PARTNUM first")
        if len(events) == 2:
            check(events[1][0]-events[0][1] == 28 and events[1][2] == b"\xf1\x00", "VERSION second")
        delays = bytearray()
        for start, end, _ in events:
            lag = clk.index(1, start, end)-start
            check(10 <= lag <= 16394, "ready guard")
            delays += lag.to_bytes(2, "big")
        return b"".join(e[2] for e in events) + delays

    trials = []
    for lag, part, revision, state in [(2, 0, 20, 0), (7200, 0, 20, 0),
                                        (2, 0, 4, 0x12), (2, 0x5a, None, 0)]:
        first = 13+lag+10
        end = first+379
        data = bytes([state, part])
        events = [(13+lag, 0)] + serial_reply(first, data, 5) + [(end+1, 1)]
        commands = b"\xf0\x00"
        delays = (lag+10).to_bytes(2, "big")
        if revision is not None:
            second = end+28
            reply = bytes([state, revision])
            events += [(second+2, 0)] + serial_reply(second+12, reply, 5) + [(second+392, 1)]
            commands += b"\xf1\x00"
            delays += bytes([0, 12])
        else:
            reply = b"\xff\xff"
        trials.append(vector(bytes(4), data+reply, commands+delays, end+500,
                             drive(events), ("clk", first+9)))
    card("CC1101 gated identity reads", "Radio register interface", 48,
         "https://www.ti.com/lit/ds/symlink/cc1101.pdf#page=29",
         "At 2 MHz SCLK on CLK, assert OUT as CSn and wait for SO on IN before each AUX status-register header, reading VERSION only after PARTNUM matches and omitting all RF operations.",
         code, trials, decode, wide=True)


identify()

def axes():
    """Drain Z only if the previous axis response passes its header and CRC."""
    # Queue slot zero is the first operation code. Compute its CRC before CS.
    code = ["RESET_CODEC", "LDX 29", "POLY_HI_X", "LDX 255", "CRC_HI_X",
            "X_PAYLOAD", "ANDI 12", "TX_X"]
    code += [f"CRCP {j}" for j in range(7, -1, -1)]
    code += ["LDX 0"] + ["CRCP 0"] * 16
    code += ["X_CRC_HI", "XORI 255", "PIN OUT LOW 5", "CALL octet"]
    code += ["DELAY 1", "BYTE 0", "CALL octet"] * 2
    code += ["DELAY 1", "TX_X", "CALL octet", "PIN AUX LOW 4", "PIN OUT HIGH 240", "DELAY 240"]

    # Issue ACC_Z while receiving X or Y from the previous frame. Check
    # the echoed operation and RS=01 in the final header clock's high half.
    code += ["LDX 255", "CRC_HI_X", "BYTE 12", "PIN OUT LOW 7"]
    code += ["SEND AUX MSB 5", "PIN CLK HIGH 2", "TAKE IN MSB 8", "X_RX",
             "CRCP 0", "PIN CLK LOW 7"] * 7
    code += ["SEND AUX MSB 5", "PIN CLK HIGH 2", "TAKE IN MSB 2", "X_RX",
             "CRCP 0", "X_PAYLOAD", "XORI 1", "X_XOR_RX", "JXZ normal"]
    tail = ["PIN CLK LOW 3"] + ["NEXT", "BYTE 0", "CALL absorb"] * 2
    tail += ["NEXT", "BYTE 251", "CALL octet", "PIN AUX LOW 4", "PIN OUT HIGH 240", "DELAY 240"]
    # Complete all 32 clocks even when the first byte reports an error.
    code += ["DELAY 2"] + tail + ["JMP reject", "normal:", "DELAY 1"] + tail
    code += ["X_CRC_HI", "XORI 255", "X_XOR_RX", "JXZ drain",
             "reject:", "LDX 255"] + ["NEXT", "RX_X"] * 4 + ["JMP end"]
    code += ["drain:", "NEXT", "BYTE 64", "PIN OUT LOW 5", "CALL octet"]
    code += ["NEXT", "BYTE 0", "CALL octet"] * 2
    code += ["NEXT", "BYTE 145", "CALL octet", "PIN AUX LOW 4", "PIN OUT HIGH 8", "JMP end"]
    code += spi_byte("octet") + spi_byte("absorb", True) + ["end:", "HALT"]

    def decode(out, clk, aux):
        events = list(transactions(out, clk, aux, 4))
        check(len(events) in (2, 3), "pipeline frame count")
        for j, (a, b, frame) in enumerate(events):
            check(clk.index(1, a, b)-a == 12, "select guard")
            check(not j or a-events[j-1][1] >= 480, "10 us request gap")
            # Fixed read encodings from the device's Table 15 also check
            # the first lane-generated checksum independently of CRCP.
            legal = ((0x040000f7, 0x080000fd), (0x0c0000fb,), (0x40000091,))
            check(int.from_bytes(frame, "big") in legal[j], "operation or command CRC")
        return b"".join(e[2] for e in events)

    def response(header, value):
        body = bytes([header]) + value.to_bytes(2, "big")
        r = 255
        for octet in body:
            r ^= octet
            for _ in range(8):
                r = ((r << 1) & 255) ^ (29 if r & 128 else 0)
        return body + bytes([255-r])

    trials = []
    for axis, header, value, corrupt, accept in [
            (4, 5, 0x0127, False, True), (8, 9, 0xffef, False, True),
            (4, 5, 0x0127, True, False), (4, 7, 0x0127, False, False),
            (4, 9, 0x0127, False, False)]:
        body = response(header, value)
        if corrupt:
            body = body[:3] + bytes([body[-1] ^ 4])
        z = response(13, 0x0a8c)
        commands = response(axis, 0) + response(12, 0)
        first = 35+12
        second = first+763+483+12
        events = serial_reply(first, response(0x7d, 0)) + [(first+764, 1)]
        events += serial_reply(second, body) + [(second+764, 1)]
        if accept:
            third = second+763+487+12
            events += serial_reply(third, z) + [(third+764, 1)]
            commands += response(64, 0)
        trials.append(vector(bytes([axis])+bytes(7), body+(z if accept else b"\xff"*4),
                             commands, 3500, drive(events), ("aux", first+24*30)))
    card("SCA3300 conditional axis pipeline", "Off-frame sensor", 48,
         "https://www.murata.com/-/media/webrenewal/products/sensor/pdf/datasheet/datasheet_sca3300-d01.ashx?la=en#page=21",
         "On OUT/CLK/AUX as CSB/SCK/MOSI, issue X or Y then Z at 2 MHz and drain Z with WHOAMI only for a matching healthy first reply and CRC on IN, assuming bank zero and leaving final Z validation to the host.",
         code, trials, decode, wide=True)


axes()
