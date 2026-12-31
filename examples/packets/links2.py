"""Seven wired digital formats with pin-only observers. Synthetic traffic only."""

CASES = []


def check(ok, field):
    if not ok:
        raise ValueError(field)


def stable(line, start, end):
    """Read a cell only if every sample agrees."""
    check(0 <= start < end <= len(line), 'short cell')
    level = line[start]
    check(line.count(level, start, end) == end - start, 'glitch or edge off grid')
    return level


def integer(bits):
    v = 0
    for bit in bits:
        v = (v << 1) | bit
    return v


def octets(bits):
    check(len(bits) % 8 == 0, 'partial octet')
    return bytes(integer(bits[i:i+8]) for i in range(0, len(bits), 8))


def binary(value, count):
    return [(value >> k) & 1 for k in reversed(range(count))]


def pin(value, ticks):
    return f"PIN OUT {('LOW', 'HIGH')[value]} {ticks}"


def code(lines):
    return '\n'.join(lines)


def register(name, family, url, scope, mhz, lines, observe, trials, receiver=None,
             listen_scope='', wide=False):
    card = dict(name=name, family=family, url=url, scope=scope, clock=mhz,
                asm=code(lines), decode=observe, trials=trials, wide=wide)
    if receiver is not None:
        card.update(listener=code(receiver), listen_scope=listen_scope,
                    listen_expect=lambda t: t['listen'])
    CASES.append(card)


# 1. Static FlexRay frame, channel A. Only the host prepares the two CRCs.
def make_flex(data):
    """Direct MSB feedback register for offline header and trailer generation."""
    def crc(bits, init, width, taps):
        r = init
        for bit in bits:
            feedback = (r >> (width - 1)) ^ bit
            r = ((r << 1) & ((1 << width) - 1)) ^ (taps if feedback else 0)
        return r

    fields = [0, 0] + binary(42, 11) + binary(len(data)//2, 7)
    hcrc = crc(fields, 0x01a, 11, 0x385)
    head = octets([0, 0, 1] + fields + binary(hcrc, 11) + binary(17, 6))
    frame = head + data
    value = crc([bit for b in frame for bit in binary(b, 8)], 0xfedcba, 24, 0x5d6dcb)
    return frame + value.to_bytes(3, 'big')


def flex_read(out, clk, aux):
    """Check both zero residues by long division, independent of host feedback."""
    def divide(bits, width, init, divisor):
        word = integer(bits) ^ (init << (len(bits) - width))
        while word.bit_length() > width:
            word ^= divisor << (word.bit_length() - width - 1)
        return word

    check(stable(out, 0, 72) == 0 and stable(out, 72, 80) == 1, 'TSS/FSS')
    payload = []
    for i in range(12):
        k = 80 + i*80
        check(stable(out, k, k+8) == 1 and stable(out, k+8, k+16) == 0, 'BSS')
        payload.extend(stable(out, j, j+8) for j in range(k+16, k+80, 8))
    check(stable(out, 1040, 1048) == 0 and stable(out, 1048, len(out)) == 1, 'FES')
    check(integer(payload[:5]) == 4 and integer(payload[5:16]) == 42, 'static slot')
    check(integer(payload[16:23]) == 2 and integer(payload[34:40]) == 17, 'length or cycle')
    check(divide(payload[3:34], 11, 26, 0xb85) == 0, 'header CRC')
    check(divide(payload, 24, 0xfedcba, 0x15d6dcb) == 0, 'trailer CRC')
    return octets(payload[40:-24])


def flex():
    header = make_flex(bytes(4))[:5]
    lines = ['PIN OUT LOW 72', 'PIN OUT HIGH 8']
    rx = ['WAIT IN LOW 5', 'DELAY 3'] + ['TEST IN LOW 8']*9 + ['TEST IN HIGH 8']
    for i in range(12):
        loaders = [f'BYTE {header[i]}'] if i < 5 else (['NEXT'] if i > 5 else []) + ['PAYLOAD']
        lines += ['PIN OUT HIGH 8', pin(0, 8-len(loaders))] + loaders + ['SEND OUT MSB 8']*8
        rx += ['TEST IN HIGH 8', 'TEST IN LOW 8']
        if i < 5:
            rx += [f"TEST IN {('LOW','HIGH')[b]} 8" for b in binary(header[i], 8)]
        else:
            rx += ['TAKE IN MSB 8']*7
            rx += ['TAKE IN MSB 7', 'NEXT'] if i < 11 else ['TAKE IN MSB 8']
    lines += ['PIN OUT LOW 8', 'PIN OUT HIGH 8', 'HALT']
    rx += ['TEST IN LOW 8', 'TEST IN HIGH 1', 'HALT']
    trials = []
    for data in (bytes.fromhex('8af03c61'), bytes.fromhex('10ff0042')):
        tail = make_flex(data)[5:]
        trials.append(dict(tx=tail, listen=tail, ticks=1120, expected=data, damage=('out', 92)))
    register('FlexRay static channel A', 'Time-triggered serial',
             'https://www.plus.ac.at/wp-content/uploads/2021/02/FlexRayCommunicationSystem.pdf#page=56',
             'At 10 Mbit/s OUT carries a full static TxD frame for slot 42, cycle 17, with two host CRCs and no TxEN, bus driver or cluster synchronization.',
             80, lines, flex_read, trials, rx,
             'B checks the slot header and byte boundaries, then returns four data and three CRC octets.')


# 2. J1850 PWM, one header byte and three synthetic bytes from SAE table 1.
def pwm_read(out, clk, aux):
    start = out.index(0)
    check(stable(out, start, start+32) == 0 and stable(out, start+32, start+48) == 1, 'PWM SOF')
    bits = []
    for i in range(40):
        k = start + 48 + i*24
        check(stable(out, k, k+8) == 0 and stable(out, k+16, k+24) == 1, 'PWM endpoints')
        bits.append(stable(out, k+8, k+16))
    check(len(out)-k >= 96 and stable(out, k+24, len(out)) == 1, 'PWM EOF/IFS')
    r = 255
    for b in bits:
        r = ((r << 1) ^ (0x1d if b != (r >> 7) else 0)) & 255
    check(r == 0xc4, 'SAE check residue')
    return octets(bits)


def pwm():
    lines = ['RESET_CODEC', 'LDX 29', 'POLY_HI_X', 'LDX 255', 'CRC_HI_X',
             'PIN OUT LOW 32', 'PIN OUT HIGH 12', 'X_PAYLOAD', 'TX_X']
    # The 16-bit register's high byte is an 8-bit recurrence when poly_lo and crc_lo are zero.
    for i in range(4):
        lines += ['CALL data']
        lines += ['NEXT', 'X_PAYLOAD', 'TX_X'] if i < 3 else ['X_CRC_HI', 'XORI 255', 'TX_X']
    lines += ['CALL checksum', 'DELAY 80', 'HALT', 'data:']
    # At the last bit, hold HIGH during CRCP, return, three setup ticks and call.
    # Retain a positive-duration HIGH instruction by moving CRCP into the middle cell.
    for j in reversed(range(8)):
        lines += ['PIN OUT LOW 8', 'SEND OUT MSB 7', f'CRCP {j}', pin(1, 8 if j else 1)]
    lines += ['RET', 'checksum:'] + ['PIN OUT LOW 8', 'SEND OUT MSB 8', 'PIN OUT HIGH 8']*8 + ['RET']
    rx = ['WAIT IN LOW 5', 'DELAY 15', 'TEST IN LOW 24', 'TEST IN HIGH 20']
    for i in range(5):
        rx += ['TAKE IN MSB 24']*7
        rx += ['TAKE IN MSB 23', 'NEXT'] if i < 4 else ['TAKE IN MSB 24']
    rx += ['TEST IN HIGH 50', 'TEST IN HIGH 1', 'HALT']
    trials = []
    for example in ('0000000059', '0faa005579', '00ff5511b8', 'ffffffff74'):
        frame = bytes.fromhex(example)
        trials.append(dict(tx=frame[:4], expected=frame, listen=frame,
                           ticks=1120, damage=('out', 24)))
    register('SAE J1850 PWM frame', 'Dual-wire vehicle link',
             'https://law.resource.org/pub/us/cfr/ibr/005/sae.j1850.2001.pdf#page=16',
             'OUT active LOW carries the 24 µs PWM format with full SOF, four test octets, on-lane CRC and passive EOF/IFS, excluding arbitration, IFR and differential levels.',
             1, lines, pwm_read, trials, rx,
             'B samples five full octets independently at the center of each symbol and checks passive idle.')


flex()
pwm()

# 3. T1 D4 superframe at the binary framer interface.
def d4_read(out, clk, aux):
    """Recover 2,316 bits on the ideal 193/125 µs grid, with one tick for rounding."""
    markers = []
    rows = []
    for i in range(12):
        edges = [5000*i + round(5000*j/193) for j in range(194)]
        raw = [stable(out, a+1, b-1) for a, b in zip(edges, edges[1:])]
        markers.append(raw[0])
        row = octets(raw[1:])
        check(row == row[:4]*6 and row[1:4] == bytes.fromhex('a5cc3c'), 'DS0 assignment')
        rows.append(row[0])
    check(integer(markers) == 0x8dc, 'Ft/Fs alignment')
    check(all((b >> 1) == (rows[0] >> 1) for b in rows), 'channel test pattern')
    check(all(b == rows[0] for i,b in enumerate(rows) if i not in (5,11)), 'robbed-bit positions')
    check(stable(out, 60000, len(out)) == 1, 'D4 end')
    return bytes((rows[0], rows[5] & 1, rows[11] & 1))


def d4():
    # One 26-tick marker and six 829-tick quartets = exactly 5,000 clocks.
    lines = []
    for n, f in enumerate('100011011100', 1):
        lines += [pin(int(f), 23), 'CALL slots', 'NEXT' if n in (5, 6, 11) else 'DELAY 1']
    lines += ['HALT', 'slots:']
    for tail in (False, True):
        for ch, load in enumerate(('PAYLOAD', 'BYTE 165', 'BYTE 204', 'BYTE 60')):
            lines.append(load)
            for bit in range(8):
                ticks = 26 - (8*ch + bit in (5, 16, 26))
                if bit == 7:
                    ticks -= 3 if ch == 3 else 1
                lines.append(f'SEND OUT MSB {ticks}')
        lines += ['RET'] if tail else ['LOOP 5 slots', 'DELAY 1']

    # First sample locks on channel 1's known zero MSB after the leading one.
    rx = ['WAIT IN LOW 5', 'DELAY 12']
    for frames in (5, 1, 5, 0):
        rx += ['TAKE IN MSB 26']*7 + ['TAKE IN MSB 1']
        if frames:
            rx.append('NEXT')
            gap = 5000*frames - 184
            rx += ['DELAY 4096']*(gap//4096) + [f'DELAY {gap%4096}']
    rx.append('HALT')
    trials = []
    for d, a, b in ((0x52, 1, 0), (0x69, 0, 1)):
        data = bytes((d, (d & 254) | a, d, (d & 254) | b))
        trials.append(dict(tx=data, listen=data, expected=bytes((d,a,b)), ticks=60080,
                           damage=('out', 25012)))
    register('DS1 D4 superframe', 'Framed telephony',
             'https://www.dialogic.com/-/media/manuals/docs/digital_network_api_v5.pdf#page=19',
             'OUT sends 12 complete 193-bit DS1 frames at 1.544 Mbit/s with A/B signaling on each fourth-slot group’s first channel and fixed neighbors, prior to bipolar coding or line recovery.',
             40, lines, d4_read, trials, rx,
             'B assumes a zero MSB on channel 1, locks on the first falling edge and reads it in frames 1, 6, 7 and 12.')


# 4. ITU-T I.430 TE to NT. OUT low denotes positive, CLK high denotes negative.
def isdn_words(channels):
    """Encode a fixed active prefix and 32 variable pseudo-ternary cells."""
    pulses = []
    for b in channels:
        data = binary(b, 8)
        # Every channel quartet starts after a pair with zero net area.
        polarity = 3
        for bit in data + [1 - (data.count(0) % 2)]:
            pulses.append(0 if bit else polarity)
            if not bit:
                polarity ^= 1
        pulses += [0, 0]  # D=1, L=1
    check(pulses[0] == 0 and len(pulses) == 33, 'B2 MSB must be one')
    return bytes(sum(v << (6-2*i) for i,v in enumerate(pulses[k:k+4]))
                 for k in range(1, 33, 4))


def isdn_read(out, clk, aux):
    signs = []
    for start in range(0, 6000, 125):
        pos = 1-stable(out, start, start+125)
        neg = stable(clk, start, start+125)
        check(not (pos and neg), 'opposed line drivers')
        signs.append(pos-neg)
    check(signs[:2] == [1,-1], 'F and balance')
    previous = 1  # Deliberate repeat of L polarity at the next zero.
    for v in signs[2:]:
        if v:
            check(v == -previous, 'unexpected alternate-mark violation')
            previous = v
    pos, recovered = 2, []
    for name in ('B1','D','Fa','B2','D','B1','D','B2','D'):
        width = 9 if name.startswith('B') else 2
        field = signs[pos:pos+width]
        check(sum(field) == 0, 'unbalanced ' + name)
        value = integer([int(v == 0) for v in field[:-1]])
        if width == 9:
            recovered.append(value)
        else:
            check(value == int(name == 'D'), 'idle D or Fa')
        pos += width
    check(stable(out, 6000, len(out)) == 1 and stable(clk, 6000, len(out)) == 0, 'S/T release')
    return bytes(recovered)


def isdn():
    lines = []
    for i, mask in enumerate([0, 3] + [1]*11 + [3, 0, 1]):
        lines += [f'MASK UO 3 {mask} 8', f'DELAY {110 if i == 15 else 117}']
    # Each packed two-bit symbol selects one simultaneous rail update after seven clocks.
    lines.append('quad:')
    for i in range(4):
        lines += ['X_PAYLOAD', f'ANDI {128 >> (i*2)}', f'JXZ off{i}',
                  'X_PAYLOAD', f'ANDI {64 >> (i*2)}', f'JXZ plus{i}',
                  'DELAY 1', 'MASK UO 3 3 8', f'JMP join{i}',
                  f'plus{i}:', 'MASK UO 3 0 8', f'JMP join{i}',
                  f'off{i}:', 'DELAY 3', 'MASK UO 3 1 8', 'DELAY 2',
                  f'join{i}:', f'DELAY {104 if i == 3 else 108}']
    lines += ['JLAST stop', 'NEXT', 'JMP quad', 'stop:', 'DELAY 9', 'HALT']
    trials = []
    for channels in (bytes.fromhex('81fc00'), bytes.fromhex('f00fa4'), bytes.fromhex('ff00fe')):
        trials.append(dict(tx=isdn_words(channels), expected=b'\xff'+channels, ticks=6064,
                           damage=('clk', 14*125-44)))
    register('ISDN S/T basic access', 'Framed telephony',
             'https://www.itu.int/rec/dologin_pub.asp?id=T-REC-I.430-198811-S%21%21PDF-E&lang=e&type=items#page=9',
             'One 192 kbit/s TE-to-NT frame uses OUT active LOW and CLK active HIGH for opposite marks with F, Fa, four balanced B octets and idle D, assuming alignment without NT clock extraction, Q or analog drive.',
             24, lines, isdn_read, trials, wide=True)


d4()
isdn()

# 5. Original Märklin/Motorola locomotive packet, trits in transmission order.
def mm_read(out, clk, aux):
    packets = []
    for start in (1, 5745):
        bits = []
        for i in range(18):
            k = start + i*208
            check(stable(out, k, k+26) == 0 and stable(out, k+182, k+208) == 1, 'MM pulse')
            bits.append(1-stable(out, k+26, k+182))
        check(stable(out, start+3744, start+5744) == 1, 'MM pause')
        trits = []
        for i in range(0, 18, 2):
            p = integer(bits[i:i+2])
            check(p in (0, 3) or (i < 8 and p == 2), 'invalid MM1 trit')
            trits.append({0:0, 3:1, 2:2}[p])
        packets.append(bytes(trits))
    check(packets[0] == packets[1], 'MM1 duplicate differs')
    return packets[0]


def mm():
    lines = ['PAYLOAD']
    rx = []
    for copy in range(2):
        rx += ['WAIT IN LOW 40', 'DELAY 103']
        for i in range(18):
            end = i in (7, 15)
            lines += ['PIN OUT LOW 26', 'SEND OUT MSB 156', pin(1, 24 if end else 26)]
            if end:
                lines += ['NEXT', 'PAYLOAD']
            if end or i == 17 and not copy:
                rx += ['TAKE IN MSB 207', 'NEXT']
            else:
                rx += [f'TAKE IN MSB {1 if i == 17 else 208}']
        if not copy:
            lines += ['DELAY 1998', 'NEXT', 'PAYLOAD']
    lines += ['DELAY 2000', 'HALT']
    rx.append('HALT')
    trials = []
    for trits in ('021010110', '102001001', '210010000'):
        packet = bytes(int(t) for t in trits)
        inv = ''.join(('11', '00', '01')[t] for t in packet)
        tx = bytes((int(inv[:8], 2), int(inv[8:16], 2), int(inv[16:], 2) << 6))
        raw = tx[:2] + bytes((tx[2] >> 6,))
        trials.append(dict(tx=tx*2, expected=packet, listen=raw*2,
                           ticks=11520, damage=('out', 5770)))
    register('Märklin Motorola I paired packets', 'Model railway',
             'https://sti.passtek.net/revues/Elektor_EN/2002/US200205.pdf#page=43',
             'With LOW representing a positive rail interval, OUT emits two identical 18-pulse locomotive packets separated by 2 ms, without rail voltage, power stage or decoder action.',
             1, lines, mm_read, trials, rx,
             'B locks separately to each copy and returns the sampled wire polarity in 8+8+2 bits per copy.')


# 6. Selectrix SX bus, a full station base frame at 20 kbit/s.
def sx_read(out, clk, aux):
    bits = []
    for k in range(0, 4800, 50):
        check(stable(clk, k, k+10) == 1 and stable(clk, k+10, k+50) == 0, 'SX T0')
        bits.append(stable(out, k+2, k+50))
    check(integer(bits[:6]) == 0b000111, 'SX sync or on flag')
    check(all(bits[i] for i in range(8,96,3)), 'SX separator')
    check(integer([bits[i] for i in (6,7,9,10)]) == 0, 'SX base address complement')
    check(stable(clk, 4800, len(out)) == 0 and stable(out, 4800, len(out)) == 1, 'SX idle')
    return bytes(integer([b for i,b in enumerate(bits[p:p+12]) if i%3 != 2][::-1])
                 for p in range(12,96,12))


def sx():
    lines = []
    rx = ['WAIT IN LOW 5', 'DELAY 29']
    for bit in '000111001001':
        lines += ['PIN CLK HIGH 2', pin(int(bit), 8), 'PIN CLK LOW 40']
        rx.append(f"TEST IN {('LOW','HIGH')[int(bit)]} 50")
    lines[-1] = 'PIN CLK LOW 39'
    lines += ['channel:', 'PAYLOAD']
    for i in range(12):
        data = 'PIN OUT HIGH 8' if i%3 == 2 else 'SEND OUT LSB 8'
        lines += ['PIN CLK HIGH 2', data, 'PIN CLK LOW 40']
    lines[-1] = 'PIN CLK LOW 35'
    lines += ['JLAST done', 'NEXT', 'JMP channel', 'done:', 'DELAY 3', 'HALT']
    for channel in range(7):
        rx += ['TAKE IN LSB 50','TAKE IN LSB 50','TEST IN HIGH 50']*4
        rx[-1] = 'TEST IN HIGH 49' if channel < 6 else 'TEST IN HIGH 1'
        if channel < 6:
            rx.append('NEXT')
    rx.append('HALT')
    trials = []
    for tx in (bytes.fromhex('0081422418c3ff'), bytes.fromhex('99bd665aa57ee7')):
        trials.append(dict(tx=tx, expected=tx, listen=tx, ticks=4900, damage=('clk', 4408)))
    register('Selectrix SX base frame', 'Model railway',
             'https://doehler-haass.de/cms/pages/system-spezifikation/bus-protokoll.php',
             'OUT=T1 and CLK=inverted T0 carry synchronization, power flag, inverted base 15 and seven data channels at 50 µs per cell, excluding the D return and other 15 base frames.',
             1, lines, sx_read, trials, rx,
             'B locks to the data prefix, checks synchronization and all 28 data separators, and returns seven octets.',
             wide=True)


mm()
sx()

# 7. LocalTalk FM-0. Host supplies the stuffed packet with its FCS.
def llap_body(dst, src):
    frame = bytes((dst, src, 0x84))
    r = 65535
    for value in frame:
        r ^= value
        for _ in range(8):
            r = (r >> 1) ^ (0x8408 if r & 1 else 0)
    frame += (r ^ 65535).to_bytes(2, 'little')
    raw = ''.join(f'{v:08b}'[::-1] for v in frame)
    stuffed = raw.replace('11111', '111110')
    check(len(stuffed) == 42 and stuffed.count('1') % 2 == 0, 'fixed packet extent')
    wire = [int(b) for b in stuffed]
    states = []
    state = 1
    for bit in wire:
        state ^= bit
        states.append(state)
    return octets(wire + [0]*6), octets(states[:40]) + bytes([integer(states[-2:])])


def llap_read(out, clk, aux):
    check(stable(out, 0, 79) == 0 and stable(out, 79, 313) == 1, 'missing clock sync')
    end = 313 + 6250
    check(stable(out, end, len(out)) == 1, 'LLAP release')
    # Decode transitions on a nominal 230400 Hz grid.
    bits, last = [], 1
    for bit in range(80):
        a,b,c = (313 + int(0.5 + (2*bit + p)*18_000_000/460_800) for p in range(3))
        first, second = stable(out,a,b), stable(out,b,c)
        check(first != last, 'FM-0 boundary')
        bits.append(int(first == second))
        last = second
    check(integer(bits[:16]) == 0x7e7e and integer(bits[-22:-14]) == 0x7e, 'LLAP flags')
    check(all(bits[-14:]), 'abort')
    data = []
    streak = 0
    for bit in bits[16:-22]:
        if streak == 5:
            check(bit == 0, 'missing stuff')
            streak = 0
            continue
        data.append(bit)
        streak = (streak + 1) if bit else 0
    check(streak != 5 and len(data) == 40, 'stuffed length')
    # MSB-forward division over wire-order bits, including both FCS octets.
    reg = 65535
    for bit in data:
        reg = ((reg << 1) ^ (0x1021 if bit != (reg >> 15) else 0)) & 65535
    check(reg == 0x1d0f, 'SDLC residue')
    result = bytes(integer(data[p:p+8][::-1]) for p in (0, 8, 16))
    check(result[2] == 0x84 and 0 < result[1] != result[0], 'RTS')
    return result


def localtalk():
    def width(i):
        return ((i+1)*625 + 8)//16 - (i*625 + 8)//16

    def fixed(pattern, start):
        level = 1
        p = []
        for i, bit in enumerate(pattern):
            level ^= 1
            p.append(pin(level, width(start+2*i)))
            level ^= int(bit == '0')
            p.append(pin(level, width(start+2*i+1)))
        check(level == 1, 'delimiter phase')
        return p

    def variable(count):
        p = []
        for i in range(count):
            # Zero makes NRZI toggle at every boundary. The data zero adds a mid-bit toggle.
            last = i == count - 1
            overhead = (7 if count == 8 else 0) if last else 2
            p += ['LDX 0', 'NRZI 0', f'SEND OUT MSB {width(2*i)-2}',
                  'X_PAYLOAD', f'NRZI {7-i}', f'SEND OUT MSB {width(2*i+1)-overhead}']
        return p

    flag = '01111110'
    lines = [pin(0, 79), pin(1, 232), 'LDX 1', 'LINE_X'] + fixed(flag*2, 0)
    lines[-1] = pin(1, width(31)-4)
    lines += ['CALL byte', 'NEXT']*5 + ['DELAY 2'] + variable(2)
    lines += fixed(flag + '1'*14, 116) + ['HALT', 'byte:'] + variable(8) + ['RET']
    # Sample every second half-cell, starting after sync and two flags.
    rx = ['WAIT IN LOW 6', 'DELAY 38', 'TEST IN LOW 100', 'TEST IN HIGH 1']
    sample = [313 + round((2*i + 1.5)*625/16) for i in range(16,59)]
    rx += [f'DELAY {sample[0]-140}']
    for i in range(42):
        advance = (i % 8 == 7)
        rx += [f'TAKE IN MSB {sample[i+1]-sample[i]-advance}']
        if advance:
            rx.append('NEXT')
    rx.append('HALT')
    trials = []
    for dst, src in ((63,2), (125,1), (235,3)):
        body, observed = llap_body(dst, src)
        trials.append(dict(tx=body, listen=observed, expected=bytes((dst,src,132)),
                           ticks=6640, damage=('out', 405)))
    register('LocalTalk LLAP RTS', 'Biphase space',
             'https://www.tmetz.net/os/Apple/Inside_AppleTalk.pdf#page=68',
             'OUT emits a 230.4 kbit/s FM-0 request-to-send with sync, two flags, host-stuffed SDLC frame, FCS, closing flag and 14-bit abort, omitting line enable, contention and subsequent dialog.',
             18, lines, llap_read, trials, rx,
             'B samples the second-half line levels for all 42 stuffed body cells, including the FCS, without destuffing.')


localtalk()
