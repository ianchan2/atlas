"""Pulse links on one lane. Timings use ideal clocks and digital edges only.

OUT idles high. For a positive pulse at an idle-low receiver we label the
external inversion explicitly. Open-drain examples use separate digital
sink intent (OUT low) and peer sense (IN), without analog bus resolution.
The host supplies any check digits. Receivers verify them from the wire.
"""


CASES = []


def _case(name, family, mhz, url, scope, program, decode, *trials):
    CASES.append(dict(name=name, family=family, clock=mhz, url=url, scope=scope,
                      asm='\n'.join(program + ['HALT']), decode=decode, trials=list(trials)))


def _trial(data, ticks, damage, decoded=None, **extra):
    b = bytes.fromhex(data)
    return dict(tx=b, expected=b if decoded is None else bytes.fromhex(decoded),
                ticks=ticks, damage=('out', damage), **extra)


def _check(condition, reason):
    if not condition:
        raise ValueError(reason)


def _pulses(out, count=None):
    """Find all complete low pulses and their falling-edge intervals."""
    _check(out[0] and out[-1], 'missing idle')
    changes = [k for k in range(1, len(out)) if out[k] != out[k-1]]
    falls, rises = changes[::2], changes[1::2]
    _check(falls and len(falls) == len(rises), 'incomplete waveform')
    if count is not None:
        _check(len(falls) == count, 'pulse count')
    widths = [b-a for a, b in zip(falls, rises)]
    periods = [b-a for a, b in zip(falls, falls[1:])]
    return falls, widths, periods


def _pack(bits, lsb=False):
    _check(len(bits) % 8 == 0, 'byte length')
    return bytes(sum(v << (j if lsb else 7-j) for j, v in enumerate(bits[k:k+8]))
                 for k in range(0, len(bits), 8))


def _class(width, zero, one):
    if zero[0] <= width <= zero[1]:
        return 0
    if one[0] <= width <= one[1]:
        return 1
    raise ValueError(f'invalid symbol width {width}')


# The variable middle part of each cell comes directly from the TX register.
# Invert the queued byte because OUT is low during a physical HIGH.
def _positive_bits(short, long, cell, gap):
    lines = [f'DELAY {gap}', 'load:', 'X_PAYLOAD', 'XORI 255', 'TX_X']
    for j in range(8):
        # NEXT, redirect and reload use seven ticks of the last low.
        tail = cell-long-(7 if j == 7 else 0)
        lines += [f'PIN OUT LOW {short}', f'SEND OUT MSB {long-short}', f'PIN OUT HIGH {tail}']
    return lines + ['JLAST end', 'NEXT', 'JMP load', 'end:', f'DELAY {gap}']


def _pixel(out, clk, aux):
    falls, widths, periods = _pulses(out, 24)
    _check(falls[0] > 1200 and len(out)-falls[-1]-widths[-1] > 1200, 'reset gaps')
    bits = [_class(w, (6, 13), (16, 22)) for w in widths]
    for n, period in enumerate(periods):
        low = period-widths[n]
        _check(29 <= period <= 31 and (8 <= low <= 14 if bits[n] else 17 <= low <= 24),
               'WS2812B cell')
    green, red, blue = _pack(bits)
    return bytes([red, green, blue])


_case('WS2812B pixel', 'Lighting', 24,
      'https://cdn.sparkfun.com/datasheets/BreakoutBoards/WS2812B.pdf',
      'Inverted OUT sends one GRB pixel at 800 kbit/s with 60 µs reset gaps for the cited revision, excluding optical response and chain regeneration.',
      _positive_bits(10, 19, 30, 1440), _pixel,
      _trial('82 34 5a', 3700, 1450, '34 82 5a'),
      _trial('43 17 fa', 3700, 1488, '17 43 fa'))


def _dshot(out, clk, aux):
    _, widths, periods = _pulses(out, 16)
    _check(all(p == 40 for p in periods), 'DShot600 cell')
    raw = _pack([_class(w, (15, 15), (30, 30)) for w in widths])
    hi, lo = raw
    _check((hi >> 4) ^ (hi & 15) ^ (lo >> 4) == lo & 15, 'DShot check nibble')
    _check(not (lo & 16), 'unexpected telemetry request')
    return (int.from_bytes(raw, 'big') >> 5).to_bytes(2, 'big')


_case('DShot600 frame', 'Actuator signaling', 24,
      'https://brushlesswhoop.com/dshot-and-bidirectional-dshot/',
      'Inverted OUT transmits a synthetic 16-bit DShot600 word with check nibble and no telemetry, without an ESC or motor.',
      _positive_bits(15, 30, 40, 120), _dshot,
      _trial('0c84', 920, 128, '0064'), _trial('2828', 920, 173, '0141'))


# One byte per nibble. A zero bit takes four ticks, while a set bit adds
# exactly weight * mask ticks because an untaken branch saves a refill.
def _weighted(tag, weight, count=8, invert=False):
    lines = []
    for i in range(count):
        lines += ['X_PAYLOAD']
        if invert:
            lines.append('XORI 255')
        lines += [f'ANDI {1 << i}', f'JXZ {tag}{i}',
                  f'DELAY {weight*(1 << i)+1}', f'{tag}{i}:']
    return lines


def _sent(out, clk, aux):
    falls, widths, periods = _pulses(out, 10)
    _check(periods[0] == 336 and all(w == 30 for w in widths), 'sync or low phase')
    tick = periods[0] // 56
    _check(all(p % tick == 0 and 12*tick <= p <= 27*tick for p in periods[1:]), 'nibble')
    values = [p//tick - 12 for p in periods[1:]]
    # Recommended CRC-4, seed 5. Feed six data nibbles then four zero bits.
    crc = 5
    for nib in values[1:7] + [0]:
        for shift in range(3, -1, -1):
            crc = (crc << 1 | ((nib >> shift) & 1)) ^ (0x1d if crc & 8 else 0)
    _check(crc == values[-1], 'SENT CRC')
    return bytes(values[:7])


_case('SENT fast channel', 'Automotive sensor', 2,
      'https://ww1.microchip.com/downloads/aemDocuments/documents/OTH/ProductDocuments/ReferenceManuals/70005145b.pdf',
      'Pulled-up OUT transmits a 3 µs tick sync, status, six data nibbles and padded CRC-4 with a final boundary pulse, excluding the slow channel and continuous operation.',
      ['DELAY 12', 'PIN OUT LOW 30', 'PIN OUT HIGH 256', 'DELAY 50',
       'nibble:', 'PIN OUT LOW 30', 'PIN OUT HIGH 22'] + _weighted('v', 6, 4)
      + ['JLAST boundary', 'NEXT', 'JMP nibble', 'boundary:', 'DELAY 2', 'PIN OUT LOW 30'],
      _sent, _trial('00 01 02 03 04 05 06 02', 1740, 26, '00 01 02 03 04 05 06'),
      _trial('01 0f 0c 00 0a 08 03 04', 1740, 358, '01 0f 0c 00 0a 08 03'))


def _dht_code():
    # Host release is visible after two clocks. Respond 30 µs after release.
    lines = ['WAIT IN LOW 2', 'WAIT IN HIGH 20', 'DELAY 27',
             'PIN OUT LOW 80', 'PIN OUT HIGH 80', 'octet:']
    for i in range(7, -1, -1):
        lines += ['PIN OUT LOW 50', f'PIN OUT HIGH {22 if i else 18}', 'X_PAYLOAD',
                  f'ANDI {1 << i}', f'JXZ short{i}', 'DELAY 45', f'short{i}:']
    return lines + ['JLAST finish', 'NEXT', 'JMP octet', 'finish:', 'DELAY 2', 'PIN OUT LOW 50']


def _dht(out, clk, aux):
    falls, widths, periods = _pulses(out, 42)
    _check(20 <= falls[0]-1020 <= 200 and 75 <= widths[0] <= 85
           and 75 <= periods[0]-widths[0] <= 85, 'AM2302 response')
    _check(all(48 <= w <= 55 for w in widths[1:41]) and 45 <= widths[41] <= 55, 'low phase')
    b = _pack([_class(periods[k]-widths[k], (22, 30), (68, 75)) for k in range(1, 41)])
    _check(sum(b[:4]) % 256 == b[4], 'AM2302 checksum')
    _check(int.from_bytes(b[:2], 'big') <= 1000, 'humidity')
    return b[:4]


_case('AM2302 humidity and temperature', 'Environmental sensor', 1,
      'https://www.makerguides.com/wp-content/uploads/2019/02/DHT22-AM2302-Datasheet.pdf',
      'A 1 ms low request on IN triggers the pulled-up OUT response with 40 MSB-first bits and checksum, without modeling acquisition or repeat intervals.',
      _dht_code(), _dht,
      _trial('02 2b 00 eb 18', 6100, 1080, '02 2b 00 eb', input=[(20, 0), (1020, 1)]),
      _trial('01 e5 80 40 a6', 6100, 1230, '01 e5 80 40', input=[(20, 0), (1020, 1)]))


def _zac(out, clk, aux):
    _, widths, periods = _pulses(out, 20)
    _check(all(p == (1000 if i == 9 else 500) for i, p in enumerate(periods)), 'ZACwire stop')
    result = bytearray()
    for k in (0, 10):
        _check(widths[k] == 250, 'ZACwire start')
        bits = [_class(w, (375, 375), (125, 125)) for w in widths[k+1:k+10]]
        _check(sum(bits) % 2 == 0, 'ZACwire even parity')
        result.extend(_pack(bits[:8]))
    _check(result[0] <= 7, '11-bit temperature')
    return bytes(result)


_case('TSic 306 ZACwire', 'Temperature sensor', 4,
      'https://www.ist-ag.com/sites/default/files/downloads/TSic%20306%20SOP-8%20TO92.pdf',
      'OUT sends a two-packet 11-bit temperature at 8 kbit/s with one host-supplied even parity bit per byte, omitting conversion and power timing.',
      ['DELAY 40', 'packet:', 'PIN OUT LOW 250', 'PIN OUT HIGH 249', 'PAYLOAD',
       'bit:', 'PIN OUT LOW 125', 'SEND OUT MSB 250', 'PIN OUT HIGH 123', 'LOOP 7 bit',
       'DELAY 1', 'PIN OUT LOW 125', 'SEND OUT MSB 250', 'PIN OUT HIGH 123',
       'NEXT', 'PAYLOAD', 'PIN OUT LOW 125', 'SEND OUT LSB 250', 'PIN OUT HIGH 125',
       'JLAST end', 'NEXT', 'DELAY 496', 'JMP packet', 'end:'],
      _zac, _trial('03 00 96 00', 10700, 120, '03 96'), _trial('02 01 57 01', 10700, 620, '02 57'))


def _ds18(out, clk, aux):
    falls, widths, periods = _pulses(out, 17)
    _check(480 <= widths[0] <= 960 and periods[0]-widths[0] >= 480, 'reset or recovery')
    _check(all(60 <= p <= 120 and p-w >= 1 for p, w in zip(periods[1:], widths[1:])),
           'write slot')
    command = _pack([_class(w, (60, 120), (1, 15)) for w in widths[1:]], True)
    _check(command[0] == 0xcc and command[1] in (0xbe, 0xb4), 'unexpected read header')
    return command


_case('1-Wire DS18B20 read header', 'Thermometer interface', 1,
      'https://www.analog.com/media/en/technical-documentation/data-sheets/ds18b20.pdf',
      'Open-drain OUT resets a single-drop bus, samples a presence pulse on IN and sends Skip ROM plus a read command in 72 µs slots, stopping before data reads.',
      ['DELAY 10', 'PIN OUT LOW 250', 'DELAY 250', 'PIN OUT HIGH 70', 'TEST IN LOW 120',
       'TEST IN HIGH 1', 'DELAY 310', 'BYTE 204', 'prefix:', 'PIN OUT LOW 6',
       'SEND OUT LSB 59', 'PIN OUT HIGH 5', 'LOOP 8 prefix', 'PAYLOAD', 'command:',
       'PIN OUT LOW 6', 'SEND OUT LSB 59', 'PIN OUT HIGH 5', 'LOOP 8 command'], _ds18,
      _trial('be', 2200, 68, 'cc be', input=[(540, 0), (660, 1)]),
      _trial('b4', 2200, 1600, 'cc b4', input=[(551, 0), (686, 1)]))


def _hdq_request(address):
    # 220 µs break followed by 50 µs recovery, then an eight-bit read.
    edges = [(30, 0), (250, 1)]
    for bit in range(8):
        start = 300 + 210*bit
        edges += [(start, 0), (start+(40 if address & (1 << bit) else 120), 1)]
    return edges


def _hdq(out, clk, aux):
    falls, widths, periods = _pulses(out, 8)
    # Last command bit starts at 1,770 µs. Response time includes that bit.
    _check(190 <= falls[0]-1770 <= 320 and all(190 <= p <= 250 for p in periods),
           'response or bit period')
    return _pack([_class(w, (80, 145), (32, 50)) for w in widths], True)


_case('HDQ8 read responder', 'Gauge interface', 1,
      'https://www.ti.com/lit/an/slua408a/slua408a.pdf',
      'A fixed 210 µs host slot schedule on IN returns the sampled command to the queue and clocks an open-drain OUT response, omitting address lookup and battery behavior.',
      ['WAIT IN LOW 2', 'DELAY 200', 'TEST IN LOW 1', 'WAIT IN HIGH 3', 'address:',
       'WAIT IN LOW 3', 'DELAY 65', 'TAKE IN LSB 1', 'WAIT IN HIGH 3', 'LOOP 8 address',
       'PAYLOAD', 'DELAY 115', 'answer:', 'PIN OUT LOW 40', 'SEND OUT LSB 80',
       'PIN OUT HIGH 88', 'LOOP 8 answer'], _hdq,
      _trial('52', 3790, 2030, input=_hdq_request(2), rx=b'\x02'),
      _trial('bd', 3790, 2240, input=_hdq_request(50), rx=b'\x32'))


def _range(out, clk, aux):
    falls, widths, _ = _pulses(out, 1)
    _check(falls[0] >= 42+200, 'earlier than eight 40 kHz cycles after trigger')
    cm, rem = divmod(widths[0], 58)
    _check(not rem and 2 <= cm <= 255, 'echo out of range or off grid')
    return bytes([cm])


_case('HC-SR04 echo', 'Ultrasonic ranging', 1,
      'https://cdn.sparkfun.com/datasheets/Sensors/Proximity/HCSR04.pdf',
      'A 12 µs inverted-IN trigger yields one inverted-OUT echo of 58 µs per queued centimeter after a nominal burst delay, excluding acoustics and repeat timing.',
      ['WAIT IN LOW 1', 'WAIT IN HIGH 1', 'DELAY 200', 'X_PAYLOAD', 'PIN OUT LOW 1',
       'cm:', 'ADDI 255', 'JXZ done', 'DELAY 54', 'JMP cm', 'done:', 'DELAY 54'], _range,
      _trial('19', 1760, 299, input=[(30, 0), (42, 1)]),
      _trial('80', 7750, 6800, input=[(30, 0), (42, 1)]))


def _lmt(out, clk, aux):
    _, widths, periods = _pulses(out)
    # Frequency 82–94 kHz, duty cycle 40–60% at a 1 MHz sample rate.
    _check(all(82*p <= 1000 <= 94*p and 2*p <= 5*w <= 3*p
               for w, p in zip(widths, periods)), 'LMT01 pulse timing')
    _check(widths[-1] == 5 and 1 <= len(widths) <= 4095, 'last pulse or count')
    return len(widths).to_bytes(2, 'big')


_case('LMT01 pulse count', 'Temperature sensor', 1,
      'https://www.ti.com/lit/ds/symlink/lmt01.pdf',
      'Inverted OUT represents a comparator measuring 90.9 kHz LMT01 current pulses in groups of eight per payload unit, omitting actual conversion and analog sensing.',
      ['X_PAYLOAD', 'group:', 'train:', 'PIN OUT LOW 5', 'PIN OUT HIGH 4',
       'LOOP 7 train', 'DELAY 1', 'PIN OUT LOW 5', 'PIN OUT HIGH 2', 'ADDI 255',
       'JXZ end', 'JMP group', 'end:'], _lmt,
      _trial('96', 13300, 25, '04b0'), _trial('c8', 17700, 91, '0640'))


def _hold(level, ticks):
    pin = min(256, ticks)
    lines = [f'PIN OUT {level} {pin}']
    remaining = ticks-pin
    while remaining:
        chunk = min(4096, remaining)
        lines.append(f'DELAY {chunk}')
        remaining -= chunk
    return lines


def _scale(tag, unit, inverted=False):
    """Delay 3 + unit × payload, or 4 + unit × (255 - payload).

    The initial two-tick delay balances the skipped loop on a zero input.
    ADDI 255 decrements X modulo 256. A taken exit saves one tick.
    """
    lines = ['X_PAYLOAD']
    if inverted:
        lines.append('XORI 255')
    lines += [f'JXZ end{tag}', 'DELAY 2', f'more{tag}:']
    if unit > 4:
        lines.append(f'DELAY {unit-4}')
    return lines + ['ADDI 255', f'JXZ end{tag}', f'JMP more{tag}', f'end{tag}:']


def _servo(out, clk, aux):
    falls, widths, periods = _pulses(out, 2)
    _check(periods == [20000] and len(out)-falls[1] >= 20000, 'servo period')
    _check(widths[0] == widths[1] and 1000 <= widths[0] <= 2000, 'servo width')
    return widths[0].to_bytes(2, 'big')


_case('Hobby servo PWM', 'Actuator signaling', 1,
      'https://www.pololu.com/blog/17/servo-control-interface-in-detail',
      'Inverted OUT signals two 50 Hz frames with 1–2 ms pulses in 4 µs increments for codes 0–250, excluding any servo motion or calibration.',
      ['DELAY 40', 'frame:'] + _hold('LOW', 997) + _scale('high', 4)
      + _hold('HIGH', 17974) + _scale('low', 4, True) + ['LOOP 2 frame', 'DELAY 1'],
      _servo, _trial('32', 40060, 530, '04b0'), _trial('c8', 40060, 20350, '0708'))


def _ppm(out, clk, aux):
    falls, widths, periods = _pulses(out, 10)
    _check(all(w == 300 for w in widths), 'separator')
    _check(falls[-1]-falls[0] == 20000 and periods[-1] >= 4300, 'frame or sync gap')
    _check(all(1000 <= p <= 2000 and p % 4 == 0 for p in periods[:8]), 'channel span')
    return bytes((p-1000)//4 for p in periods[:8])


_case('Eight-channel sum PPM', 'RC signaling', 1,
      'https://github.com/fanfanlatulipe26/ESP32_ppm',
      'Inverted OUT marks eight 1–2 ms channel intervals with 300 µs pulses and an 8 ms sync interval, limited to test vectors summing to 12 ms of channel time.',
      ['DELAY 100', 'channel:'] + _hold('LOW', 300) + _hold('HIGH', 693)
      + _scale('channel', 4) + ['JLAST sync', 'NEXT', 'JMP channel', 'sync:', 'DELAY 2']
      + _hold('LOW', 300) + _hold('HIGH', 7700) + _hold('LOW', 300), _ppm,
      _trial('00 fa 64 96 32 c8 50 aa', 20500, 241),
      _trial('fa 64 0a 50 00 96 f0 aa', 20500, 20130))


def _angle(out, clk, aux):
    falls, widths, _ = _pulses(out, 3)
    rises = [a + w for a, w in zip(falls, widths)]
    codes = []
    for k in range(2):
        high = falls[k+1] - rises[k]
        _check(rises[k+1]-rises[k] == 4351 and high >= 128 and widths[k+1] >= 128,
               'AS5600 framing')
        codes.append(high-128)
    _check(codes[0] == codes[1], 'position changed')
    return codes[0].to_bytes(2, 'big')


_case('AS5600 angle PWM', 'Position sensor', 4,
      'https://cdn.sparkfun.com/assets/f/a/b/b/a/AS5600_Datasheet.pdf',
      'OUT repeats a 4351-clock angle frame near 920 Hz with 128-clock high and low guards and eight variable MSBs, excluding angle acquisition and magnetic diagnostics.',
      ['DELAY 4', 'PIN OUT LOW 128', 'sample:', 'PIN OUT HIGH 125'] + _scale('pos', 16)
      + ['PIN OUT LOW 137'] + _scale('rem', 16, True) + ['LOOP 2 sample', 'DELAY 1'],
      _angle, _trial('35', 8900, 220, '0350'), _trial('eb', 8900, 5000, '0eb0'))
