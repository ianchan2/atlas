"""Logic-level bus examples. Sample times are relative to the first issue.

A queued byte is consumed by PAYLOAD or X_PAYLOAD. For host-coded fields the
vectors below are literal test data, checked by readers that see only pins.
Timing checks target the indicated synchronous fixtures, excluding pad delays.
"""
CASES = []


def need(ok, message):
    if not ok:
        raise ValueError(message)


def trial(tx, expected, ticks, damage, **extra):
    return dict(tx=bytes.fromhex(tx), expected=bytes.fromhex(expected),
                ticks=ticks, damage=damage, **extra)


def add(name, family, clock, url, scope, code, trials, decode, wide=False):
    CASES.append(dict(name=name, family=family, clock=clock, url=url, scope=scope,
                      asm='\n'.join(code + ['HALT']), trials=trials, decode=decode, wide=wide))


def level(line, start, end, val):
    need(0 <= start < end <= len(line) and line.count(val, start, end) == end-start,
         f'expected steady {val} from tick {start} to {end-1}')


def cells(line, start, width, count):
    """Quantize complete cells only. Reject one-tick glitches anywhere in a cell."""
    need(0 <= start and start + count * width <= len(line), 'truncated stream')
    values = line[start:start + count * width:width]
    for i, v in enumerate(values):
        level(line, start + width*i, start + width*(i+1), v)
    return values


def number(bits):
    value = 0
    for b in bits:
        value = 2*value + b
    return value


def remainder(bits, order, poly):
    """MSB-first polynomial remainder on the observed codeword."""
    state = 0
    for b in bits:
        state = (state << 1) | b
        if state >> order:
            state ^= poly
    return state


def hold(high, duration):
    op = 'PIN OUT HIGH' if high else 'PIN OUT LOW'
    if duration <= 256:
        return [f'{op} {duration}']
    return [op + ' 1', f'DELAY {duration-1}']


def biphase(n, half, first):
    """Generate both Manchester paths with equal duration, including refills."""
    words = []
    for i in range(n):
        words += ['NEXT' if i and i % 8 == 0 else 'DELAY 1',
                  'X_PAYLOAD', f'ANDI {128 >> (i%8)}', f'JXZ zero{i}', 'DELAY 1']
        words += hold(first, half) + hold(not first, half-7)
        words += [f'JMP next{i}', f'zero{i}:']
        words += hold(not first, half) + hold(first, half-5) + [f'next{i}:']
    return words + ['DELAY 5']


def dali(out, clk, aux):
    halves = cells(out, 0, 417, 34)
    level(out, 34*417, len(out), 1)
    need(len(out) >= 38*417 and halves[:2] == bytes([0, 1]), 'DALI start/stop')
    need(all(a != b for a,b in zip(halves[::2], halves[1::2])), 'Manchester transition')
    address, power = number(halves[3:18:2]), number(halves[19:34:2])
    need(address < 128 and not address & 1 and power < 255, 'short-address direct level')
    return bytes([address >> 1, power])


add('DALI', 'Lighting control', 1,
    'https://ww1.microchip.com/downloads/en/appnotes/01465a.pdf#page=5',
    'At 1 MHz Atlas Manchester-encodes one short-address direct arc power frame on OUT with 417 µs half-bits, without bus power or backward traffic.',
    hold(False, 417) + hold(True, 412) + biphase(16, 417, False) + hold(True, 1668),
    [trial('0a 80', '05 80', 15854, ('out', 213)),
     trial('72 19', '39 19', 15854, ('out', 8900))], dali)


def mil(out, clk, aux):
    halves = cells(out, 0, 16, 40)
    need(halves[:6] == bytes([0,0,0,1,1,1]), 'data-word sync')
    need(all(a != b for a,b in zip(halves[6::2], halves[7::2])), 'Manchester II transition')
    need(sum(halves[6::2]) % 2 == 1, 'odd parity')
    level(out, 640, len(out), 1)
    return number(halves[6:38:2]).to_bytes(2, 'big')


add('MIL-STD-1553B data word', 'Avionics line coding', 32,
    'https://www.milstd1553.com/resources-2/desginers-guide/review-and-rationale-of-mil-std-1553-a-and-b/4-0-general-requirements/',
    'OUT represents bipolar sign at 1 Mbit/s from 32 MHz, with a three-bit data sync and Manchester II data plus host parity in byte 3 bit 7, excluding coupling and command exchange.',
    hold(False, 48) + hold(True, 43) + biphase(17, 16, True),
    [trial('13 57 80', '13 57', 648, ('out', 42)),
     trial('42 01 00', '42 01', 648, ('out', 635))], mil)


def stream(fields, bit, last_width=8, shorten=0):
    """Clock out literal octets or queued fields (None) with no interbyte gap."""
    words = []
    used = False
    for i,v in enumerate(fields):
        if i:
            words += ['NEXT' if used and v is None else 'DELAY 1']
        words += ['PAYLOAD' if v is None else f'BYTE {v}']
        used |= v is None
        end = i == len(fields)-1
        words += [f'SEND OUT MSB {bit}'] * ((last_width if end else 8)-1)
        words += [f'SEND OUT MSB {bit-(shorten if end else 2)}']
    return words


def spdif(out, clk, aux):
    # Prior state high selects the complementary Z preamble.
    start = out.index(0)
    wire = cells(out, start, 7, 64)
    need(number(wire[:8]) == 0x17, 'Z preamble')
    values = []
    for i in range(8, 64, 2):
        need(wire[i] != wire[i-1], 'missing biphase-mark boundary')
        values.append(wire[i] ^ wire[i+1])
    need(sum(values) % 2 == 0, 'subframe parity')
    need(not any(values[:8] + values[24:27]), 'padding, validity, user or channel status')
    level(out, start + 448, len(out), 1)
    return number(values[8:24][::-1]).to_bytes(2, 'big')


add('S/PDIF', 'Digital audio', 43,
    'https://www.ti.com/lit/ug/spru041j/spru041j.pdf#page=21',
    'OUT sends a block-start subframe with firmware Z and host biphase-mark cells for a synthetic 16-bit test word at 43 MHz ÷ 7 (47,991 Hz equivalent), excluding continuous stereo and block status.',
    stream([0x17] + [None]*7, 7),
    [trial('33 33 34 ac d3 4c cd', '12 34', 457, ('out', 31)),
     trial('33 33 34 aa aa d5 33', 'ef f4', 457, ('out', 441))], spdif)


def can(out, clk, aux):
    start = out.index(0)
    bits = cells(out, start, 8, 59)
    # TXD must remain recessive through delimiter, ACK, EOF and intermission.
    need(all(bits[46:]), 'CAN trailer')
    data = []
    previous, run = None, 0
    for v in bits[:46]:
        if run == 5:
            need(v != previous, 'CAN stuff bit')
        else:
            data.append(v)
        run = run + 1 if v == previous else 1
        previous = v
    need(len(data) == 42 and run < 5 and not data[0], 'CAN frame length')
    need(number(data[12:19]) == 1, 'standard data frame with DLC 1')
    need(remainder(data, 15, 0xC599) == 0, 'CAN CRC-15')
    return number(data[1:12]).to_bytes(2, 'big') + bytes([number(data[19:27])])


add('Classical CAN', 'Automotive data link', 1,
    'https://tekeye.uk/downloads/can2spec.pdf#page=14',
    'OUT drives host-stuffed TXD through CRC-15 and a recessive ACK slot at 125 kbit/s from 1 MHz, testing a peer ACK on IN without arbitration, resynchronization or error recovery.',
    stream([None]*6, 8, shorten=2) + ['TEST IN LOW 2', 'PIN OUT HIGH 88'],
    [trial('12 30 5f 5b 83 e7', '01 23 fb', 481, ('out', 450), input=[(377,0),(385,1)]),
     trial('26 41 10 ef 9f 07', '02 64 0e', 481, ('out', 43), input=[(378,0),(384,1)])], can)


def ppp(out, clk, aux):
    start = out.index(0)
    wire = cells(out, start, 8, 98)
    need(number(wire[:8]) == number(wire[-8:]) == 0x7E, 'frame flags')
    payload, ones = [], 0
    for b in wire[8:-8]:
        if ones == 5:
            need(b == 0, 'missing stuffed zero')
        else:
            payload.append(b)
        ones = ones + 1 if b else 0
    need(len(payload) == 80 and ones != 5, 'LCP width')
    fcs = 65535
    for b in payload:
        fcs = (fcs >> 1) ^ (0x8408 if (fcs ^ b) & 1 else 0)
    need(fcs == 0xF0B8, 'PPP FCS-16')
    msg = bytes(number(payload[j:j+8][::-1]) for j in range(0, 80, 8))
    need(msg[:5] == bytes.fromhex('ff 03 c0 21 01') and msg[6:8] == b'\x00\x04', 'LCP header')
    level(out, start+784, len(out), 1)
    return msg[4:8]


add('PPP over bit-synchronous HDLC', 'Data link', 1,
    'https://www.rfc-editor.org/rfc/rfc1662.html#section-5',
    'Atlas brackets a short LCP Configure-Request at 125 kbit/s from 1 MHz on synchronous OUT, using a fixed stuffed prefix and host-packed identifier and FCS, excluding negotiation and clock recovery.',
    stream([126, 251, 224, 0, 225, 32] + [None]*6, 8, last_width=2, shorten=1)
    + ['BYTE 126'] + ['SEND OUT MSB 8']*8,
    [trial('20 00 08 22 eb 40', '01 01 00 04', 793, ('out', 109)),
     trial('38 00 08 04 31 80', '01 07 00 04', 793, ('out', 757))], ppp)


def pulses(n, period, low, first):
    """External clock, initially high. The list ends on its final rising edge."""
    return [(first + k*period + offset, value)
            for k in range(n) for offset, value in ((0, 0), (low, 1))]


EDGE = ['WAIT IN LOW 2', 'WAIT IN HIGH 2']


def pad(out, clk, aux):
    # Read at each falling clock. After a rise, allow two sync ticks and issue.
    states = []
    for i in range(8):
        t = 12 + 16*i
        states.append(out[t] ^ 1)
        level(out, 1 if i == 0 else t-7, t+9, out[t])
    level(out, 133, 145, 0)
    level(out, 145, len(out), 1)
    need(not (states[4] and states[5] or states[6] and states[7]), 'opposing directions')
    return bytes([number(states[::-1])])


add('NES controller', 'Controller readout', 4,
    'https://www.nesdev.org/wiki/Standard_controller',
    'Job launch substitutes for the latch and rising IN clocks shift eight active-low buttons on OUT at 250 kHz from 4 MHz, with one post-read low interval and no continuous polling.',
    ['PAYLOAD', 'SEND OUT LSB 1'] + (EDGE + ['SEND OUT LSB 1'])*7 + EDGE + ['PIN OUT LOW 12'],
    [trial('7e', '81', 154, ('out', 15), input=pulses(8, 16, 6, 12)),
     trial('b5', '4a', 154, ('out', 116), input=pulses(8, 16, 6, 12))], pad)


def biss(out, clk, aux):
    # The second rising MA edge at 32 produces ACK three core clocks later.
    level(out, 0, 35, 1)
    wire = cells(out, 35, 16, 27)
    need(number(wire[:3]) == 2, 'BiSS ACK, start, control')
    data = wire[3:21]
    need(all(data[-2:]), 'encoder error or warning')
    need(remainder([*data, *(b ^ 1 for b in wire[21:])], 6, 0x43) == 0, 'BiSS CRC-6')
    level(out, 467, 787, 0)
    level(out, 787, len(out), 1)
    return number(data[:16]).to_bytes(2, 'big')


def biss_program():
    words = EDGE + EDGE + ['PIN OUT LOW 1'] + EDGE + ['PIN OUT HIGH 1']
    words += EDGE + ['PIN OUT LOW 1']
    for k in range(3):
        if k:
            words += ['NEXT']
        words += ['PAYLOAD'] + (EDGE + ['SEND OUT MSB 1'])*8
    return words + EDGE + ['PIN OUT LOW 1', 'DELAY 319']


add('BiSS C unidirectional', 'Encoder', 16,
    'https://biss-interface.com/wp-content/uploads/2024/07/BiSS_C_unidirectional_protocol_A3en.pdf#page=3',
    'A 16 MHz lane waits for 1 MHz MA on IN and answers on OUT with ACK, start, control, host-packed position, flags and inverted CRC-6, using a fixed 20 µs stop hold without a control channel.',
    biss_program(),
    [trial('32 10 de', '32 10', 795, ('out', 64), input=pulses(29, 16, 8, 8)),
     trial('ab c9 d0', 'ab c9', 795, ('out', 158), input=pulses(29, 16, 8, 8))], biss)


def clock_edges(clk, count, high, low):
    """Return clock edges on the observed trace, without using firmware labels."""
    rises, falls = [], []
    old = 0
    for t,v in enumerate(clk):
        if v != old:
            (rises if v else falls).append(t)
            old = v
    need(len(rises) == len(falls) == count, 'clock count')
    need(all(b-a == high for a,b in zip(rises, falls)), 'high time')
    need(all(b-a == low for a,b in zip(falls, rises[1:])), 'low time')
    return rises, falls


def microwire_program():
    # DI carries a literal start followed by opcode and six address bits.
    code = ['PAYLOAD', 'PIN AUX HIGH 1']
    for b in range(9):
        code += ['PIN OUT HIGH 7' if b == 0 else 'SEND OUT MSB 7',
                 'PIN CLK HIGH 8', 'PIN CLK LOW 1']
    for b in range(16):
        if b == 0:
            code += ['TEST IN LOW 7']
        elif b == 8:
            code += ['NEXT', 'DELAY 6']
        else:
            code += ['DELAY 7']
        code += ['PIN CLK HIGH 7', 'TAKE IN MSB 1', 'PIN CLK LOW 1']
    return code + ['DELAY 7', 'PIN AUX LOW 4']


def memory_data(word):
    # Model the device's DO propagation delay as two 8 MHz clocks.
    changes = [(139, 0)]  # dummy zero after the last address bit
    changes += [(155+16*k, (word >> (15-k)) & 1) for k in range(16)]
    return changes + [(411, 1)]


def microwire(out, clk, aux):
    rises, falls = clock_edges(clk, 25, 8, 8)
    level(aux, 0, 1, 0)
    level(aux, 1, falls[-1]+8, 1)
    level(aux, falls[-1]+8, len(aux), 0)
    for t in rises[:9]:
        level(out, t-6, t+8, out[t])
    cmd = number(out[t] for t in rises[:9])
    need(cmd >> 6 == 6, 'Microwire start and READ opcode')
    return bytes([cmd & 63])


add('Microwire 93LC46B', 'EEPROM read', 8,
    'https://ww1.microchip.com/downloads/en/DeviceDoc/21749G.pdf#page=9',
    'Atlas sends a READ address on OUT under active-high AUX select and 500 kHz CLK at 8 MHz, checks dummy zero and captures 16 IN bits in two queue results, excluding write and sequential modes.',
    microwire_program(),
    [trial('85 00', '05', 422, ('clk', 75), input=memory_data(0x593A), rx=bytes.fromhex('59 3a')),
     trial('b2 00', '32', 422, ('aux', 201), input=memory_data(0xA64F), rx=bytes.fromhex('a6 4f'))],
    microwire, wide=True)


def sd_program():
    code = []
    for i in range(6):
        if i == 5:
            code.append('NEXT')
        code.append(f'BYTE {(0x48,0,0,1)[i]}' if i < 4 else 'PAYLOAD')
        for k in range(8):
            # Compensate the first bit's setup for loading the next octet.
            setup = 4 if k else (2 if i == 5 else 3)
            code += [f'SEND OUT MSB {setup}', 'PIN CLK HIGH 5', 'PIN CLK LOW 1']
    return code + ['DELAY 8']


def sd(out, clk, aux):
    rises, falls = clock_edges(clk, 48, 5, 5)
    bits = []
    for t in rises:
        level(out, t-2, t+5, out[t])
        bits.append(out[t])
    need(number(bits[:8]) == 0x48 and bits[-1] == 1, 'CMD8 framing')
    need(number(bits[8:32]) == 1, 'reserved bits or VHS')
    need(remainder(bits[:-1], 7, 0x89) == 0, 'SD CRC-7')
    level(out, falls[-1], len(out), 1)
    level(aux, 0, len(aux), 0)
    return bytes([number(bits[32:40])])


add('SD native CMD8', 'Card identification', 4,
    'https://www.sdcard.org/cms/wp-content/themes/sdcard-org/dl.php?f=Part1_Physical_Layer_Simplified_Specification_Ver6.00.pdf#page=91',
    'Atlas emits a single native SEND_IF_COND token on OUT at 400 kHz CLK from 4 MHz with a host check pattern and CRC-7, excluding line release, card initialization and R7.',
    sd_program(),
    [trial('aa 87', 'aa', 499, ('clk', 24)),
     trial('55 75', '55', 499, ('out', 365))], sd, wide=True)


def tdm_program():
    # Offset one. FSYNC spans the cell immediately preceding slot zero.
    code = ['PAYLOAD', 'MASK UO 6 6 1', 'DELAY 62', 'PIN CLK LOW 62']
    for k in range(64):
        code += [f'MASK UO 6 {6 if k == 63 else 2} 1', 'SEND OUT MSB 62']
        if k % 8 == 7 and k < 63:
            code += ['PIN CLK LOW 60', 'NEXT', 'PAYLOAD']
        else:
            code += ['PIN CLK LOW 62']
    return code


def tdm(out, clk, aux):
    rises, falls = clock_edges(clk, 65, 63, 62)
    level(aux, 0, rises[0], 0)
    level(aux, rises[0], rises[1], 1)
    level(aux, rises[1], rises[-1], 0)
    level(aux, rises[-1], rises[-1]+125, 1)
    level(aux, rises[-1]+125, len(aux), 0)
    need(rises[-1]-rises[0] == 8000, '8 kHz frame')
    bits = []
    for a,b in zip(rises[1:], falls[1:]):
        level(out, a+2, b+61, out[b])
        bits.append(out[b])
    return bytes(number(bits[i:i+8]) for i in range(0,64,8))


add('PCM short-frame TDM', 'Multichannel audio', 64,
    'https://www.ti.com/lit/ds/symlink/pcmd3140.pdf#page=18',
    'OUT carries four synthetic 16-bit slots between AUX frame strobes with one-bit offset and falling-edge capture, using 512 kHz CLK and 8 kHz frames from 64 MHz without continuous playback.',
    tdm_program(),
    [trial(v, v, 8134, ('aux', k)) for v,k in
     [('0001 4000 8000 fffe', 16), ('7531 2468 aaaa 5555', 8008)]], tdm, wide=True)
