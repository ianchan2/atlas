"""Complete named units on synthetic consumer links at their stated layers.

No carrier, analogue, cable or physical-device model. Host packets supply
variable data and any transmitted checks. The independent pin readers verify
the framing, timing and integrity fields before returning the named payloads.
OUT/IN idle high. CLK/AUX are spare outputs, idle low.
"""
from itertools import groupby
from functools import reduce
from operator import xor


def _check(ok, why):
    if not ok:
        raise ValueError(why)


def _example(name, family, url, mhz, scope, program, read, trials, wide=False):
    return dict(name=name, family=family, url=url, clock=mhz, wide=wide,
                scope=f"At {mhz} MHz, {scope}.", asm="\n".join(program+["HALT"])+"\n",
                decode=read, trials=trials)


def _test(tx, fields, ticks, damage, edges=(), rx=None):
    case = dict(tx=bytes.fromhex(tx), expected=bytes.fromhex(fields), ticks=ticks,
                damage=damage, input=list(edges))
    if rx is not None:
        case["rx"] = bytes.fromhex(rx)
    return case


def _level(wire, a, b):
    _check(0<=a<b<=len(wire) and wire[a] in (0,1) and wire.count(wire[a],a,b)==b-a,
           "level changed within interval")
    return wire[a]


def _number(bits):
    return int(''.join(map(str,bits)),2)


def _idle(wire, start):
    _check(start<len(wire) and all(wire[start:]),"idle")


def _delay(n):
    _check(n>=0,"delay")
    return ["DELAY 4096"]*(n//4096)+([f"DELAY {n%4096}"] if n%4096 else [])


# Dreamcast Maple. CLK and AUX are the low-true A and B lines inverted
# to fit idle-low outputs. Three phases per bit, roles swap every time.
def _maple():
    seq = ["PIN CLK HIGH 8"]+["PIN AUX HIGH 8","PIN AUX LOW 8"]*4+["PIN CLK LOW 8"]
    for i in range(5):
        if i:
            seq += ["NEXT"]
        seq += ["X_PAYLOAD","XORI 255","TX_X"]
        for j in range(8):
            clock,data = ("CLK","AUX") if j%2==0 else ("AUX","CLK")
            seq += [f"PIN {clock} LOW 8",f"SEND {data} MSB 8",
                    f"PIN {clock} HIGH {4 if j==7 and i<4 else 8}"]
    return seq+["PIN CLK LOW 8","PIN AUX LOW 8","PIN AUX HIGH 8"] + (
        ["PIN CLK HIGH 8","PIN CLK LOW 8"]*2+["PIN AUX LOW 8"])


def _read_maple(out, clk, aux):
    _check(all(out) and not any(clk[72:83]+aux[72:83]),"turnaround")
    _check(_level(clk,0,72)==1,"start gate")
    for j in range(9):
        _check(_level(aux,j*8,j*8+8)==j%2,"four start pulses")
    bits = []
    previous = 0
    for j in range(40):
        a = 83+j*24
        clock,data = (clk,aux) if j%2==0 else (aux,clk)
        _check(_level(clock,a,a+16)==0 and _level(clock,a+16,a+24)==1,
               "clock conditioning and falling edge")
        _check(_level(data,a,a+8)==previous,"line handoff")
        bits.append(1-_level(data,a+8,a+24))
        previous = 1
    k = 83+40*24
    _check(_level(aux,k,k+8)==1 and _level(aux,k+8,k+16)==0 and
           _level(aux,k+16,k+56)==1 and not any(aux[k+56:]),"end gate")
    _check(not any(clk[k:k+24]+clk[k+56:]),"end idle")
    for j in range(4):
        _check(_level(clk,k+24+j*8,k+32+j*8)==1-j%2,"two end pulses")
    payload = _number(bits).to_bytes(5,"big")
    size,src,dst,cmd,check = payload
    _check(size==0 and src%64==0 and dst==src+32 and cmd in (1,2),"information request")
    _check(reduce(xor,payload)==0,"maple check")
    return bytes((dst,cmd))


# TI-83 DBus. IN is a test adapter's indication that the opposite
# conductor has been pulled down by a listener. No wired-node resolution.
def _ti():
    seq = ["JMP start","bit:","JXZ tip","PIN AUX HIGH 1","JMP waitack",
           "tip:","PIN CLK HIGH 2","waitack:","WAIT IN LOW 2","MASK UO 6 0 1",
           "WAIT IN HIGH 2","RET","start:","octet:"]
    for bit in range(8):
        seq += ["X_PAYLOAD",f"ANDI {1<<bit}","CALL bit"]
    return seq+["JLAST end","NEXT","JMP octet","end:","DELAY 2"]


def _ti_ack(step):
    return [(35+step*i+j,v) for i in range(32) for j,v in ((0,0),(17,1))]


def _read_ti(out, clk, aux):
    _check(all(out),"spare output")
    state = [a+2*b for a,b in zip(clk,aux)]
    spans = [(k,sum(1 for _ in run)) for k,run in groupby(state)]
    _check(len(spans)==65 and all(c==0 and n>=5 for c,n in spans[::2]),"release")
    bits = []
    t = 0
    ends = []
    for k,n in spans:
        t += n
        if k:
            _check(k in (1,2) and 12<=n<=45,"single line held to acknowledge")
            bits.append(k-1)
            ends.append(t)
    _check(ends[0]==38 and len(set(b-a for a,b in zip(ends,ends[1:])))==1 and
           45<=ends[1]-ends[0]<=65,"peer-paced release times")
    data = bytes(_number(bits[i:i+8][::-1]) for i in range(0,32,8))
    _check(data[0]==0x83 and data[1] in (0x56,9) and data[2:]==bytes(2),"nodata packet")
    return data[:2]


# AC-link. Bit-clock rising at the start of each six-tick slot, sample
# at +3. SYNC rises one bit ahead of tag[15]. Slots 3 and 4 each carry
# a 16-bit signed sample plus four zeros. All other slots are quiet.
def _ac97():
    zero_id = 0
    def zeros(n):
        nonlocal zero_id
        result = []
        while n:
            count = min(16,n)
            tag = f"zero{zero_id}"
            zero_id += 1
            result += [tag+":","MASK UO 3 2 3","PIN CLK LOW 1",f"LOOP {count} {tag}","DELAY 1"]
            n -= count
        return result

    seq = ["MASK UO 7 6 3","PIN CLK LOW 2","BYTE 152"]
    # Require codec-ready and status address/data tags from the peer.
    for i in range(8):
        seq += ["PIN CLK HIGH 1","SEND OUT MSB 2","PIN CLK LOW 2",
                "TEST IN HIGH 1" if i<3 else "TEST IN LOW 1"]
    # SYNC remains high for the previous bit plus 15 tag bits.
    seq += zeros(7)+["MASK UO 7 2 3","PIN CLK LOW 3"]
    # Simultaneous slot 1 echoes a previous read of register 02h.
    for i in range(8):
        seq += ["MASK UO 3 2 3","PIN CLK LOW 2",
                "TEST IN HIGH 1" if i==6 else "TEST IN LOW 1"]
    seq += zeros(12)
    # At +4, TAKE sees the ideal peer at +2, one tick before falling.
    # Each eighth sample is followed by a queue advance in the low phase.
    for i in range(16):
        seq += ["MASK UO 3 2 3","PIN CLK LOW 1","TAKE IN MSB 1",
                "NEXT" if i%8==7 else "DELAY 1"]
    seq += zeros(4)
    for side in range(2):
        seq[-1] = "PAYLOAD"
        for i in range(2):
            label = f"sample{side}_{i}"
            seq += [label+":","PIN CLK HIGH 1","SEND OUT MSB 2","PIN CLK LOW 1",
                    f"LOOP 7 {label}","DELAY 1","PIN CLK HIGH 1","SEND OUT MSB 2"]
            if not i:
                seq += ["PIN CLK LOW 1","NEXT","PAYLOAD"]
            elif not side:
                seq += ["PIN CLK LOW 2","NEXT"]
            else:
                seq += ["PIN CLK LOW 3"]
        seq += zeros(4)
    return seq+zeros(160)


def _codec(status):
    # 16 tag bits, register echo plus next-slot requests, status and zeros.
    bits = f"{0xe000:016b}{0x023fc:020b}{status:016b}"+"0"*204
    return [(6+6*i,int(b)) for i,b in enumerate(bits) if i and b!=bits[i-1]]+[(1542,1)]


def _read_ac97(out, clk, aux):
    _check(_level(aux,0,96)==1 and not any(aux[96:]),"SYNC length")
    values = []
    for k in range(0,257*6,6):
        _check(_level(clk,k,k+3)==1 and _level(clk,k+3,k+6)==0,"BIT_CLK")
        if k:
            # SEND changes live bits one tick after rising. Fixed zero
            # fields clear on the rising tick itself.
            n = len(values)
            held = n<8 or 56<=n<72 or 76<=n<92
            _check(out[k]==(values[-1] if held and values else 0),"data handoff")
            values.append(_level(out,k+1,k+6))
        else:
            _check(_level(out,0,6)==0,"previous idle bit")
    _check(not any(clk[1542:]),"trailing bit clock")
    _idle(out,1542)
    _check(_number(values[:16])==0x9800,"frame and slot validity")
    slots = [_number(values[k:k+20]) for k in range(16,256,20)]
    _check(not any(slots[:2]+slots[4:]) and (slots[2]|slots[3])&15==0,"padding")
    return b"".join((v>>4).to_bytes(2,"big") for v in slots[2:4])


# Direct bit cells at a recovered digital boundary. Arbitrary byte choice
# remains live, with NEXT and PAYLOAD charged to the last cell of a byte.
def _serial_data(dt, order):
    seq = ["PAYLOAD","byte:"]+[f"SEND OUT {order} {dt}"]*7
    return seq+[f"SEND OUT {order} {dt-5}","JLAST tail","NEXT","PAYLOAD",
                "JMP byte","tail:","DELAY 3"]


def _cells(out, offset, n, dt):
    return [_level(out,k,k+dt) for k in range(offset,offset+n*dt,dt)]


# The end-of-gap one enters the same reflected CCITT recurrence as the
# following data. The preceding zero fill leaves a zero register unchanged.
def _fds(out, clk, aux):
    _check(_level(out,0,976*31)==0 and _level(out,976*31,977*31)==1,"gap and start")
    bits = _cells(out,977*31,32,31)
    values = bytes(_number(bits[i:i+8][::-1]) for i in range(0,32,8))
    residue = 0
    for b in [1]+bits:
        residue = (residue>>1) ^ (0x8408 if (residue^b)&1 else 0)
    _check(residue==0 and values[0]==2,"FDS count block or residue")
    _idle(out,1009*31)
    return values[1:2]


def _fax(out, clk, aux):
    _check(out[0]==1,"leading idle")
    data = ''.join(map(str,_cells(out,1,64,104)))
    _idle(out,6657)
    _check(data.startswith("000000000001011000") and data.endswith("000000000001"),
           "EOL and white make-up")
    tail = data[18:-12]
    white = {"00110011":62,"00110100":63}.get(tail[:8])
    _check(white is not None,"white terminating run")
    black = 1 if tail[8:].startswith("010") else 2 if tail[8:].startswith("11") else 0
    _check(black and white+black==64 and not any(int(c) for c in tail[12-black:]),
           "black run, zero fill or line length")
    return (1664+white).to_bytes(2,"big")+bytes([black])


def _vitc():
    seq = []
    for i in range(9):
        seq += ["PIN OUT HIGH 16"]
        if i==7:   # Tens-of-hours and group eight are zero in this profile.
            seq += ["PIN OUT LOW 15","BYTE 0"]
        else:
            seq += ["PIN OUT LOW 14","NEXT","PAYLOAD"] if i else ["PIN OUT LOW 15","PAYLOAD"]
        seq += [f"SEND OUT {'MSB' if i==8 else 'LSB'} 16"]*8
    return seq


def _read_vitc(out, clk, aux):
    bits = _cells(out,0,90,16)
    _idle(out,1440)
    value = _number(bits)
    while value>255:
        value ^= 0x101<<(value.bit_length()-9)
    _check(value==0 and bits[0::10]==[1]*9 and bits[1::10]==[0]*9,"VITC CRC or sync")
    digits = [_number(bits[i+2:i+10][::-1]) for i in range(0,80,10)]
    _check(max(digits)<=9,"BCD or nonzero flags/user bits")
    ff,ss,mm,hh = [u+10*t for u,t in zip(digits[::2],digits[1::2])]
    _check(ff<25 and max(mm,ss)<60 and hh<10,"25-frame range")
    return bytes((hh,mm,ss,ff))


# Character-oriented transports. Require every bit to be stable and allow
# only the small, explicit control overhead between bytes.
def _chars(out, dt, odd=False):
    result = []
    cursor = 0
    while True:
        pos = out.find(b'\x00',cursor)
        if pos<0:
            break
        _check(pos-cursor<=(1024 if not result else 40),"inter-character gap")
        cells = _cells(out,pos,11 if odd else 10,dt)
        _check(cells[0]==0 and cells[-1]==1,"character framing")
        if odd:
            _check(sum(cells[1:-1])%2==1,"odd parity")
        result.append(_number(cells[1:9][::-1]))
        cursor = pos+dt*len(cells)
    _idle(out,cursor)
    return bytes(result)


def _put(dt):
    return ["JMP start","put:",f"PIN OUT LOW {dt}"]+[
        f"SEND OUT LSB {dt}"]*8+[f"PIN OUT HIGH {dt}","RET","start:"]


def _xmodem():
    seq = _put(26)+["WAIT IN LOW 4","DELAY 12"]
    for bit in (0,1,0,1,0,1,0,0,0,1):   # Initial NAK requests additive checksum.
        seq += ["TEST IN HIGH 26" if bit else "TEST IN LOW 26"]
    for octet in (1,1,254):
        seq += [f"BYTE {octet}","CALL put"]
    for _ in range(3):
        seq += ["PAYLOAD","CALL put","NEXT"]
    for i,count in enumerate([16]*7+[13]):
        seq += [f"pad{i}:","BYTE 0","CALL put",f"LOOP {count} pad{i}"]
    seq += ["PAYLOAD","CALL put","WAIT IN LOW 80","DELAY 12","TEST IN LOW 26"]
    return seq+["TAKE IN LSB 26"]*8+["TEST IN HIGH 1"]


def _peer(start, value):
    return [(start,0)]+[(start+26*(i+1),value>>i&1) for i in range(8)]+[(start+234,1)]


def _read_xmodem(out, clk, aux):
    body = _chars(out,26)
    _check(len(body)==132 and body[:3]==bytes((1,1,254)) and not any(body[6:-1]),
           "XMODEM block one")
    _check(sum(body[3:-1])%256==body[-1],"additive block check")
    return body[3:6]


def _osc():
    # Escape the live network-order integer on lane. Both delimiter and
    # escape itself can occur anywhere in the argument.
    seq = _put(52)
    for byte in b"\xc0/x\x00\x00,i\x00\x00":
        seq += [f"BYTE {byte}","CALL put"]
    return seq+["argument:","X_PAYLOAD","XORI 192","JXZ delim","XORI 27",
                "JXZ escape","PAYLOAD","JMP emit","delim:","BYTE 219","CALL put",
                "BYTE 220","JMP emit","escape:","BYTE 219","CALL put","BYTE 221",
                "emit:","CALL put","JLAST close","NEXT","JMP argument",
                "close:","BYTE 192","CALL put"]


def _read_osc(out, clk, aux):
    raw = _chars(out,52)
    _check(len(raw)>2 and raw[0]==raw[-1]==192 and 192 not in raw[1:-1],"SLIP boundary")
    decoded = bytearray()
    escaped = False
    for b in raw[1:-1]:
        if escaped:
            _check(b in (220,221),"unknown SLIP escape")
            decoded.append(192 if b==220 else 219)
            escaped = False
        elif b==219:
            escaped = True
        else:
            decoded.append(b)
    _check(not escaped and len(decoded)==12 and decoded[:8]==b"/x\0\0,i\0\0",
           "OSC address, type or padding")
    return bytes(decoded[8:])


def _rcx():
    # The single-bit CRC feedback register seeded high accumulates odd parity.
    seq = ["JMP init","put:","TX_X","PIN OUT LOW 1"]
    seq += [f"CRCP {i}" for i in range(8)]
    seq += ["DELAY 408"]+["SEND OUT LSB 200","DELAY 217"]*7
    seq += ["SEND OUT LSB 200","DELAY 215","X_CRC_HI","TX_X",
            "SEND OUT MSB 200","DELAY 217","PIN OUT HIGH 200","DELAY 217","RET",
            "init:","RESET_CODEC","LDX 128","POLY_HI_X"]
    for i,value in enumerate((85,255,0,None,None,None,None,None,None)):
        if i>3:
            seq.append("NEXT")
        seq += ["LDX 128","CRC_HI_X",f"LDX {value}" if value is not None else "X_PAYLOAD","CALL put"]
    return seq


def _read_rcx(out, clk, aux):
    frame = _chars(out,417,True)
    _check(len(frame)==9 and frame[:3]==b"\x55\xff\x00","RCX header")
    _check(all(a^b==255 for a,b in zip(frame[3::2],frame[4::2])),"inverse pair")
    _check(frame[3]==247 and sum(frame[3:6:2])%256==frame[7],"message command or check")
    return frame[5:6]


# Pulse and phase alphabets. A selector consumes six or ten ticks.
# Return, optional dibit join and dispatch are included in symbol time.
def _patterns(bits, shapes, prefix=(), suffix=(), little=False):
    def pins(intervals, debt):
        lines = []
        for j,n in enumerate(intervals):
            ticks = abs(n)-(debt if j+1==len(intervals) else 0)
            _check(ticks>0,"pulse budget")
            lines += [f"PIN OUT {'LOW' if n<0 else 'HIGH'} {min(256,ticks)}"]
            lines += _delay(max(0,ticks-256))
        return lines

    quad = len(shapes)==4
    cost = 10 if quad else 6
    seq = ["JMP start"]
    for base in range(0,len(shapes),2):
        seq += [f"pair{base}:",f"JXZ zero{base}","DELAY 1"]
        for bit in (1,0):
            if not bit:
                seq.append(f"zero{base}:")
            seq += pins(shapes[base+bit],18 if quad else 12)+["RET"]
    seq += ["start:"]+pins(prefix,cost)
    for n in ([bits%8,8] if bits%8 else [8]):
        if n==8:
            seq.append("byte:")
        positions = list(range(n)) if little else list(range(n-1,-1,-2 if quad else -1))
        for i,k in enumerate(positions):
            if i:
                seq += ["DELAY 4"]
            seq += ["X_PAYLOAD",f"ANDI {1<<k}"]
            if quad:
                get = ["X_PAYLOAD",f"ANDI {1<<(k-1)}"]
                seq += [f"JXZ a{n}_{k}","DELAY 1"]+get+["CALL pair2",f"JMP b{n}_{k}",
                        f"a{n}_{k}:"]+get+["CALL pair0","DELAY 2",f"b{n}_{k}:"]
            else:
                seq += ["CALL pair0"]
        if n!=8:
            seq += ["NEXT","DELAY 3"]
    return seq+["JLAST end","NEXT","JMP byte","end:",f"DELAY {cost+2}"]+pins(suffix,0)


def _pulses(out):
    runs = [(v,sum(1 for _ in run)) for v,run in groupby(out)]
    _check(len(runs)>=3 and runs[0][0]==runs[-1][0]==1 and all(v in (0,1) for v,n in runs),
           "pulse idle")
    return [(lo[1],hi[1]) for lo,hi in zip(runs[1::2],runs[2::2])]


def _coco(out, clk, aux):
    pulses = _pulses(out)
    _check(len(pulses)==64,"eight-byte data block")
    pulses = pulses[:-1]+[(pulses[-1][0],min(pulses[-1][1],416))]
    values = []
    for i in range(0,64,8):
        bits = [((417,416),(208,209)).index(pair) for pair in pulses[i:i+8]]
        values.append(_number(bits[::-1]))
    _check(values[:4]==[85,60,1,2] and values[-1]==85 and
           sum(values[2:6])%256==values[6],"sync, data length, checksum or trailer")
    return bytes(values[4:6])


def _hp(out, clk, aux):
    marks = _pulses(out)
    _check(len(marks)==15 and all(pulse==214 for pulse,gap in marks),"IR envelope")
    occupied = set()
    cursor = 0
    for low,high in marks:
        _check(cursor%427==0,"HP half-cell")
        occupied.add(cursor//427)
        cursor += low+high
    _check(occupied.issuperset((0,1,2)) and cursor>=30*427,"start or inter-frame gap")
    bits = []
    for n in range(3,27,2):
        _check((n in occupied)!=(n+1 in occupied),"missing or double burst")
        bits.append(int(n in occupied))
    char = _number(bits[4:])
    _check(all(p==bin(char&m).count("1")%2 for p,m in zip(bits[:4],(120,230,213,139))),
           "printer protection bits")
    return bytes([char])


def _distance(out, n, leader, mark, short, long):
    runs = _pulses(out)
    _check(len(runs)==n+2 and runs[0]==leader and runs[-1][0]==mark,"leader or end mark")
    _check(all(low==mark for low,gap in runs[1:]),"mark width")
    return [(short,long).index(gap) for low,gap in runs[1:-1]]


def _lego(out, clk, aux):
    bits = _distance(out,16,(158,1026),158,263,553)
    a,m,d,check = [_number(bits[k:k+4]) for k in range(0,16,4)]
    _check(a&4==0 and m==1 and a^m^d^check==15 and _pulses(out)[-1][1]>=1026,
           "Combo Direct or LRC")
    return bytes((a,d))


def _gi(out, clk, aux):
    bits = _distance(out,12,(4960,1984),992,992,2976)
    key,device = _number(bits[:6][::-1]),_number(bits[6:8][::-1])
    for bit,f,d in zip(bits[8:],(25,43,22,44),(1,3,3,2)):
        _check(bit==(bin(key&f).count("1")+bin(device&d).count("1"))%2,"parity group")
    return bytes((device,key))


def _humax(out, clk, aux):
    _check(all(out[:2]) and _level(out,2,212)==0 and _level(out,212,422)==1,"start pair")
    phases = _cells(out,422,44,105)
    dibits = [(12,14,7,3).index(_number(phases[i:i+4])) for i in range(0,44,4)]
    data = sum(d<<(20-2*i) for i,d in enumerate(dibits))
    _check((data>>8)&3==0 and data&3 in (1,2),"initial toggle or inverse bit")
    _idle(out,5042)
    return bytes((data>>16,data>>10&63,data>>1&127))


def _grundig(out, clk, aux):
    _check(all(out[:2]) and _level(out,2,808)==0 and _level(out,808,3768)==1 and
           _level(out,3768,5114)==0,"three-phase leader")
    phases = _cells(out,5114,48,578)
    data = 0
    for i in range(0,48,6):
        data = 4*data+(60,58,54,46).index(_number(phases[i:i+6]))
    _idle(out,32858)
    return bytes((data>>15,data>>7&255,data&127))


def _xmp():
    # Time one high space from the four live bits. The 5-symbol exception
    # in the published timing table is nine microseconds longer.
    seq = ["JMP start","pair:"]
    for shift in (4,0):
        seq += ["PIN OUT LOW 210","PIN OUT HIGH 240"]
        for i in range(4):
            label = f"bit{shift+i}"
            seq += ["X_PAYLOAD",f"ANDI {1<<(shift+i)}",f"JXZ {label}",
                    f"DELAY {1+(136<<i)}",label+":"]
        seq += ["X_PAYLOAD",f"ANDI {15<<shift}",f"XORI {5<<shift}",f"JXZ extra{shift}",
                f"JMP join{shift}",f"extra{shift}:","DELAY 10",f"join{shift}:",
                f"DELAY {498 if shift else 493}"]
    seq += ["RET","start:"]
    for j in range(8):
        if j==4:
            seq += ["DELAY 3","PIN OUT LOW 210","PIN OUT HIGH 256"]+_delay(13541)
        if j:
            seq += ["NEXT"]
        seq += ["CALL pair"]
    return seq+["DELAY 3","PIN OUT LOW 210"]


def _read_xmp(out, clk, aux):
    bursts = _pulses(out)
    _check(len(bursts)==18 and all(low==210 for low,gap in bursts) and bursts[8][1]==13800,
           "XMP half boundaries")
    lengths = (760,896,1032,1168,1304,1449,1576,1712,1848,1984,2120,2256,2392,2528,2664,2800)
    a,b = ([lengths.index(gap) for _,gap in bursts[k:k+8]] for k in (0,9))
    _check(sum(a)%16==sum(b)%16==0 and a[3]==15 and b[2]==0,"XMP sums or flags")
    _check(a[0]==b[0] and a[2]==b[3],"subdevice copy")
    return bytes((a[0]*16+a[2],a[4]*16+a[5],a[6]*16+a[7],b[4]*16+b[5],b[6]*16+b[7]))


_IRP = ("https://github.com/bengtmartensson/IrpTransmogrifier/blob/"
        "c945e7638355ca5697f458d33338ee1bfd4d1640/src/main/resources/IrpProtocols.xml#L")


CASES = [
    _example("Dreamcast Maple information request","Game peripheral",
             "https://dreamcast.wiki/Maple_bus",50,
             "inverted SDCKA/B on CLK/AUX alternate clock roles for an entire no-payload request with XOR and delimiters, excluding replies",
             _maple(),_read_maple,
             [_test("0000200121","2001",1140,("clk",325)),
              _test("0040600222","6002",1140,("aux",786))],True),
    # Physical bit handshake in https://debrouxl.github.io/tilp-linkguide/hardware.html
    _example("TI-83 DBus control packet","Calculator link",
             "https://merthsoft.com/linkguide/ti83/packet.html",1,
             "CLK/AUX assert tip/ring pull-down requests for an ACK or CTS packet while IN reports each scripted opposite-wire acknowledgment, excluding electrical sharing",
             _ti(),_read_ti,
             [_test("83560000","8356",1740,("clk",261),_ti_ack(50)),
              _test("83090000","8309",2010,("aux",303),_ti_ack(60))],True),
    _example("AC’97 stereo output frame","Digital audio",
             "https://course.ece.cmu.edu/~ece545/F16/resources/ac97_r23.pdf#page=29",74,
             "CLK/AUX emulate 12.333 MHz BIT_CLK and leading SYNC (12.288 MHz nominal), OUT sends all slots with stereo samples in 3/4 and IN returns a scripted prior register read sampled one tick early, excluding clock ownership",
             _ac97(),_read_ac97,
             [_test("0000328fa054","328fa054",1560,("clk",267),_codec(0x1010),"101000000000"),
              _test("000001197ace","01197ace",1560,("aux",94),_codec(0x0408),"040800000000")],True),
    _example("Famicom Disk System file-count block","Disk format",
             "https://www.nesdev.org/wiki/FDS_disk_format",3,
             "OUT carries 976 gap zeros, start, type, file count and reflected check at 31 ticks per recovered bit (96.77 kbit/s), excluding magnetic coding and files",
             ["PIN OUT LOW 256"]+_delay(976*31-256)+["PIN OUT HIGH 30"]+_serial_data(31,"LSB"),_fds,
             [_test("0201d52e","01",31320,("out",30130)),
              _test("0207e34b","07",31320,("out",30988))]),
    _example("T.4 modified Huffman scanline","Document raster",
             "https://www.itu.int/rec/dologin_pub.asp?id=T-REC-T.4-199303-S%21%21PDF-E&lang=e&type=items#page=10",1,
             "OUT carries one 1728-pel white/black line with make-up, terminating runs, fill and EOLs at 104 µs per recovered bit, excluding modem and page signaling",
             _serial_data(104,"MSB"),_fax,
             [_test("00160d1000000001","06bf01",6700,("out",990)),
              _test("00160cf000000001","06be02",6700,("out",4017))]),
    _example("SMPTE vertical interval timecode","Video data",
             "https://pub.smpte.org/doc/st12-1/20140220-pub/st0012-1-2014.pdf#page=24",29,
             "OUT carries a 625-line VITC codeword at 116 bits per line with nine sync pairs, BCD, zero flags and user bits, and CRC, excluding composite insertion",
             _vitc(),_read_vitc,
             [_test("020106030805025b","023a240c",1460,("out",900)),
              _test("010208040900078d","07093015",1460,("out",1317))]),
    _example("XMODEM checksum block","File transport",
             "https://jacobfilipp.com/DrDobbs/articles/CUJ/1990/9009/ward/ward.htm",1,
             "after an IN checksum NAK, OUT sends a full 128-byte first block at 26 µs per bit with three variable octets then zeros and receives ACK or NAK, excluding retry and file termination",
             _xmodem(),_read_xmodem,
             [_test("51627326","516273",36410,("out",884),_peer(100,21)+_peer(36000,6),"00000006"),
              _test("138021b4","138021",36410,("out",17677),_peer(100,21)+_peer(36000,21),"00000015")]),
    # Packet structure in https://opensoundcontrol.stanford.edu/spec-1_0.html
    _example("Open Sound Control over SLIP","Control message",
             "https://opensoundcontrol.stanford.edu/files/osc-best-practices-final.pdf#page=5",1,
             "OUT sends a padded /x integer message with on-lane END/ESC escaping and both delimiters over 52 µs UART bits, excluding bundles and application effects",
             _osc(),_read_osc,
             [_test("000000c0","000000c0",8800,("out",220)),
              _test("ffffffdb","ffffffdb",8800,("out",6205))]),
    _example("Mindstorms RCX infrared message","Optical data",
             "https://www.mralligator.com/rcx/protocol.html",1,
             "OUT sends header, F7 message, complements and sum with on-lane odd parity at 417 µs per optical bit, excluding carrier and tower echo",
             _rcx(),_read_rcx,
             [_test("f70812ed09f6","12",41600,("out",250)),
              _test("f70821de18e7","21",41600,("out",25720))]),
    _example("CoCo Color BASIC cassette data block","Tape format",
             "https://lomont.org/software/misc/coco/Lomont_CoCoHardware.pdf#page=26",1,
             "OUT supplies the sliced full cycles of one ungapped two-byte data block with 55/3C, type, length, sum and 55 trailer at rounded 1200/2400 Hz, excluding the surrounding file",
             _patterns(64,[(-417,416),(-208,209)],little=True),_coco,
             [_test("553c010241428655","4142",53500,("out",1198)),
              _test("553c0102f1312555","f131",53500,("out",30527))]),
    _example("HP 82240 Red Eye character","Optical printer",
             "https://www.transnull.com/files/hp48/82240bte.pdf#page=6",1,
             "OUT models active-low bursts through a three-half-cell start, four correction bits, one character and inter-frame idle at rounded 427 µs half-cells, excluding carrier",
             _patterns(12,[(427,-214,213),(-214,640)],(-214,213)*3),_hp,
             [_test("0d41","41",13200,("out",411)),_test("047a","7a",13200,("out",10380))]),
    _example("LEGO Power Functions Combo Direct","IR control",
             "https://philohome.com/pf/LEGO_Power_Functions_RC_v120.pdf#page=11",1,
             "OUT sends one full active-low Combo Direct packet with start, toggle/channel, mode, output pair, LRC and stop, excluding carrier and repeated sends",
             _patterns(16,[(-158,263),(-158,553)],(-158,1026),(-158,1026)),_lego,
             [_test("0179","0007",14250,("out",321)),_test("91ad","090a",14250,("out",4050))]),
    _example("General Instrument 4DTV","IR control",_IRP+"986",1,
             "OUT sends a demodulated active-low command with six function bits, two device bits and four masked parity groups for devices 0–3, excluding carrier and repeat spacing",
             _patterns(12,[(-992,992),(-992,2976)],(-4960,1984),(-992,)),_gi,
             [_test("0aab","0115",55800,("out",7532)),_test("0ed1","0237",55800,("out",600))]),
    _example("Humax 4Phase","IR control",_IRP+"1167",1,
             "OUT sends a complete active-low first frame with four phase symbols, device, subdevice, toggle, key and inverse low bit, excluding carrier and repeat scheduling",
             _patterns(22,[(210,-210),(315,-105),(-105,315),(-210,210)],(-210,210)),_humax,
             [_test("2a3c4d","2a0f26",5250,("out",180)),_test("16bcb6","162f5b",5250,("out",3092))]),
    _example("Grundig16","IR control",_IRP+"1031",1,
             "OUT sends an active-low three-part leader and eight six-cell dibits encoding a toggle, function and device, excluding carrier and repeat spacing",
             _patterns(16,[(2312,-1156),(1734,-578,578,-578),(1156,-578,1156,-578),
                           (578,-578,1734,-578)],(-806,2960,-1346)),_grundig,
             [_test("5497","00a917",33200,("out",2049)),_test("8b2c","01162c",33200,("out",19050))]),
    _example("XMP initial command","IR control",_IRP+"3012",1,
             "OUT sends both halves with all 16 active-low nibble symbols, duplicate subdevice, two sums, internal separator and final mark, excluding carrier and inter-frame quiet time",
             _xmp(),_read_xmp,
             [_test("434f449548044912","4444954912",60500,("out",8954)),
              _test("3e5f441238053805","3544123805",60500,("out",19621))]),
]
