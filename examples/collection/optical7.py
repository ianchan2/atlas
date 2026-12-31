"""Select a queued key on UI3 and drive its active-low envelope at 1 MHz.

The second lane reads the function from the pin alone. The Python decoders
also check framing, exact integer timings and fixed fields for each profile.
Positive durations denote marks (low), negative durations spaces (high).
"""

SOURCE = 'https://hifi-remote.com/wiki/index.php/DecodeIR'


def delay(n):
    if n < 0:
        raise ValueError('negative timing budget')
    return ['DELAY 4096'] * (n // 4096) + ([f'DELAY {n % 4096}'] if n % 4096 else [])


def pin(us, debit):
    active = abs(us) - debit
    if active <= 0:
        raise ValueError('symbol shorter than control path')
    head = min(256, active)
    state = 'LOW' if us > 0 else 'HIGH'
    return [f'PIN OUT {state} {head}', *delay(active - head)]


def assemble(parts, spec):
    """Emit fixed spans and dispatch variable bits from the selected byte in RX."""
    # JMP at entry costs two clocks. Sample at tick 4, join at tick 10.
    main = ['start:', 'DELAY 2', 'TAKE IN MSB 1', 'J1 second',
            'X_PAYLOAD', 'NEXT', 'JMP chosen',
            'second:', 'NEXT', 'X_PAYLOAD', 'DELAY 1', 'chosen:', 'RX_X']
    # X_RX, ANDI, CALL and balanced JXZ cost six ticks. In the absence
    # of a preceding span pay these up front. The first mark starts at t=17.
    if isinstance(parts[0], int):
        main.append('DELAY 6')
    used = set()
    for i, item in enumerate(parts):
        bill = 6 if i + 1 < len(parts) and isinstance(parts[i + 1], tuple) else 0
        if isinstance(item, int):
            main += pin(item, bill)
        else:
            bit, inv = item
            label = f's{int(inv)}d{bill}'
            main += ['X_RX', f'ANDI {1 << bit}', 'CALL ' + label]
            used.add((label, inv, bill))

    lines = ['JMP start']
    for label, inv, bill in sorted(used):
        lines += [label + ':', 'JXZ ' + label + 'z', 'DELAY 1']
        for value in (1, 0):
            if not value:
                lines += [label + 'z:']
            a, b = spec[value ^ inv]
            # RET itself holds the last level for two clocks.
            lines += pin(a, 0) + pin(b, bill + 2) + ['RET']
    return '\n'.join(lines + main + ['HALT'])


def word(n, msb=False, inv=False):
    return [(k, inv) for k in (reversed(range(n)) if msb else range(n))]


def fixed(value, bits, alphabet, msb=False):
    return [v for k, _ in word(bits, msb) for v in alphabet[value >> k & 1]]


def need(ok):
    if not ok:
        raise ValueError('invalid infrared envelope')


class Eye:
    """Read a pin capture independently of the firmware, TX and selector."""
    def __init__(self, out):
        self.buf = out
        self.start = self.i = out.index(0)
        need(out.count(1, 0, self.i) == self.i)

    def spans(self, *periods):
        for t in periods:
            j = self.i + abs(t)
            need(self.buf.count(int(t < 0), self.i, j) == abs(t))
            self.i = j

    def distance(self, n, mark, zero, one, msb=False):
        value = 0
        for k in range(n):
            self.spans(mark)
            # Require the next falling edge, even for the last data bit.
            gap = self.buf.index(0, self.i) - self.i
            need(gap in (zero, one))
            self.spans(-gap)
            value |= int(gap == one) << (n - k - 1 if msb else k)
        return value

    def biphase(self, n, half, msb=True):
        value = 0
        for k in range(n):
            need(self.i < len(self.buf))
            first = self.buf[self.i]
            width = half if first == 0 else -half
            self.spans(width, -width)
            value |= (1 - first) << (n - k - 1 if msb else k)
        return value

    def end(self, data, extent=0):
        need(len(self.buf) - self.start >= extent)
        need(self.i < len(self.buf) and self.buf.count(1, self.i) == len(self.buf) - self.i)
        return bytes([data])


def receive_distance(n, mark, short, long, skip=0, msb=False, invert=False):
    """Measure each space from the preceding rising edge, in either bit order."""
    seq = ['WAIT IN LOW 4']
    if skip:
        seq += delay(skip - 1) + ['TEST IN LOW 1']
    # Sample inside the following mark for a short gap, still high for
    # a long one. WAIT LOW succeeds immediately or waits for the late mark.
    # WAIT HIGH then re-locks at its end, regardless of the previous bit.
    offset = short + mark // 2
    high = (mark + 63) // 64
    low = (long - offset + 63) // 64
    order = 'MSB' if msb else 'LSB'
    seq += ['pulse:', f'WAIT IN HIGH {high}', *delay(offset - 1),
            f'TAKE IN {order} 1', f'WAIT IN LOW {low}', f'LOOP {n} pulse']
    if not msb:
        # Shift in zeros from the following mark. Even the 10-tick Barco
        # stop has ticks 8 and 9 free on the short path.
        seq += ['TAKE IN LSB 1'] * (8 - n)
    seq.append(f'WAIT IN HIGH {high}')
    if invert:
        seq += ['X_RX', f'XORI {(1 << n) - 1}', 'RX_X']
    return '\n'.join(seq + ['HALT'])


def fixed_samples(first, stride, n, msb=True, invert=False):
    """Sample on a fixed grid relative to the first falling edge."""
    order = 'MSB' if msb else 'LSB'
    code = ['WAIT IN LOW 4', *delay(first - 1)]
    for i in range(n):
        code.append(f'TAKE IN {order} 1')
        if i + 1 < n:
            code += delay(stride - 1)
    if invert:
        code += ['X_RX', 'XORI 255', 'RX_X']
    return '\n'.join(code + ['HALT'])


def case(name, detail, limit, keys, body, alphabet, read, listen, field, anchor, damage):
    trials = []
    for select, code in enumerate(keys):
        # Both trials queue identical bytes. Change the select line after
        # TAKE as well, so the selected value must survive later activity.
        stimulus = [(7, 0), (12, 1)] if select else [(0, 0), (7, 1)]
        trials.append(dict(tx=bytes(keys), ticks=limit, input=stimulus,
                           expected=bytes([code]), rx=bytes([select, code]),
                           damage=('out', 17 + damage)))
    return dict(name=name, family='Optical controls', clock=1, asm=assemble(body, alphabet),
                scope='At 1 MHz a live input selects one of two queued keys for ' + detail +
                      ' on an active-low pin, without optical hardware, carrier or held-key repeats.',
                trials=trials, url=SOURCE + '#' + anchor, decode=read, listener=listen,
                listen_expect=lambda t: t['expected'],
                listen_scope=field + ' The pin decoder checks the remaining framing.')


def canal(out, clk, aux):
    e = Eye(out)
    need(e.biphase(16, 250) == 0x9564)
    return e.end(e.biphase(7, 250))


def blau(out, clk, aux):
    e = Eye(out)
    e.spans(528, -2640)
    need(e.biphase(10, 528) == 1023)
    e.spans(-20592, 528, -2640)
    need(e.biphase(1, 528) == 1)
    value = e.biphase(7, 528, msb=False)
    need(e.biphase(2, 528, msb=False) == 2)
    return e.end(value)


def elan(out, clk, aux):
    e = Eye(out)
    e.spans(1194, -796)
    need(e.distance(16, 398, 398, 796, True) == 0x56a9)
    e.spans(796, -796)
    v = e.distance(16, 398, 398, 796, True)
    need((v >> 8) ^ (v & 255) == 255)
    e.spans(398)
    return e.end(v >> 8, 50000)


def barco(out, clk, aux):
    e = Eye(out)
    e.spans(10, -250)
    need(e.distance(5, 10, 50, 150) == 13)
    v = e.distance(6, 10, 50, 150)
    e.spans(10, -250, 10)
    return e.end(v)


def proton(out, clk, aux):
    e = Eye(out)
    e.spans(8000, -4000)
    need(e.distance(8, 500, 500, 1500) == 0x39)
    e.spans(500, -4000)
    v = e.distance(8, 500, 500, 1500)
    e.spans(500)
    return e.end(v, 63000)


def viewstar(out, clk, aux):
    e = Eye(out)
    v = e.distance(5, 337, 2696, 1685)
    e.spans(337, -5729)
    return e.end(v)


def f12(out, clk, aux):
    e = Eye(out)
    frames = []
    for idx in range(2):
        if idx:
            e.spans(-14348)
        data = 0
        for i in range(13):
            mark = e.buf.index(1, e.i) - e.i
            need(mark in (422, 1266))
            e.spans(mark, mark - 1688)
            data |= int(mark == 1266) << i
        need(data & 127 == 0x15)
        frames.append(data >> 7)
    need(frames[0] == frames[1] and frames[0].bit_count() == 1)
    return e.end(frames[0])


def rg(out, clk, aux):
    e = Eye(out)
    e.spans(5000, -3000)
    v = e.distance(16, 1000, 1000, 3000, True)
    need(v & 1023 == 0x124)
    e.spans(1000)
    return e.end(v >> 10)


def thomson(out, clk, aux):
    e = Eye(out)
    need(e.distance(6, 500, 2000, 4500) == 0x16)
    v = e.distance(6, 500, 2000, 4500)
    e.spans(500)
    return e.end(v)


def cases():
    m = ((-250, 250), (250, -250))
    yield case('CanalSat initial key', 'the 23 biphase bits of an initial frame with T clear',
               12000, (0x15, 0x6a), fixed(0x9564, 16, m, True) + word(7, True), m, canal,
               fixed_samples(16 * 500 + 375, 500, 7),
               'Sample the second half of each of seven MSB-first function bits.',
               'CanalSat', 14 * 500 + 125)

    m = ((-528, 528), (528, -528))
    lead = [528, -2640]
    # DecodeIR supplies no msb flag. D=2 transmits 0 then 1, so its
    # first bit ends low and provides the eighth (zero) sample in RX.
    yield case('Blaupunkt two-word key', 'ten leading ones followed by a command and device 2, both LSB first',
               49000, (0x22, 0x4e),
               lead + fixed(1023, 10, m) + [-20592] + lead + [528, -528] + word(7) + fixed(2, 2, m),
               m, blau, fixed_samples(73 * 528 + 792, 1056, 8, msb=False),
               'Read the seven function bits and the low zero bit of device 2 in the second word.',
               'Blaupunkt', 65 * 528 + 264)

    m = ((398, -398), (398, -796))
    header = [1194, -796] + fixed(0x56a9, 16, m, True) + [796, -796]
    yield case('Elan complemented fields', 'an address and function with their complements over a 50 ms extent',
               50100, (0x4d, 0x96), header + word(8, True) + word(8, True, True) + [398],
               m, elan, receive_distance(8, 398, 398, 796, 49 * 398, msb=True),
               'Recover the MSB-first function after the fixed address pair and separator.',
               'Elan', 45 * 398 + 398)

    m = ((10, -50), (10, -150))
    yield case('Barco unmodulated key', 'a baseband address and command ending in two 10 µs stop marks',
               2650, (0x32, 0x0d), [10, -250] + fixed(13, 5, m) + word(6) + [10, -250, 10],
               m, barco, receive_distance(6, 10, 50, 150, 860),
               'Read six LSB-first function bits and zero-extend them during the first stop mark.',
               'Barco', 860 + 5)

    m = ((500, -500), (500, -1500))
    yield case('Proton address separator', 'a 63 ms extent with a second 4 ms gap after address 39h',
               63100, (0x6a, 0x95), [8000, -4000] + fixed(0x39, 8, m) + [500, -4000] + word(8) + [500],
               m, proton, receive_distance(8, 500, 500, 1500, 28500),
               'Recover the eight LSB-first function bits after the address separator.',
               'Proton', 24000 + 250)

    m = ((337, -2696), (337, -1685))
    yield case('Viewstar five-bit key', 'five bits with shorter spaces for ones and a 17-unit final space',
               23000, (0x0d, 0x13), word(5) + [337, -5729],
               m, viewstar, receive_distance(5, 337, 1685, 2696, invert=True),
               'Invert the five LSB-first gap samples after shifting in zeros from the stop mark.',
               'Viewstar', 36 * 337 + 168)

    m = ((422, -1266), (1266, -422))
    frame = fixed(0x15, 7, m) + word(6)
    # Two extra midpoint samples in the inter-copy space are high. Invert
    # the byte to restore the six function bits and clear the top two.
    yield case('Toshiba F12 paired key', 'two A=1 words with one function bit set and a 34-unit gap',
               60000, (1, 32), frame + [-14348] + frame, m, f12,
               fixed_samples(7 * 1688 + 844, 1688, 8, msb=False, invert=True),
               'Slice the first copy at cell midpoints and invert the six-bit field with its padding.',
               'F12', 86 * 422 + 211)

    m = ((1000, -1000), (1000, -3000))
    yield case('G.I.RG address frame', 'a six-bit function followed by subdevice, address and stop mark',
               64000, (0x36, 0x09), [5000, -3000] + word(6, True) + fixed(0x124, 10, m, True) + [1000],
               m, rg, receive_distance(6, 1000, 1000, 3000, 8000, msb=True),
               'Read the six MSB-first function bits directly after the leader.',
               'G.I.RG', 8500)

    m = ((500, -2000), (500, -4500))
    yield case('Thomson toggle frame', 'the legacy T=1 header, six function bits and stop mark',
               64000, (0x1a, 0x2d), fixed(0x16, 6, m) + word(6) + [500],
               m, thomson, receive_distance(6, 500, 2000, 4500, 22500),
               'Read six LSB-first function bits after four address bits, T and the extra device bit.',
               'Thomson', 15000 + 250)


CASES = list(cases())
