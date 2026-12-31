"""Wired bus experiments. All observations use only sampled output pins."""
CASES = []


def valid(ok, what):
    if not ok:
        raise ValueError(what)


def cell(signal, t, n):
    """The entire interval must be present, constant and binary."""
    valid(0 <= t < t+n <= len(signal), 'cell bounds')
    bit = signal[t]
    valid(bit in (0, 1) and signal.count(bit, t, t+n) == n, 'unstable cell')
    return bit


def tail(signal, t, level=1):
    valid(cell(signal, t, len(signal)-t) == level, 'idle')


def number(bits):
    x = 0
    for bit in bits:
        x = x*2 + bit
    return x


def edges(start, bits, width):
    """Script peer levels before the two synchronizer stages."""
    last = 1
    changes = []
    for i, v in enumerate([*bits, 1]):
        if v != last:
            changes.append((start+i*width, v))
            last = v
    return changes


def add(name, family, url, scope, clock, lines, decode, trials, wide=False):
    CASES.append(dict(name=name, family=family, url=url, scope=scope, clock=clock,
                      asm='\n'.join(lines), decode=decode, trials=trials, wide=wide))


# SFF-8485, clauses 6 and 7. Twelve zero output bits establish the boundary.
def sgpio_read(out, clk, aux):
    values = []
    for i in range(24):
        k = 20*i
        valid(cell(clk, k, 10) and not cell(clk, k+10, 10), 'SClock')
        # Require setup until and hold through 9 us after falling edge.
        valid(cell(aux, k+2, 18) == (i in (11, 23)), 'SLoad')
        values.append(cell(out, k+1, 19))
    valid(not any(values[:12]), 'backplane primer')
    for line, idle in ((clk, 0), (out, 1), (aux, 0)):
        tail(line, 480, idle)
    return bytes(number(values[k:k+3]) for k in range(12, 24, 3))


def sgpio():
    seq = []
    for i in range(24):
        seq += ['PIN CLK HIGH 1', 'PIN OUT LOW 1' if i < 12 else 'SEND OUT MSB 1',
                'PIN AUX HIGH 8' if i in (11, 23) else 'PIN AUX LOW 8']
        if i < 11:
            seq += ['PIN CLK LOW 10']
        elif i == 11:
            seq += ['PIN CLK LOW 9', 'PAYLOAD']
        else:
            seq += ['PIN CLK LOW 2', 'TAKE IN MSB 6' if i == 19 else 'TAKE IN MSB 8']
            if i == 19:
                seq += ['NEXT', 'PAYLOAD']
    seq += ['HALT']
    tests = []
    for drives, reply in (((0, 1, 2, 4), 0x825), ((7, 3, 6, 1), 0x513),
                          ((7, 3, 6, 1), 0x056)):
        tx = sum(d << (13-3*i) for i, d in enumerate(drives)).to_bytes(2, 'big')
        data = [int(b) for b in f'{reply:012b}']
        tests.append(dict(tx=tx, input=edges(240, data, 20), rx=bytes([reply >> 4, reply & 15]),
                          ticks=500, expected=bytes(drives), damage=('aux', 470)))
    add('SGPIO four-drive exchange', 'Storage backplane',
        'https://members.snia.org/document/dl/25923#page=17',
        'CLK clocks two 12-bit streams at 50 kHz, AUX marks each last bit and OUT sends four drive triplets after a zero primer while IN returns the second stream, without open-drain modeling or vendor interpretation.',
        1, seq, sgpio_read, tests, True)


# Intel Core M I/O datasheet section 5.8. One 24 MHz interface clock = two ticks.
def irq_read(out, clk, aux):
    valid(not cell(out, 0, 8) and cell(out, 8, 4), 'continuous start')
    fields = []
    for i in range(21):
        k = 12 + 6*i
        fields.append(cell(out, k, 2))
        valid(cell(out, k+2, 4), 'recovery or turnaround')
    valid(all(fields[i] for i in (0, 8, 13)), 'unused ISA inputs')
    valid(not cell(out, 138, 4), 'missing stop')
    mode = cell(out, 142, 2)
    tail(out, 144)
    return bytes((number(fields[:8]), number(fields[8:16]), number(fields[16:]), mode))


def irq():
    seq = ['PIN OUT LOW 8', 'PIN OUT HIGH 3', 'PAYLOAD']
    for i in range(21):
        seq += ['SEND OUT MSB 2', 'PIN OUT HIGH 2' if i in (7, 15) else 'PIN OUT HIGH 4']
        if i in (7, 15):
            seq += ['NEXT', 'PAYLOAD']
    # Sample requested next mode while the stop is already asserted.
    seq += ['PIN OUT LOW 1', 'TAKE IN MSB 1', 'J1 quiet', 'DELAY 3', 'quiet:', 'HALT']
    tests = []
    for a, b, c, quiet in ((0xbf, 0xff, 0x1f, 0), (0xfb, 0x9f, 0x15, 1),
                           (0xfb, 0x9f, 0x15, 0)):
        tests.append(dict(tx=bytes((a, b, c << 3)), ticks=160, expected=bytes((a,b,c,quiet)),
                          input=[] if quiet else [(120,0),(148,1)], rx=bytes((0,0,quiet)),
                          damage=('out', 136)))
    add('SERIRQ 21-slot cycle', 'Chipset sideband',
        'https://www.intel.co.uk/content/dam/www/public/us/en/documents/datasheets/core-m-processor-platform-i-o-datasheet.pdf#page=154',
        'OUT synthesizes the resolved bus on an implicit 24 MHz grid from continuous start through 21 sample/recover/turnaround slots, with IN selecting quiet or continuous stop, excluding actual tri-state handoffs and interrupt handling.',
        48, seq, irq_read, tests)


# Lenz XpressNet, sections 2.1 and 2.2. IN is a full station call at t=16.
def express_read(out, clk, aux):
    if 0 not in out:
        return b''
    k = out.index(0)
    valid(192 <= k < 272, 'outside transmission window')
    packet = []
    while k < len(out) and not out[k]:
        valid(not cell(out, k, 16), 'start')
        packet.append(number(cell(out, k+j*16, 16) for j in range(8, 0, -1)))
        valid(not cell(out, k+144, 16) and cell(out, k+160, 16), 'mark or stop')
        k += 176
    tail(out, k)
    valid(len(packet) == 2 + (packet[0] & 15), 'length')
    check = 0
    for byte in packet:
        check ^= byte
    valid(check == 0 and (packet[:1] == [0x20] or packet[:2] in ([0x21,0x24],[0x21,0x21])),
          'request or check byte')
    return bytes(packet)


def express():
    seq = ['WAIT IN LOW 1', 'DELAY 23'] + ['TAKE IN LSB 16']*8
    seq += ['TEST IN HIGH 16', 'TEST IN HIGH 16', 'X_RX', 'XORI 65', 'JXZ poll',
            'XORI 192', 'JXZ acknowledge', 'HALT', 'acknowledge:', 'BYTE 32',
            'CALL write', 'DELAY 2', 'BYTE 32', 'CALL write', 'HALT', 'poll:', 'BYTE 33',
            'CALL write', 'X_PAYLOAD', 'XORI 33', 'PAYLOAD', 'CALL write', 'DELAY 2',
            'TX_X', 'CALL write', 'HALT', 'write:', 'PIN OUT LOW 16']
    # 9 clocks plus return, three setup ticks and call.
    seq += ['SEND OUT LSB 16']*8 + ['PIN OUT LOW 16', 'PIN OUT HIGH 9', 'RET']
    tests = []
    for call, req, expected in ((0x41,0x21,'212100'), (0x41,0x24,'212405'),
                                (0x81,0x24,'2020'), (0x42,0x24,'')):
        bits = [0] + [(call >> j)&1 for j in range(8)] + [1,1]
        tests.append(dict(tx=bytes((req,)), input=edges(16,bits,16), rx=bytes((call,)),
                          ticks=784, expected=bytes.fromhex(expected), damage=('out', 351)))
    add('XpressNet poll and acknowledgement', 'Model railway',
        'https://www.bsmj.se/wp-content/uploads/2016/02/xpressnet.pdf#page=20',
        'At 62.5 kbit/s the lane reads a marked nine-bit call on IN for address 1 and emits an XOR-checked version or status request, ACK or silence on OUT, excluding station replies and the RS-485 driver.',
        1, seq, express_read, tests)


sgpio()
irq()
express()


# J1708. At 1 MHz, 10 bits span 1041.667 ticks. Monitor the MID independently.
def truck_read(out, clk, aux):
    first = out.index(0)
    valid(first >= 2500, 'priority seven access delay')
    packet = []
    for start in range(first, first+3126, 1042):
        if out[start]:
            break
        # Reset baud phase at each start. Bound errors to one tick.
        sample = [cell(out, start+round(j*625/6)+1, 102) for j in range(10)]
        valid(not sample[0] and sample[9], 'J1708 framing')
        packet.append(number(sample[8:0:-1]))
    valid(packet[0] == 129 and len(packet) in (1, 3), 'MID or length')
    if len(packet) == 3:
        valid(sum(packet) % 256 == 0, 'J1708 checksum')
    tail(out, first + len(packet)*1042)
    return bytes(packet)


def truck():
    # Idle from k=0. 250 repetitions of 8+2 clocks, last loop falls through.
    seq = ['DELAY 2', 'idle:'] + ['TEST IN HIGH 10']*24
    seq += ['TEST IN HIGH 8', 'LOOP 10 idle', 'BYTE 129',
           'TEST IN HIGH 1', 'PIN OUT LOW 104']
    for i in range(8):
        seq += ['SEND OUT LSB 54', f'TAKE IN LSB {51 if i in (2, 7) else 50}']
    seq += ['PIN OUT HIGH 99', 'X_RX', 'XORI 129', 'JXZ won', 'HALT', 'won:',
            'PAYLOAD', 'PIN OUT LOW 104']
    widths = [104,104,105,104,104,104,104,105]
    seq += [f'SEND OUT LSB {w}' for w in widths]
    seq += ['PIN OUT HIGH 100', 'X_PAYLOAD', 'XORI 255', 'ADDI 128', 'TX_X',
            'PIN OUT LOW 104']
    seq += [f'SEND OUT LSB {w}' for w in widths] + ['PIN OUT HIGH 104', 'HALT']
    tests = []
    for data, mid in ((0x61, 129), (0xf0, 129), (0xf0, 128)):
        echo = [0] + [(mid >> i)&1 for i in range(8)] + [1]
        # Only the echo of the contested character is supplied.
        stimulus = [(2503+round(k*625/6), b) for k,b in enumerate(echo)
                    if b != (echo[k-1] if k else 1)]
        packet = bytes([129, data, (-129-data) % 256]) if mid == 129 else bytes([129])
        tests.append(dict(tx=bytes([data]), input=stimulus, rx=bytes([mid]), ticks=6800,
                          expected=packet, damage=('out', 3489)))
    add('SAE J1708 MID arbitration', 'Shared vehicle link',
        'https://ww1.microchip.com/downloads/en/AppNotes/01230A.pdf#page=3',
        'At nominal 9600 baud after priority-seven idle checks OUT sends MID 129, reads its echo on IN and either yields or adds one synthetic data byte and a computed checksum, without retries, J1587 semantics or transceiver.',
        1, seq, truck_read, tests)


# PJDL v5 mode 3 and PJON v4 local message. Both physical levels are inverted.
def pjdl_read(out, clk, aux):
    p = out.index(0)
    valid(p >= 330, 'medium idle')
    valid(not cell(out, p, 140), 'preamble')
    p += 140
    packet = []
    for i in range(9):
        valid(not cell(out, p, 70) and cell(out, p+70, 28), 'sync pad')
        p += 98
        if i >= 3:
            packet.append(number(1-cell(out, p+28*j, 28) for j in range(7,-1,-1)))
            p += 224
    tail(out, p)
    valid(packet[:3] == [12,0,6], 'local metadata')
    # Independently divide the received LSB-first bit stream, including both CRCs.
    r = 0
    for i, byte in enumerate(packet):
        r ^= byte
        for j in range(8):
            r = (r >> 1) ^ (0x97 if r&1 else 0)
        if i in (3, 5):
            valid(r == 0, 'CRC8')
    return bytes(packet[4:5])


def pjdl():
    seq = ['RESET_CODEC', 'LDX 233', 'POLY_HI_X', 'idle:', 'TEST IN HIGH 8',
           'TEST IN HIGH 8', 'TEST IN HIGH 8', 'TEST IN HIGH 8', 'LOOP 10 idle', 'PIN OUT LOW 140']
    pad = ['PIN OUT LOW 70', 'PIN OUT HIGH 28']
    seq += pad*3
    # Send inverted levels but feed original bits into CRC. MSB register is
    # bit-reversed, hence the reflected 0x97 taps become 0xe9 in this lane.
    for value in (12, 0, 6, 'crc', 'data', 'crc'):
        if value == 'crc':
            seq += ['PIN OUT LOW 70', 'PIN OUT HIGH 23', 'X_CRC_HI', 'XORI 255', 'TX_X',
                    'LDX 0', 'CRC_HI_X']
            seq += ['SEND OUT MSB 28']*8
        else:
            load = 'X_PAYLOAD' if value == 'data' else f'LDX {value}'
            seq += ['PIN OUT LOW 70', 'PIN OUT HIGH 22', load, 'XORI 255', 'TX_X',
                    'XORI 255', 'CALL send']
            # The header CRC is its own zero-residue terminator.
    seq += ['HALT', 'send:']
    for j in range(8):
        seq += [f'SEND OUT LSB {25 if j == 7 else 27}', f'CRCP {j}']
    seq += ['RET']
    tests = [dict(tx=bytes([d]), expected=bytes([d]), ticks=2800, damage=('out', 558))
             for d in (0x40,0x83)]
    add('PJDL padded PJON local packet', 'Single-wire network',
        'https://github.com/gioblu/PJON/blob/master/src/strategies/SoftwareBitBang/specification/PJDL-specification-v5.0.md',
        'Inverted OUT sends a mode-3 PJDL preamble, three pads and six PJON bytes with two on-lane CRCs after sampled idle on inverted IN, omitting contention recovery and optional response.',
        1, seq, pjdl_read, tests)


truck()
pjdl()


# eBUS V1.3.1. The fixed prefix is a private synthetic broadcast. One variable byte.
def ebus_read(out, clk, aux):
    p = out.index(0)
    valid(4200 <= p < 4600, 'SYN turnaround')
    raw = []
    while p < len(out) and not out[p]:
        bits = [cell(out, p+j*417, 417) for j in range(10)]
        valid(not bits[0] and bits[9], 'symbol framing')
        raw.append(number(bits[8:0:-1]))
        p += 4170
        if 0 not in out[p:]:
            break
        q = out.index(0, p)
        valid(q-p < 100, 'excessive symbol gap')
        p = q
    tail(out, p)
    valid(raw[-1] == 170 and 170 not in raw[:-1], 'SYN delimiter')
    plain = []
    starts = []
    i = 0
    while i < len(raw)-1:
        starts.append(i)
        v = raw[i]
        i += 1
        if v == 169:
            valid(raw[i] in (0,1), 'escape')
            v += raw[i]
            i += 1
        plain.append(v)
    valid(len(plain) == 7 and plain[:5] == [49,254,242,64,1], 'header or logical size')
    # Divide the expanded pre-CRC bytes by x^8+x^7+x^4+x^3+x+1, without augmentation.
    w = int.from_bytes(bytes(raw[:starts[-1]]), 'big')
    while w > 255:
        w ^= 0x19b << (w.bit_length()-9)
    valid(w == plain[-1], 'eBUS check')
    return bytes(plain[5:6])


def ebus():
    seq = ['WAIT IN LOW 2', 'DELAY 208']
    for bit in '0010101011':  # start, AA LSB first, stop
        seq += ['TEST IN ' + ('HIGH' if bit == '1' else 'LOW') + ' 200', 'DELAY 217']
    seq += ['RESET_CODEC', 'LDX 155', 'POLY_HI_X']
    # PrevCRC * x^8 reduced by CRCP with X zero. XOR each wire octet afterward.
    for v in (49,254,242,64,1):
        seq += [f'BYTE {v}', f'LDX {v}', 'CALL symbol']
    seq += ['X_PAYLOAD', 'XORI 169', 'JXZ esc0', 'XORI 3', 'JXZ esc1',
            'PAYLOAD', 'X_PAYLOAD', 'CALL symbol', 'JMP check',
            'esc0:', 'BYTE 169', 'LDX 169', 'CALL symbol', 'BYTE 0', 'LDX 0',
            'CALL symbol', 'JMP check',
            'esc1:', 'BYTE 169', 'LDX 169', 'CALL symbol', 'BYTE 1', 'LDX 1',
            'CALL symbol', 'check:']
    # Escaping also applies to the final check byte itself.
    seq += ['X_CRC_HI', 'TX_X', 'XORI 169', 'JXZ crc0', 'XORI 3', 'JXZ crc1',
            'CALL symbol', 'JMP sync', 'crc0:', 'BYTE 169', 'CALL symbol',
            'BYTE 0', 'CALL symbol', 'JMP sync', 'crc1:', 'BYTE 169', 'CALL symbol',
            'BYTE 1', 'CALL symbol', 'sync:', 'BYTE 170', 'CALL symbol',
            'LDX 0', 'RX_X', 'HALT', 'symbol:', 'PIN OUT LOW 200', 'RX_X', 'LDX 0']
    seq += [f'CRCP {j}' for j in range(8)] + ['X_CRC_HI', 'X_XOR_RX', 'CRC_HI_X', 'DELAY 204']
    seq += ['SEND OUT LSB 200', 'DELAY 217']*8 + ['PIN OUT HIGH 200', 'DELAY 215', 'RET']
    tests = []
    for d in (0x42, 0xa9, 0xaa, 0x64, 0x67):
        tests.append(dict(tx=bytes([d]), input=edges(32,[0, *[(0xaa >> k) & 1 for k in range(8)], 1],417),
                          ticks=43500, expected=bytes([d]), damage=('out', 4662)))
    add('eBUS escaped broadcast', 'Building control bus',
        'https://adapter.ebusd.eu/Spec_Prot_12_V1_3_1.pdf#page=8',
        'After a SYN on IN, OUT sends an eBUS broadcast with 417 µs bits, expanding reserved bytes on the lane and checking the expanded stream by CRC before final SYN, assuming uncontested access and a private message type.',
        1, seq, ebus_read, tests)


# IEBus structure with measured AVC-LAN pulse conventions. Active drive reads LOW.
def avc_read(out, clk, aux):
    valid(not cell(out, 0, 165) and cell(out, 165, 30), 'AVC start')
    bits = []
    for p in range(195, 2355, 40):
        if out[p]:
            break
        valid(not cell(out, p, 20) and cell(out, p+33, 7), 'dominant or stop')
        bits.append(cell(out, p+20, 13))
    tail(out, 195 + len(bits)*40)
    valid(len(bits) in (28,34,44,54) and bits[0] == 1, 'early release')
    values = []
    for start, width in ((1,12), (14,12), (28,4), (34,8), (44,8)):
        if start >= len(bits):
            break
        group = bits[start:start+width+1]
        valid(sum(group) % 2 == 0, 'even parity')
        if start != 1:
            valid(bits[start+width+1] == 1, 'master drove ACK')
        values.append(number(group[:-1]))
    valid(values[:4] == [0x110,0x440,15,1][:len(values)], 'write fields')
    return bytes(values[4:])


def avc():
    seq = ['PIN OUT LOW 165', 'PIN OUT HIGH 25', 'RESET_CODEC', 'LDX 128',
           'POLY_HI_X', 'X_PAYLOAD', 'TX_X', 'PIN OUT LOW 20', 'PIN OUT HIGH 20']
    for v, width in ((0x110,12), (0x440,12), (15,4), (1,8)):
        field = f'{v:0{width}b}'
        for b in field+str(field.count('1')%2):
            seq += ['PIN OUT LOW 20', 'PIN OUT HIGH 20'] if b == '1' else [
                    'PIN OUT LOW 33', 'PIN OUT HIGH 7']
        if v != 0x110:
            seq += ['PIN OUT LOW 20', 'PIN OUT HIGH 8', 'TAKE IN MSB 11', 'J1 failed']
    # A degree-one check, left-justified, accumulates even parity during transmission.
    for j in reversed(range(8)):
        seq += ['PIN OUT LOW 20', 'SEND OUT MSB 12', f'CRCP {j}', 'PIN OUT HIGH 7']
    seq[-1:] = ['PIN OUT HIGH 5', 'X_CRC_HI', 'TX_X']
    seq += ['PIN OUT LOW 20', 'SEND OUT MSB 13', 'PIN OUT HIGH 7',
            'PIN OUT LOW 20', 'PIN OUT HIGH 8', 'TAKE IN MSB 12', 'failed:', 'HALT']
    tests = []
    for data, count in ((0x5a,4), (0x07,4), (0x07,0), (0x5a,2)):
        ack = []
        for slot in (27,33,43,53)[:count]:
            k = 195 + slot*40
            ack += [(k+18,0),(k+33,1)]
        tests.append(dict(tx=bytes([data]), input=ack, rx=bytes([int(count!=4)]),
                          ticks=2450, expected=bytes([data]) if count==4 else b'',
                          damage=('out', 209)))
    add('AVC-LAN IEBus write', 'Automotive equipment bus',
        'https://geier99.de/wiki/lib/exe/fetch.php?media=avc-lan%3Atoyota_corolla_mp3_project.pdf#page=2',
        'Using 40 µs AVC-LAN pulses on active-low OUT the lane sends an addressed one-byte write, computes data parity and stops on missing ACK extension on IN, excluding arbitration, retry, upper layers and analog drive.',
        1, seq, avc_read, tests)


ebus()
avc()


# ISO CAN FD base frame. Hardware supports the two admitted stuffing patterns.
def fd_host(data):
    """Form just the 17-bit host check value, also guarding the firmware subset."""
    bits = '0001001000110010100001' + f'{data:08b}'
    stream = ''
    insertions = []
    for i, b in enumerate(bits):
        if stream.endswith(('00000','11111')):
            insertions.append(i)
            stream += '1' if stream[-1] == '0' else '0'
        stream += b
    valid(insertions in ([], [26]) and not stream.endswith(('00000','11111')),
          'unsupported stuffing pattern')
    r = 1 << 16
    for b in stream + ('0011' if insertions else '0000'):
        tap = int(b) ^ (r >> 16)
        r = ((r << 1) & 0x1ffff) ^ (0x1685b if tap else 0)
    return bytes([data]) + (r << 7).to_bytes(3, 'big'), len(insertions)


def fd_read(out, clk, aux):
    # Receiver parses the actual run lengths, including insertions.
    p, run, previous = 0, 0, None
    covered, logical = [], []
    while len(logical) < 30:
        dt = 32 if len(logical) < 16 else 26 if len(logical) == 16 else 8
        v = cell(out, p, dt)
        covered.append(v)
        p += dt
        if run == 5:
            valid(v != previous, 'stuff bit')
        else:
            logical.append(v)
        run = run+1 if v == previous else 1
        previous = v
    valid(number(logical[:12]) == 0x123 and number(logical[12:22]) == 0b0010100001,
          'base identifier or control')
    count = (len(covered) - len(logical)) % 8
    block = []
    for j in range(21):
        if j % 4 == 0:
            valid(cell(out,p,8) != previous, 'fixed stuff')
            p += 8
        previous = cell(out,p,8)
        block.append(previous)
        p += 8
    g = number(block[:3])
    valid((g ^ (g >> 1) ^ (g >> 2)) == count and sum(block[:4])%2 == 0,
          'Gray count or parity')
    raw = covered + block
    w = number(raw) ^ (1 << (len(raw)-1))
    while w.bit_length() >= 18:
        w ^= 0x3685b << (w.bit_length()-18)
    valid(not w, 'CRC17 residue')
    valid(cell(out,p,14+32), 'CRC delimiter and transmitter ACK slot')
    p += 46
    error = 1-out[p]
    if error:
        valid(not cell(out,p,192), 'active error flag')
        p += 192
    valid(len(out)-p >= 352, 'delimiter and intermission')
    tail(out,p)
    return bytes((number(logical[-8:]),error))


def fd():
    def pin(level, n):
        return 'PIN OUT ' + ('HIGH' if level else 'LOW') + f' {n}'

    def group(name, mask, advance):
        # Insert the complement of the previous data/CRC bit, keeping the
        # branch latency constant. Optionally refill TX during this cell.
        k = 4 if advance else 6
        ops = ['SEND OUT MSB 8']*3 + [
            'SEND OUT MSB 4', 'X_PAYLOAD', f'ANDI {mask}', f'JXZ positive{name}',
            'DELAY 1', pin(0,k), f'JMP ready{name}',
            f'positive{name}:', pin(1,k), 'DELAY 2', f'ready{name}:']
        if advance:
            ops += ['NEXT', 'PAYLOAD']
        return ops

    # 75% sampling at both rates. BRS width 24+2, CRC delimiter width 6+8.
    seq = [pin(int(b), 32) for b in '0001001000110010'] + [pin(1,26), pin(0,32),
           pin(1,7), 'PAYLOAD'] + ['SEND OUT MSB 8']*3
    seq += ['SEND OUT MSB 3', 'X_PAYLOAD', 'ANDI 240', 'XORI 240', 'JXZ insert',
            'DELAY 1'] + group('plain',1,False)
    seq += [pin(0,32), pin(1,4), 'JMP crc', 'insert:', pin(0,8)]
    seq += group('extra',1,False) + [pin(0,16), pin(1,16), pin(0,6), 'crc:', 'NEXT', 'PAYLOAD']
    for i in range(4):
        seq += group(str(i),16 if i%2 == 0 else 1, i%2 == 1)
    seq += ['SEND OUT MSB 8', pin(1,40), 'TAKE IN MSB 4', 'J1 error',
            'DELAY 353', 'HALT', 'error:', pin(0,192), pin(1,1), 'DELAY 351', 'HALT']
    tests = []
    for data, missed in ((0x55,False),(0xf2,False),(0xf2,True),(0xfb,False)):
        tx, insertions = fd_host(data)
        ack = 872 + 8*insertions
        tests.append(dict(tx=tx, input=[] if missed else [(ack,0),(ack+32,1)],
                          ticks=1500, rx=bytes((0,0,0,int(missed))),
                          expected=bytes((data,int(missed))), damage=('out', 646+8*insertions)))
    add('ISO CAN FD rate-switched base frame', 'Shared vehicle link',
        'https://can-cia.org/fileadmin/cia/documents/publications/cnlm/previous_issues/15-1_cnlm.pdf#page=10',
        'OUT changes from 500 kbit/s to 2 Mbit/s and back with two admitted stuffing patterns, fixed CRC-field stuffing, host CRC17 and an active error flag on missing IN acknowledgement, without arbitration, retry or error confinement.',
        16, seq, fd_read, tests)


fd()
