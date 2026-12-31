"""Historical links and storage formats, ideal digital samples only.

Wide examples use idle-high OUT and active-high helper pins. CLK means a
low level on the historical clock wire (Atari uses it for /COMMAND). A
debug strobe is labelled as such. No shared physical wires, pull-ups,
analogue tape, head electronics or real devices. All bytes are synthetic.
"""
from itertools import groupby


def _check(ok, error):
    if not ok:
        raise ValueError(error)


def _code(lines):
    return "\n".join(lines + ["HALT"]) + "\n"


def _trial(raw, expected, ticks, damage, edges=()):
    return dict(tx=bytes.fromhex(raw), expected=bytes.fromhex(expected), ticks=ticks,
                damage=damage, input=list(edges))


def _case(name, family, url, mhz, scope, asm, decode, trials, wide=False):
    return dict(name=name, family=family, url=url, clock=mhz, wide=wide,
                scope=f"At {mhz} MHz, {scope}.", asm=asm, decode=decode, trials=trials)


def _waves(count, zero, one, lead=(), tail=(), lsb=False):
    """Drive low/high cycles from host data. Each byte is masked at runtime."""
    lines = ["JMP begin", "select:", "JXZ short", "DELAY 1"]

    def cycles(shapes, reserve=0):
        for i, (low, high) in enumerate(shapes):
            for name, ticks in (("LOW", low), ("HIGH", high - reserve*(i == len(shapes)-1))):
                _check(ticks > 0, "cycle shorter than instruction overhead")
                lines.append(f"PIN OUT {name} {min(256, ticks)}")
                if ticks > 256:
                    lines.append(f"DELAY {ticks-256}")

    # Last high covers RET (2), NEXT or pad (1), mask (2), CALL (2),
    # and a two-clock selector, including the bubble on a taken branch.
    cycles(one, 9)
    lines.extend(["RET", "short:"])
    cycles(zero, 9)
    lines.extend(["RET", "begin:"])
    cycles(lead, 7)
    for n in range(count):
        lines.append("NEXT" if n and n % 8 == 0 else "DELAY 1")
        bit = n % 8 if lsb else 7 - n % 8
        lines.extend(["X_PAYLOAD", f"ANDI {1<<bit}", "CALL select"])
    lines.append("DELAY 7")
    cycles(tail)
    return _code(lines)


def _cycles(out):
    runs = [(value, sum(1 for _ in group)) for value, group in groupby(out)]
    _check(len(runs) >= 3 and len(runs) % 2 == 1, "missing idle or half-cycle")
    _check(all(value == 1-i%2 for i, (value, _) in enumerate(runs)), "polarity")
    return [(a[1], b[1]) for a, b in zip(runs[1::2], runs[2::2])]


def _values(pulses, table):
    """Read complete cycles. The final high merges into idle."""
    bits = []
    for i, (low, high) in enumerate(pulses):
        _check(low in table, "low duration")
        _check(high == table[low][0] or (i == len(pulses)-1 and high > table[low][0]),
               "high duration")
        bits.append(table[low][1])
    return bits


def _octet(bits):
    _check(len(bits) == 8, "octet size")
    return sum(bit << (7-i) for i, bit in enumerate(bits))


def _tape(spectrum):
    def decode(out, clk, aux):
        cycles = _cycles(out)
        _check(len(cycles) == 25, "record width")
        sync = (191, 210) if spectrum else (200, 250)
        _check(cycles[0] == sync, "sync interval")
        levels = {244:(244,0), 489:(489,1)} if spectrum else {250:(250,0), 500:(500,1)}
        bits = _values(cycles[1:], levels)
        a, b, c = [_octet(bits[i:i+8]) for i in range(0,24,8)]
        if spectrum:
            _check(a == 255 and not a ^ b ^ c, "data flag or XOR")
            return bytes([b])
        _check(a ^ b ^ c == 255, "Apple cassette XOR")
        return bytes([a, b])
    return decode


def _datasette(out, clk, aux):
    pulses = _cycles(out)
    _check(len(pulses) == 22 and pulses[:2] == [(336,336), (256,256)], "byte marker")
    _check(pulses[-2] == (336,336) and pulses[-1][0] == 176 and pulses[-1][1] >= 176,
           "end marker")
    bits = []
    for i in range(2, 20, 2):
        pair = pulses[i:i+2]
        _check(sorted(pair) == [(176,176),(256,256)], "illegal bit pair")
        bits.append(int(pair[0][0] > pair[1][0]))
    _check(sum(bits) % 2 == 1, "odd parity")
    return bytes([_octet(bits[:8][::-1])])


def _kansas(out, clk, aux):
    units = _values(_cycles(out), {417:(417,0), 208:(208,1)})
    i, bits = 0, []
    while i < len(units):
        value = units[i]
        n = 8 if value else 4
        _check(units[i:i+n] == [value]*n, "truncated or mixed FSK cell")
        bits.append(value)
        i += n
    _check(len(bits) == 11 and bits[0] == 0 and bits[-2:] == [1,1], "KCS frame")
    return bytes([_octet(bits[1:9][::-1])])


def _adb(out, clk, aux):
    pulses = _cycles(out)
    _check(len(pulses) == 10 and pulses[0] == (800,70), "ADB attention")
    bits = _values(pulses[1:], {65:(35,0), 35:(65,1)})
    cmd = _octet(bits[:8])
    _check(bits[-1] == 0 and cmd & 12 == 12, "ADB stop or Talk opcode")
    return bytes([cmd >> 4, cmd & 3])


def _joybus(out, clk, aux):
    pulses = _cycles(out)
    _check(len(pulses) == 25, "poll size")
    bits = _values(pulses, {75:(25,0), 25:(75,1)})
    values = bytes(_octet(bits[i:i+8]) for i in (0,8,16))
    _check(bits[24] == 1 and values[0] == 0x40 and values[1] <= 4 and values[2] <= 1,
           "status command, mode, rumble or stop")
    return values[1:]


def _flat(line, start, length):
    _check(0 <= start < start+length <= len(line), "range")
    v = line[start]
    _check(v in (0,1) and line.count(v, start, start+length) == length, "unstable field")
    return v


def _idle(line, start, value):
    _check(start < len(line) and line.count(value, start) == len(line)-start, "idle")


def _disk_code():
    # Last empty cell of sync, address prologue, host 4-and-4 bytes, epilogue.
    items = ["BYTE 213","BYTE 170","BYTE 150"] + ["PAYLOAD"]*8 + ["BYTE 222","BYTE 170","BYTE 235"]
    code = ["PIN OUT LOW 15"]
    for i, word in enumerate(items):
        if 4 <= i <= 10:
            code.append("NEXT")
        code.extend([word]+["SEND OUT MSB 16"]*7)
        reserve = 2 if 3 <= i < 10 else int(i+1 < len(items))
        code.append(f"SEND OUT MSB {16-reserve}")
    return _code(code)


def _disk(out, clk, aux):
    _check(_flat(out,0,16) == 0, "sync tail")
    nibbles = bytes(_octet([_flat(out, 16+(8*j+b)*16, 16) for b in range(8)])
                    for j in range(14))
    _idle(out, 16+112*16, 1)
    _check(nibbles[:3] == b'\xd5\xaa\x96' and nibbles[-3:] == b'\xde\xaa\xeb',
           "address framing")
    words = []
    for i in (3,5,7,9):
        a, b = nibbles[i:i+2]
        _check(a & b & 170 == 170, "4-and-4 clock bits")
        words.append(((a & 85) << 1) | (b & 85))
    v,t,s,check = words
    _check(t < 35 and s < 16 and v ^ t ^ s == check, "geometry or address XOR")
    return bytes(words[:3])


def _sio_code():
    lines = ["PIN CLK HIGH 1", "DELAY 4000", "DELAY 4000", "DELAY 3998"]
    for i in range(5):
        if i:
            lines.append("NEXT")
        lines.extend(["PAYLOAD", "PIN OUT LOW 1", "DELAY 624"])
        lines.extend(["SEND OUT LSB 1","DELAY 624"]*8)
        lines.extend(["PIN OUT HIGH 1", "DELAY 622" if i < 4 else "DELAY 624"])
    return _code(lines + ["DELAY 3200"]*3)


def _sio(out, clk, aux):
    _check(_flat(clk,0,52850) == 1 and _flat(out,0,12000) == 1, "COMMAND lead")
    _idle(clk,52850,0)
    _idle(aux,0,0)
    record = []
    for j in range(5):
        data = [_flat(out,12000+(j*10+i)*625,625) for i in range(10)]
        _check(data[0] == 0 and data[9] == 1, "8N1 frame")
        record.append(_octet(data[1:-1][::-1]))
    _idle(out,43250,1)
    total = sum(record[:4])
    while total > 255:
        total = (total & 255) + (total >> 8)
    _check(record[-1] == total and 0x31 <= record[0] <= 0x38 and record[1] == 0x52,
           "SIO disk read or carry checksum")
    return bytes((record[0], record[3], record[2]))


def _active(line):
    """Return the half-open intervals where an active-high helper is set."""
    spans = []
    tick = 0
    for v, run in groupby(line):
        width = sum(1 for _ in run)
        _check(v in (0,1), "invalid digital sample")
        if v:
            spans.append((tick,tick+width))
        tick += width
    return spans


def _keyboard_code(mac):
    words = ["PAYLOAD"]
    if mac:
        words.extend(["WAIT IN LOW 8", "WAIT IN HIGH 8", "DELAY 100"])
    setup, asserted, hold = (40,160,130) if mac else (20,20,20)
    words.extend([f"SEND OUT MSB {setup}", f"PIN CLK HIGH {asserted}",
                  f"PIN CLK LOW {hold}"] * 8)
    if not mac:
        words.extend(["PIN OUT HIGH 1", "WAIT IN LOW 5", "WAIT IN HIGH 5",
                      "PIN AUX HIGH 8"])
    return _code(words)


def _keyboard(mac):
    def decode(out, clk, aux):
        spans = _active(clk)
        width, step, setup = (160,330,40) if mac else (20,60,20)
        _check(len(spans) == 8, "keyboard clock count")
        start = spans[0][0] - setup
        _check(start >= 103 if mac else start == 1, "turnaround")
        _check(_flat(out,0,start) == 1, "data before clock")
        bits = []
        for i, (a,b) in enumerate(spans):
            t = start + i*step
            _check(a == t+setup and b-a == width, "keyboard clock shape")
            bits.append(_flat(out,t,step))
        _idle(out,start+8*step,1)
        byte = _octet(bits)
        if mac:
            _idle(aux,0,0)
            _check(byte & 1, "key transition suffix")
            return bytes([byte])
        ack = _active(aux)
        _check(len(ack) == 1 and ack[0][0] > 481 and ack[0][1]-ack[0][0] == 8,
               "missing handshake strobe")
        logical = 255-byte
        return bytes([(logical >> 1) | ((logical & 1) << 7)])
    return decode


def _clocked_reply(ps):
    """Forward each sampled clock low as a high strobe, change data one tick later."""
    code = ["load:", "PAYLOAD", "edge:", "WAIT IN LOW 6", "PIN CLK HIGH 1",
            "SEND OUT LSB 1" if ps else "SEND OUT MSB 1",
            "WAIT IN HIGH 2", "PIN CLK LOW 1", "LOOP 8 edge"]
    if ps:
        code.extend(["JLAST done", "DELAY 93", "PIN AUX HIGH 16", "PIN AUX LOW 1",
                     "NEXT", "JMP load", "done:", "DELAY 32"])
    else:
        code.append("DELAY 20")
    return _code(code)


def _external_clock(ps, lead):
    # PlayStation 250 kHz with 24 us gaps. DMG half-period rounds from
    # 61.035 us to 61 us, an external source running 0.058% fast.
    half, spacing = (16,448) if ps else (61,976)
    return [(lead + j*spacing + i*half, i % 2)
            for j in range(5 if ps else 1) for i in range(16)]


def _reply(ps):
    def decode(out, clk, aux):
        strobes = _active(clk)
        _check(len(strobes) == (40 if ps else 8), "missing response clock")
        origin = strobes[0][0]
        _check(origin >= 3 and _flat(out,0,origin+1) == 1, "unexpected early data")
        hold = 36 if ps else 22
        half = 16 if ps else 61
        bits, acknowledgements = [], []
        for i, (fall,rise) in enumerate(strobes):
            expected = origin + i*2*half + (i//8)*192
            _check(fall == expected and rise-fall == half, "source clock or byte gap")
            end = strobes[i+1][0]+1 if i+1 < len(strobes) else rise+hold
            bits.append(_flat(out,fall+1,end-fall-1))
            if ps and i % 8 == 7 and i < 39:
                acknowledgements.append((rise+96,rise+112))
        _idle(out,strobes[-1][1]+hold,1)
        _check(_active(aux) == acknowledgements, "ACK pulse or final ACK")
        if ps:
            record = bytes(_octet(bits[i:i+8][::-1]) for i in range(0,40,8))
            _check(record[:3] == b'\xff\x41\x5a', "digital pad signature")
            return record[3:]
        return bytes([_octet(bits)])
    return decode


# Pulse records are sliced square waves, not simulated tape replay electronics.
# For the Spectrum, 667, 735, 855 and 1710 T-states at 3.5 MHz are rounded
# independently to the nearest microsecond. Kansas City's 417 and 208 us
# half-cycles approximate 1200 and 2400 Hz to within 0.17 percent.
CASES = [
    _case("ZX Spectrum ROM tape", "cassette",
          "https://www.worldofspectrum.net/faq/reference/48kreference.htm", 1,
          "send the rounded sync pair, FF flag, one byte and XOR on OUT without pilot or header",
          _waves(24, [(244,244)], [(489,489)], [(191,210)]), _tape(True),
          [_trial("ff35ca","35",20400,("out",2300)),
           _trial("ff8c73","8c",20400,("out",3100))]),

    _case("Apple II Monitor cassette", "cassette",
          "https://mirrors.apple2.org.za/Apple%20II%20Documentation%20Project/Computers/Apple%20II/Apple%20II/Documentation/Apple%20II%20Cassette%20Interface%20Notes%201.pdf#page=2", 1,
          "send the asymmetric sync, two MSB-first data bytes and FF-seeded XOR on OUT without header tone",
          _waves(24, [(250,250)], [(500,500)], [(200,250)]), _tape(False),
          [_trial("31529c","3152",23000,("out",2730)), _trial("a70f57","a70f",23000,("out",3700))]),

    _case("Commodore Datasette ROM", "cassette",
          "https://commodorefree.com/magazine/vol6/issue59.html", 1,
          "send a terminal byte with odd parity between the long-medium and long-short markers on OUT without block redundancy",
          _waves(9, [(176,176),(256,256)], [(256,256),(176,176)],
                 [(336,336),(256,256)], [(336,336),(176,176)], True),
          _datasette, [_trial("3501","35",11000,("out",1400)),
                       _trial("4600","46",11000,("out",2350))]),

    _case("Kansas City cassette", "FSK",
          "https://www.swtpc.com/mholley/ac30/kansascitystandard.html", 1,
          "send one LSB-first 300-baud character with rounded tone periods and two marks on OUT without leader",
          _waves(8, [(417,417)]*4, [(208,208)]*8, [(417,417)]*4, [(208,208)]*16, True),
          _kansas, [_trial("96","96",38000,("out",7500)), _trial("37","37",38000,("out",15245))]),

    _case("Disk II address field", "disk",
          "https://mirrors.apple2.org.za/Apple%20II%20Documentation%20Project/Books/Beneath%20Apple%20DOS.pdf#page=24", 4,
          "emit 4 us logical cells on OUT for a 16-sector address including host 4-and-4 codewords and XOR without flux or sector data",
          _disk_code(), _disk,
          [_trial("fffeaaabafaafaff","fe010a",1900,("out",540)),
           _trial("babbbbaaababaaba","312203",1900,("out",785))]),

    _case("Apple Desktop Bus", "pulse width",
          "https://ww1.microchip.com/downloads/en/AppNotes/00591b.pdf#page=2", 1,
          "issue attention, sync, a Talk command and stop on logical OUT without physical open drain or device reply",
          _waves(8, [(65,35)], [(35,65)], [(800,70)], [(65,35)]), _adb,
          [_trial("2c","0200",2000,("out",1134)), _trial("3f","0303",2000,("out",1090))]),

    _case("GameCube Joybus", "pulse width",
          "https://jefflongo.dev/posts/gc-controller-reverse-engineering-part-1/", 20,
          "send a 5 us console poll stream including mode, rumble field and stop on logical OUT without wire turnaround or controller data",
          _waves(24, [(75,25)], [(25,75)], tail=[(25,75)]), _joybus,
          [_trial("400300","0300",2600,("out",1400)), _trial("400201","0201",2600,("out",2320))]),

    _case("Atari SIO", "command bus",
          "https://atari8.com/hardware/sio-serial-bus/", 12,
          "assert COMMAND via CLK during a 19200-baud disk-read frame on OUT with end-around carry, omitting peripheral response",
          _sio_code(), _sio,
          [_trial("3152010084","310001",54000,("out",14000)),
           _trial("3252ef0074","3200ef",54000,("clk",33500))], True),

    _case("Amiga keyboard", "keyboard",
          "https://www.ikod.se/wp-content/uploads/2020/08/Amiga_Hardware_Reference_Manual_3rd_Edition.pdf#page=372", 1,
          "clock a host-rotated and inverted transition on OUT, wait for split IN acknowledgment and mark completion on AUX without open-collector pads",
          _keyboard_code(False), _keyboard(False),
          [_trial("bf","20",850,("clk",145),[(530,0),(630,1)]),
           _trial("be","a0",850,("aux",715),[(590,0),(710,1)])], True),

    _case("Macintosh M0110", "keyboard",
          "https://github.com/tmk/tmk_keyboard/wiki/Apple-M0110-Keyboard-Protocol", 1,
          "wait for command-tail release on split IN then send the transition with 160/170 us clock phases and 40 us setup on OUT without parsing the host byte",
          _keyboard_code(True), _keyboard(True),
          [_trial("01","01",3300,("clk",445),[(20,0),(120,1)]),
           _trial("81","81",3300,("out",620),[(37,0),(320,1)])], True),

    _case("Game Boy link", "clocked peripheral",
          "https://gbdev.gg8.se/wiki/articles/Serial_Data_Transfer_%28Link_Cable%29", 1,
          "shift one MSB-first byte on OUT from external IN clock edges at rounded 61 us half-cycles with inverted clock monitor CLK, excluding the peer data path",
          _clocked_reply(False), _reply(False),
          [_trial("53","53",1150,("clk",292),_external_clock(False,17)),
           _trial("ce","ce",1150,("out",718),_external_clock(False,53))], True),

    _case("PlayStation digital pad", "clocked peripheral",
          "https://store.curiousinventor.com/guides/PS2", 8,
          "respond on OUT to a selected digital poll with external 250 kHz IN clock, inverted clock monitor CLK and active-high ACK intent on AUX without command or select decode",
          _clocked_reply(True), _reply(True),
          [_trial("ff415affff","ffff",2400,("clk",754),_external_clock(True,37)),
           _trial("ff415acf7f","cf7f",2400,("aux",430),_external_clock(True,81))], True),
]
