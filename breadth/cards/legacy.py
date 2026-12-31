"""Finite historical interface experiments. All payloads and peers are synthetic.

OUT/IN idle high. CLK/AUX idle low. Inverted wire names and reduced buses are
called out in the scopes. Timing is in ideal digital clocks, with no attached
hardware, operating-system integration, media images or analog recordings.
"""
from itertools import groupby


def _ok(value, error):
    if not value:
        raise ValueError(error)


def _card(name, family, url, rate, scope, program, read, trials, wide=True):
    return dict(name=name, family=family, url=url, clock=rate, wide=wide,
                scope=f"At {rate} MHz, {scope}.", asm="\n".join(program+["HALT"])+"\n",
                decode=read, trials=trials)


def _test(tx, decoded, ticks, line, index, inputs=(), rx=None):
    t = dict(tx=bytes.fromhex(tx), ticks=ticks, input=list(inputs),
             expected=bytes.fromhex(decoded), damage=(line,index))
    if rx is not None:
        t["rx"] = bytes.fromhex(rx)
    return t


def _level(wire, start, end):
    _ok(0<=start<end<=len(wire) and wire[start] in (0,1)
        and wire.count(wire[start],start,end)==end-start, "unstable or truncated level")
    return wire[start]


def _spans(wire, active=1):
    t, pulses = 0,[]
    for state, block in groupby(wire):
        _ok(state in (0,1), "logic value")
        n = sum(1 for _ in block)
        if state==active:
            pulses.append((t,t+n))
        t += n
    return pulses


def _number(bits):
    return int(''.join(map(str,bits)),2)


def _paths(a, b):
    return ["X_PAYLOAD","ANDI 1","JXZ alt"]+b+["JMP done","alt:"]+a+["done:"]


# Z80. Begin T1 at tick 16. /WAIT is sampled at T2 falling by issuing
# TAKE two ticks later to account for the input synchronizer. If /WAIT
# remains low after one inserted Tw the second sample rejects the job.
def _z80_path(h, lead):
    ok = f"go{h}"
    return [f"DELAY {16+h-lead}", "MASK UO 7 2 1", f"DELAY {2*h+1}",
            "TAKE IN MSB 1", f"J1 {ok}", f"DELAY {2*h-2}",
            "TEST IN HIGH 3", ok+":", f"DELAY {h-5}",
            "MASK UO 7 5 1", f"DELAY {h-1}", "MASK UO 7 4 1",
            f"DELAY {2*h-1}", "MASK UO 7 5 1", f"DELAY {h-1}",
            "MASK UO 7 1 1"]


def _z80(out, clk, aux):
    rd, rf, req = _spans(clk), _spans(aux), _spans(out,0)
    _ok(len(rd)==1 and len(rf)==1 and len(req)==2, "fetch/refresh count")
    begin, end = rd[0]
    step = begin-16
    _ok(step in (8,16) and end-begin in (3*step,5*step), "T2 wait extension")
    _ok(req[0]==rd[0] and req[1]==(end+step,end+3*step)
        and rf[0]==(end,end+4*step), "MREQ or refresh phase")
    return bytes([32//step,int(end-begin>3*step)])


# MC68000 read. 80 MHz sample clock, eight ticks per state, /AS active
# from S2 to S7. /DTACK low at the end of S4 permits normal termination.
def _m68k_path(mask, lead):
    extra,finish = f"tw{mask}",f"end{mask}"
    return [f"DELAY {16-lead}",f"MASK UO 7 {mask} 8","DELAY 18",
            "TAKE IN MSB 1",f"J1 {extra}","DELAY 10",f"JMP {finish}",
            extra+":","DELAY 13","TEST IN LOW 1","DELAY 13",
            finish+":","MASK UO 7 1 8"]


def _m68k(out, clk, aux):
    address,upper,lower = _spans(out,0),_spans(clk),_spans(aux)
    _ok(len(address)==1 and len(upper)+len(lower)==1, "byte strobes")
    _ok((upper or lower)==address, "AS/strobe skew")
    begin,end = address[0]
    _ok(begin==16 and end in (56,72), "DTACK sampling cadence")
    return bytes([int(bool(lower)),(end-56)//16])


# Parallel handshakes. The unused data bit positions are all assumed low.
def _print_program():
    send = ["WAIT IN LOW 4","PAYLOAD","SEND CLK LSB 1","PAYLOAD","SEND AUX MSB 1",
            "DELAY 4","PIN OUT LOW 8","PIN OUT HIGH 4","WAIT IN HIGH 4"]
    return send+["NEXT"]+send+["WAIT IN LOW 4","DELAY 8"]


def _printer(out, clk, aux):
    strobe = _spans(out,0)
    _ok(len(strobe)==2, "strobe count")
    items = []
    for a,b in strobe:
        _ok(b-a==8, "1 us strobe")
        items.extend((a,_level(clk,a-4,b+4)+128*_level(aux,a-4,b+4)))
    _ok(0<items[0]<items[2]-16<240, "BUSY sequencing")
    return bytes(items)


def _scsi_program():
    # TX=0 or 1. Present DB0 plus DB(P), including odd parity.
    send = ["X_PAYLOAD","TX_X","SEND CLK LSB 1","XORI 1","TX_X","SEND AUX LSB 1",
            "DELAY 7","PIN OUT LOW 1","WAIT IN LOW 3","PIN OUT HIGH 2","WAIT IN HIGH 3"]
    return send+["NEXT"]+send+["DELAY 4"]


def _scsi(out, clk, aux):
    requests = _spans(out,0)
    _ok(len(requests)==2, "REQ count")
    data = []
    for start,stop in requests:
        value = _level(clk,start-8,stop+2)
        _ok((_level(aux,start-8,stop+2)^value)==1, "SCSI odd parity")
        _ok(4<stop-start<160, "ACK delay")
        data.extend((value,start,stop))
    _ok(data[1]==13 and data[4]-data[2]>=16, "handshake order")
    return bytes(data)


def _iec_program():
    body = ["PAYLOAD","PIN CLK HIGH 1","WAIT IN LOW 4","WAIT IN HIGH 4",
            "DELAY 37","PIN CLK LOW 1"]
    for i in range(8):
        body += ["SEND OUT LSB 69","PIN CLK HIGH 60","PIN CLK LOW 1"]
    return body+["PIN OUT HIGH 1","WAIT IN LOW 8","PIN AUX HIGH 2",
                 "WAIT IN HIGH 8","PIN AUX LOW 3"]


def _iec(out, clk, aux):
    pulses, receipt = _spans(clk),_spans(aux)
    _ok(len(pulses)==9 and len(receipt)==1, "talker clock/receipt count")
    first,fall = pulses[0]
    _ok(first==1 and 40<fall<200, "listener ready window")
    bits = []
    for i,(a,b) in enumerate(pulses[1:]):
        _ok(a==fall+70+i*130 and b-a==60, "talker setup/valid interval")
        bits.append(_level(out,a-69,b+1))
    end = pulses[-1][1]
    _ok(all(out[end+1:]) and end<receipt[0][0]<end+1000, "listener ACK window")
    return bytes([_number(bits[::-1]),fall,receipt[0][0]-end])


def _inmos_program():
    send = ["X_PAYLOAD","XORI 255","TX_X","PIN OUT LOW 16"]+["SEND OUT LSB 8"]*8
    # /ACK is normalized active low here. A short or long acknowledgement
    # fails one of the two boundary checks. This fixture uses late ACKs.
    return send+["PIN OUT HIGH 8","WAIT IN LOW 4","DELAY 6","TEST IN LOW 1",
                 "TEST IN HIGH 1","NEXT"]+send+["PIN OUT HIGH 8","WAIT IN LOW 4",
                 "DELAY 6","TEST IN LOW 1","TEST IN HIGH 1"]


def _inmos(out, clk, aux):
    t = 0
    fields = []
    for i in range(2):
        k = out.find(b'\0',t)
        _ok(k>=t and _level(out,k,k+16)==0, "link data prefix")
        payload = [1-_level(out,k+16+j*8,k+24+j*8) for j in range(8)]
        _ok(_level(out,k+80,k+88)==1, "link stop")
        if i:
            _ok(12<=k-t<200, "late ACK gap")
            fields.append(k-t)
        fields.append(_number(payload[::-1]))
        t = k+88
    _ok(all(out[t:]), "link idle")
    return bytes(fields)


# Sega six-button pad. OUT mirrors the received TH level to make every
# slot visible, CLK and AUX represent normalized D0 and D1 assertions.
def _pad_path(button):
    seq = []
    for i in range(8):
        high = i%2
        active = {4:6,5:button}.get(i,0)
        seq += ["WAIT IN HIGH 3" if high else "WAIT IN LOW 3",f"MASK UO 7 {high+active} 2"]
    return seq


def _sega(out, clk, aux):
    phases = _spans(out,0)
    _ok(len(phases)==4, "TH sequence")
    slots = []
    for i,(lo,hi) in enumerate(phases):
        end = phases[i+1][0] if i<3 else hi+10
        _ok(10<=hi-lo<=100 and 10<=end-hi<=100, "TH period")
        for a,b in ((lo,hi),(hi,end)):
            slots.append(_level(clk,a,b)+2*_level(aux,a,b))
    _ok(slots[:5]==[0,0,0,0,3] and slots[6:]==[0,0], "identification or neutral")
    return bytes((slots[5],phases[0][0],phases[-1][1]))


def _th(step):
    return [(16+i*step,i%2) for i in range(8)]


def _uart(bits, width):
    def span(op, time):
        return [f"{op} {min(time,256)}"]+([f"DELAY {time-256}"] if time>256 else [])
    seq = []
    for i in range(3):
        if i:
            seq.append("NEXT")
        seq += ["PAYLOAD"]+span("PIN OUT LOW",width)
        for _ in range(bits):
            seq += span("SEND OUT LSB",width)
        seq += span("PIN OUT HIGH",width-(2 if i<2 else 0))
    return seq


def _chars(out, width, bits):
    t = 1
    result = []
    _ok(out[0]==1, "idle")
    for _ in range(3):
        cells = []
        for _ in range(bits+2):
            cells.append(_level(out,t,t+width))
            t += width
        _ok(cells[0]==0 and cells[-1]==1, "UART start or stop")
        result.append(_number(cells[1:-1][::-1]))
    _ok(all(out[t:]), "mark")
    return result


def _ikbd(out, clk, aux):
    tag,x,y = _chars(out,128,8)
    _ok(248<=tag<=251 and (x or y), "relative mouse packet")
    return bytes([tag&3,x,y])


def _ms(out, clk, aux):
    head,lo_x,lo_y = _chars(out,833,7)
    _ok(head>=64 and max(lo_x,lo_y)<64, "mouse packet phase")
    x = ((head&3)<<6)|lo_x
    y = ((head&12)<<4)|lo_y
    return bytes([(head>>4)&3,x,y])


# Tape and disk read-channel examples, all on synthetic data.
def _trs_program():
    bipole = ["PIN CLK HIGH 125","MASK UO 6 4 1","DELAY 124","PIN AUX LOW 1"]
    seq = []
    for i in range(8):
        seq += bipole+["DELAY 745","X_PAYLOAD",f"ANDI {128>>i}",f"JXZ gap{i}","DELAY 1"]
        seq += bipole+["DELAY 747",f"JMP next{i}",f"gap{i}:","DELAY 1000",f"next{i}:"]
    return seq


def _trs(out, clk, aux):
    up,down = _spans(clk),_spans(aux)
    _ok(len(up)==len(down) and 8<=len(up)<=16, "bipolar count")
    ones = []
    sync = []
    for (a,b),(c,d) in zip(up,down):
        _ok(a%1000==0 and a<16000 and b==c==a+125 and d==b+125, "pulse width")
        (ones if a%2000 else sync).append(a//2000)
    _ok(sync==list(range(8)) and len(clk)>=16000, "500 baud clocks")
    return bytes([sum(128>>i for i in ones)])


def _cassette():
    # 1667 us cells with 125 us or 94 us half-periods. Finish each cell
    # with a shortened high interval to restart phase at the boundary.
    def tone(i, mark, extra):
        h,n = (94,8) if mark else (125,6)
        total = 1667-2*h*n-h-extra
        tag = f"f{h}_{i}"
        return [tag+":",f"PIN OUT LOW {h}",f"PIN OUT HIGH {h-2}",f"LOOP {n} {tag}",
                "DELAY 1",f"PIN OUT LOW {h}",f"PIN OUT HIGH {total}"]
    seq = tone(0,False,4)
    for i in range(8):
        seq += ["X_PAYLOAD",f"ANDI {1<<i}",f"JXZ space{i}","DELAY 1"]
        seq += tone(i+1,True,6)+[f"JMP end{i}",f"space{i}:"]
        seq += tone(i+1,False,4)+[f"end{i}:"]
    return seq+["DELAY 4"]+tone(9,True,0)


def _atari(out, clk, aux):
    symbols = []
    _ok(len(out)>=16670 and all(out[16670:]), "cassette span")
    for i in range(10):
        lows = _spans(out[1667*i:1667*(i+1)],0)
        _ok(len(lows) in (7,9), "tone count")
        mark = len(lows)==9
        half = 94 if mark else 125
        for j,(start,stop) in enumerate(lows):
            _ok(stop-start==half and start==2*j*half, "tone pitch")
        symbols.append(int(mark))
    _ok(symbols[0]==0 and symbols[-1]==1, "cassette framing")
    return bytes([_number(symbols[1:-1][::-1])])


def _gcr_program():
    # First five GCR octets encode four variable header bytes. The other
    # five are the fixed disk ID pair and the two 0F padding bytes.
    seq = ["PIN OUT LOW 8","PIN OUT HIGH 160","DELAY 159","PAYLOAD"]
    tail = (0x72,0xdd,0x25,0x55,0x55)
    for i in range(10):
        if 0<i<5:
            seq += ["NEXT","PAYLOAD"]
        elif i>=5:
            seq += [f"BYTE {tail[i-5]}"]
        seq += ["SEND OUT MSB 8"]*7+[f"SEND OUT MSB {6 if i<4 else 7 if i<9 else 8}"]
    return seq


def _gcr(out, clk, aux):
    alphabet = (10,11,18,19,14,15,22,23,9,25,26,27,13,29,30,21)
    _ok(_level(out,0,8)==0 and _level(out,8,328)==1, "40-bit sync")
    data = [_level(out,k,k+8) for k in range(328,968,8)]
    nibbles = [alphabet.index(_number(data[i:i+5])) for i in range(0,80,5)]
    tag,cs,sector,track,x,y,a,b = [(u<<4)|v for u,v in
                                    zip(nibbles[::2],nibbles[1::2])]
    _ok(tag==8 and a==b==15 and 31<=track<=35 and sector<17, "zone 0 header")
    _ok(cs==sector^track^x^y and all(out[968:]), "header checksum")
    return bytes((track,sector,x,y))


CASES = [
    _card("Z80 M1 fetch and refresh", "Processor bus",
          "https://www.bitsavers.org/components/zilog/z80/03-0029-01_Z80_CPU_Technical_Manual_1977.pdf#page=18",64,
          "OUT=/MREQ, CLK=read and AUX=refresh track one 2 or 4 MHz fetch with zero or one IN=/WAIT extension at T2 falling, excluding address, data and instruction execution",
          _paths(_z80_path(16,4),_z80_path(8,3)),_z80,
          [_test("00","0200",190,"aux",120,rx="01"),
           _test("01","0401",125,"out",42,[(24,0),(51,1)],"00"),
           _test("01","0400",125,"clk",39,[(24,0),(39,1)],"01")]),
    _card("MC68000 byte read", "Processor bus",
          "https://www.nxp.com/docs/en/reference-manual/MC68000UM.pdf#page=45",80,
          "OUT=/AS and CLK/AUX assert upper/lower read strobes for one 5 MHz byte cycle, sampling IN=/DTACK after S4 for zero or one wait, excluding data and errors",
          _paths(_m68k_path(2,4),_m68k_path(4,3)),_m68k,
          [_test("00","0000",96,"clk",40,[(32,0),(61,1)],"00"),
           _test("01","0101",96,"out",63,[(48,0),(77,1)],"01"),
           _test("01","0100",96,"aux",47,[(39,0),(61,1)],"00")]),
    _card("Centronics printer strobe", "Parallel peripheral",
          "https://files.support.epson.com/pdf/general/escp2ref.pdf#page=549",8,
          "OUT brackets two 1 µs active-low strobes gated by IN=BUSY, carrying D0 and D7 on CLK/AUX with D1–6 assumed zero and ACK omitted",
          _print_program(),_printer,
          [_test("0180","1f017380",205,"aux",118,[(20,0),(36,1),(104,0),(118,1),(160,0),(199,1)]),
           _test("8100","29818700",232,"out",44,[(30,0),(45,1),(124,0),(140,1),(185,0),(228,1)])]),
    _card("SCSI asynchronous DATA IN", "Parallel storage",
          "https://www.bitsavers.org/pdf/ansi/X3/X3.131-1986_SCSI.pdf#page=38",40,
          "a target drives OUT=/REQ, CLK=DB0 and AUX=odd parity for two bytes gated by IN=/ACK, assuming DB1–7 zero and omitting selection and phase lines",
          _scsi_program(),_scsi,
          [_test("0001","000d21 014355",128,"aux",22,[(30,0),(50,1),(82,0),(104,1)]),
           _test("0100","010d26 004d64",141,"out",85,[(35,0),(60,1),(97,0),(117,1)])]),
    _card("Commodore IEC talker", "Serial peripheral",
          "https://www.pagetable.com/201",1,
          "CLK and OUT send a non-EOI byte LSB-first after listener release on split IN, with its ACK marked by AUX and no ATN, arbitration or open-collector drive",
          _iec_program(),_iec,
          [_test("96","96461f",1300,"clk",152,[(8,0),(30,1),(1138,0),(1205,1)]),
           _test("2d","2d647b",1360,"out",133,[(9,0),(60,1),(1260,0),(1310,1)])]),
    _card("INMOS transputer link", "Processor link",
          "https://bitsavers.computerhistory.org/components/inmos/transputer/C012_Link_Adaptor.pdf#page=8",80,
          "OUT sends two inverted 10 Mbit/s data tokens gated by late two-bit ACKs on inverted IN, excluding overlapping ACKs and simultaneous inbound data",
          _inmos_program(),_inmos,
          [_test("833e","83243e",292,"out",8,[(112,0),(120,1),(249,0),(257,1)]),
           _test("a811","a84811",320,"out",176,[(148,0),(156,1),(279,0),(287,1)])],False),
    _card("Mega Drive six-button multiplex", "Game peripheral",
          "https://huguesjohnson.com/programming/genesis/6button/",1,
          "IN=TH selects eight response slots mirrored by OUT, with active-high D0/D1 on CLK/AUX showing neutral directions, six-button ID and Z/Y only, excluding timeout",
          _paths(_pad_path(2),_pad_path(4)),_sega,
          [_test("00","01139f",195,"clk",128,_th(20)),
           _test("01","0213bb",222,"aux",144,_th(24))]),
    _card("Atari ST IKBD relative report", "Input device",
          "https://x868k.com/retro/st/ikbd.html",1,
          "OUT transmits an F8–FB relative mouse report with signed deltas in 7812.5 baud 8N1, excluding mode changes and other keyboard traffic",
          _uart(8,128),_ikbd,
          [_test("f911fb","0111fb",3860,"out",1210),_test("fa853d","02853d",3860,"out",3750)],False),
    _card("Microsoft serial mouse", "Input device",
          "https://linuxman7.org/linux/man-pages/man4/mouse.4.html",1,
          "OUT sends one three-character 7N1 motion report at 833 µs per bit with split signed deltas, excluding modem lines and identification",
          _uart(7,833),_ms,
          [_test("6c113b","0211fb",22530,"out",7150),_test("52053d","01853d",22530,"out",22010)],False),
    _card("TRS-80 Model I cassette", "Tape coding",
          "https://www.toptensoftware.com/blog/trs-80-in-an-fpga-virtual-cassette-player/",1,
          "CLK/AUX represent the positive and negative halves of 250 µs sync and optional midpoint pulses for one 500 baud MSB-first byte, excluding the leader and analog channel",
          _trs_program(),_trs,
          [_test("c1","c1",16050,"aux",177),_test("36","36",16050,"clk",2040)]),
    _card("Atari 8-bit cassette FSK", "Tape coding",
          "https://www.atarimania.com/documents/atari-800-technical-reference-notes.pdf#page=196",1,
          "OUT approximates a 600 baud LSB-first character with 4000/5319 Hz square tones and phase restart at each 1667 µs cell, excluding records and exact POKEY phase",
          _cassette(),_atari,
          [_test("53","53",16710,"out",609),_test("be","be",16710,"out",1711)],False),
    _card("Commodore 1541 GCR header", "Disk coding",
          "https://www.pagetable.com/docs/Inside%20Commodore%20DOS.pdf#page=32",2,
          "OUT emits 40 sync ones and ten 250 kbit/s GCR octets for a zone-zero header with host-coded variable fields and fixed ID, excluding flux and sector data",
          _gcr_program(),_gcr,
          [_test("5265653a4b","21044142",1000,"out",192),
           _test("5265d57653","230d4142",1000,"out",473)],False),
]
