"""Synthetic digital media and instrumentation fixtures, one job per capture.

All tests use OUT before the external line driver. Times are measured in core
ticks from first issue. A reader consumes samples only, never firmware or TX.
"""
from zlib import crc32

CASES = []


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def case(name, family, mhz, url, scope, program, trials, decode, wide=False):
    CASES.append(dict(name=name, family=family, clock=mhz, url=url, scope=scope,
                      wide=wide, asm='\n'.join(program + ['HALT']), trials=trials, decode=decode))


def trial(tx, expected, ticks, damage, **extra):
    return dict(tx=bytes.fromhex(tx), expected=bytes.fromhex(expected),
                ticks=ticks, damage=damage, **extra)


def steady(signal, start, stop):
    need(0 <= start < stop <= len(signal), 'short trace')
    v = signal[start]
    need(signal.count(v, start, stop) == stop-start, f'glitch at {start}..{stop-1}')
    return v


def cells(signal, start, count, dt):
    return [steady(signal, a, a+dt) for a in range(start, start+count*dt, dt)]


def number(bits):
    result = 0
    for bit in bits:
        result = 2*result + bit
    return result


def octets(bits, lsb=False):
    need(len(bits) % 8 == 0, 'partial byte')
    groups = (bits[i:i+8] for i in range(0, len(bits), 8))
    return bytes(number(b[::-1] if lsb else b) for b in groups)


def ethernet():
    """At 80 MHz, use eight clocks per bit including all loop and queue work."""
    words = ['LDX 2']  # X[0] = 0 and X[1] = 1 for fixed fields

    def fixed(bits, label=None, repeats=1):
        if label:
            words.append(label + ':')
        for index in bits:
            words.extend([f'MANCHESTER {index}', 'SEND OUT MSB 4', 'SEND OUT MSB 3'])
        if label:
            words[-1] = 'SEND OUT MSB 1'
            words.extend([f'LOOP {repeats} {label}', 'DELAY 1'])

    fixed('1010', 'lead', 15)
    fixed('1011')  # last four bits of D5
    fixed('111', 'broadcast', 16)
    fixed('01')
    fixed('000', 'address', 15)
    fixed('0')  # locally assigned source 02-00-00-00-00-00
    fixed('00010001' '10101101')  # experimental EtherType 88B5, LSB first
    fixed('0'*24, 'padding', 14)  # first 42 payload bytes
    words[-1] = 'X_PAYLOAD'
    words += ['tail:']
    for i in range(7):
        words += [f'MANCHESTER {i}', 'SEND OUT MSB 4', 'SEND OUT MSB 3']
    # NEXT and X_PAYLOAD run after the first symbol. TX still holds the second.
    words += ['MANCHESTER 7', 'SEND OUT MSB 1', 'JLAST end', 'NEXT', 'X_PAYLOAD',
              'SEND OUT MSB 1', 'JMP tail', 'end:', 'DELAY 1', 'SEND OUT MSB 4']
    return words


def read_ethernet(out, clk, aux):
    # OUT high represents the negative side. A rising differential edge means 1.
    halves = cells(out, 2, 1152, 4)
    need(all(x ^ y for x,y in zip(halves[::2], halves[1::2])), 'Manchester midpoint')
    packet = octets(halves[::2], lsb=True)
    need(packet[:8] == b'\x55'*7+b'\xd5', 'Ethernet preamble or delimiter')
    frame = packet[8:]
    need(len(frame) == 64 and frame[:6] == b'\xff'*6, 'frame length or destination')
    need(frame[6:14] == bytes.fromhex('02 00 00 00 00 00 88 b5'), 'source or EtherType')
    need(crc32(frame[:-4]) == int.from_bytes(frame[-4:], 'little'), 'frame check sequence')
    return frame[-8:-4]


case('10BASE-T Manchester', 'Ethernet', 80,
     'https://ww1.microchip.com/downloads/en/appnotes/01120a.pdf',
     'At 80 MHz Atlas encodes a 64-byte experimental broadcast plus preamble and delimiter on OUT at 10 Mbit/s, using four host payload bytes and their frame FCS without line pulses or magnetics.',
     ethernet(),
     [trial('ab cd ef 01 84 70 53 a5', 'ab cd ef 01', 4618, ('out', 4010), rx=b'\x01'*8),
      trial('1a d3 5c 0a f2 f3 1f 4e', '1a d3 5c 0a', 4618, ('out', 4590), rx=b'\x01'*8)],
     read_ethernet)


def ltc():
    """A zero at the NRZI input changes polarity. Toggle again for a mark."""
    words = ['JMP begin', 'byte:']
    for i in range(8):
        words += ['LDX 0', 'NRZI 0', 'SEND OUT MSB 247',
                  'X_PAYLOAD', 'XORI 255', f'NRZI {i}', f'SEND OUT MSB {243 if i==7 else 248}']
    words += ['RET', 'begin:', 'CALL byte'] + ['NEXT', 'CALL byte']*7 + ['DELAY 3']
    for i, b in enumerate('0011111111111101'):
        words += ['LDX 0', 'NRZI 0', 'SEND OUT MSB 248', f'LDX {1-int(b)}',
                  'NRZI 0', f'SEND OUT MSB {250 if i==15 else 248}']
    return words


def read_ltc(out, clk, aux):
    halves = cells(out, 6, 160, 250)
    need(all(halves[i-1] != halves[i] for i in range(2,160,2)), 'missing bit boundary')
    bits = [a^b for a,b in zip(halves[::2], halves[1::2])]
    need(number(bits[64:]) == 0x3ffd and bits.count(0) % 2 == 0, 'LTC sync or phase correction')
    digits = list(octets(bits[:64], lsb=True))
    digits[7] &= ~8  # phase correction bit 59
    need(max(digits) <= 9, 'BCD or unsupported user flags')
    values = [digits[i] + 10*digits[i+1] for i in (6,4,2,0)]
    need(all(v < n for v,n in zip(values, (24,60,60,25))), 'time field')
    return bytes(values)


case('EBU longitudinal timecode', 'Time reference', 1,
     'https://tech.ebu.ch/docs/tech/tech3097.pdf#page=5',
     'Atlas generates one 25 fps LTC word on OUT with 250 µs half-cells at 1 MHz from host BCD and correction bits, including firmware sync but no tape electronics.',
     ltc(),
     [trial('05 01 00 02 04 03 09 00', '09 22 14 0f', 40014, ('out', 710)),
      trial('04 02 09 05 09 05 03 02', '17 3b 3b 18', 40014, ('out', 39689))], read_ltc)


def adat():
    """Program a full 256-bit frame with one changing 24-bit channel."""
    words = ['LDX 1', 'LINE_X', 'LDX 15']

    def symbol(index, before=()):
        if before:
            words[-1] = f'SEND OUT MSB {6-len(before)}'
            words.extend(before)
        words.extend([f'NRZI {index}', 'SEND OUT MSB 6'])

    # ADAT changes level on a one. Select the complement at the NRZI input.
    for b in '0000000000100001':
        symbol(4 if b == '1' else 0)
    for j in range(6):
        prefix = ['NEXT'] if j and not j % 2 else []
        for i in range(4):
            symbol(7-4*(j%2)-i, prefix+['X_PAYLOAD', 'XORI 255'] if i == 0 else [])
        symbol(0, ['LDX 0'])
    # Seven remaining channels hold zero. Each nibble has a trailing one.
    words[-1] = 'SEND OUT MSB 5'
    words += ['LDX 15', 'silent:']
    for b in '00001'*3:
        symbol(4 if b == '1' else 0)
    words[-1] = 'SEND OUT MSB 4'
    return words + ['LOOP 14 silent', 'DELAY 2']


def read_adat(out, clk, aux):
    states = cells(out, 4, 256, 7)
    bits = [a^b for a,b in zip([1]+states, states)]
    need(number(bits[:16]) == 0x21, 'ADAT sync and user bits')
    need(all(bits[20::5]), 'missing nibble separator')
    words = octets([b for i,b in enumerate(bits[16:]) if i%5 != 4])
    need(len(words) == 24 and not any(words[3:]), 'channel map')
    return words[:3]


case('ADAT optical frame', 'Digital audio', 86,
     'https://interstage.dk/_arkiv/Sider/Produkter/Brochure_manual/GrahamPatten/GrahamPatten_ADAT_man.pdf#page=89',
     'Atlas drives NRZI on OUT before the optical interface at 86 MHz ÷ 7, carrying one host sample and seven zero channels in one 256-bit frame at about 47,991 frames/s.',
     adat(),
     [trial('a5 3c 55', 'a5 3c 55', 1804, ('out', 320)),
      trial('17 d9 e0', '17 d9 e0', 1804, ('out', 1400))], read_adat)


def rds():
    """Two adjacent type 2A RadioText blocks, each protected by its own offset."""
    words = ['JMP begin']
    for n in (8,4):
        words.append(f'emit{n}:')
        for k in range(n):
            words += [f'MANCHESTER {7-k}', 'SEND OUT MSB 210', 'DELAY 211',
                      'SEND OUT MSB 210', f'DELAY {204 if k==n-1 else 210}']
        words += ['RET']
    words += ['begin:', 'X_PAYLOAD', 'CALL emit8']
    for j in range(6):
        words += ['NEXT', 'X_PAYLOAD', 'CALL emit4' if j==5 else 'CALL emit8']
    return words + ['DELAY 5']


def read_rds(out, clk, aux):
    states = cells(out, 6, 104, 421)
    need(all(x^y for x,y in zip(states[::2], states[1::2])), 'bi-phase midpoint')
    levels = states[::2]
    bits = [a^b for a,b in zip([0]+levels, levels)]
    text = bytearray()
    for start,offset in ((0,0x168), (26,0x1b4)):
        block = bits[start:start+26]
        r = number(block) ^ offset
        for degree in range(25,9,-1):
            if r >> degree:
                r ^= 0x5b9 << (degree-10)
        need(r == 0, 'RDS checkword or block offset')
        text += octets(block[:16])
    return bytes(text)


case('RDS RadioText', 'Broadcast metadata', 1,
     'https://www.nrscstandards.org/standards-and-guidelines/documents/archive/nrsc-4-2004.pdf#page=14',
     'OUT emits bi-phase blocks C and D of a type 2A group from host differential and check bits at 1 MHz ÷ 842, about 1187.65 bit/s, excluding the other blocks and RF.',
     rds(),
     [trial('7e 7c 06 e0 9e 19 60', '41 42 43 44', 43798, ('out', 300), rx=b'\x01'*7),
      trial('65 90 fb 64 64 fc 70', '57 58 59 5a', 43798, ('out', 30000), rx=b'\x01'*7)], read_rds)


def rises(clk, count, half):
    """Check every high and low interval, including a quiet return to idle."""
    starts = [t for t,b in enumerate(clk) if b and t and not clk[t-1]]
    need(not clk[0] and len(starts) == count and clk.count(1) == half*count, 'pulse count')
    need(all(b-a == 2*half for a,b in zip(starts, starts[1:])), 'clock period')
    need(all(steady(clk, t, t+half) for t in starts), 'duty cycle')
    return starts


def right_audio():
    words = []
    for side in ('HIGH','LOW'):
        # LRCK changes at the beginning of the empty half of each slot.
        words += [f'PIN AUX {side} 1', f'PIN OUT LOW {5 if side == "HIGH" else 4}', f'pad{side}:',
                  'DELAY 2', 'PIN CLK HIGH 8', 'PIN CLK LOW 4', f'LOOP 16 pad{side}']
        for i in range(16):
            if i == 0:
                # The last iteration pays one clock for loop exit.
                if side == 'LOW':
                    words += ['NEXT']
                words += ['PAYLOAD', f'SEND OUT MSB {1 if side == "LOW" else 2}']
            elif i == 8:
                words += ['NEXT', 'PAYLOAD', 'SEND OUT MSB 5']
            else:
                words += ['SEND OUT MSB 7']
            words += ['PIN CLK HIGH 8', 'PIN CLK LOW 1']
    return words


def read_right(out, clk, aux):
    edges = rises(clk, 64, 8)
    need(aux[:edges[31]+8].count(0) == 0 and not any(aux[edges[32]-3:]), 'word select')
    data = [steady(out, t-1, t+8) for t in edges]
    need(not any(data[:16]+data[32:48]), 'padding')
    return octets(data[16:32]+data[48:])


case('PCM1602A right-justified stereo', 'Digital audio', 48,
     'https://www.ti.com/lit/ds/symlink/pcm1602a.pdf#page=16',
     'At 48 MHz Atlas places two 16-bit words at the ends of 32-clock slots on OUT with 3 MHz CLK and left-high AUX, omitting the DAC system clock and analog output.',
     right_audio(),
     [trial('80 01 7f fe', '80 01 7f fe', 1040, ('aux', 344)),
      trial('42 00 f3 31', '42 00 f3 31', 1040, ('clk', 880))], read_right, True)


def adc_link():
    words = ['PIN AUX HIGH 7']
    for i in range(4):
        if i:
            words += ['NEXT']
        words += ['PAYLOAD']
        for bit in range(8):
            words += ['PIN CLK HIGH 1', 'SEND OUT MSB 7', 'PIN CLK LOW 1',
                      f'TAKE IN MSB {5 if bit == 7 and i < 3 else 7}']
    return words + ['PIN AUX LOW 8']


def adc_reply(cfg, conversion, damage):
    # A previously completed conversion precedes the new config. SS reads zero.
    rx = bytes.fromhex(conversion+cfg)
    stimuli = [(9+16*i, (rx[i//8] >> (7-i%8)) & 1) for i in range(32)]
    return trial(cfg+'0000', cfg, 540, damage, rx=rx, input=stimuli+[(521,1)])


def read_adc(out, clk, aux):
    edges = rises(clk, 32, 8)
    need(edges[0] >= 4 and steady(aux, edges[0]-4, edges[-1]+13) and not aux[-1],
         'active chip select must span both words')
    data = octets([steady(out, t+3, t+12) for t in edges])
    config = int.from_bytes(data[:2],'big')
    need(config & 0x8007 == 3 and data[2:] == b'\x00\x00', 'valid write then no-op')
    return data[:2]


case('ADS1118 conversion and configuration', 'Instrumentation', 16,
     'https://www.ti.com/lit/ds/symlink/ads1118.pdf#page=25',
     'One 32-clock cycle at 1 MHz on CLK with inverted AUX select writes config then zeros on OUT, sampling a prior conversion and config echo on IN from a scripted converter without analog acquisition.',
     adc_link(),
     [adc_reply('4383','14a7', ('out', 114)), adc_reply('5383','e293', ('aux', 306))],
     read_adc, True)


def cec_query():
    """In each directed block drive EOM explicitly, release and test peer ACK."""
    words = ['JMP start', 'octet:']
    for i in range(8):
        next_cost = 2 if i == 7 else 4  # return or next bit select
        words += ['X_PAYLOAD', f'ANDI {128 >> i}', f'JXZ zero{i}', 'DELAY 1',
                  'PIN OUT LOW 1', 'DELAY 599', 'PIN OUT HIGH 1', f'DELAY {1797-next_cost}',
                  f'JMP done{i}', f'zero{i}:',
                  'PIN OUT LOW 1', 'DELAY 1499', 'PIN OUT HIGH 1', f'DELAY {899-next_cost}',
                  f'done{i}:']
    words += ['RET', 'start:', 'PIN OUT LOW 1', 'DELAY 3699', 'PIN OUT HIGH 1', 'DELAY 793']
    for last in (False, True):
        words += ['CALL octet', 'PIN OUT LOW 1', f'DELAY {599 if last else 1499}',
                  'PIN OUT HIGH 1', f'DELAY {1799 if last else 899}',
                  'PIN OUT LOW 1', 'DELAY 599', 'PIN OUT HIGH 1', 'DELAY 449',
                  'TEST IN LOW 1', f'DELAY {1349 if last else 1342}']
        if not last:
            words += ['NEXT']
    return words


def read_cec(out, clk, aux):
    falls = [t for t in range(1,len(out)) if out[t-1] and not out[t]]
    need(len(falls) == 21 and out[-1], 'start plus two directed blocks')
    a,b = falls[:2]
    need(4300 <= b-a <= 4700 and 3500 <= out.count(0,a,b) <= 3900, 'CEC start bit')
    bits = []
    for start,end in zip(falls[1:], falls[2:]+[len(out)]):
        width = out.count(0,start,end)
        need(2050 <= end-start <= 2750 and (400 <= width <= 800 or
                                           1300 <= width <= 1700), 'CEC pulse')
        bits.append(int(width<1000))
    need(bits[8:10] == [0,1] and bits[18:] == [1,1], 'EOM or ACK release')
    header,opcode = octets(bits[:8]+bits[10:18])
    need(header & 15 == 0 and header>>4 in (4,8,11) and opcode in (0x8f,0x46),
         'playback query to TV')
    return bytes([header,opcode])


def cec_trial(data, damage):
    # IN presents only the follower's contribution at the two ACK sample times.
    inputs = [(a+d,level) for a in (26102,50102) for d,level in ((550,0),(1500,1))]
    return trial(data, data, 52510, ('out',damage), input=inputs)


case('HDMI CEC directed query', 'Media control', 1,
     'https://ez.analog.com/cfs-file/__key/telligent-evolution-components-attachments/00-331-01-00-00-02-17-37/CECAppNote.pdf#page=4',
     'At 1 MHz Atlas drives a two-block TV query with an external open-drain OUT buffer and samples both ACKs on IN, assuming an idle bus without arbitration or subsequent TV reply.',
     cec_query(), [cec_trial('40 8f', 3100), cec_trial('80 46', 51030)], read_cec)


def bitmap():
    """One four-column, eight-dot print strip, with DTR checked per byte."""
    words = ['JMP start', 'put:', 'WAIT IN LOW 16', 'PIN OUT LOW 104']
    words += ['SEND OUT LSB 104']*8 + ['PIN OUT HIGH 104', 'RET', 'start:']
    for v in (27,42,0,4,0):
        words += [f'BYTE {v}', 'CALL put']
    words += ['PAYLOAD', 'CALL put'] + ['NEXT','PAYLOAD','CALL put']*3
    return words + ['BYTE 10','CALL put']


def read_bitmap(out, clk, aux):
    starts = []
    data = bytearray()
    cursor = 0
    while 0 in out[cursor:]:
        start = out.index(0,cursor)
        starts.append(start)
        bits = cells(out,start,10,104)
        need(bits[0] == 0 and bits[-1] == 1, '8N1 start or stop')
        data += octets(bits[1:9],lsb=True)
        cursor = start+1040
    need(data[:5] == bytes([27,42,0,4,0]) and len(data)==10 and data[-1]==10, 'strip header or LF')
    need(starts[0] >= 20 and starts[4] < 4900 and 5450 <= starts[5] < 5470, 'DTR pause')
    return bytes(number([(v >> i)&1 for v in data[5:9]]) for i in range(7,-1,-1))


# DTR active at the TTL receiver's low level. The busy interval straddles the
# end of nH and defers the first column. RS-232 electrical levels are external.
# https://files.support.epson.com/pdf/pos/bulk/tm-h6000vi_trg_en_revb.pdf#page=157
def print_trial(tx, rows, damage):
    return trial(tx, rows, 10710, ('out',damage),
                 input=[(20,0),(4900,1),(5450,0),(10600,1)])


case('ESC/POS bit-image strip', 'Printer control', 1,
     'https://download4.epson.biz/sec_pubs/pos/reference_en/escpos/esc_asterisk.html',
     'At 1 MHz Atlas sends ESC * mode 0 and LF on OUT at 9615 bit/s with live DTR gating on IN, transmitting four host bitmap columns without simulating a print mechanism.',
     bitmap(),
     [print_trial('ff 81 81 ff', '0f 09 09 09 09 09 09 0f', 6001),
      print_trial('81 42 24 18', '08 04 02 01 01 02 04 08', 10006)], read_bitmap)


def transport():
    """One PAT section, including 167 stuffing bytes on PID zero."""
    words = ['JMP begin', 'byte:', 'SEND OUT MSB 1','PIN CLK HIGH 9','PIN CLK LOW 1']
    words += ['SEND OUT MSB 8','PIN CLK HIGH 9','PIN CLK LOW 1']*7 + ['RET','begin:']
    words += ['PIN AUX HIGH 2','BYTE 71','CALL byte','PIN AUX LOW 2','BYTE 64','CALL byte']
    for b in bytes.fromhex('00 10 00 00 b0 0d 00 01 c1 00 00'):
        words += ['DELAY 2', f'BYTE {b}', 'CALL byte']
    words += ['DELAY 2', 'PAYLOAD', 'CALL byte']
    words += ['DELAY 1', 'NEXT', 'PAYLOAD', 'CALL byte']*7
    # Six individual stuffing bytes, sixteen groups of ten, then the last.
    words += ['DELAY 2', 'BYTE 255', 'CALL byte']*6
    words += ['DELAY 2', 'fill:', 'BYTE 255', 'CALL byte']
    words += ['DELAY 2', 'BYTE 255', 'CALL byte']*9
    return words + ['LOOP 16 fill','DELAY 1','BYTE 255','CALL byte','DELAY 6']


def read_transport(out, clk, aux):
    edges = rises(clk, 188*8, 9)
    need([steady(aux,t-1,t+9) for t in edges] == [1]*8+[0]*1496, 'byte sync')
    packet = octets([steady(out,t-1,t+9) for t in edges])
    need(packet[:5] == b'\x47\x40\0\x10\0', 'TS sync, PID, unit start or pointer')
    section = packet[5:8 + (int.from_bytes(packet[6:8],'big') & 0xfff)]
    need(section[:8] == bytes.fromhex('00 b0 0d 00 01 c1 00 00'), 'PAT section')
    need(len(section)==16 and packet[21:] == b'\xff'*167, 'stuffing or length')
    # CRC-32/MPEG-2, MSB first including the received check bits.
    r = 0xffffffff
    for byte in section:
        r ^= byte << 24
        for _ in range(8):
            r = ((r << 1) & 0xffffffff) ^ (0x04c11db7 if r >> 31 else 0)
    need(r == 0, 'PAT CRC')
    pid = int.from_bytes(section[10:12],'big')
    need(section[8:10] != b'\0\0' and 0xe010 <= pid < 0xffff, 'program map')
    return section[8:10] + (pid & 0x1fff).to_bytes(2,'big')


case('MPEG-2 TS program association', 'Broadcast metadata', 18,
     'https://www.telestream.net/pdfs/technical/MPEG-Poster-ATSC-21W150204.pdf#page=3',
     'OUT carries one 188-byte PAT packet with a host program, PMT PID and CRC at 1 MHz serial CLK and first-byte AUX sync, without an elementary stream or modulator.',
     transport(),
     [trial('00 01 e1 00 e8 f9 5e 7d', '00 01 01 00', 27090, ('aux', 45)),
      trial('00 2a e1 e0 1a e9 79 55', '00 2a 01 e0', 27090, ('out', 2391))],
     read_transport, True)


def captions():
    # At 72 MHz each nominal bit contains exactly 143 clocks. Capture the
    # positive halves of seven run-in cycles before the final negative crossing.
    words = ['PIN OUT LOW 36'] + ['PIN OUT HIGH 71','PIN OUT LOW 72']*6
    words += ['PIN OUT HIGH 71', 'PIN OUT LOW 143', 'PIN OUT LOW 143', 'PIN OUT HIGH 142']
    words += ['PAYLOAD'] + ['SEND OUT LSB 143']*7 + ['SEND OUT LSB 141','NEXT','PAYLOAD']
    return words + ['SEND OUT LSB 143']*8 + ['PIN OUT LOW 50']


def read_captions(out, clk, aux):
    # Recover phase from the seven negative crossings of the sliced run-in.
    falling = [t for t in range(1,len(out)) if out[t-1] and not out[t]]
    need(len(falling) >= 7, 'clock run-in')
    for i,t in enumerate(falling[:7]):
        need(t-falling[0] == 143*i and steady(out,t-71,t)==1 and
             steady(out,t-107 if not i else t-143,t-71)==0, 'run-in phase')
    bits = cells(out, falling[6], 19, 143)
    need(bits[:3] == [0,0,1], 'caption start')
    data = octets(bits[3:], lsb=True)
    need(all(bin(b).count('1')%2 and 32 <= b&127 < 127 for b in data), 'caption character or parity')
    return bytes(v & 127 for v in data)


case('CTA-608 line 21 captions', 'Broadcast metadata', 72,
     'https://decode-orc.github.io/analogue-video-specifications/video_metadata/ANSI-CTA-608-E-S-2019/ANSI-CTA-608-E-S-2019/',
     'At 72 MHz ÷ 143 OUT produces a sliced seven-cycle run-in, start and two caption characters with host odd parity, omitting analog levels, sync and caption control codes.',
     captions(),
     [trial('4f cb', '4f 4b', 3760, ('out', 2020)), trial('c8 49', '48 49', 3760, ('out', 577))],
     read_captions)


def psi5():
    """Use one feedback bit of the CRC unit to accumulate even parity."""
    words = ['RESET_CODEC','LDX 128','POLY_HI_X','LDX 1','WAIT IN LOW 16','DELAY 396']
    # OUT high commands quiescent current. The current driver inverts OUT,
    # so the two start zeros each have a falling edge on OUT at mid-bit.
    words += ['MANCHESTER 0','SEND OUT MSB 16','SEND OUT MSB 15',
              'MANCHESTER 0','SEND OUT MSB 16','SEND OUT MSB 12']
    for i in range(10):
        if i == 8:
            words += ['NEXT']
        words += ['X_PAYLOAD', f'CRCP {i%8}', 'XORI 255', f'MANCHESTER {i%8}',
                  'SEND OUT MSB 16', f'SEND OUT MSB {11 if i == 7 else 13 if i == 9 else 12}']
    return words + ['X_CRC_HI','XORI 255','MANCHESTER 7','SEND OUT MSB 16','SEND OUT MSB 16']


def read_psi(out, clk, aux):
    start = out.index(0)-16
    need(start-400 in (40,120), 'response slot')
    halves = cells(out,start,26,16)
    need(all(a!=b for a,b in zip(halves[::2],halves[1::2])), 'sensor modulation')
    bits = halves[1::2]
    need(bits[:2]==[0,0] and sum(bits)%2==0 and all(out[start+416:]), 'sync, parity or release')
    return number(bits[2:12][::-1]).to_bytes(2,'big')


case('PSI5 synchronous sensor', 'Instrumentation', 4,
     'https://www.st.com/resource/en/datasheet/fxps71407bps.pdf#page=60',
     'With a 4 MHz clock Atlas answers a conditioned active-low IN trigger after 100 µs with a 125 kbit/s 10-bit value and lane-computed even parity on inverted OUT, excluding current modulation hardware.',
     psi5(),
     [trial('59 01', '01 59', 968, ('out', 501), input=[(40,0),(100,1)], rx=b'\1\1'),
      trial('a8 02', '02 a8', 968, ('out', 920), input=[(120,0),(180,1)], rx=b'\1\1')],
     read_psi)


def hdb3():
    """Host packs four ternary symbols per byte, 10 positive and 01 negative."""
    words = ['again:']
    # Four nominal cell lengths span 125 clocks at 64 MHz. The branches for
    # positive, negative and zero pulses have equal delay to their leading edge.
    for i in range(4):
        pause = 5 if i < 3 else 2
        words += ['X_PAYLOAD', f'ANDI {128 >> (2*i)}', f'JXZ other{i}', 'DELAY 5',
                  'PIN OUT LOW 16', f'PIN OUT HIGH {pause}', f'JMP next{i}',
                  f'other{i}:','X_PAYLOAD',f'ANDI {64 >> (2*i)}',f'JXZ zero{i}','DELAY 1',
                  'PIN CLK HIGH 16', f'PIN CLK LOW {pause}', f'JMP next{i}',
                  f'zero{i}:',f'DELAY {18+pause}',f'next{i}:']
    return words + ['JLAST done','NEXT','JMP again','done:','DELAY 10']


def read_hdb3(out, clk, aux):
    """Undo deliberate AMI violations with a preceding negative violation."""
    last = previous_violation = -1
    data = []
    zeros = 0
    need(out.index(0) == 8 and not any(clk[:8]), 'first mark')
    for i in range(32):
        a = 8 + 125*i//4
        b = 8 + 125*(i+1)//4
        pos,neg = 1-steady(out,a,a+16),steady(clk,a,a+16)
        need(not (pos and neg) and steady(out,a+16,b)==1 and steady(clk,a+16,b)==0,
             'bipolar return to zero')
        mark = pos-neg
        if not mark:
            zeros += 1
            need(zeros<4, 'unsubstituted four zeros')
            data.append(0)
        elif mark == last:
            need(zeros in (2,3) and mark != previous_violation and i>=3, 'illegal violation')
            if zeros == 2:
                need(data[-3]==1, 'missing balancing pulse')
                data[-3] = 0
            data.append(0)
            previous_violation = mark
            zeros = 0
        else:
            data.append(1)
            last = mark
            zeros = 0
    need(number(data[:8]) == 0x9b, 'alignment octet')
    return octets(data[8:])


case('E1 bipolar HDB3', 'Telecommunications', 64,
     'https://www.itu.int/rec/dologin_pub.asp?id=T-REC-G.703-201604-I%21%21PDF-E&lang=s&type=items#page=57',
     'At 64 MHz Atlas drives 250 ns marks on active-low OUT and active-high CLK at a mean 2.048 Mbit/s from 32 host-coded HDB3 symbols, excluding the analog mask and full E1 frame.',
     hdb3(),
     [trial('81 86 02 41 98 09 01 99', '00 e1 0f', 1016, ('out', 361)),
      trial('81 86 60 90 66 02 41 02', '80 70 01', 1016, ('clk', 550))],
     read_hdb3, True)
