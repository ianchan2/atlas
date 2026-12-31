"""Opposite-role lane programs for the synthetic IR and telemetry fixtures.

All programs lock to the first low on IN. At 1 MHz the input synchronizer
shifts the entire waveform by two ticks. All subsequent times are relative
to a sampled edge. The programs consume only empty job slots, never payload
bits from the host. The expectations below are outside the lane programs.
"""
from functools import reduce
from operator import xor


def _fields(t):
    return t["expected"]


def _raw(t):
    return t["tx"]


def _delay(n):
    if n < 0:
        raise ValueError("negative instruction budget")
    return ["DELAY 4096"]*(n//4096) + ([f"DELAY {n%4096}"] if n%4096 else [])


def _wait(level, budget):
    return [f"WAIT IN {level} {(budget+63)//64}"]


def _leader(mark, gap):
    # Require both levels near their expected ends, then admit each edge
    # inside a 64-tick aperture. Acquire the first data mark separately.
    return (["WAIT IN LOW 4"] + _delay(mark-33) + ["TEST IN LOW 1","WAIT IN HIGH 1"]
            + _delay(gap-33) + ["TEST IN HIGH 1","WAIT IN LOW 1"])


def _boundary(seq, i, count, invert=0):
    if invert:
        seq += ["X_RX", f"XORI {invert}", "RX_X"]
    if i+1<count:
        seq.append("NEXT")


def _gap(leader, mark, short, long, fields, inverted=False):
    """Sample during the *next* mark for a short gap, still high for a long one.

    Re-lock to the rising edge of every mark, including the trailing stop.
    For LSB-first partial fields, the next low also supplies zero extension.
    """
    seq = _leader(*leader) if leader else ["WAIT IN LOW 4"]
    delta = min(mark//3,(long-short)//3)
    # Limit rounding in the bounded WAIT for the end of the mark.
    if delta%64>16:
        delta -= delta%64-16
    head = mark-delta-40
    for i,(bits,order) in enumerate(fields):
        seq += [f"g{i}:",f"DELAY {head}","TEST IN LOW 1"]
        seq += _wait("HIGH",mark-head+8)
        seq += [f"DELAY {short-41}","TEST IN HIGH 1",f"DELAY {delta+39}",
                f"TAKE IN {order} 1"]
        seq += _wait("LOW",long-short-delta+8)
        seq += [f"LOOP {bits} g{i}"]
        if inverted:
            seq += ["X_RX",f"XORI {255 if order=='LSB' else (1<<bits)-1}","RX_X"]
        if order=="LSB":
            seq += ["TAKE IN LSB 1"]*(8-bits)
        _boundary(seq,i,len(fields))
    seq += [f"DELAY {head}","TEST IN LOW 1"]+_wait("HIGH",mark-head+8)
    return seq+["DELAY 16","TEST IN HIGH 1"]


def _width(sirc):
    """Width-slice active-low bursts midway between short and long."""
    seq = _leader(2400,600) if sirc else _leader(520,520)
    widths = (7,5) if sirc else (4,8,1)
    threshold = 900 if sirc else 1040
    sample = ["DELAY 440","TEST IN LOW 1",f"DELAY {threshold-443}",
              "TAKE IN LSB 1" if sirc else "TAKE IN MSB 1","WAIT IN HIGH 10"]
    for i,n in enumerate(widths):
        if sirc:
            # Extend the last bit with high samples before inversion. Its
            # final space merges with idle, without a closing stop mark.
            seq += [f"field{i}:"]+sample+["WAIT IN LOW 11",f"LOOP {n-1} field{i}"]
            seq += sample+["TAKE IN LSB 1"]*(8-n)
            if i==0:
                seq.append("WAIT IN LOW 11")
        else:
            seq += [f"field{i}:"]+sample+["WAIT IN LOW 18"]
            if n>1:
                seq.append(f"LOOP {n} field{i}")
        _boundary(seq,i,len(widths),255 if sirc else (1<<n)-1)
    if not sirc:
        seq += ["DELAY 460","TEST IN LOW 1","WAIT IN HIGH 2","TEST IN HIGH 1"]
    return seq


def _biphase(name):
    """Check both half-cells, including the widened RC6 toggle."""
    rc5,rc6 = name=="Philips RC5",name=="Philips RC6"
    half = 889 if rc5 else 444 if rc6 else 488
    # RC5's first half is indistinguishable from leading idle. Its first
    # falling edge starts the second half of the first start bit.
    if rc5:
        seq, phases, widths = ["WAIT IN LOW 20"],"010",(1,5,6)
    elif rc6:
        seq, phases, widths = _leader(2664,888),"01101010",(1,8,8)
    else:
        seq, phases, widths = ["WAIT IN LOW 4"],"01"*11+"1001",(8,)*6

    seq = ["JMP lock","cell:","TAKE IN MSB 1","J1 high",
           f"DELAY {half-2}","TEST IN HIGH 1","JMP join","high:",
           f"DELAY {half-3}","TEST IN LOW 3","join:",
           f"DELAY {half-11}","RET","lock:"] + seq
    seq += _delay(half//2-1)
    for i,level in enumerate(phases):
        # Leave two clocks for the first CALL (after the toggle in RC6).
        overhead = 2 if not rc6 and i+1==len(phases) else 0
        seq += ["TEST IN HIGH 1" if level=="1" else "TEST IN LOW 1"]
        seq += _delay(half-1-overhead)
    if rc6:
        # The toggle is twice as wide. Sample its first half then verify
        # the second with a balanced branch and invert the result.
        seq += [f"DELAY {half//2}","TAKE IN MSB 1","J1 toggle_high",
                f"DELAY {2*half-2}","TEST IN HIGH 1","JMP again","toggle_high:",
                f"DELAY {2*half-3}","TEST IN LOW 3","again:",
                "X_RX","XORI 1","RX_X","NEXT",f"DELAY {half+half//2-9}"]
        widths = widths[1:]
    # One call plus its four-clock slot costs exactly two half-cells.
    for i,n in enumerate(widths):
        for bit in range(n):
            seq.append("CALL cell")
            if bit+1<n:
                seq.append("DELAY 4")
        if rc5:
            seq.append("DELAY 3")
        _boundary(seq,i,len(widths),0 if rc5 else 255)
    return seq+["TEST IN HIGH 1"]


def _directv():
    # Mark and gap are independent. Resolve the two possible phases after
    # each threshold sample before testing the second duration.
    seq = _leader(6000,1200) + ["DELAY 324"]
    for i in range(2):
        seq += [f"pair{i}:", "DELAY 235","TEST IN LOW 1","DELAY 339",
                "TAKE IN MSB 1",f"J1 short{i}",
                "WAIT IN HIGH 6","DELAY 559","TEST IN HIGH 1",
                "DELAY 337",f"JMP gap{i}",f"short{i}:",
                "DELAY 257","TEST IN HIGH 1","DELAY 339",f"gap{i}:",
                "TAKE IN MSB 1",f"J1 long{i}",
                # A short gap ended 300 ticks ago. Rebate these clocks in
                # the next mark, then join both paths at its +322 sample.
                "DELAY 18",f"JMP next{i}",f"long{i}:","WAIT IN LOW 6",
                "DELAY 321",f"next{i}:","TEST IN LOW 1",f"LOOP 4 pair{i}"]
        _boundary(seq,i,2,170)
    return seq+["WAIT IN HIGH 6","TEST IN HIGH 1"]


def _nokia():
    # Each gap is 278, 444, 611 or 778 ticks. Avoid a one-tick overlap
    # between the first two marks. Probe at +361, +527, +694 and stop as
    # soon as the following mark begins. Prefix the three-bit thermometer
    # code with a low, then convert 000/100/110/111 to 0/1/2/3 in place.
    seq = ["JMP lock","pair:","TAKE IN MSB 1","WAIT IN HIGH 3",
           "DELAY 360","TAKE IN MSB 1","J1 p1",
           "TAKE IN MSB 1","TAKE IN MSB 1","RET",
           "p1:","DELAY 163","TAKE IN MSB 1","J1 p2",
           "TAKE IN MSB 1","X_RX","XORI 5","RX_X","RET",
           "p2:","DELAY 164","TAKE IN MSB 1","X_RX","XORI 4","RX_X",
           "WAIT IN LOW 2","RET","lock:"] + _leader(417,278)
    for i in range(6):
        seq += ["CALL pair","CALL pair"]
        _boundary(seq,i,6)
    return seq+["WAIT IN HIGH 3","TEST IN HIGH 1"]


def _nokia_values(t):
    return bytes(((x>>(k+2)&3)<<4)|(x>>k&3) for x in _raw(t) for k in (4,0))


def _ir(name):
    lsb,msb = (8,"LSB"),(8,"MSB")
    if name=="NEC extended":
        return (_gap((9024,4512),564,564,1692,[lsb]*4),
                lambda t: _fields(t)+bytes([255^_fields(t)[2]]),
                "Return address, subaddress, command and inverse, with complement checking on the host.")
    if name=="JVC":
        return (_gap((8432,4216),527,527,1581,[lsb]*2),_fields,
                "Return LSB-first device and command bytes after the leader and stop mark.")
    if name=="Sharp":
        return (_gap((),264,792,1848,[(5,"LSB"),lsb,(2,"MSB")]),
                lambda t: _fields(t)+bytes([_raw(t)[-1]&3]),
                "Return address, key and final flag pair from the first half only.")
    if name=="Panasonic Kaseikyo":
        return (_gap((3456,1728),432,432,1296,[lsb]*6),
                lambda t: b'\x02\x20'+_fields(t)+bytes([reduce(xor,_fields(t))]),
                "Return both vendor octets, device, subdevice, key and check byte for host XOR validation.")
    if name=="DISH Network":
        return (_gap((406,6090),406,1624,2842,[(6,"MSB"),(5,"LSB"),(5,"LSB")],True),
                _fields,"Return the MSB-first function and both LSB-first device fields after correcting gap polarity.")
    if name=="RCA":
        return (_gap((3680,3680),460,920,1840,[(4,"MSB"),msb]*2),
                lambda t: _fields(t)+bytes([15^_fields(t)[0],255^_fields(t)[1]]),
                "Return address, key and their two inverse fields, with host complement validation.")
    if name=="Sony SIRC":
        return (_width(True),_fields,"Return the seven-bit command and five-bit device after active-low width slicing.")
    if name=="GXB":
        return (_width(False),lambda t: _fields(t)+bytes([_raw(t)[-1]&1]),
                "Return device, key and parity bit for host verification.")
    if name in ("Philips RC5","Philips RC6"):
        return (_biphase(name),_fields,"Test start phases and paired halves, returning toggle, address and command.")
    if name=="DirecTV P0":
        return (_directv(),_raw,"Return both octets carrying device, key and weighted check nibble for host verification.")
    if name=="Nokia RC-MM":
        return (_nokia(),_nokia_values,
                "Return all 12 device, subdevice and key dibits, one per nibble in chronological order.")


def _pwm(short, long, training=(), n=5, separator=False, tail=(), period=None):
    """Fixed-period OOK. Check both outside phases and sample the middle.

    Each CALL plus its four-clock inter-bit slot takes one symbol. WS7000
    separators supply zeroes to right-justify LSB-first nibbles.
    """
    mid = (short+long)//2
    period = period or short+long
    order = "LSB" if separator else "MSB"
    seq = ["JMP sync","sample:",f"DELAY {short-38}","TEST IN LOW 1",
           f"DELAY {mid-short+35}",f"TAKE IN {order} 1",f"DELAY {long-mid+35}",
           "TEST IN HIGH 1",f"DELAY {period-long-43}","RET","sync:","WAIT IN LOW 4"]
    elapsed = 1
    for low,high in training:
        seq += [f"DELAY {low-elapsed-36}","TEST IN LOW 1","DELAY 71",
                "TEST IN HIGH 1",f"DELAY {high-37}"]
        elapsed = 0
    for i in range(n):
        for bit in range(4 if separator else 8):
            seq.append("CALL sample")
            if separator or bit<7:
                seq.append("DELAY 4")
        if separator:
            seq += ["TEST IN LOW 1"] + ["TAKE IN LSB 1"]*4
            seq += [f"DELAY {mid-5}","TEST IN HIGH 1",f"DELAY {period-mid-2}"]
        else:
            seq += ["X_RX","XORI 255","RX_X"]
        seq.append("NEXT" if i+1<n else "DELAY 1")
    for value in tail:
        seq += ["TEST IN LOW 1",f"DELAY {mid-1}",
                "TEST IN LOW 1" if value else "TEST IN HIGH 1",
                f"DELAY {long-mid+35}","TEST IN HIGH 1",f"DELAY {period-long-37}"]
    return seq+["TEST IN HIGH 1"]


def _nibbles(t):
    payload = int.from_bytes(_raw(t),"big")
    return bytes(int(f"{payload>>shift&15:04b}"[::-1],2) for shift in range(31,0,-5))


def _pcm(width, prefix, count, spacer=()):
    """Lock after any initial ones. Check the rest of the training and
    fixed header at cell centers and shift in every variable byte."""
    stream = ''.join(f"{b:08b}" for b in bytes.fromhex(prefix))
    seq = ["WAIT IN LOW 8",f"DELAY {width//2-1}"]

    def check(bits):
        for bit in bits:
            line = "HIGH" if bit=="1" else "LOW"
            seq.append(f"TEST IN {line} {width}")

    check(stream[stream.index("0"):])
    for i in range(count):
        if spacer and i==count-1:
            check(''.join(f"{b:08b}" for b in spacer))
        seq += [f"byte{i}:", f"TAKE IN MSB {width-2}", f"LOOP 8 byte{i}"]
        seq.append("NEXT" if i+1<count else "DELAY 1")
    return seq+["TEST IN HIGH 1"]


def _radio(name):
    if name=="LaCrosse TX141TH-Bv2":
        return (_pwm(208,417,[(833,833)]*4),_raw,
                "Check four sync pairs and return all five octets for host temperature, humidity and check-byte processing.")
    if name=="Bresser 3CH":
        return (_pwm(250,500,[(750,750)]*4),_raw,
                "Return five octets including packed temperature, humidity and additive checksum for the host.")
    if name=="AcuRite 592TXR":
        return (_pwm(220,408,[(620,596)]*4,n=7,period=612),_raw,
                "Return seven tower octets including humidity and split temperature, with host parity and sum validation.")
    if name=="Baldr rain gauge":
        return (_gap((),500,1000,2000,[(4,"MSB")]+[(8,"MSB")]*4),_raw,
                "Return all 36 bits right-justified, including the 20-bit rain count and flags, with no check byte.")
    if name=="ELV WS7000":
        return (_pwm(400,800,[(800,400)]*10+[(400,800)],n=7,separator=True),_nibbles,
                "Check each separator and return seven unpacked nibbles for host sign, BCD, XOR and sum processing.")
    if name=="TFA Drop":
        return (_pwm(250,500,n=8,tail=(1,0,1,1)),_raw,
                "Check the four tail bits and return eight octets for host rain-count reconstruction and check-byte validation.")
    if name=="Ambient F007TH":
        return (_biphase(name),_raw,
                "Check training and both Manchester phases, returning six octets for host temperature, humidity and digest processing.")
    if name=="LaCrosse TX35DTH-IT":
        return (_pcm(105,"aa 2d d4",5),_raw,
                "Check sync and return all five bytes for host BCD temperature, humidity and CRC processing.")
    if name=="Fine Offset WH25":
        return (_pcm(58,"aa 2d d4",8),_raw,
                "Return all eight octets including pressure, humidity, temperature, sum and swapped XOR for host processing.")
    if name=="ThermoPro TX7B":
        return (_pcm(108,"d2 55 2d d4",6,(170,85,170)),_raw,
                "Check sync and the three-byte spacer, returning five data octets and the host-verified check byte.")
    if name=="Inkbird ITH-20R":
        return (_pcm(100,"2d d4 d3 91 0f 00 01 03 01 52 01 02",8),_raw,
                "Check the fixed prefix and return temperature, probe flags, humidity and CRC-16 for the host.")


def attach(c):
    spec = _ir(c["name"]) or _radio(c["name"])
    if spec:
        lines,expect,scope = spec
        c.update(listener="\n".join(lines+["HALT"])+"\n",listen_scope=scope,listen_expect=expect)
