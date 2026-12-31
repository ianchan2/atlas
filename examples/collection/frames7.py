"""Synthetic inventory, timing and telemetry format units for isolated digital pins."""

CASES = []


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def cell(wire, a, b):
    """Strict fixtures. The whole interval must agree, including both end samples."""
    require(0 <= a < b <= len(wire), 'short capture')
    level = wire[a]
    require(wire.count(level, a, b) == b-a, 'edge outside symbol grid')
    return level


def cells(wire, start, count, width):
    return [cell(wire, i, i+width) for i in range(start, start+width*count, width)]


def end(wire, tick):
    require(cell(wire, tick, len(wire)) == 1, 'idle')


def number(bits):
    value = 0
    for b in bits:
        value = value*2+b
    return value


def octets(bits):
    require(len(bits) % 8 == 0, 'partial octet')
    return bytes(number(bits[i:i+8]) for i in range(0, len(bits), 8))


def residue(bits, width, polynomial, initial=0):
    """Long division on received symbols, including the transmitted check field."""
    v = number(bits) ^ (initial << (len(bits)-width))
    while v.bit_length() > width:
        v ^= polynomial << (v.bit_length()-width-1)
    return v


def pin(v, n):
    return f"PIN OUT {('LOW', 'HIGH')[v]} {n}"


def trial(tx, expected, ticks, damage, result=0):
    return dict(tx=tx, expected=expected, ticks=ticks, damage=('out', damage),
                rx=bytes([result])*len(tx))


def register(name, family, url, scope, mhz, lines, reader, trials):
    CASES.append(dict(name=name, family=family, url=url, scope=scope, clock=mhz,
                      asm='\n'.join(lines), decode=reader, trials=trials))


def crc16(seed=True):
    setup = ['RESET_CODEC', 'LDX 16', 'POLY_HI_X', 'LDX 33', 'POLY_LO_X']
    if seed:
        setup += ['LDX 255', 'CRC_HI_X', 'CRC_LO_X']
    return setup


def manchester(wire, start, count, half):
    symbols = cells(wire, start, count*2, half)
    require(all(a != b for a, b in zip(symbols[::2], symbols[1::2])), 'missing mid-bit edge')
    return symbols[::2]


# Each row is a nibble plus even parity. A one-stage XOR accumulator uses bit
# 15 with feedback to bit 15. The host supplies only the four column checks.
def em_read(out, clk, aux):
    bits = manchester(out, 0, 64, 256)
    require(all(bits[:9]) and not bits[-1], 'EM header or stop')
    rows = [bits[i:i+5] for i in range(9, 59, 5)]
    require(all(sum(r) % 2 == 0 for r in rows), 'EM row parity')
    for i in range(4):
        require((sum(row[i] for row in rows) + bits[59+i]) % 2 == 0, 'EM column parity')
    end(out, 32768)
    return octets([b for row in rows for b in row[:4]])


def em():
    lines = ['header:', pin(1, 256), pin(0, 254), 'LOOP 8 header', 'DELAY 1',
             pin(1, 256), pin(0, 249)]
    for i in range(5):
        if i:
            lines += ['NEXT']
        for j in (7, 3):
            lines += ['RESET_CODEC', 'LDX 128', 'POLY_HI_X', 'X_PAYLOAD', f'CALL row{j}']
    lines += ['NEXT', 'X_PAYLOAD', 'DELAY 5']
    for j in (3, 2, 1, 0):
        lines += [f'MANCHESTER {j}', 'SEND OUT MSB 256', f'SEND OUT MSB {255 if j else 256}']
    lines += [pin(0, 256), pin(1, 256), 'HALT']
    for j in (7, 3):
        lines += [f'row{j}:']
        for k in range(j, j-4, -1):
            lines += [f'MANCHESTER {k}', 'SEND OUT MSB 255', f'CRCP {k}',
                      f'SEND OUT MSB {254 if k == j-3 else 255}']
        lines += ['X_CRC_HI', 'MANCHESTER 7', 'SEND OUT MSB 256',
                  f'SEND OUT MSB {247 if j == 7 else 246}', 'RET']
    trials = []
    for data in (bytes.fromhex('a511221188'), bytes.fromhex('5a0081fe7c')):
        column = 0
        for b in data:
            column ^= (b >> 4) ^ (b & 15)
        trials.append(trial(data+bytes([column]), data, 32784, 6959, 1))
    register('EM4100 Manchester 64', 'LF inventory',
             'https://www.emmicroelectronic.com/sites/default/files/products/datasheets/em4200_ds.pdf#page=6',
             'OUT emits a synthetic 125 kHz RF/64 ROM word with nine header ones, lane row parity, host column parity and stop, omitting repetition, the coil and any physical tag.',
             1, lines, em_read, trials)


def phase_byte(label, order, h1, h2, check, separator):
    """Toggle on the boundary, and at center for zero. NRZI on b then
    its complement toggles once regardless of b. X is restored before use.
    Leave exactly ten ticks for RET, two setup ticks, CALL and the next four instructions.
    """
    lines = [label+':']
    for i, k in enumerate(order):
        lines += [f'NRZI {k}', f'XORI {1 << k}', f'NRZI {k}', f'XORI {1 << k}',
                  f'SEND OUT MSB {h1-1-int(check)}']
        if check:
            lines += [f'CRCP {k}']
        cost = 4 if i < 7 else (2 if separator else 10)
        lines += [f'NRZI {k}', f'SEND OUT MSB {h2-cost}']
    if separator:
        lines += ['LDX 0', 'NRZI 0', 'SEND OUT MSB 256', f'DELAY {h1+h2-266}']
    return lines+['RET']


def phase_data(out, start, n, a, b, previous):
    result = []
    for i in range(start, start+n*(a+b), a+b):
        left = cell(out, i, i+a)
        require(left != previous, 'missing boundary inversion')
        previous = cell(out, i+a, i+a+b)
        result.append(int(left == previous))
    return result


def animal_read(out, clk, aux):
    bits = phase_data(out, 0, 128, 238, 239, 1)
    require(number(bits[:11]) == 1 and all(bits[19::9]), 'sync or control')
    raw = [v for i, v in enumerate(bits[11:]) if i % 9 != 8]
    require(not any(raw[80:]) and number(raw[48:64]) == 1, 'flags or extension')
    require(residue(raw[:80], 16, 0x11021) == 0, 'animal CRC')
    end(out, 61056)
    return octets(raw[:64][::-1])


def animal():
    lines = ['sync:', pin(0, 238), pin(1, 237), 'LOOP 10 sync', 'DELAY 1',
             pin(0, 256), 'DELAY 208'] + crc16(False)
    for i in range(8):
        lines += ['NEXT' if i else 'DELAY 1', 'X_PAYLOAD', 'CALL data']
    for get in ('X_CRC_HI', 'X_CRC_LO', 'LDX 0', 'LDX 0', 'LDX 0'):
        lines += [get, 'DELAY 1', 'CALL tail']
    lines += ['DELAY 8', 'HALT']
    lines += phase_byte('data', range(8), 238, 239, True, True)
    lines += phase_byte('tail', reversed(range(8)), 238, 239, False, True)
    trials = []
    for tag in (123456789, 0x3a1133cc85):
        field = (1 << 63) | (999 << 38) | tag
        trials.append(trial(field.to_bytes(8, 'little'), field.to_bytes(8, 'big'), 61080, 40112))
    register('FDX-B animal identification', 'LF inventory',
             'https://www.emmicroelectronic.com/sites/default/files/products/datasheets/em4200_ds.pdf#page=5',
             'OUT uses ideal differential biphase at 477 ticks per RF/32 bit near 134.2 kHz for a complete 128-bit test telegram with lane CRC, controls and empty extension, before analog edge shaping or coupling.',
             2, lines, animal_read, trials)


def inventory_read(out, clk, aux):
    require(number(cells(out, 0, 12, 50)) == 0x2dc, 'FM0 preamble or violation')
    raw = phase_data(out, 600, 129, 50, 50, 0)
    require(raw[-1] and number(raw[:16]) == 0x3000, 'dummy or PC')
    require(residue(raw[:-1], 16, 0x11021, 65535) == 0xffff, 'PacketCRC')
    end(out, 13500)
    return octets(raw[16:-17])


def inventory():
    # Invert the diagram levels so idle is HIGH. The low final half leaves
    # the lane line register initialized by RESET_CODEC at the right phase.
    prefix = bytes.fromhex('35001234')
    lines = [pin(int(c), 50) for c in '00101101110'] + [pin(0, 34)] + crc16()
    for b in b'\x30\x00'+prefix:
        lines += [f'LDX {b}', 'DELAY 1', 'CALL body']
    for i in range(8):
        lines += ['NEXT' if i else 'DELAY 1', 'X_PAYLOAD', 'CALL body']
    for get in ('X_CRC_HI', 'X_CRC_LO'):
        lines += [get, 'XORI 255', 'CALL tail']
    lines += ['DELAY 6', 'LDX 0', 'NRZI 0', 'SEND OUT MSB 100', 'HALT']
    lines += phase_byte('body', reversed(range(8)), 50, 50, True, False)
    lines += phase_byte('tail', reversed(range(8)), 50, 50, False, False)
    trials = [trial(t, prefix+t, 13520, 8530)
              for t in (bytes.fromhex('0011223344556677'), bytes.fromhex('7eff5500c004812a'))]
    register('EPC Gen2 FM0 inventory reply', 'UHF inventory',
             'https://ref.gs1.org/standards/gen2/3.0.1/#page=41',
             'OUT inverted carries a 160 kbit/s FM0 short preamble, PC, synthetic 96-bit EPC, computed PacketCRC and trailing dummy one, without reader exchange, anti-collision or RF.',
             16, lines, inventory_read, trials)


em()
animal()
inventory()


# IRIG G, time of year, fractions and year. Coded positions are one-indexed
# after the reference pulse, with control functions left unassigned.
def time_read(out, clk, aux):
    digits = {}
    for pos in range(100):
        hi = out.find(b'\x01', 100*pos, 100*pos+100)
        n = hi - 100*pos
        require(n in (20, 50, 80) and cell(out, hi, 100*pos+100), 'DCLS shape')
        require((n == 80) == (pos == 0 or pos % 10 == 9), 'reference or position')
        if n != 80:
            digits[pos] = int(n == 50)

    def value(offset, count):
        return sum(digits.pop(offset+i) << i for i in range(count))

    def decimal(low, high, count):
        d, t = value(low, 4), value(high, count)
        require(d < 10 and t < 10, 'malformed digit')
        return 10*t + d

    sec = decimal(1, 6, 3)
    minute = decimal(10, 15, 3)
    hour = decimal(20, 25, 2)
    day = 100*value(40, 2)+decimal(30, 35, 4)
    fraction = decimal(50, 45, 4)
    year = decimal(60, 65, 4)
    require(not any(digits.values()), 'index or control')
    require(hour < 24 and minute < 60 and sec < 60 and 1 <= day <= 365 + (year % 4 == 0),
            'out of range for fixture century')
    end(out, 10000)
    return bytes([year])+day.to_bytes(2, 'big')+bytes([hour, minute, sec, fraction])


def irig():
    starts = {1, 10, 20, 30, 40, 45, 60}
    slots = {i for pos, count in ((1, 4), (6, 3), (10, 4), (15, 3), (20, 4), (25, 2),
                                  (30, 4), (35, 4), (40, 2), (45, 4), (50, 4), (60, 4),
                                  (65, 4)) for i in range(pos, pos+count)}
    lines = []
    for i in range(70):
        if i in starts:
            if i != 1:
                lines.append('NEXT')
            lines += ['X_PAYLOAD', 'XORI 255', 'TX_X']
        reserve = (3 if i == 0 else 4) if i+1 in starts else 0
        if i in slots:
            lines += [pin(0, 20), 'SEND OUT LSB 30', pin(1, 50-reserve)]
        else:
            width = 80 if i == 0 or i % 10 == 9 else 20
            lines += [pin(0, width), pin(1, 100-width-reserve)]
    lines += ['control:'] + [pin(0, 20), pin(1, 80)]*9
    lines += [pin(0, 80), pin(1, 18), 'LOOP 3 control', 'DELAY 1', 'HALT']
    trials = [
        trial(bytes.fromhex('42182173010803'), bytes([3, 0, 173, 21, 18, 42, 80]), 10020, 4784),
        trial(bytes.fromhex('58592366039224'), bytes([24, 1, 110, 23, 59, 58, 29]), 10020, 6024)]
    register('IRIG-G time-of-year word', 'Range time code',
             'https://irig106.org/docs/rcc/200-16_IRIG_Serial_Time_Code_Formats.pdf#page=47',
             'OUT active LOW sends all 100 slots of a 10 ms format G word with day, time to hundredths, year, position markers and unused controls at zero, without carrier or continuous timekeeping.',
             1, lines, time_read, trials)


def radar_read(out, clk, aux):
    require(cells(out, 0, 2, 36) == [1, 0], 'BOW sync')
    b = manchester(out, 72, 1600, 12)
    require(cells(out, 38472, 2, 36) == [0, 1], 'EOW sync')
    end(out, 38544)
    require(number(b[:8]) == 0o55, 'display label')
    word = sum(v << i for i, v in enumerate(b[8:64], 8))
    require(word == (3 << 8) | (1 << 26) | (1 << 45) | (3 << 49), 'weather header')
    bins = [number(b[k:k+3][::-1]) for k in range(64, 1600, 3)]
    require(all(v <= 4 for v in bins), 'non-weather bin')
    require(all(v == bins[i//64*64] for i, v in enumerate(bins)), 'nonuniform test stripe')
    return bytes(bins[::64])


def radar():
    # One display radial. Bit 1 is the label MSB. Other fields are LSB first.
    lines = [pin(1, 36), pin(0, 32)]
    for b in (0xb4, 3, 0, 4, 0, 32, 6, 0):
        lines += [f'LDX {b}', 'CALL status']
    for i in range(8):
        if i:
            lines.append('NEXT')
        lines += ['X_PAYLOAD', 'CALL stripe']
    lines += ['DELAY 5', pin(0, 36), pin(1, 36), 'HALT']
    lines += ['status:']
    for j in range(8):
        lines += [f'MANCHESTER {j}', 'SEND OUT MSB 12', f'SEND OUT MSB {6 if j == 7 else 11}']
    lines += ['RET', 'stripe:']
    # Fifteen groups of four bins, then a final four with space for NEXT.
    for tail in (False, True):
        for i in range(12):
            margin = (7 if tail else 3) if i == 11 else 1
            lines += [f'MANCHESTER {i%3}', 'SEND OUT MSB 12', f'SEND OUT MSB {12-margin}']
        if not tail:
            lines += ['LOOP 15 stripe', 'DELAY 1']
    lines += ['RET']
    trials = [trial(data, data, 38560, 38100, 1)
              for data in (bytes([0, 1, 2, 3, 4, 3, 2, 1]), bytes([3, 0, 4, 0, 2, 1, 0, 2]))]
    register('ARINC 708 weather radial', 'Avionics display',
             'https://www.artisantg.com/info/excalibur_systems_m4k708_manual_20157214207.pdf#page=32',
             'OUT is a binary polarity reference for both 3 µs syncs and 1,600 Manchester bits at 1 Mbit/s including label 055, 40 NM status and 512 weather bins in eight constant stripes, without the transformer or a full scan.',
             24, lines, radar_read, trials)


def squitter_read(out, clk, aux):
    pulses = cells(out, 0, 16, 12)
    require([i for i, level in enumerate(pulses) if not level] == [0, 2, 7, 9],
            'preamble spacing')
    data = cells(out, 192, 112, 12)
    require(all(a+b == 1 for a, b in zip(data[::2], data[1::2])), 'pulse position')
    bits = data[1::2]
    require(number(bits[:5]) == 11 and number(bits[5:8]) == 5, 'DF or capability')
    require(residue(bits, 24, 0x1fff409) == 0, 'PI with II zero')
    end(out, 1536)
    return octets(bits[8:32])


def squitter():
    lines = [pin(0, 12), pin(1, 12), pin(0, 12), pin(1, 48), pin(0, 12),
             pin(1, 12), pin(0, 12), pin(1, 69), 'byte:', 'X_PAYLOAD', 'XORI 255']
    for bit in reversed(range(8)):
        lines += [f'MANCHESTER {bit}', 'SEND OUT MSB 12', f'SEND OUT MSB {5 if not bit else 11}']
    lines += ['JLAST stop', 'NEXT', 'JMP byte', 'stop:', 'DELAY 5', 'HALT']
    trials = []
    for address in (b'\xf1\x23\x45', b'\xf0\x0f\xa5'):
        head = bytes([(11 << 3)+5])+address
        shift = 0
        for b in head:
            shift ^= b << 16
            for _ in range(8):
                shift = ((shift << 1) & 0xffffff) ^ (0xfff409 if shift >> 23 else 0)
        trials.append(trial(head+shift.to_bytes(3, 'big'), address, 1560, 114, 1))
    register('Mode S acquisition squitter', 'Surveillance format',
             'https://applications.icao.int/tools/ATMiKIT/story_content/external_files/story_content/external_files/Annex10_Volume%204_cons.pdf#page=74',
             'OUT active LOW models one 8 µs preamble and 56 pulse-position cells at 1 Mbit/s for a synthetic DF11 with host parity and II zero, excluding RF, repetition and interrogation.',
             24, lines, squitter_read, trials)


irig()
radar()
squitter()


def checked_stream(prefix, count, suffix, period, complement):
    """MSB-first serial interface with the CRC clocked as each bit leaves.
    One octet boundary takes RET, two setup instructions, CALL and TX_X.
    """
    lines = crc16()
    for i, byte in enumerate(list(prefix) + [None]*count + list(suffix)):
        if byte is None:
            lines += ['NEXT' if i > len(prefix) else 'DELAY 1', 'X_PAYLOAD']
        else:
            lines += [f'LDX {byte}', 'DELAY 1']
        lines.append('CALL data')
    for half in ('X_CRC_HI', 'X_CRC_LO'):
        lines += [half, 'XORI 255' if complement else 'DELAY 1', 'CALL check']
    lines += ['DELAY 5', 'HALT']
    for checked in (True, False):
        lines += ['data:' if checked else 'check:', 'TX_X']
        for i in reversed(range(8)):
            gap = (7 if not i else 0)+int(checked)
            lines.append(f'SEND OUT MSB {period-gap}')
            if checked:
                lines.append(f'CRCP {i}')
        lines.append('RET')
    return lines


def block(out, count, period):
    require(cell(out, 0, 13) == 1, 'preamble idle')
    message = cells(out, 13, count*8, period)
    end(out, 13+count*8*period)
    return message


def tm_read(out, clk, aux):
    bits = block(out, 16, 16)
    require(residue(bits, 16, 0x11021, 0xffff) == 0, 'TM FECF')
    require(not any(bits[:2]) and number(bits[2:12]) == 0x123, 'version or spacecraft')
    require(number(bits[12:16]) == 6 and number(bits[16:32]) == 0x2a03, 'VC or counts')
    require(number(bits[32:48]) == 0x4000, 'VCA status')
    return octets(bits[48:-16])


def tm():
    lines = checked_stream(bytes.fromhex('12362a034000'), 8, b'', 16, False)
    trials = [trial(data, data, 2080, 1957)
              for data in (bytes.fromhex('c40475e40002fe34'), bytes.fromhex('00ff8000013c4d62'))]
    register('CCSDS TM virtual channel access frame', 'Space telemetry',
             'https://ccsds.org/Pubs/132x0b3.pdf#page=65',
             'OUT serializes a 16-octet TM transfer frame at a chosen 1 Mbit/s framer rate with one VCA service data unit on VC3 and lane FECF, before synchronization, randomization and channel coding.',
             16, lines, tm_read, trials)


def fib_read(out, clk, aux):
    bits = block(out, 32, 125)
    require(residue(bits, 16, 0x11021, 0xffff) == 0xffff, 'DAB CRC')
    require(number(bits[:16]) == 0x070a, 'FIG type, length or extension')
    require(bits[16] == 0 and number(bits[34:37]) == 1, 'flags or form')
    require(all(bits[64:72]) and not any(bits[72:240]), 'end marker or padding')
    values = [number(bits[a:b]) for a, b in ((17, 34), (37, 42), (42, 48), (48, 54), (54, 64))]
    require(all(v < limit for v, limit in zip(values, (100000, 24, 60, 60, 1000))), 'UTC range')
    return values[0].to_bytes(3, 'big') + bytes(values[1:4]) + values[4].to_bytes(2, 'big')


def fib():
    lines = checked_stream(b'\x07\x0a', 6, b'\xff'+bytes(21), 125, True)
    trials = []
    for mjd, h, m, sec, ms in ((58000, 0, 2, 31, 72), (60310, 19, 54, 18, 936)):
        minute = (mjd << 14) | (1 << 11) | (h << 6) | m
        tx = minute.to_bytes(4, 'big') + (sec*1024+ms).to_bytes(2, 'big')
        expected = mjd.to_bytes(3, 'big') + bytes([h, m, sec]) + ms.to_bytes(2, 'big')
        trials.append(trial(tx, expected, 32032, 31476))
    register('DAB fast information block with UTC', 'Broadcast clock',
             'https://www.etsi.org/deliver/etsi_en/300400_300499/300401/02.01.01_60/en_300401v020101p.pdf#page=23',
             'OUT emits a 256-bit FIB at the 32 kbit/s average input rate with long FIG 0/10, end marker, padding and lane CRC, before FIC coding and ensemble scheduling.',
             4, lines, fib_read, trials)


tm()
fib()


def ais_read(out, clk, aux):
    require(cell(out, 0, 8) == 1, 'NRZI idle')
    edges = [8+(i*3_000_000)//9600 for i in range(131)]
    prev = 1
    bits = []
    for first, last in zip(edges, edges[1:]):
        level = cell(out, first, last)
        bits.append(int(prev == level))
        prev = level
    end(out, edges[-1])
    require(number(bits[:24]) == 0x555555 and number(bits[24:32]) == 0x7e
            and number(bits[-8:]) == 0x7e, 'AIS training or flag')
    body = []
    ones = 0
    for v in bits[32:-8]:
        if ones == 5:
            require(v == 0, 'missing stuff zero')
            ones = 0
        else:
            body.append(v)
            ones = ones+1 if v else 0
    require(ones != 5 and len(body) == 88, 'stuffed size')
    require(residue(body, 16, 0x11021, 65535) == 0xffff, 'AIS frame check')
    msg = bytes(number(body[i:i+8][::-1]) for i in range(0, 72, 8))
    require(msg[0] == 40 and not ((msg[4] | msg[8]) & 3), 'type, repeat or spare')
    src, dst = (int.from_bytes(msg[k:k+4], 'big') >> 2 for k in (1, 5))
    require(src != dst and all(100000000 <= n <= 999999999 for n in (src, dst)), 'identity fields')
    return src.to_bytes(4, 'big') + dst.to_bytes(4, 'big')


def ais():
    # The first 32 message bits are constant, including 24 source bits.
    # This profile reserves 58 more bits for the remaining fields and FCS.
    fixed = bytes.fromhex('14f4f513')
    lines = ['RESET_CODEC', 'LDX 1', 'LINE_X']
    for b in b'\x55\x55\x55\x7e' + fixed:
        lines += [f'LDX {b}', 'DELAY 1', 'CALL byte']
    for i in range(8):
        lines += ['NEXT' if i else 'DELAY 1', 'X_PAYLOAD', 'CALL pair' if i == 7 else 'CALL byte']
    lines += ['LDX 126', 'DELAY 1', 'CALL byte', 'DELAY 5', 'HALT']
    for count in (8, 2):
        lines += ['byte:' if count == 8 else 'pair:']
        for i in range(count):
            remaining = 312 + i%2 - 256 - (7 if i == count-1 else 1)
            lines += [f'NRZI {7-i}', 'SEND OUT MSB 256', f'DELAY {remaining}']
        lines.append('RET')
    trials = []
    src = 200012345
    for dst in (200015101, 200015103):
        fields = b'\x28'+(src << 2).to_bytes(4, 'big')+(dst << 2).to_bytes(4, 'big')
        fcs = 65535
        for b in fields:
            fcs ^= b
            for _ in range(8):
                fcs = (fcs >> 1) ^ (0x8408 if fcs & 1 else 0)
        packet = fields+(fcs ^ 65535).to_bytes(2, 'little')
        raw = ''.join(f'{v:08b}'[::-1] for v in packet).replace('11111', '111110')
        require(len(raw) == 90 and int(raw[:32], 2) == int.from_bytes(fixed, 'big'), 'fixture size')
        tx = (int(raw[32:], 2) << 6).to_bytes(8, 'big')
        expected = src.to_bytes(4, 'big') + dst.to_bytes(4, 'big')
        trials.append(trial(tx, expected, 40656, 39249))
    register('AIS UTC and date inquiry', 'Maritime format',
             'https://www.itu.int/dms_pubrec/itu-r/rec/m/R-REC-M.1371-5-201402-S%21%21PDF-E.pdf#page=121',
             'OUT models 9,600 bit/s NRZI training, flags and a synthetic message 10 with host FCS and two stuffed zeros at the digital input to the modulator, without slot access, RF or any station exchange.',
             3, lines, ais_read, trials)


ais()
