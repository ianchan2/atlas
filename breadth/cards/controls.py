"""Digital fixtures for event timing, instrumentation and fieldbus framing.

A trial exercises a finite pin contract. No motor model, transducer, analog bus,
equipment access or field data. CLK/AUX are additional active-high outputs.
OUT and IN are normally high. All stimulus and host fields are synthetic.
"""
from itertools import groupby


def _check(ok, why):
    if not ok:
        raise ValueError(why)


def _row(name, family, source, mhz, scope, program, decoder, trials, wide=False):
    return dict(name=name, family=family, url=source, clock=mhz, wide=wide,
                scope=f"At {mhz} MHz, {scope}.", asm="\n".join(program+["HALT"])+"\n",
                decode=decoder, trials=trials)


def _t(tx, message, ticks, flip, edges=(), rx=None):
    item = dict(tx=bytes.fromhex(tx), expected=bytes.fromhex(message), ticks=ticks,
                damage=flip, input=list(edges))
    if rx is not None:
        item["rx"] = bytes.fromhex(rx)
    return item


def _stable(w, a, b):
    _check(0 <= a < b <= len(w) and w[a] in (0,1) and w.count(w[a],a,b) == b-a,
           "unstable interval")
    return w[a]


def _windows(wire, level=1):
    offset = 0
    result = []
    for x, run in groupby(wire):
        _check(x in (0,1), "logic level")
        n = sum(1 for _ in run)
        if x == level:
            result.append((offset,offset+n))
        offset += n
    return result


def _number(bits):
    return int(''.join(map(str,bits)),2)


def _select(zero, one):
    return ["X_PAYLOAD", "ANDI 1", "JXZ clear"] + one + ["JMP done", "clear:"] + zero + ["done:"]


# One frame marker on IN, two full turns. The LOOP fallthrough saves one
# tick, recovered after each counted run and before each two-tooth gap.
def _wheel(half):
    seq = ["WAIT IN LOW 4"]
    for turn in range(2):
        for j, n in enumerate((16,16,16,10)):
            label = f"p{half}r{turn}t{j}"
            seq.extend([label+":", f"PIN OUT LOW {half}", f"PIN OUT HIGH {half-2}",
                        f"LOOP {n} {label}", "DELAY 1"])
        seq.append(f"DELAY {4*half}")
    return seq


def _crank(out, clk, aux):
    teeth = _windows(out,0)
    _check(len(teeth)==116, "teeth")
    period = teeth[1][0]-teeth[0][0]
    _check(period in (200,400), "wheel pitch")
    for i,(lo,hi) in enumerate(teeth):
        _check((hi-lo)*2 == period, "tooth width")
        if i:
            _check(lo-teeth[i-1][0] == period*(3 if i==58 else 1), "missing pair")
    origin = teeth[0][0]
    _check(len(out) >= origin+120*period, "second gap")
    return (1000000//period).to_bytes(2,'big')+bytes([origin])


# Each change on IN advances exactly one Hall sector, regardless of speed.
def _hall_seq(codes):
    result = []
    for i,code in enumerate(codes*2):
        result.extend(["WAIT IN HIGH 3" if i%2 else "WAIT IN LOW 3", f"MASK UO 7 {code} 2"])
    return result


def _hall(out, clk, aux):
    states = [(x<<2)|(y<<1)|z for x,y,z in zip(aux,clk,out)]
    runs = [(state,sum(1 for _ in group)) for state,group in groupby(states)]
    _check(len(runs)==13 and runs[0][0]==runs[-1][0]==1, "electrical cycles")
    phase = {6:0,4:1,5:2,1:3,3:4,2:5}
    _check(all(code in phase for code,dwell in runs), "invalid Hall code")
    direction = (phase[runs[1][0]]-phase[1])%6
    pitch = runs[1][1]
    _check(direction in (1,5) and 16<=pitch<=160, "direction or period")
    for i,(code,dt) in enumerate(runs[1:],1):
        _check(phase[code] == (3+i*direction)%6, "non-adjacent Hall sector")
        _check(dt==pitch or i==12, "sector timing")
    return bytes((direction,pitch,runs[0][1]))


def _edges(start, pitch):
    return [(start+i*pitch,i%2) for i in range(12)]


# Each block emits 16 cycles in 640 us. The last loop exit leaves exactly
# one tick for a tach sample, preserving PWM frequency across all blocks.
def _fan_seq(high):
    seq = []
    for j in range(8):
        loop = f"p{high}_{j}"
        seq.extend([loop+":", f"PIN OUT LOW {40-high}", f"PIN OUT HIGH {high-2}",
                    f"LOOP 16 {loop}", "TAKE IN MSB 1"])
    return seq


def _fan(out, clk, aux):
    lows = _windows(out,0)
    _check(len(lows)==128, "PWM length")
    width = lows[0][1]-lows[0][0]
    _check(0<width<40, "PWM duty")
    for i,(lo,hi) in enumerate(lows):
        _check(hi-lo==width and lo==lows[0][0]+i*40, "25 kHz PWM")
    _check(lows[-1][0]+40<=len(out), "short final period")
    return bytes(((40-width)*100//40,))


# A single simulated sync edge arms eight 20 kHz periods. For each source
# transition turn the old channel off immediately, delay the other by 2 us.
def _pair_seq(edge):
    return ["WAIT IN LOW 4", f"sync{edge}:", "MASK UO 6 0 2",
            f"PIN CLK HIGH {edge-2}", "PIN CLK LOW 2", f"PIN AUX HIGH {48-edge-2}",
            f"LOOP 8 sync{edge}", "DELAY 1", "PIN AUX LOW 2"]


def _pair(out, clk, aux):
    a,b = _windows(clk),_windows(aux)
    _check(len(a)==len(b)==8 and _stable(out,0,len(out))==1, "phase count")
    start = a[0][0]-2
    boundary = a[0][1]-start
    for i,((rise,fall),(late,end)) in enumerate(zip(a,b)):
        t = start+50*i
        _check(rise==t+2 and fall==t+boundary and late==fall+2 and end==t+50,
               "dead time, overlap or phase")
    return bytes((start,boundary))


# XY2-100 16-bit standard mode. Host packs 001, X and parity MSB-first.
# SYNC changes with rising CLK, data settles nine ticks before falling CLK.
def _xy_program():
    seq = ["PAYLOAD"]
    for i in range(20):
        if i in (8,16):
            seq.extend(["NEXT", "PAYLOAD"])
        seq.extend([f"MASK UO 6 {6 if i<19 else 2} 1", "SEND OUT MSB 9",
                    f"PIN CLK LOW {8 if i in (7,15) else 10}"])
    return seq


def _xy(out, clk, aux):
    pulses = _windows(clk)
    _check(len(pulses)==20 and _windows(aux)==[(1,381)], "SYNC and CLK")
    bits = []
    for i,(a,b) in enumerate(pulses):
        _check(a==1+i*20 and b==a+10, "2 MHz falling edge")
        bits.append(_stable(out,b-9,b+10))
    _check(bits[:3]==[0,0,1] and sum(bits)%2==0, "control or parity")
    return _number(bits[3:-1]).to_bytes(2,'big')


# ADNS-2610 split port. OUT = SCK. CLK/AUX = SDIO value/drive request.
# Reading the optical sensor is synthetic. IN carries its independent byte.
def _adns_program():
    seq = ["PAYLOAD","PIN AUX HIGH 3"]
    for _ in range(8):
        seq += ["PIN OUT LOW 1","SEND CLK MSB 3","PIN OUT HIGH 4"]
    seq += ["PIN AUX LOW 1","DELAY 800"]
    for _ in range(8):
        seq += ["PIN OUT LOW 4","PIN OUT HIGH 2","TAKE IN MSB 2"]
    return seq


def _adns(out, clk, aux):
    pulses = _windows(out,0)
    _check(len(pulses)==16 and _windows(aux)==[(1,68)], "drive interval")
    addr = []
    for i,(a,b) in enumerate(pulses):
        _check(b-a==4 and a==4+i*8+(801 if i>=8 else 0), "read clock or turnaround")
        if i<8:
            addr.append(_stable(clk,a+1,b+4))
    _check(_number(addr) in (2,3), "delta address")
    return bytes([_number(addr)])


def _data(v):
    return [(869+i*8,(v>>(7-i))&1) for i in range(8)]+[(934,1)]


# Common asynchronous shifter. For 7E1 the queued octet includes parity.
# For 8E1 the lane accumulates XOR with a one-bit feedback polynomial.
def _span(line, n):
    return [f"{line} {min(256,n)}"]+([f"DELAY {n-256}"] if n>256 else [])


def _serial(n, period, even=False):
    seq = ["RESET_CODEC", "LDX 128", "POLY_HI_X"] if even else []
    for i in range(n):
        if i:
            seq.append("NEXT")
        seq += ["PAYLOAD"]
        if even:
            seq += ["PIN OUT LOW 1", "LDX 0", "CRC_HI_X", "X_PAYLOAD"]
            seq += [f"CRCP {bit}" for bit in range(8)]
            seq += [f"DELAY {period-12}"]
        else:
            seq += _span("PIN OUT LOW",period)
        for b in range(8):
            seq += _span("SEND OUT LSB",period-(2 if even and b==7 else 0))
        if even:
            seq += ["X_CRC_HI","TX_X"]+_span("SEND OUT MSB",period)
        seq += _span("PIN OUT HIGH",period-(2 if i<n-1 else 0))
    return seq


def _octets(out, start, count, period, data, parity):
    t = start
    result = []
    for _ in range(count):
        cells = []
        for _ in range(2+data+int(parity)):
            cells.append(_stable(out,t,t+period))
            t += period
        _check(cells[0]==0 and cells[-1]==1, "start/stop")
        if parity:
            _check(sum(cells[1:-1])%2==0, "character parity")
        result.append(_number(cells[1:1+data][::-1]))
    _check(all(out[t:]), "idle mark")
    return bytes(result)


def _tmc(out, clk, aux):
    _check(all(out[:1]), "idle")
    sync,addr,reg,crc = _octets(out,1,4,8,8,False)
    _check(sync==5 and addr<4 and reg in (2,6), "sync or register")
    # Polynomial long division on the transmitted data order. CRC itself
    # is an ordinary least-significant-bit-first UART character.
    value = int(''.join(f'{v:08b}'[::-1] for v in (sync,addr,reg)),2)<<8
    while value>=256:
        value ^= 0x107 << (value.bit_length()-9)
    _check(value==crc, "CRC-8")
    return bytes([addr,reg])


def _sdi(out, clk, aux):
    lead = _windows(out,0)
    _check(len(lead)>1 and lead[0]==(0,12000) and lead[1][0]==20400,
           "break/mark")
    command = _octets(out,20400,3,833,7,True)
    _check(48<=command[0]<=57 and command[1:]==b'M!', "measurement request")
    return command


def _meter(out, clk, aux):
    _check(all(out[:4]), "mark")
    sd,c,a,cs,ed = _octets(out,4,5,417,8,True)
    _check(sd==16 and ed==22 and c==64 and 1<=a<=250 and cs==(a+c)%256,
           "SND_NKE or checksum")
    return bytes((c,a))


def _fdl(out, clk, aux):
    _check(all(out[:2116]), "33-bit synchronization gap")
    sd,dest,src,fc,fcs,end = _octets(out,2116,6,64,8,True)
    _check((sd,fc,end)==(16,73,22) and src!=dest and max(src,dest)<=126,
           "status request header")
    _check(fcs==(dest+src+fc)%256, "FDL checksum")
    return bytes((dest,src))


CASES = [
    _row("60-2 crank reference", "Position reference",
         "https://wiki.speeduino.com/en/decoders/Missing_Tooth",1,
         "an IN falling edge starts two active-low 60−2 turns on OUT at 2500 or 5000 nominal rpm, excluding cam phase and analog pickup",
         _select(_wheel(200),_wheel(100)),_crank,
         [_t("00","09c4 35",48100,("out",120),[(50,0),(70,1)]),
          _t("01","1388 57",24100,("out",120),[(84,0),(97,1)])]),
    _row("120-degree BLDC Hall sequence", "Position reference",
         "https://www.ti.com/lit/an/slaa503/slaa503.pdf",1,
         "each IN toggle advances one sector on AUX/CLK/OUT for two forward or reverse electrical cycles, with no power stage or mechanical model",
         _select(_hall_seq([3,2,6,4,5,1]),_hall_seq([5,4,6,2,3,1])),_hall,
         [_t("00","015035",980,("clk",70),_edges(50,80)),
          _t("01","056e44",1330,("clk",92),_edges(65,110))],True),
    _row("Four-wire fan PWM and tach", "Pulse control",
         "https://www.konilabs.net/docs/standards/fan/intel_4wire_pwm_fans_specs_rev1_2.pdf#page=9",1,
         "OUT supplies 128 cycles at 25 kHz and IN samples an independent synthetic two-pulse-per-turn tach every 640 µs, excluding speed inference or regulation",
         _select(_fan_seq(10),_fan_seq(30)),_fan,
         [_t("00","19",5140,("out",200),[(300,0),(1580,1),(2860,0),(4140,1)],"33"),
          _t("01","4b",5140,("out",200),[(300,0),(2860,1)],"0f")]),
    _row("Complementary ePWM dead-band", "Pulse control",
         "https://www.ti.com/lit/an/sprad12a/sprad12a.pdf#page=10",1,
         "an IN falling edge starts eight CLK/AUX active-high complementary periods with 2 µs non-overlap on both edges, excluding gate delays or drive",
         _select(_pair_seq(20),_pair_seq(30)),_pair,
         [_t("00","2314",465,("aux",56),[(32,0),(50,1)]),
          _t("01","3f1e",500,("aux",94),[(60,0),(70,1)])],True),
    _row("XY2-100 standard axis", "Optical positioning",
         "https://lasia.org/LIA202001/xy2_100_specification.pdf#page=2",40,
         "one 16-bit X position plus host-packed control and even parity on OUT is sampled on 20 falling edges of 2 MHz CLK with AUX as SYNC, excluding Y/Z, differential pairs and continuous refresh",
         _xy_program(),_xy,
         [_t("34a970","a54b",420,("clk",180)),_t("232ed0","1976",420,("aux",383))],True),
    _row("ADNS-2610 motion read", "Optical position",
         "https://fab.cba.mit.edu/classes/863.09/people/labrune/files/camera/ADNS2610.pdf#page=13",8,
         "OUT clocks a delta X or Y address on CLK, drops AUX drive request, then samples synthetic IN after a ≥100 µs pause, using split SDIO with no electrical turnaround claim",
         _adns_program(),_adns,
         [_t("03","03",956,("out",600),_data(0xa6),"a6"),
          _t("02","02",956,("aux",72),_data(0x39),"39")],True),
    _row("TMC2209 UART register request", "Motion controller",
         "https://www.analog.com/media/en/technical-documentation/data-sheets/tmc2209_datasheet_rev1.08.pdf#page=19",1,
         "OUT sends a 125 kbaud read datagram for IFCOUNT or IOIN including a host-provided CRC, excluding slave reply and single-wire direction switching",
         _serial(4,8),_tmc,
         [_t("05 00 02 8f","0002",340,("out",78)),_t("05 02 06 34","0206",340,("out",318))]),
    _row("SDI-12 measurement command", "Field instrumentation",
         "https://www.sdi-12.org/archives.php?file_id=13#page=16",1,
         "OUT uses normalized high mark for a 12 ms break, 8.4 ms mark and 7E1 address/M/! at 833 µs per bit, excluding bus inversion, release and measurement reply",
         ["PIN OUT LOW 1","DELAY 4000","DELAY 4000","DELAY 3999",
          "PIN OUT HIGH 1","DELAY 4000","DELAY 4000","DELAY 398"]+_serial(3,833),_sdi,
         [_t("304d21","304d21",45420,("out",19222)),_t("b14d21","314d21",45420,("out",45123))]),
    _row("Wired M-Bus short frame", "Meter link",
         "https://m-bus.com/documentation-wired/05-data-link-layer",1,
         "OUT sends a five-byte SND_NKE request with lane-computed 8E1 parity at 417 µs per bit, excluding voltage modulation and acknowledgment",
         _serial(5,417,True),_meter,
         [_t("1040014116","4001",22960,("out",3930)),_t("1040074716","4007",22960,("out",8350))]),
    _row("PROFIBUS FDL status", "Industrial fieldbus",
         "https://www.acromag.com/wp-content/uploads/2019/06/Acromag_Intro_ProfibusDP_698A.pdf#page=17",12,
         "OUT supplies 33 mark bits and one SD1 status request at 187.5 kbit/s with lane-computed 8E1 parity, excluding differential drive, arbitration and DP exchange",
         ["DELAY 2112"]+_serial(6,64,True),_fdl,
         [_t("100201494c16","0201",6360,("out",812)),_t("100301494d16","0301",6360,("out",2750))]),
]
