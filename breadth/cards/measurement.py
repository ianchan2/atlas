"""Synthetic sensor and instrument contracts, with no access to equipment.

OUT is idle high. CLK and AUX are idle low. Each scope identifies inversions
and the part of the wire contract exercised. The host provides synthetic
readings and register fields. All sampling is digital at the declared clock.
"""
from itertools import groupby


def _ok(condition, reason):
    if not condition:
        raise ValueError(reason)


def _asm(body):
    return "\n".join(body + ["HALT"]) + "\n"


def _case(name, family, url, rate, scope, body, read, trials, wide=True):
    return dict(name=name, family=family, url=url, clock=rate, wide=wide,
                scope=f"At {rate} MHz, {scope}.", asm=body, decode=read, trials=trials)


def _trial(data, expected, length, line, index, edges=(), rx=None):
    row = dict(tx=bytes.fromhex(data), expected=bytes.fromhex(expected),
               ticks=length, damage=(line,index), input=list(edges))
    if rx is not None:
        row['rx'] = bytes.fromhex(rx)
    return row


def _stable(wire, a, b):
    _ok(0 <= a < b <= len(wire), "capture length")
    x = wire[a]
    _ok(x in (0,1) and wire.count(x,a,b) == b-a, "unstable level")
    return x


def _asserted(wire, level=1):
    windows = []
    t = 0
    for x, segment in groupby(wire):
        duration = sum(1 for _ in segment)
        _ok(x in (0,1), "logic value")
        if x == level:
            windows.append((t,t+duration))
        t += duration
    return windows


def _integer(levels):
    return int(''.join(map(str,levels)), 2)


def _serial(words, width, lsb=False, sample=False):
    """CLK assertion selects the latch edge. AUX is active select."""
    program = []
    for i in range(words):
        program.append(f"PIN AUX HIGH {15 if i == 0 else 14}")
        for j in range(width):
            if i or j:
                program.append("NEXT")
            program.append("PAYLOAD")
            for bit in range(8):
                program.append(f"SEND OUT {'LSB' if lsb else 'MSB'} 8")
                if sample:
                    # TAKE sees IN two ticks ago, at the clock transition.
                    program.extend(["PIN CLK HIGH 2", "TAKE IN MSB 14"])
                else:
                    program.append("PIN CLK HIGH 16")
                program.append("PIN CLK LOW 6" if bit == 7 and j+1 < width else "PIN CLK LOW 8")
        program.extend(["PIN AUX LOW 1", "PIN OUT HIGH 23"])
    return _asm(program)


def _words(out, clk, aux, n, bits, lsb=False):
    """Reconstruct the bus by counting strobes inside measured select intervals."""
    gates, pulses = _asserted(aux), _asserted(clk)
    _ok(len(gates) == n and len(pulses) == n*bits, "clock or gate count")
    result = []
    cursor = 0
    for j, (lo, hi) in enumerate(gates):
        _ok(lo == cursor and hi-lo == 16+32*bits, "select timing")
        _ok(_stable(out,lo,lo+16) == 1, "lead idle")
        samples = []
        for i in range(bits):
            a,b = pulses[j*bits+i]
            _ok(a == lo+24+32*i and b == a+16, "clock phase")
            samples.append(_stable(out,a-8,b+8))
        if lsb:
            samples = [v for k in range(0,bits,8) for v in samples[k:k+8][::-1]]
        _ok(out[hi] == out[hi-1] and _stable(out,hi+1,hi+24) == 1, "deselect")
        result.append(_integer(samples))
        cursor = hi+24
    _ok(_stable(out,cursor,len(out)) == 1, "idle")
    return result


def _adc(out, clk, aux):
    cmd, = _words(out, clk, aux, 1, 24)
    _ok(cmd & 0xff8fff == 0x018000, "ADC start, single-ended mode or padding")
    return bytes([cmd >> 12 & 7])


def _adc_reply(value):
    """Test peer. The first 13 clocks are pulled high, then null and 10 data bits."""
    received = 0xfff800 | value
    edges, previous = [], 1
    for i in range(13,24):
        bit = (received >> (23-i)) & 1
        if previous != bit:
            edges.append((16 + i*32 - 6, bit))
            previous = bit
    if not previous:
        edges.append((786,1))
    return edges


def _dds(out, clk, aux):
    start, lo, hi, run = _words(out,clk,aux,4,16)
    _ok((start,run) == (0x2100,0x2000) and lo>>14 == hi>>14 == 1, "B28 reset and FREQ0")
    return (((hi & 16383)<<14) + (lo & 16383)).to_bytes(4,'big')


def _rtc(out, clk, aux):
    word, = _words(out,clk,aux,1,16,True)
    seconds = word & 255
    _ok(word >> 8 == 0x80 and seconds >> 4 <= 5 and seconds & 15 <= 9,
        "seconds write, CH or BCD")
    return bytes([(seconds>>4)*10 + (seconds & 15)])


def _thermocouple():
    code = ["PAYLOAD", "SEND OUT MSB 1"]
    for bit in range(16):
        code.extend(["WAIT IN LOW 6", "PIN CLK HIGH 1"])
        if bit < 15:
            code.extend(["NEXT", "PAYLOAD"] if bit == 7 else ["DELAY 2"])
            code.append("SEND OUT MSB 1")
        code.extend(["WAIT IN HIGH 6", "PIN CLK LOW 1"])
    return _asm(code)


def _thermo(out, clk, aux):
    strobes = _asserted(clk)
    _ok(len(strobes) == 16 and not any(aux) and out[0] == 1, "read clocks")
    start = strobes[0][0]
    data = []
    for i,(a,b) in enumerate(strobes):
        _ok(a == start+32*i and b-a == 16, "external clock phase")
        data.append(_stable(out, a-29 if i else 1, a+3))
    word = _integer(data)
    _ok(_stable(out,strobes[-1][0]+3,len(out)) == 1, "release")
    _ok(word & 0x8007 == 1, "sign, open probe, ID or pull-up")
    return (word >> 3).to_bytes(2,'big')


def _clock(offset):
    return [(offset+16*i, i%2) for i in range(32)]


def _sht_code():
    seq = ["PAYLOAD", "PIN CLK HIGH 4", "PIN OUT LOW 4", "PIN CLK LOW 8",
           "PIN CLK HIGH 4", "PIN OUT HIGH 4", "PIN CLK LOW 4"]
    seq.extend(["SEND OUT MSB 4", "PIN CLK HIGH 8", "PIN CLK LOW 4"]*7)
    return _asm(seq + ["SEND OUT MSB 4", "PIN CLK HIGH 8", "MASK UO 3 1 1",
                       "WAIT IN LOW 2", "PIN CLK HIGH 8", "PIN CLK LOW 2",
                       "WAIT IN HIGH 2", "PIN AUX HIGH 8"])


def _sht(out, clk, aux):
    pulses = _asserted(clk)
    _ok(len(pulses)==11 and pulses[:2] == [(1,9),(17,25)], "transmission start clock")
    _ok(_asserted(out[:29],0) == [(5,21)], "transmission start data")
    bits = []
    for i,(a,b) in enumerate(pulses[2:10]):
        _ok(a == 33+i*16 and b-a == 8, "measurement clock")
        bits.append(_stable(out,a-4,min(b+4,153)))
    op = _integer(bits)
    _ok(op in (3,5) and _stable(out,153,len(out)) == 1, "command or data release")
    a,b = pulses[-1]
    status = _asserted(aux)
    _ok(157 <= a <= 160 and b-a == 8 and len(status) == 1, "ACK clock")
    _ok(b+3 <= status[0][0] <= b+8 and status[0][1]-status[0][0] == 8, "ACK release")
    return bytes([op])


def _gauge_code():
    seq = ["WAIT IN LOW 32", "DELAY 4000", "DELAY 4000", "DELAY 2999"]
    for i in range(52):
        if i % 8 == 0:
            if i:
                seq.append("NEXT")
            seq.append("PAYLOAD")
        seq.extend(["SEND OUT LSB 75", "PIN CLK HIGH 150",
                    "PIN CLK LOW 73" if i%8 == 7 else "PIN CLK LOW 75"])
    return _asm(seq + ["TEST IN HIGH 1"])


def _gauge(out, clk, aux):
    pulses = _asserted(clk)
    _ok(len(pulses) == 52 and not any(aux), "Digimatic d1 length")
    t = pulses[0][0]-75
    _ok(t >= 11003 and _stable(out,0,t) == 1, "gauge turnaround")
    values = []
    for i,(a,b) in enumerate(pulses):
        _ok(a == t+75+300*i and b-a == 150, "CK phase")
        values.append(_stable(out,a-75,b+75))
    _ok(out[t+15600] == values[-1] and _stable(out,t+15601,len(out)) == 1, "release")
    d = [_integer(values[i:i+4][::-1]) for i in range(0,52,4)]
    _ok(d[:4] == [15]*4 and d[4] in (0,8) and max(d[5:11]) <= 9, "header or BCD")
    _ok(d[11:] == [3,0], "thousandths of a millimetre required")
    microns = int(''.join(map(str,d[5:11])))
    return (-microns if d[4] else microns).to_bytes(4,'big',signed=True)


def _imager_code():
    """Two complete SI windows. Keep the selector cost inside the dark interval."""
    code = []
    for scan in range(2):
        code += ["PIN AUX HIGH 4", "PIN CLK HIGH 4", "PIN CLK LOW 2", "PIN AUX LOW 2"]
        for k in range(8):
            tag = f"scan{scan}_{k}"
            code.extend([tag+":", "PIN CLK HIGH 4", "PIN CLK LOW 2", "LOOP 16 "+tag, "DELAY 1"])
        if not scan:
            code.extend(["X_PAYLOAD", "ANDI 1", "JXZ quick", "DELAY 395", "JMP second",
                         "quick:", "DELAY 196", "second:"])
    return _asm(code + ["DELAY 200"])


def _imager(out,clk,aux):
    gates = _asserted(aux)
    pulses = _asserted(clk)
    _ok(len(gates) == 2 and len(pulses) == 258 and all(out), "scan size")
    _ok(gates[0][0] == 0, "first SI")
    for n,(a,b) in enumerate(gates):
        _ok(b-a == 10, "SI width")
        for i in range(129):
            c,d = pulses[129*n+i]
            _ok(c == a+4+8*i and d-c == 4, "read clock")
        _ok((gates[1][0] if n == 0 else len(clk)) - d >= 160, "array settle")
    period = gates[1][0]
    _ok(period in (1236,1436), "integration cadence")
    return period.to_bytes(2,'big')


def _step_code():
    # A zero nibble parks immediately. Bounded expansion also lets the
    # assembler check the entire watchdog range without modelling X.
    lines = ["PAYLOAD","SEND OUT MSB 1","WAIT IN LOW 4","X_PAYLOAD","ANDI 15","JXZ end"]
    for _ in range(15):
        lines.extend(["PIN CLK HIGH 3","PIN CLK LOW 3","ADDI 255","JXZ end","DELAY 2"])
    return _asm(lines + ["end:","DELAY 4"])


def _steps(out, clk, aux):
    pulses = _asserted(clk)
    _ok(1 <= len(pulses) <= 15 and not any(aux) and out[0] == 1, "pulse count")
    first = pulses[0][0]
    _ok(first >= 5, "direction setup")
    for i,(a,b) in enumerate(pulses):
        _ok(a == first+i*10 and b-a == 3, "step rate")
    # Last high -> low (3), ADDI (1), taken JXZ (2), final hold (4).
    stop = pulses[-1][1]+10
    direction = _stable(out,1,stop)
    _ok(_stable(out,stop,len(out)) == 1, "park")
    return bytes([direction,len(pulses)])


def _quadrature_code():
    lines = ["X_PAYLOAD", "ANDI 1", "JXZ reverse", "DELAY 1"]
    for order in ((2,6,4,0),(4,6,2,0)):
        for i,state in enumerate(order*4):
            # The active-low index occupies only the first phase.
            lines.extend([f"MASK UO 7 {state + int(i != 0)} 4", "DELAY 46"])
        if order[0] == 2:
            lines.extend(["JMP park", "reverse:"])
    return _asm(lines + ["park:", "DELAY 5"])


def _quadrature(out,clk,aux):
    _ok(_asserted(out,0) == [(4,54)], "index width and phase")
    trace = [a*2+b for a,b in zip(clk,aux)]
    edges = [i for i in range(1,len(trace)) if trace[i] != trace[i-1]]
    _ok(trace[0] == trace[-1] == 0 and edges == list(range(4,804,50)), "A/B cadence")
    cycle = (0,2,3,1)
    directions = {(cycle.index(trace[i]) - cycle.index(trace[i-1])) % 4 for i in edges}
    _ok(directions in ({1},{3}), "direction reversal or simultaneous edges")
    return bytes([int(directions == {1}), len(edges)])


def _hold(level, length):
    chunks = [f"PIN OUT {level} 1"]
    length -= 1
    while length:
        chunks.append(f"DELAY {min(4096,length)}")
        length -= min(4096,length)
    return chunks


def _acceleration_code():
    code = ["X_PAYLOAD","ANDI 1","JXZ negative","DELAY 1"]
    for low in (5000,3000):
        code.extend((_hold("LOW",low)+_hold("HIGH",8000-low))*2)
        if low == 5000:
            code.extend(["JMP park","negative:"])
    return _asm(code+["park:","DELAY 1"])


def _acceleration(out,clk,aux):
    pulses = _asserted(out,0)
    _ok(len(pulses) == 2 and pulses[0][0] == 4, "axis start or period count")
    (a,b),(c,d) = pulses
    _ok(c-a == 8000 and b-a == d-c and b-a in (3000,5000), "axis duty")
    return ((b-a-4000)//1000).to_bytes(1,"big",signed=True)


def _irig_code():
    code = _hold("LOW",8000)+_hold("HIGH",1996)
    for bit in range(4):
        code += ["X_PAYLOAD", f"ANDI {1<<bit}", f"JXZ zero{bit}", "DELAY 1"]
        reserve = 4 if bit < 3 else 0
        code += _hold("LOW",5000)+_hold("HIGH",5000-reserve-2)
        code += [f"JMP done{bit}", f"zero{bit}:"]
        code += _hold("LOW",2000)+_hold("HIGH",8000-reserve)
        code += [f"done{bit}:"]
    return _asm(code+_hold("LOW",2000)+_hold("HIGH",8000))


def _irig(out,clk,aux):
    pulses = _asserted(out,0)
    _ok([a for a,b in pulses] == list(range(0,60000,10000)), "DCLS position")
    lengths = [b-a for a,b in pulses]
    _ok(lengths[0] == 8000 and lengths[-1] == 2000, "reference or separator")
    _ok(all(n in (2000,5000) for n in lengths[1:5]), "DCLS pulse width")
    units = sum((n==5000)<<i for i,n in enumerate(lengths[1:5]))
    _ok(units <= 9, "second units BCD")
    return bytes([units])


# Serial words, conversion reads and acknowledgments. In each SPI example
# the host supplies all register values. No two devices share physical pins.
CASES = [
    _case("MCP3008", "sampled ADC",
          "https://ww1.microchip.com/downloads/aemDocuments/documents/MSLD/ProductDocuments/DataSheets/MCP3004-MCP3008-Data-Sheet-DS20001295.pdf#page=21",
          8, "select via AUX and sample a 250 kHz single-ended SPI read on IN into RX including pull-up padding and null, excluding conversion physics",
          _serial(1,3,sample=True), _adc,
          [_trial("018000","00",900,"clk",166,_adc_reply(341),"fff955"),
           _trial("01f000","07",900,"out",277,_adc_reply(682),"fffaaa")]),

    _case("AD9833", "waveform generator",
          "https://www.analog.com/en/resources/app-notes/an-1070.html",
          8, "send reset, two 14-bit tuning halves and enable on OUT with inverted SCLK and active AUX select, excluding synthesis or analog output",
          _serial(4,2), _dds,
          [_trial("21004567448d2000","01234567",2300,"clk",893),
           _trial("21006dcb403f2000","000fedcb",2300,"aux",1777)]),

    _case("DS1302", "clock register",
          "https://www.analog.com/media/en/technical-documentation/data-sheets/DS1302.pdf#page=8",
          4, "send the LSB-first seconds write with CE on AUX and oscillator enabled, assuming write protection clear and omitting timekeeping",
          _serial(1,2,lsb=True), _rtc,
          [_trial("8017","11",600,"out",284), _trial("8059","3b",600,"clk",154)]),

    _case("MAX6675", "clocked conversion",
          "https://www.analog.com/media/en/technical-documentation/data-sheets/max6675.pdf#page=5",
          8, "model an already-selected thermocouple reply in quarter degrees C on OUT with IN falling strobes mirrored inverted on CLK, treating high-Z D0 as pulled high",
          _thermocouple(), _thermo,
          [_trial("0c81","0190",700,"out",173,_clock(44)),
           _trial("0329","0065",700,"clk",317,_clock(108))]),

    _case("Sensirion SHT1x", "measurement handshake",
          "https://sensirion.com/en/media/documents/BD45ECB5/61642783/Sensirion_Humidity_Sensors_SHT1x_Datasheet.pdf#page=6",
          4, "generate the transmission start, issue a measurement command and observe split IN acknowledgment with AUX completion, excluding conversion time and open drain",
          _sht_code(), _sht,
          [_trial("03","03",206,"out",62,[(154,0),(166,1)]),
           _trial("05","05",206,"aux",173,[(155,0),(167,1)])]),

    _case("Mitutoyo Digimatic d1", "measurement handshake",
          "https://manual.mitutoyo.co.jp/download/pdf?id=150043&type=web#page=13",
          1, "respond to IN request after 11 ms with a signed six-digit BCD reading in micrometres, 150 us inverted clock phases and no electrical drive model",
          _gauge_code(), _gauge,
          [_trial("ffff0020543600","00000998",29500,"clk",16772,[(120,0),(12800,1)]),
           _trial("ffff0810323500","fffffb2d",29500,"out",21220,[(754,0),(14200,1)])]),

    _case("TSL1401CL", "line scan",
          "https://look.ams-osram.com/m/3ee0d6d48c7a2cc7/original/TSL1401CL-DS000136.pdf#page=16",
          8, "generate two AUX SI pulses with 129 clocks each at 1 MHz and payload-selected settling intervals, omitting analog pixel data",
          _imager_code(), _imager,
          [_trial("00","04d4",2800,"clk",534), _trial("01","059c",2800,"aux",1440)]),

    _case("A4988 STEP DIR", "step control",
          "https://www.allegromicro.com/~/media/files/datasheets/a4988-datasheet.pdf#page=6",
          1, "gate a 1 to 15 step burst on a synthetic active-low IN trigger with DIR on OUT and STEP on CLK, omitting motor behavior",
          _step_code(),
          _steps, [_trial("06","0006",300,"clk",102,[(64,0),(100,1)]),
                   _trial("8d","010d",300,"out",174,[(113,0),(132,1)])]),

    _case("Quadrature ABZ", "incremental encoder",
          "https://knowledge.ni.com/KnowledgeArticleDetails?id=kA03q000000x1riCAA&l=en-US",
          1, "emit a four-cycle synthetic revolution on CLK and AUX with one active-low OUT index and 50 us states, excluding mechanical noise",
          _quadrature_code(), _quadrature,
          [_trial("01","0110",825,"aux",215),_trial("00","0010",825,"out",22)]),

    _case("ADXL202E", "inertial duty cycle",
          "https://www.analog.com/media/en/technical-documentation/data-sheets/adxl202e.pdf#page=1",
          1, "emit two inverted 8 ms single-axis periods for nominal plus or minus one g on OUT, excluding calibration and analog response",
          _acceleration_code(), _acceleration,
          [_trial("00","ff",16400,"out",5560), _trial("01","01",16400,"out",9940)],False),

    _case("IRIG-B DCLS", "time distribution",
          "https://www.etep.com/resources/irig-b-time-code-history",
          1, "emit inverted OUT slots 0 to 5 only with reference, four seconds-unit bits and a zero position, omitting the rest of the second",
          _irig_code(), _irig,
          [_trial("03","03",60500,"out",22777),_trial("09","09",60500,"out",14752)],False),
]
