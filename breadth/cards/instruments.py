"""Synthetic test instruments. Dedicated I/O signals precede external buffers."""

CASES = []


def add(name, family, clock, url, scope, program, decode, tests, wide=True):
    CASES.append(dict(name=name, family=family, clock=clock, url=url, scope=scope,
                      asm='\n'.join(program+['HALT']), trials=tests, decode=decode, wide=wide))


def sample(tx, result, ticks, damage, stimulus=(), received=None):
    return dict(tx=bytes.fromhex(tx),expected=bytes.fromhex(result),ticks=ticks,
                damage=damage,input=list(stimulus),
                rx=received if received is not None else bytes(len(bytes.fromhex(tx))))


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def flat(line, a, z):
    need(0<=a<z<=len(line) and line.count(line[a],a,z)==z-a,'glitch or length')
    return line[a]


def pulses(line, active=1):
    need(line[0]!=active and line[-1]!=active,'idle level')
    starts = [t for t in range(1,len(line)) if line[t]==active and line[t-1]!=active]
    stops = [t for t in range(1,len(line)) if line[t]!=active and line[t-1]==active]
    return list(zip(starts,stops))


def number(bits):
    x = 0
    for b in bits:
        x = 2*x+b
    return x


def train(line, n, high, period):
    p = pulses(line)
    need(len(p)==n and all(a==p[0][0]+period*i and b-a==high for i,(a,b) in enumerate(p)),
         'clock count, period or duty')
    return [a for a,b in p]


def tap():
    """TMS changes in the low phase. The synthetic TAP selects IDCODE on reset."""
    words = ['X_PAYLOAD']

    def tick(tms, setup=7, capture=False):
        words.append(f'PIN OUT {"HIGH" if tms else "LOW"} {setup}')
        words.extend(['PIN CLK HIGH 4','TAKE IN LSB 4'] if capture else ['PIN CLK HIGH 8'])
        words.append('PIN CLK LOW 1')

    for bit in '111110100':
        tick(int(bit))
    for i in range(32):
        if i and i%8==0:
            words += ['NEXT']
        if i==15:
            words += ['JXZ continuous']
            tick(1,6,True)
            for bit in '0010':  # Exit1 to Pause, hold, Exit2, resume Shift
                tick(int(bit))
            words += ['JMP resume','continuous:']
            tick(0,5,True)
            words += ['DELAY 2','resume:']
        else:
            tick(i==31,4 if i==16 else 6 if i in (8,24) else 7,True)
    tick(1)
    tick(0)
    return words


def idcase(pause, word):
    # Script TDO after falling TCK. The shifter waits through Pause-DR.
    data = [(146+16*(i+4*pause*(i>=16)),word>>i & 1) for i in range(32)]
    return sample('01000000' if pause else '00000000', '04' if pause else '00',
                  782,('out',394),data+[(data[-1][0]+16,1)],word.to_bytes(4,'little'))


def read_tap(out, clk, aux):
    n = len(pulses(clk))
    need(n in (43,47) and not any(aux),'ID scan length or TDI')
    bits = [flat(out,t-3,t+8) for t in train(clk,n,8,16)]
    need(all(bits[:5]), 'test logic reset')
    # Follow the data-register branch of the TAP. Count shifts only while
    # the current state is Shift-DR, including exit clocks.
    states = dict(reset=('idle','reset'), idle=('idle','select'), select=('capture','ir'),
                  capture=('shift','exit'), shift=('shift','exit'), exit=('pause','update'),
                  pause=('pause','exit2'),exit2=('shift','update'),update=('idle','select'))
    state = 'reset'
    count = pauses = 0
    for tms in bits[5:]:
        need(state in states,'unexpected IR scan')
        if state=='shift':
            count += 1
        if state=='pause':
            need(count==16,'pause location')
            pauses += 1
        state = states[state][tms]
    need(state=='idle' and count==32 and pauses==(2 if n==47 else 0),'capture or update')
    return bytes([n-43])


add('IEEE 1149.1 IDCODE scan','Logic test',16,
    'https://www.ti.com/jp/lit/an/scta029/scta029.pdf#page=20',
    'At 1 MHz TCK on CLK the lane resets the TAP via OUT, reads a synthetic 32-bit ID from IN continuously or via Pause-DR, and leaves AUX low on TDI, assuming one IDCODE-selected part.',
    tap(),read_tap,[idcase(0,0x12345013),idcase(1,0x4e278029)])


def listener():
    # NRFD and NDAC are active-low signals. AUX clocks an external DIO latch.
    words = []
    for i in range(2):
        if i:
            words += ['NEXT']
        words += ['WAIT IN LOW 8','STAMP','PIN OUT LOW 2','PIN AUX HIGH 3',
                  'PIN AUX LOW 2','PIN CLK HIGH 1','WAIT IN HIGH 8','PIN CLK LOW 4',
                  'X_TLO','RX_X','PIN OUT HIGH 1']
    return words


def read_listener(out, clk, aux):
    busy = pulses(out,0)
    accepted = pulses(clk)
    samples = pulses(aux)
    need(len(busy)==len(accepted)==len(samples)==2, 'two interlocked cycles')
    spans = []
    for (a,z),(b,y),(c,d) in zip(busy,accepted,samples):
        need(c==a+2 and d==c+3 and b==d+2 and y-b>=4 and z==y+6, 'listener order')
        spans.append(y-b)
    return bytes(spans)


add('IEEE 488 interlocked listener','Bench bus',10,
    'https://download.ni.com/support/manuals/370428r.pdf#page=86',
    'A 10 MHz listener reacts to DAV on IN with NRFD on OUT and NDAC on CLK, strobes an external data latch on AUX and reports two arrival times without implementing DIO or addressing.',
    listener(),read_listener,
    [sample('0000','161a',205,('aux',48),[(40,0),(70,1),(110,0),(144,1)],bytes([44,114])),
     sample('0000','2a0c',205,('clk',145),[(20,0),(70,1),(130,0),(150,1)],bytes([24,134]))])


def prbs():
    # Map the seven-stage Galois register into CRC[15:9]. Shift in zeros.
    words = ['RESET_CODEC','LDX 130','POLY_HI_X','X_PAYLOAD','CRC_HI_X','body:']
    for i in range(10):
        words += ['X_CRC_HI','TX_X',f'SEND OUT MSB {1 if i in (0,9) else 3}',
                  'PIN CLK HIGH 8','PIN CLK LOW 1','LDX 0','CRCP 0']
        if i==8:
            words += ['LOOP 14 body','DELAY 1']
    return words+['DELAY 8']


def read_prbs(out, clk, aux):
    bits = [flat(out,t-1,t+8) for t in train(clk,127,8,16)]
    cyclic = bits+bits[:7]
    need(all(cyclic[i]^cyclic[i+6]==cyclic[i+7] for i in range(127)), 'PRBS7 recurrence')
    need({number(cyclic[i:i+7]) for i in range(127)}==set(range(1,128)), 'missing states')
    return bytes([number(bits[:7])])


add('PRBS7 full period','Logic test',16,
    'https://www.analog.com/media/en/technical-documentation/data-sheets/adn2913.pdf#page=30',
    'At 1 MHz CLK the lane uses the CRC datapath to generate all 127 states of a seeded x⁷ + x⁶ + 1 pattern on OUT, excluding analog eye or bit-error-rate measurement.',
    prbs(),read_prbs,[sample('fe','55',2060,('clk',368)),sample('5a','36',2060,('out',971))])


def counter():
    words = ['WAIT IN LOW 8','WAIT IN HIGH 8','STAMP','PIN OUT LOW 1',
             'X_TLO','RX_X','NEXT','X_THI','RX_X','NEXT']
    words += ['period:','WAIT IN LOW 8','WAIT IN HIGH 8','LOOP 15 period',
              'WAIT IN LOW 8','WAIT IN HIGH 8','STAMP','PIN OUT HIGH 1',
              'X_TLO','RX_X','NEXT','X_THI','RX_X']
    return words


def frequency(period):
    # Sixteen complete periods between like edges after the first valley.
    events = [(48+i*period+d,v) for i in range(17) for d,v in ((-period//2,0),(0,1))]
    data = (52).to_bytes(2,'little')+(52+16*period).to_bytes(2,'little')
    return sample('00000000',f'{80000//period:04x}',596,('out',103),events,data)


def read_counter(out, clk, aux):
    spans = pulses(out,0)
    need(len(spans)==1,'single gate')
    ticks = spans[0][1]-spans[0][0]
    need(ticks>=256 and not 1280000%ticks,'integral kHz result')
    return (1280000//ticks).to_bytes(2,'big')


add('Reciprocal frequency counter','Timing measurement',80,
    'https://www.keysight.com/uy/en/assets/9018-40469/reference-guides/9018-40469.pdf#page=152',
    'The 80 MHz lane timestamps two rising IN edges 16 periods apart and marks that interval on OUT for a host kHz estimate, assuming conditioned 50% duty inputs and ideal reference timing.',
    counter(),read_counter,[frequency(16),frequency(32)],False)


def width():
    # A synchronized falling edge arms eight tests, spaced four clocks apart.
    # The last test is 30 ticks after the observed edge. Track completion of a
    # rejected pulse too, to distinguish it from a signal that never returned.
    return ['WAIT IN LOW 8','PIN CLK HIGH 1','test:','TAKE IN MSB 1','J1 brief',
            'LOOP 8 test','WAIT IN HIGH 8','PIN CLK LOW 1','JMP end',
            'brief:','PIN CLK LOW 1','PIN OUT LOW 8','end:']


def read_width(out, clk, aux):
    g = pulses(clk)
    need(len(g)==1,'one arm interval')
    a,z = g[0]
    triggers = pulses(out,0)
    if z-a<=32:
        need((z-a)%4==0 and triggers==[(z+1,z+9)],'short pulse trigger')
        return b'\x01'
    need(not triggers,'spurious trigger')
    return b'\x00'


add('Pulse width qualifier','Logic trigger',20,
    'https://www.tek.com/en/support/faqs/tds1000-and-tds2000-series-scopes-where-trigger-point-when-pulse-width-trigger-used-and',
    'A 20 MHz sampled qualifier observes one low IN pulse on CLK and asserts OUT for 400 ns if it ends within 1.5 µs, with four-tick resolution and no analog threshold model.',
    width(),read_width,
    [sample('00','01',120,('out',43),[(20,0),(34,1)],b'\1'),
     sample('00','00',120,('clk',46),[(26,0),(70,1)])])


def fifo():
    words = []
    for i in range(3):
        if i:
            words += ['NEXT']
        words += ['WAIT IN LOW 4','PIN OUT LOW 2','PIN CLK HIGH 1','PIN CLK LOW 1',
                  'PIN OUT HIGH 1','WAIT IN HIGH 4','STAMP','X_TLO','RX_X']
    return words


def read_fifo(out, clk, aux):
    strobes = pulses(out,0)
    captures = pulses(clk)
    need(len(strobes)==len(captures)==3,'read count')
    gaps = []
    for i,((a,b),(c,d)) in enumerate(zip(strobes,captures)):
        need(b-a==4 and (c,d)==(a+2,b-1),'RD duration or latch window')
        if i:
            gap = a-strobes[i-1][1]
            need(gap>=3, 'RXF inactive interval')
            gaps.append(gap)
    return bytes(gaps)


def requests(times):
    # RXF returns inactive one tick after RD rises in this digital fixture.
    events = [(t+d,v) for t in times for d,v in [(0,0),(8,1)]]
    gaps = bytes([b-a-4 for a,b in zip(times,times[1:])])
    return sample('000000',gaps.hex(),230,('clk',times[1]+5),events,bytes(t+12 for t in times))


add('FT245 asynchronous read strobes','Data acquisition',80,
    'https://ftdichip.com/wp-content/uploads/2025/11/DS_FT2232H.pdf#page=35',
    'A shared 80 MHz clock times the wait for each RXF transition on IN before issuing a 50 ns RD on OUT and a delayed CLK latch strobe, reporting flag return times without the parallel data bus or USB.',
    fifo(),read_fifo,[requests([12,41,143]),requests([15,99,126])])


def stops():
    return ['WAIT IN LOW 4','WAIT IN HIGH 4','DELAY 13','PIN CLK HIGH 8','PIN CLK LOW 1',
            'TEST IN LOW 1','X_PAYLOAD','JXZ early','DELAY 83','JMP stop',
            'early:','DELAY 36','stop:','PIN AUX HIGH 8','PIN AUX LOW 72',
            'PIN AUX HIGH 8','PIN AUX LOW 10']


def read_stops(out, clk, aux):
    a = pulses(clk)
    b = pulses(aux)
    need(len(a)==1 and len(b)==2 and all(y-x==8 for x,y in a+b), 'START or STOP shape')
    d = [x-a[0][0] for x,y in b]
    need(d[0]>=8 and d[1]-d[0]==80, 'two separated stops')
    return bytes(d)


add('TDC7200 two-stop fixture','Timing stimulus',16,
    'https://www.ti.com/lit/ds/symlink/tdc7200.pdf#page=19',
    'At 16 MHz a rising TRIGG on IN elicits a START on CLK and two AUX stops 5 µs apart for Mode 2, testing trigger return without configuring or reading a physical timer.',
    stops(),read_stops,
    [sample('00','3181',288,('aux',91),[(0,0),(20,1),(40,0),(248,1)]),
     sample('01','61b1',288,('clk',58),[(0,0),(40,1),(60,0),(250,1)])])


def spectrum():
    # The first rising clock after ST falls begins the sensor transfer.
    # No video sample clock is synthesized from CLK. Conversion requires TRG.
    def clocks(label,n):
        return [label+':','PIN CLK HIGH 8','PIN CLK LOW 6',f'LOOP {n} {label}','DELAY 1']

    words = ['X_PAYLOAD','JXZ fast','PIN AUX HIGH 4']
    words += clocks('begin',16) + clocks('long',15)
    words += ['PIN CLK HIGH 8','PIN CLK LOW 2','JMP transfer','fast:','PIN AUX HIGH 4']
    words += clocks('short',7)
    words += ['PIN CLK HIGH 8','PIN CLK LOW 4','transfer:','PIN AUX LOW 4']
    for i in range(24):
        words += clocks(f'line{i}',16)
    return words


def read_spectrum(out, clk, aux):
    exposure = pulses(aux)
    need(len(exposure)==1,'one ST')
    a,b = exposure[0]
    rises = train(clk,len(pulses(clk)),8,16)
    need((b-a)%16==0 and rises[0]-a==4 and (b+4) in rises, 'ST phase')
    t = (b-a)//16
    need(t>=6 and len(rises)-t>=375 and len(rises)>=381, 'line too short')
    return bytes([t+48])


add('C12880MA spectrometer exposure','Optical acquisition',16,
    'https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/documents/99_SALES_LIBRARY/ssd/c12880ma_c16767ma_kacc1226e.pdf#page=7',
    'At 1 MHz CLK an AUX start window selects 56 or 80 µs integration and leaves 384 transfer clocks, omitting warm-up, TRG-synchronous conversion and optical data.',
    spectrum(),read_spectrum,
    [sample('00','38',6330,('clk',102)),sample('01','50',6720,('aux',400))])


def modulator():
    words = ['LDX 0','DELAY 13']
    for k in range(2):
        words += [f'bank{k}:','PIN CLK HIGH 2','TAKE IN MSB 1',f'J1 mark{k}',
                  'DELAY 2',f'JMP join{k}',f'mark{k}:','ADDI 1','PIN OUT LOW 2',
                  f'join{k}:','PIN CLK LOW 1','PIN OUT HIGH 5',f'LOOP 16 bank{k}','DELAY 1']
    return words+['RX_X']


def read_modulator(out, clk, aux):
    edges = train(clk,32,8,16)
    marks = pulses(out,0)
    need(all(z-a==3 and a-6 in edges for a,z in marks), 'unclocked mark')
    return bytes([len(marks)])


def density(pattern):
    # The converter changes data after a rising edge. The next rising edge
    # captures that value. The first bit is valid before the first clock.
    bits = [int(c) for c in pattern]
    arrival = [(16*i,b) for i,b in enumerate(bits)]+[(512,1)]
    return sample('00',f'{sum(bits):02x}',548,('out',43),arrival,bytes([sum(bits)]))


add('AD7401A density capture','Isolated acquisition',80,
    'https://www.analog.com/media/en/technical-documentation/data-sheets/ad7401a.pdf#page=8',
    'At 5 MHz CLK a lane samples 32 synthetic IN modulator bits, marks each one on OUT and returns the count, with no analog isolation model, decimation filter or calibrated voltage.',
    modulator(),read_modulator,[density('0100'*8),density('11011110'*4)])


def scale():
    # The leading low portion is fixed. Every fourth high lasts 260 µs longer.
    words = ['DELAY 3']
    for i in range(24):
        costs = 0
        if not i%8:
            if i:
                words += ['NEXT']
            words += ['PAYLOAD']
            costs = 2 if i else 1
        words += [f'SEND OUT LSB {195-costs}']
        if i%4==3:
            words += ['PIN CLK HIGH 172','DELAY 172']
        else:
            words += ['PIN CLK HIGH 84']
        words += ['PIN CLK LOW 1']
    return words


def read_scale(out, clk, aux):
    cycle = pulses(clk)
    need(len(cycle)==24,'reading length')
    bits = []
    last = 2
    for i,(rise,fall) in enumerate(cycle):
        need(rise-last==196 and fall-rise==(344 if i%4==3 else 84),'nibble spacing')
        bits.append(flat(out,rise-96,fall))
        last = fall
    need(not any(bits[21:23]),'unexpected status')
    flags = (bits[23]<<1)|bits[20]
    return bytes([flags])+number(bits[19::-1]).to_bytes(3,'big')


add('Cen-Tech 1×24 caliper','Dimensional metrology',1,
    'https://wire2wire.org/milling/cen-tech.html',
    'At 1 MHz OUT and CLK emit one observed 24-bit binary scale report with extended fourth highs, sign and unit, without repetition, analog levels or conversion to physical units.',
    scale(),read_scale,
    [sample('d20400','000004d2',8300,('clk',1350)),
     sample('e80390','030003e8',8300,('out',500))])
