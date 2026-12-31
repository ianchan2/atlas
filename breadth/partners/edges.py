"""One-pin companions for the digital fixtures.

The only input is the idle-high OUT trace. At a successful WAIT the next
instruction executes one tick after the matching sample. Queued bytes are
all zero on entry. Expected results are computed only in the host checks.
"""


def wire(t):
    return t['tx']


def decoded(t):
    return t['expected']


def padded_bits(n, short, long, *, inverted=False, lsb=False):
    # An edge starts each low pulse. A data sample halfway between the two
    # possible rise times separates short and long. Check both guard levels.
    code = []
    mid = (short+long)//2
    order = 'LSB' if lsb else 'MSB'
    for i in range(n):
        if i:
            code += ['NEXT']
        for j in range(8):
            code += [f'WAIT IN LOW {128 if not (i+j) else 8}', f'DELAY {short-3}',
                     f'TEST IN LOW {mid-short+2}', f'TAKE IN {order} {long+2-mid}',
                     'TEST IN HIGH 1']
        if inverted:
            code += ['X_RX', 'XORI 255', 'RX_X']
    return code


def sent():
    # Use the fixed end of each 30-tick low to restart the time measurement.
    # Poll at falling-edge candidate times +3. Each further high costs 6 ticks.
    code = ['WAIT IN LOW 8','DELAY 25','TEST IN LOW 1','WAIT IN HIGH 1',
            'DELAY 299','TEST IN HIGH 1','WAIT IN LOW 1']
    for i in range(8):
        code += ['TEST IN LOW 1','WAIT IN HIGH 1','DELAY 43','LDX 0',
                 f'poll{i}:','TAKE IN MSB 1',f'J1 advance{i}',f'JMP found{i}',
                 f'advance{i}:','ADDI 1',f'LOOP 16 poll{i}',
                 'TEST IN LOW 1','TEST IN HIGH 1',f'found{i}:','RX_X']
        if i!=7:
            code += ['NEXT']
    return code + ['TEST IN LOW 1','WAIT IN HIGH 1']


def dht():
    return ['WAIT IN LOW 64','DELAY 62','TEST IN LOW 1','WAIT IN HIGH 1',
            'DELAY 62','TEST IN HIGH 1','octet:','cell:','WAIT IN LOW 2',
            'DELAY 22','TEST IN LOW 1','WAIT IN HIGH 1','DELAY 43',
            'TAKE IN MSB 1','LOOP 8 cell','JLAST tail','NEXT','JMP octet',
            'tail:','WAIT IN LOW 2','DELAY 18','TEST IN LOW 1','WAIT IN HIGH 1']


def zac():
    code = []
    for i in range(2):
        if i:
            code += ['NEXT']
        code += ['WAIT IN LOW 20','DELAY 198','TEST IN LOW 100','TEST IN HIGH 1']
        for j in range(9):
            if j==8:
                code += ['NEXT']
            code += ['WAIT IN LOW 6','DELAY 100','TEST IN LOW 150',
                     'TAKE IN MSB 155','TEST IN HIGH 1']
    return code


def echo():
    # Count centers of 58-tick distance units until the first high sample.
    return ['WAIT IN LOW 16','DELAY 28','LDX 0','distance:','TAKE IN MSB 1',
            'J1 done','ADDI 1','DELAY 53','JMP distance','done:','RX_X']


def pulse_train():
    # Verify every pulse and count whole eight-pulse groups in X. At the
    # eighth release, look eight ticks later for the next group or idle.
    return (['LDX 0','WAIT IN LOW 8','group:','WAIT IN HIGH 1'] +
            ['WAIT IN LOW 1','DELAY 2','TEST IN LOW 1','WAIT IN HIGH 1']*7 +
            ['ADDI 1','DELAY 6','TAKE IN MSB 1','J1 idle','JMP group',
             'idle:','DELAY 10','TEST IN HIGH 1','RX_X'])


def servo():
    # RX is zero after launch and NEXT. Shifting low keeps it zero so the
    # taken JRXZ, ADDI and TAKE cost exactly one four-tick count.
    return ['pulse:','WAIT IN LOW 256','DELAY 998','LDX 255','measure:',
            'ADDI 1','TAKE IN MSB 1','JRXZ measure','RX_X','JLAST done',
            'NEXT','DELAY 4096','JMP pulse','done:','TEST IN HIGH 1']


def ppm():
    # Anchor each channel on the end of the 300 us separator. Look for the
    # next low two ticks into each possible four-tick interval.
    return ['WAIT IN LOW 16','channel:','TEST IN LOW 240','WAIT IN HIGH 2',
            'DELAY 699','LDX 255','measure:','ADDI 1','TAKE IN MSB 1',
            'J1 measure','RX_X','JLAST sync','NEXT','JMP channel','sync:',
            'TEST IN LOW 230','WAIT IN HIGH 2','DELAY 4000','TEST IN HIGH 1',
            'WAIT IN LOW 64','TEST IN LOW 240','WAIT IN HIGH 2']


def angle():
    # After the 128-tick guard, test the midpoint of each 16-clock quantum.
    return ['WAIT IN LOW 8','sample:','WAIT IN HIGH 80','DELAY 133','LDX 255',
            'window:','ADDI 1','TAKE IN MSB 13','J1 window','RX_X','JLAST done',
            'NEXT','JMP sample','done:','TEST IN LOW 48','WAIT IN HIGH 80']


def both(t):
    return t['tx']*2


PULSES = {
    'WS2812B pixel': (
        'Returns green, red and blue in transmission order from low pulse widths on the inverted input.',
        lambda: padded_bits(3,10,19,inverted=True), wire),
    'DShot600 frame': (
        'Returns all 16 bits from the inverted pulse widths, leaving the telemetry and check nibble tests to the host.',
        lambda: padded_bits(2,15,30,inverted=True), wire),
    'SENT fast channel': (
        'Times the eight fields after sync in six-clock units and returns status, six data nibbles and the CRC nibble for host verification.',
        sent, wire),
    'AM2302 humidity and temperature': (
        'Separates the high pulses after the response and returns both measurements and the checksum byte for host verification.',
        dht, wire),
    'TSic 306 ZACwire': (
        'Checks each start pulse and returns both data bytes with their two parity bits in separate bytes for host verification.',
        zac, wire),
    '1-Wire DS18B20 read header': (
        'Detects reset and recovery and reads both LSB-first command bytes from the write slots, excluding the separate presence input.',
        lambda: ['WAIT IN LOW 8','DELAY 460','TEST IN LOW 1','WAIT IN HIGH 2',
                 'DELAY 450','TEST IN HIGH 1'] + padded_bits(2,6,65,lsb=True), decoded),
    'HDQ8 read responder': (
        'Returns the LSB-first reply byte by sampling each low pulse between the short and long release times.',
        lambda: padded_bits(1,40,120,lsb=True), wire),
    'HC-SR04 echo': (
        'Counts 58 µs units in the inverted echo and returns the rounded distance in centimeters over the one-byte range.',
        echo, decoded),
    'LMT01 pulse count': (
        'Returns the number of complete eight-pulse groups for these group-aligned trains, with the host multiplying by eight for pulse count.',
        pulse_train, lambda t: bytes([int.from_bytes(t['expected'],'big')//8])),
    'Hobby servo PWM': (
        'Measures both low pulses separately and returns the two widths in 4 µs steps above 1 ms.',
        servo, both),
    'Eight-channel sum PPM': (
        'Returns eight channel spacings in 4 µs steps above 1 ms and checks for a long final sync interval.',
        ppm, decoded),
    'AS5600 angle PWM': (
        'Times both high intervals after removing the 128-clock guard and returns the upper eight position bits for each frame.',
        angle, both),
}


def level(bit):
    return 'HIGH' if bit else 'LOW'


def vpw():
    # Check polarity 40 ticks into each symbol and sample after 96. A long
    # passive or a short active symbol leaves the line high at the sample.
    # Both paths rejoin at +40 relative to the next symbol's start.
    code = ['WAIT IN LOW 12','DELAY 150','TEST IN LOW 1','WAIT IN HIGH 2',
            'DELAY 39','octet:']
    for i in range(8):
        extra = 4 if i==7 else 0
        high,low = (72,8) if i%2==0 else (8,72)
        code += [f'TEST IN {level(i%2==0)} 56','TAKE IN MSB 1',f'J1 one{i}',
                 f'DELAY {low-4-extra}',f'JMP next{i}',f'one{i}:',
                 f'DELAY {high-3-extra}',f'next{i}:']
    return code + ['JLAST done','NEXT','JMP octet','done:','DELAY 2','TEST IN HIGH 1']


def dcc():
    # Between 58 and 100 ticks, a high sample means a short half-bit.
    return ['preamble:','WAIT IN LOW 8','DELAY 76','TEST IN HIGH 1','LOOP 14 preamble',
            'field:','WAIT IN LOW 4','DELAY 76','TEST IN LOW 1','WAIT IN HIGH 1',
            'data:','WAIT IN LOW 4','DELAY 76','TAKE IN MSB 1','WAIT IN HIGH 1',
            'LOOP 8 data','JLAST tail','NEXT','JMP field','tail:','WAIT IN LOW 4',
            'DELAY 76','TEST IN HIGH 1']


def sir():
    # Sample the 117-tick pulse at +59 and confirm idle again at +219.
    return ['WAIT IN LOW 8','DELAY 58','TEST IN LOW 160','TEST IN HIGH 1','DELAY 464'] + [
        'TAKE IN LSB 160','TEST IN HIGH 1','DELAY 464']*8 + ['TEST IN HIGH 1']


def biphase(tag, half, count=8, trim=0):
    # Capture the first half of each bit. J1 observes the newest sample in
    # RX. The second sample must be the opposite level on both paths.
    code = []
    for i in range(count):
        t = half - (trim if i==count-1 else 0)
        code += [f'TAKE IN MSB {half-2}',f'J1 one{tag}{i}','DELAY 1',
                 f'TEST IN HIGH {t-2}',f'JMP next{tag}{i}',f'one{tag}{i}:',
                 f'TEST IN LOW {t}',f'next{tag}{i}:']
    return code


def unio():
    # Falling start pulse, 0x55 header, MAK, empty slave slot, address, MAK.
    code = ['WAIT IN LOW 32','DELAY 2','TEST IN LOW 12']
    for bit in '010101011':
        code += [f'TEST IN {level(bit=="0")} 20',f'TEST IN {level(bit=="1")} 20']
    return (code + ['TEST IN HIGH 40'] + biphase('address',20) +
            ['TEST IN LOW 20','TEST IN HIGH 20','X_RX','XORI 255','RX_X'])


def asi():
    # Acquire the falling midpoint of ST=0. Return the nibble and parity.
    return (['WAIT IN LOW 8','DELAY 5','TEST IN LOW 12'] +
            biphase('data',12,5) + ['TEST IN LOW 12','TEST IN HIGH 1',
                                    'X_RX','XORI 31','RX_X'])


def ccsds():
    # OUT has a deterministic bit rate and byte gaps. Phase comes from the
    # leading zero in the marker. A general receiver needs the bench clock.
    code = ['WAIT IN LOW 8','DELAY 4']
    for i,bit in enumerate(f'{0x1acffc1d:032b}'):
        period = 19 if i%8==7 else 12
        code += [f'TEST IN {level(int(bit))} {period}']
    for i,mask in enumerate((0xff,0x48,0x0e,0xc0,0x9a)):
        code += ['TAKE IN MSB 12']*7 + ['TAKE IN MSB 15','X_RX',f'XORI {mask}','RX_X']
        if i<4:
            code += ['NEXT']
    return code


def mfm():
    # The first clock slot is empty. Align to the first two-tick data pulse
    # and validate the remaining 63 half-cells of the four address marks.
    code = ['WAIT IN LOW 8']
    for slot in f'{0x4489448944895554:064b}'[1:]:
        code += [f'TEST IN {level(slot=="0")} 16']
    return (code + ['DELAY 16'] + ['TAKE IN MSB 32']*7 +
            ['TAKE IN MSB 1','X_RX','XORI 255','RX_X'])


CODES = {
    'J1850 VPW symbols': (
        'Tracks active and passive 64 or 128 µs symbols and returns all six frame bytes including the CRC for host verification.',
        vpw, wire),
    'NMRA DCC baseline packet': (
        'Checks the preamble, separators and end bit and returns the address, instruction and XOR byte for host verification.',
        dcc, wire),
    'IrDA SIR baseband': (
        'Reads the inverted SIR character at 19,200 bit/s and tests the idle portion of each cell and the stop bit.',
        sir, decoded),
    'UNI/O address handshake': (
        'Verifies the header and Manchester transitions and returns the address, excluding the separate slave acknowledgement input.',
        unio, decoded),
    'AS-Interface slave response': (
        'Checks start, stop and Manchester transitions and returns the four data bits above the parity bit for host verification.',
        asi, lambda t: bytes([(t['tx'][0]>>1)&31])),
    'CCSDS sync and randomization': (
        'Locks to the marker and removes the first five randomizer masks at the fixed bench bit and gap timings without using CLK.',
        ccsds, decoded),
    'IBM System 34 MFM ID prefix': (
        'Aligns to the first flux pulse, tests the remaining address marks and reads the cylinder data slots at the fixed grid rate.',
        mfm, decoded),
}


def hd44780():
    # A fixed four-bit RS/E field precedes each of six nibble transfers.
    # Acquiring the leading zero establishes the local 12-clock bit grid.
    # The low transfers use four additional clocks to discard the high nibble.
    code = ['WAIT IN LOW 8','DELAY 3']
    for i in range(6):
        ctrl = 3 if i%3==1 else 1
        for j in range(4):
            n = 12 if j<3 else 16 if i<3 else 20
            code.append(f'TEST IN {level(ctrl & (8>>j))} {n}')
        if i in (0,3):
            code += ['TAKE IN MSB 12']*4
        else:
            code += ['DELAY 48']
        code += ['DELAY 14']
    return code


def tm1637():
    return (['WAIT IN LOW 8','TEST IN LOW 9'] + ['TAKE IN LSB 12']*7 +
            ['TAKE IN LSB 4','TEST IN HIGH 1','WAIT IN LOW 1','WAIT IN HIGH 1'])


def easyscale():
    return (padded_bits(1,8,24) +
            ['WAIT IN LOW 1','TEST IN LOW 2','WAIT IN HIGH 1','NEXT'] +
            padded_bits(1,8,24))


def easyset():
    # The first low marks each 24-tick cell. The second low is optional.
    return ['octet:','bit:','WAIT IN LOW 16','TEST IN LOW 4','TEST IN HIGH 3',
            'TAKE IN MSB 5','TEST IN HIGH 1','LOOP 8 bit','X_RX','XORI 255',
            'RX_X','JLAST done','NEXT','JMP octet','done:','DELAY 180','TEST IN HIGH 1']


DISPLAY = {
    'HD44780 four-bit character': (
        'Checks all six RS and E fields and joins the two initial data nibbles at the fixture shift timing without sampling the latch or clock.',
        hd44780, decoded),
    'TM1637 display control': (
        'Anchors on the DIO start, reads the LSB-first control byte at fixed 12-tick spacing and checks release and stop without sampling ACK.',
        tm1637, lambda t: bytes([0x88|t['expected'][0]])),
    'TPS61165 EasyScale': (
        'Uses low pulse duration to recover both the device address and the brightness control byte across the intervening end pulse.',
        easyscale, lambda t: b'\x72'+t['expected']),
    'TLC5973 EasySet': (
        'Detects the optional second pulse in each cell and returns the six packed bytes including the 12-bit write prefix.',
        easyset, wire),
}


def displayport():
    code = ['WAIT IN LOW 8','DELAY 3']
    for label in ('charge','sync'):
        code += [label+':','TEST IN LOW 8','TEST IN HIGH 6',f'LOOP 16 {label}','DELAY 1']
    code += ['TEST IN HIGH 32','TEST IN LOW 32']
    for i in range(4):
        code += biphase(f'b{i}',8,trim=i<3)
        if i<3:
            code += ['NEXT']
    return code + ['TEST IN HIGH 32','TEST IN LOW 28','TEST IN HIGH 1']


def st7920():
    # The five leading ones have no edge relative to idle. Align at R/W.
    code = ['WAIT IN LOW 8','DELAY 8','TEST IN LOW 18','TEST IN HIGH 18','TEST IN LOW 20']
    for _ in range(2):
        code += ['TAKE IN MSB 18']*3 + ['TAKE IN MSB 17']
        code += ['TEST IN LOW 18']*3 + ['TEST IN LOW 17']
    return code


def ccb():
    code = ['WAIT IN LOW 8','DELAY 8']
    for i,bit in enumerate('00010100'):
        code += [f'TEST IN {level(int(bit))} {34 if i==7 else 18}']
    for i in range(3):
        code += ['TAKE IN LSB 18']*7 + ['TAKE IN LSB 25']
        if i<2:
            code += ['NEXT']
    return code


def dop():
    # Sample three ticks into each positive clock half, reconstructing the
    # 24 sample locations from the rounded bit grid without a second input.
    code = ['WAIT IN LOW 8','DELAY 3']
    for slot in range(4):
        grid = [j*10+(j+1)*9//24 for j in range(24)] + [250-slot%2]
        for j,(a,b) in enumerate(zip(grid,grid[1:])):
            advance = j==15 or (j==23 and slot!=3)
            if j<8:
                marker = 0x05 if slot<2 else 0xfa
                code.append(f'TEST IN {level(marker & (128>>j))} {b-a}')
            else:
                code.append(f'TAKE IN MSB {b-a-advance}')
            if advance:
                code += ['NEXT']
    return code


def subcode():
    # ADR=1 makes its second bit the first falling edge after ready.
    code = ['WAIT IN LOW 8','DELAY 31'] + ['TEST IN LOW 64']*7
    for i in range(8):
        if i==5:
            code += ['TEST IN LOW 64']*8
        code += ['TAKE IN LSB 64']*7 + ['TAKE IN LSB 63']
        if i<7:
            code += ['NEXT']
    return code


TIMING = {
    'DisplayPort AUX native request': (
        'Checks precharge, sync, Manchester transitions and STOP and returns the four native request octets.',
        displayport, wire),
    'ST7920 serial data': (
        'Aligns on the write bit, checks RS and nibble padding and joins the data nibbles at the fixed serial timing without CLK or select.',
        st7920, wire),
    'LC72131 CCB synthesizer': (
        'Locks to the IN1 address bits and returns 24 LSB-first data bits at the fixed fixture timing without CLK or CE.',
        ccb, wire),
    'DoP stereo marker pair': (
        'Verifies all four markers and recovers eight data bytes from the known rounded bit schedule without channel or bit clocks.',
        dop, wire),
    'CXD3021R CD Sub-Q readout': (
        'Uses the ADR edge, checks the separator and returns eight track and time bytes at the prescribed 250 kHz read timing without SQCK or CRC.',
        subcode, decoded),
}


def dimmer():
    # A short low ends at tick 34. Sample high at +39, before the next
    # step at +46. A long low holds through +241.
    return ['WAIT IN LOW 8','DELAY 555','TEST IN LOW 1','WAIT IN HIGH 2',
            'DELAY 108','TEST IN HIGH 1','step:','WAIT IN LOW 1','DELAY 22',
            'TEST IN LOW 16','TAKE IN MSB 1','WAIT IN HIGH 4','LOOP 8 step']


def sar(period):
    # Split the 12 sampled bits into a right-aligned four-bit high field
    # and an eight-bit low field. No TX padding or mirrored bits are needed.
    return ([f'TAKE IN MSB {period}']*3 + [f'TAKE IN MSB {period-1}','NEXT'] +
            [f'TAKE IN MSB {period}']*7 + ['TAKE IN MSB 1'])


CONVERTERS = {
    'TPS61060 single-wire dimming': (
        'Detects the long off interval and start level and returns the eight brightness step directions from pulse widths.',
        dimmer, decoded),
    'MAX1241 conversion responder': (
        'Anchors on the busy release and returns the 12-bit result at the stipulated delay and 1 MHz clock rate without sampling SCLK.',
        lambda: ['WAIT IN LOW 8','DELAY 405','TEST IN LOW 1','WAIT IN HIGH 2',
                 'DELAY 230']+sar(80), decoded),
    'MCP3201 reflected read': (
        'Anchors on NULL and reads the forward 12-bit result at the fixed SCLK rate, excluding the mirrored tail and clock input.',
        lambda: ['WAIT IN LOW 8','DELAY 17','TEST IN LOW 42']+sar(40), decoded),
}


RECEIVERS = {**PULSES, **CODES, **DISPLAY, **TIMING, **CONVERTERS}


def attach(c):
    spec = RECEIVERS.get(c['name'])
    if spec:
        scope, build, expect = spec
        c.update(listener='\n'.join(build()+['HALT']), listen_scope=scope, listen_expect=expect)
