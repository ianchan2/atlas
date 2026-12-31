"""Six transmitters for ideal digital pins. No RF, audio or peripheral models."""
from itertools import groupby


def _check(test, why):
    if not test:
        raise ValueError(why)


def _code(lines):
    return '\n'.join([*lines, 'HALT'])


def _trial(tx, message, ticks, spot, wire='out'):
    return dict(tx=tx, expected=message, ticks=ticks, damage=(wire, spot))


def _bits(data, little=False):
    return [b >> i & 1 for b in data for i in (range(8) if little else range(7, -1, -1))]


def _octets(bits, little=False):
    _check(len(bits) % 8 == 0, 'incomplete octet')
    return bytes(sum(x << (j if little else 7-j) for j, x in enumerate(bits[i:i+8]))
                 for i in range(0, len(bits), 8))


def _slice(out, count, width, hidden=0):
    """Acquire the first falling edge. For an AA preamble it ends the first cell."""
    k = out.index(0) - hidden * width
    end = k + count*width
    _check(0 <= k < end < len(out) and all(out[end:]), 'packet extent')
    for pos in range(k, end, width):
        _check(out.count(out[pos], pos, pos+width) == width, 'unstable cell')
    return out[k:end:width]


# ITU-T Q.23 §7 and Fig. 1. Simultaneous square references before filtering.
# Four row cycles versus seven column cycles approximates each diagonal pair.
def _keys():
    code = []
    for key in b'159D':
        code += ['X_PAYLOAD', f'XORI {key}', f'JXZ key{key}']
    code += ['HALT']
    for key, period, repeats in zip(b'159D', (5757, 5216, 4716, 4267), (9, 10, 11, 12)):
        code += [f'key{key}:']
        # Both oscillators toggle at t=0. Merge any coincident edges.
        toggles = {}
        for n, mask in ((8, 1), (14, 2)):
            for i in range(n):
                t = round(period*i/n)
                toggles[t] = toggles.get(t,0) | mask
        times = sorted(toggles) + [period]
        level = 5
        for t, stop in zip(times, times[1:]):
            level ^= toggles[t]
            gap = stop - t - (2 if stop == period else 0)
            if toggles[t] == 3:
                code += [f'MASK UO 7 {level} 1', f'DELAY {gap-1}']
            else:
                pin = 'OUT' if toggles[t] == 1 else 'CLK'
                state = 'HIGH' if level & toggles[t] else 'LOW'
                code += [f'PIN {pin} {state} {min(256,gap)}']
                if gap > 256:
                    code += [f'DELAY {gap-256}']
        code += [f'LOOP {repeats} key{key}', 'DELAY 1', 'HALT']
    return '\n'.join(code)


def _digit(out, clk, aux):
    start = aux.index(1)
    end = aux.index(0, start)
    _check(not any(aux[end:]) and 50000 <= end-start <= 55000, 'key duration')

    def band(pin, idle, nominal):
        _check(pin[:start].count(idle) == start and
               pin[end:].count(idle) == len(pin)-end and pin[start] != idle, 'gating')
        spans = [len(list(g)) for _,g in groupby(pin[start:end])]
        half = (end-start)/len(spans)
        _check(len(spans) % 2 == 0 and all(abs(t-half) < 1 for t in spans), 'phase')
        choices = [i for i, f in enumerate(nominal) if abs(500000/half-f) <= .018*f]
        _check(len(choices) == 1, 'frequency')
        return choices[0]

    r = band(out, 1, (697, 770, 852, 941))
    c = band(clk, 0, (1209, 1336, 1477, 1633))
    return bytes([b'123A456B789C*0#D'[4*r+c]])


# ISO 15693, high rate. 27 MHz / 13.56 MHz times 252 or 256 carrier
# clocks gives 501.77 or 509.73 ticks. Round each half-symbol, spread its
# two short cycles and pay branch costs out of the final high interval.
def _vicc():
    def burst(fast, tag, reserve):
        low, count = (28, 9) if fast else (32, 8)
        # End each subgroup one tick short. No active loop crosses RET.
        lines = []
        for n, part in enumerate((count//2, count-count//2)):
            mark = f'c{tag}_{n}'
            lines.extend([mark + ':', f'PIN OUT LOW {low}', f'PIN OUT HIGH {low-2}',
                          f'LOOP {part-1} {mark}', 'DELAY 1', f'PIN OUT LOW {low}',
                          f'PIN OUT HIGH {low-1-(reserve if n else 0)}'])
        return lines

    code = ['JMP start', 'bit:', 'JXZ zero', 'DELAY 1']
    for one in (True, False):
        if not one:
            code += ['zero:']
        code += burst(one, f'a{int(one)}', 0) + burst(not one, f'b{int(one)}', 12) + ['RET']
    for fast, name in ((True, 'fast'), (False, 'slow')):
        code += [name+':'] + burst(fast, name, 4) + ['RET']
    code += ['start:'] + ['CALL fast']*3 + ['CALL slow']*3 + ['CALL fast']
    code += ['DELAY 2'] + burst(False, 'sof', 10)

    # Always ten ticks from return to the next output, including refill.
    # The host supplies the four data bytes and complemented CRC, little-endian.
    code += ['LDX 0', 'DELAY 5', 'CALL bit']*8
    code += ['DELAY 4', 'octet:']
    for bit in range(8):
        code += ['X_PAYLOAD', f'ANDI {1<<bit}'] + (['DELAY 4'] if bit else []) + ['CALL bit']
    code += ['JLAST trailer', 'NEXT', 'JMP octet', 'trailer:', 'DELAY 6']
    code += ['CALL slow', 'CALL fast'] + ['CALL slow']*3 + ['CALL fast']*3
    return _code(code + ['DELAY 2'])


def _block(out, clk, aux):
    runs = [(bit, len(list(group))) for bit, group in groupby(out)]
    _check(len(runs) == 1+2*17*64 and runs[0][0] == 1, 'response length')
    cells = []
    for i in range(1, len(runs), 2):
        lo, hi = runs[i][1], runs[i+1][1]
        _check(lo in (28, 32), 'subcarrier low half')
        if i+2 == len(runs):
            _check(hi >= lo-1, 'last subcarrier')
            hi = lo-1
        _check(lo-1 <= hi <= lo, 'subcarrier high half')
        cells.append(lo+hi)
    halves = []
    while cells:
        fast = cells[0] < 60
        n = 9 if fast else 8
        sample, cells = cells[:n], cells[n:]
        _check(all((x < 60) == fast for x in sample) and
               sum(sample) == (502 if fast else 510), 'mixed or short burst')
        halves.append(int(fast))
    _check(halves[:8] == [1,1,1,0,0,0,1,0] and
           halves[-8:] == [0,1,0,0,0,1,1,1], 'SOF/EOF')
    data = halves[8:-8]
    _check(all(a != b for a,b in zip(data[::2],data[1::2])), 'subcarrier order')
    bits = data[::2]
    crc = 0xffff
    for bit in bits:
        crc = (crc >> 1) ^ (0x8408 if (crc ^ bit) & 1 else 0)
    _check(crc == 0xf0b8 and not any(bits[:8]), 'flags or CRC')
    return _octets(bits[8:-16], True)


def _reply(data):
    import binascii
    reflected = _octets(_bits(b'\0'+data, True))
    check = binascii.crc_hqx(reflected, 0xffff) ^ 0xffff
    tail = _octets(_bits(check.to_bytes(2, 'big')), True)
    return _trial(data+tail, data, 64800, 13080)


CASES = [
    dict(name='Q.23 DTMF frequency pair', family='Telephony', clock=1, wide=True,
         url='https://www.itu.int/rec/dologin_pub.asp?id=T-REC-Q.23-198811-I%21%21PDF-E&lang=e&type=items#page=4',
         scope='At 1 MHz a queued key selects simultaneous row and column square references on OUT and CLK gated by AUX for about 52 ms, before analog filtering or mixing.',
         asm=_keys(), decode=_digit,
         trials=[_trial(bytes([k]), bytes([k]), t, 23131, wire)
                 for k,t,wire in zip(b'159D', (51840,52180,51900,51240), ('out','clk','out','clk'))]),
    dict(name='ISO 15693 dual-subcarrier read reply', family='FSK', clock=27,
         url='https://www.st.com/resource/en/datasheet/lri512.pdf#page=24',
         scope='At 27 MHz OUT sends the high-rate two-subcarrier Read Single Block response with zero flags, four bytes and host CRC, excluding the reader command and inductive link.',
         asm=_vicc(), decode=_block, trials=[_reply(b'LIME'), _reply(bytes.fromhex('00ff963c'))]),
]

# Fixed byte routine for the LE modulator input. A call, return and the following load
# borrow ticks from each eighth bit. No gap at octet or subroutine boundaries.
def _bytes_program(fields, period, order):
    code = ['JMP main', 'octet:'] + [f'SEND OUT {order} {period}']*7
    code += [f'SEND OUT {order} {period-8}', 'RET', 'main:']
    for field in fields:
        cost = len(field)
        _check(0 < cost <= 4, 'byte load budget')
        code += field + ([f'DELAY {4-cost}'] if cost < 4 else []) + ['CALL octet']
    return _code(code + ['DELAY 6'])


# Core 5.4, Vol 6 Part B §§2 and 3. Wire octets stored LSB first.
_ADV = bytes.fromhex('420c b6a5f4e3d2c1 0509')


def _white(n):
    reg = 0x40 | 38
    seq = []
    for _ in range(8*n):
        seq.append(reg & 1)
        reg = (reg >> 1) ^ (0x44 if reg & 1 else 0)
    return _octets(seq, True)


def _le_program():
    fields = [[f'BYTE {a}'] for a in bytes.fromhex('aa d6be898e')]
    for i, mask in enumerate(_white(len(_ADV)+7)):
        if i < len(_ADV):
            fields.append([f'BYTE {_ADV[i]^mask}'])
        else:
            fields.append((['NEXT'] if i > len(_ADV) else []) +
                          ['X_PAYLOAD', f'XORI {mask}', 'TX_X'])
    return _bytes_program(fields, 16, 'LSB')


def _crc24(pdu):
    state = 0x555555
    for data in _bits(pdu, True):
        feedback = data ^ (state >> 23)
        state = ((state << 1) & 0xffffff) ^ (0x65b if feedback else 0)
    return _octets(_bits(state.to_bytes(3, 'big')), True)


def _advert(out, clk, aux):
    b = _slice(out, 176, 16)
    _check(_octets(b[:40], True) == bytes.fromhex('aa d6be898e'), 'LE preamble/access')
    # Fibonacci form. First seven whitening bits for advertising channel 38.
    mask = [0,1,1,0,1,0,1]
    while len(mask) < 136:
        mask.append(mask[-7] ^ mask[-3])
    bits = [value ^ m for value,m in zip(b[40:],mask)]
    data = _octets(bits, True)
    _check(data[:2] == b'\x42\x0c' and data[2:8] == bytes.fromhex('b6a5f4e3d2c1')
           and data[8:10] == b'\x05\x09', 'advertising header, address or AD')
    # Verify by division of the entire received codeword, including the CRC.
    word = int.from_bytes(_octets(bits), 'big') ^ (0x555555 << (len(bits)-24))
    while word.bit_length() > 24:
        word ^= 0x100065b << (word.bit_length()-25)
    _check(word == 0, 'LE CRC')
    return data[10:-3]


CASES.append(dict(name='Bluetooth LE nonconnectable advertisement', family='GFSK', clock=16,
    url='https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Core-54/out/en/low-energy-controller/link-layer-specification.html',
    scope='At 16 MHz OUT supplies the LE 1M GFSK input for one channel-38 ADV_NONCONN_IND with random static address, local name, host CRC24 and lane whitening, without RF or event scheduling.',
    asm=_le_program(), decode=_advert,
    trials=[_trial(name+_crc24(_ADV+name), name, 2832, 2103) for name in (b'Kite',b'Fern')]))

# MSB-first packet engines. One bit clock takes 16 ticks in both profiles.
# ESB protects the 24-bit address onward, CC1101 starts at the length field.
def _packet(nordic):
    poly = 0x1021 if nordic else 0x8005
    prefix = (_bits(bytes.fromhex('55 3c6d72')) + [0,0,0,0,1,1] if nordic else
              _bits(bytes.fromhex('aaaaaaaa d391d391 04')))
    widths = (3,8,8,8) if nordic else (8,8,8,8)
    setup = [f'LDX {poly>>8}', 'POLY_HI_X', f'LDX {poly&255}', 'POLY_LO_X',
             'LDX 255', 'CRC_HI_X', 'CRC_LO_X', 'LDX 1']
    setup += [f'CRCP {1-bit}' for bit in prefix[8 if nordic else 64:]]
    tx = setup.copy()
    leading = [(bit, len(list(g))) for bit,g in groupby(prefix)]
    for i, (bit, count) in enumerate(leading):
        hold = 16*count - (2 if i+1 == len(leading) else 0)
        tx += [f"PIN OUT {('LOW','HIGH')[bit]} {hold}"]
    # Hide payload and checksum loads in the preceding bit's hold interval.
    for i, width in enumerate(widths):
        tx += (['NEXT'] if i else []) + ['X_PAYLOAD', 'TX_X']
        for j in range(width):
            delay = 15 if j+1 < width else 12 if i+1 < len(widths) else 13
            tx += [f'SEND OUT MSB {delay}', f'CRCP {7-j}']
    for part in ('HI', 'LO'):
        tx += [f'X_CRC_{part}', 'TX_X'] + ['SEND OUT MSB 16']*7
        tx += ['SEND OUT MSB 14' if part == 'HI' else 'SEND OUT MSB 16']

    rx = setup + ['WAIT IN LOW 32', 'DELAY 7']
    for bit in prefix[prefix.index(0):]:
        rx += [f"TEST IN {('LOW','HIGH')[bit]} 16"]
    # Sample every variable bit. CRC integrates the two check octets too.
    for i, width in enumerate(widths+(8,8)):
        rx += ['TAKE IN MSB 16']*(width-1)
        noack = nordic and i == 0
        if noack:
            rx += ['TEST IN HIGH 1']
        rx += [f'TAKE IN MSB {16-width-1-(i<4)-noack}', 'X_RX']
        rx += [f'CRCP {k}' for k in reversed(range(width))]
        if i < 4:
            rx += ['NEXT']
    # Both residues must vanish before HALT commits the four staged bytes.
    # A bad CRC tests the opposite of the required high idle, causing fault 2.
    rx += ['X_CRC_HI', 'JXZ upper', 'TEST IN LOW 1', 'upper:',
           'X_CRC_LO', 'JXZ lower', 'TEST IN LOW 1', 'lower:', 'RX_X']
    return dict(asm=_code(tx), listener=_code(rx),
                listen_expect=lambda t:t['expected']+b'\0',
                listen_scope='B acquires the first falling edge, checks fixed fields and the CRC residue, and stages four recovered fields plus a zero final status.')


def _int(bits):
    result = 0
    for bit in bits:
        result = 2*result + bit
    return result


def _valid(bits, polynomial):
    word = _int(bits) ^ (65535 << (len(bits)-16))
    while word.bit_length() > 16:
        word ^= (65536 | polynomial) << (word.bit_length()-17)
    _check(not word, 'packet check sequence')


def _esb(out, clk, aux):
    bits = _slice(out, 81, 16)
    _check(_int(bits[:32]) == 0x553c6d72 and _int(bits[32:38]) == 3 and bits[40],
           'ESB preamble, address, length or NO_ACK')
    _valid(bits[8:], 0x1021)
    return bytes([_int(bits[38:41])]) + _octets(bits[41:-16])


def _cc(out, clk, aux):
    bits = _slice(out, 120, 16, 1)
    data = _octets(bits)
    _check(data[:8] == bytes.fromhex('aaaaaaaa d391d391') and
           data[8] == len(data)-11, 'CC1101 preamble, sync or length')
    _valid(bits[64:], 0x8005)
    return data[9:-2]


CASES += [
    dict(name='Enhanced ShockBurst NO_ACK packet', family='GFSK', clock=16,
         url='https://docs-be.nordicsemi.com/bundle/nRF24L01P_PS_v1.0/raw/resource/enus/nRF24L01P_PS_v1.0.pdf#page=28',
         scope='At 16 MHz OUT supplies 1 Mbit/s nRF24L01+ GFSK data including a dynamic-length header with PID and NO_ACK, three payload bytes and lane CRC16, without RF or retries.',
         trials=[_trial(bytes([pid*64+32])+data, bytes([2*pid+1])+data, 1350, 839)
                 for pid,data in ((1,b'Sun'), (2,b'Fog'))], decode=_esb, **_packet(True)),
    dict(name='CC1101 variable-length packet', family='2-FSK', clock=4,
         url='https://www.ti.com/lit/ds/symlink/cc1101.pdf#page=38',
         scope='At 4 MHz OUT supplies nominal 250 kbit/s 2-FSK data with doubled sync, length, destination, three data bytes and lane CRC16, excluding whitening, FEC and RF.',
         trials=[_trial(data,data,1952,1371) for data in
                 (bytes.fromhex('2a 017b00'), bytes.fromhex('6d 0284ff'))],
         decode=_cc, **_packet(False)),
]

# ITU-R M.584-2 Annex I. Frame zero with a complete five-digit message.
def _page_program():
    # A three-bit phase wheel keeps all 128 boundaries within 1/3 us.
    code = ['JMP start']
    for phase in range(3):
        code += [f'p{phase}:']
        for bit in range(8):
            width = (417,416,417)[(phase+bit)%3]
            code += ['SEND OUT MSB 256', f'DELAY {width-256-(6 if bit==7 else 0)}']
        code += ['RET']
    code += ['start:']
    for i, b in enumerate(bytes.fromhex('7cd215d8') + bytes(8) + bytes.fromhex('7a89c197')):
        if 4 <= i < 12:
            code += ['NEXT' if i > 4 else 'DELAY 1', 'PAYLOAD']
        else:
            code += ['DELAY 1', f'BYTE {b}']
        code += [f'CALL p{i*8%3}']
    return _code(code + ['DELAY 4'])


def _protect(info):
    rem = info << 10
    while rem.bit_length() > 10:
        rem ^= 0x769 << (rem.bit_length()-11)
    word = (info << 10) | rem
    return (2*word + bin(word).count('1')%2).to_bytes(4, 'big')


def _page(cap, digits):
    info = 1
    for d in digits:
        for i in range(4):
            info = info*2 + ((d-48) >> i & 1)
    _check(cap%8 == 0, 'frame assignment')
    tx = _protect(cap >> 1) + _protect(info)
    return _trial(tx, cap.to_bytes(3,'big')+digits, 53360, 30219)


def _numeric(out, clk, aux):
    base = out.index(0)
    bits = []
    for i in range(128):
        a = base + round(1e6*i/2400)
        b = base + round(1e6*(i+1)/2400)
        _check(b < len(out) and out.count(out[a],a,b) == b-a, 'paging bit width')
        bits.append(out[a])
    _check(all(out[b:]) and _int(bits[:32]) == 0x7cd215d8 and
           _int(bits[-32:]) == 0x7a89c197, 'sync or idle')
    for start in (32,64):
        group = bits[start:start+32]
        residue = 0
        for bit in group[:-1]:
            residue = ((residue<<1)|bit) ^ (0x769 if residue & 512 else 0)
        _check(residue == 0 and sum(group)%2 == 0, 'BCH or parity')
    _check(bits[32] == 0 and bits[51:53] == [0,0] and bits[64] == 1 and
           bits[32:64] != bits[-32:], 'numeric address or message flag')
    cap = _int(bits[33:51]) << 3
    digits = [_int(bits[i:i+4][::-1]) for i in range(65,85,4)]
    _check(max(digits) < 10, 'decimal subset')
    return cap.to_bytes(3,'big') + bytes(x+48 for x in digits)


CASES.append(dict(name='POCSAG numeric frame zero', family='FSK', clock=1,
    url='https://www.itu.int/dms_pubrec/itu-r/rec/m/r-rec-m.584-2-199711-i%21%21pdf-e.pdf#page=3',
    scope='At 1 MHz OUT drives a 2400 bit/s slicer stream with sync, a host BCH-protected numeric address and five-digit message, then idle, excluding preamble, remaining batch and RF.',
    asm=_page_program(), decode=_numeric, trials=[_page(17176,b'31415'), _page(280424,b'02819')]))
