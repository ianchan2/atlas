"""Synthetic digital links. Clocked words, audio, device frames and two responders.

All timestamps are core ticks. OUT is data, CLK is the driven clock and
AUX selects a word or latches a register. Responders take the clock on IN.
"""
CASES = []


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _edges(pin):
    """Return transitions after the first sample."""
    return [k for k in range(1, len(pin)) if pin[k] != pin[k-1]]


def _pulses(clk, count, high, low):
    """Measure complete high pulses and low gaps with an idle-low clock."""
    edges = _edges(clk)
    _need(not clk[0] and not clk[-1] and len(edges) == count*2, 'clock framing')
    rise, fall = edges[::2], edges[1::2]
    _need(all(high[0] <= b-a <= high[1] for a, b in zip(rise, fall)), 'high width')
    _need(all(low[0] <= b-a <= low[1] for a, b in zip(fall, rise[1:])), 'low width')
    return rise, fall


def _fixed(pin, start, end):
    _need(0 <= start < end <= len(pin) and min(pin[start:end]) == max(pin[start:end]),
          f'unstable signal over [{start}, {end})')
    return pin[start]


def _pack(bits):
    _need(len(bits) % 8 == 0, 'partial octet')
    return bytes(sum(v << (7-i) for i, v in enumerate(bits[k:k+8]))
                 for k in range(0, len(bits), 8))


def _trial(hex_bytes, ticks, damage, decoded=None, **extra):
    tx = bytes.fromhex(hex_bytes)
    return dict(tx=tx, ticks=ticks, damage=damage,
                expected=tx if decoded is None else bytes.fromhex(decoded), **extra)


# Two pilot clocks include the preceding right-channel tail. WS changes on
# a falling edge one bit before each channel begins. Use the two refill ticks
# of a taken LOOP as part of the 62-tick high phase.
def _i2s_code():
    lines = ['PIN AUX HIGH 63', 'PIN CLK HIGH 62', 'MASK UO 6 0 1',
             'DELAY 62', 'PIN CLK HIGH 62']
    for j in range(4):
        lines.append('PIN CLK LOW 1')
        if j:
            lines.append('NEXT')
        lines.extend(['PAYLOAD', f'SEND OUT MSB {60 if j else 61}', 'PIN CLK HIGH 62',
                      f'run{j}:', 'PIN CLK LOW 1', 'SEND OUT MSB 62', 'PIN CLK HIGH 60',
                      f'LOOP 6 run{j}', 'DELAY 1',
                      f'MASK UO 6 {4 if j in (1, 2) else 0} 1', 'SEND OUT MSB 62',
                      'PIN CLK HIGH 62'])
    return '\n'.join(lines + ['PIN CLK LOW 63', 'HALT'])


def _i2s(out, clk, aux):
    # UM11732 sections 3 and 4. The selected clock has 0.496T high.
    rise, fall = _pulses(clk, 34, (62, 62), (63, 63))
    _need(aux[0] and _edges(aux) == [fall[0], fall[16], fall[32]], 'WS lead')
    left, right = [], []
    for i in range(2, len(rise)):
        previous_ws = aux[rise[i-1]]
        bit = _fixed(out, rise[i]-25, fall[i])
        (right if previous_ws else left).append(bit)
    _need(len(left) == len(right) == 16, 'stereo word lengths')
    return _pack(left + right)


CASES.append(dict(
    name='I²S stereo', family='Digital audio', wide=True, clock=32,
    url='https://www.nxp.com/docs/en/user-manual/UM11732.pdf',
    scope='OUT carries one pair of 16-bit samples at 8 kHz with CLK at 256 kHz and AUX leading each word by one bit, without continuous streaming or a DAC.',
    asm=_i2s_code(), decode=_i2s,
    trials=[_trial('8123 7afe', 4320, ('aux', 125)),
            _trial('3a96 d541', 4320, ('clk', 566))]))


# 24 MHz / 10 = 2.4 MHz. Six complete bytes and the top two bits of the
# seventh give one 50-bit window. The payload is a premodulated stream.
_PDM = """PAYLOAD
SEND OUT MSB 4
PIN CLK HIGH 5
bits:
PIN CLK LOW 1
SEND OUT MSB 4
PIN CLK HIGH 3
LOOP 7 bits
DELAY 1
PIN CLK LOW 1
NEXT
PAYLOAD
SEND OUT MSB 2
PIN CLK HIGH 2
JLAST tail
JMP bits
tail:
DELAY 1
PIN CLK LOW 1
SEND OUT MSB 4
PIN CLK HIGH 5
HALT"""


def _pdm(out, clk, aux):
    rise, fall = _pulses(clk, 50, (5, 5), (5, 5))
    bits = [_fixed(out, r-2, f) for r, f in zip(rise, fall)]
    # Report the number of ones per window and all 50 raw bits, zero-padded.
    return bytes([sum(bits)]) + _pack(bits + [0]*6)


CASES.append(dict(
    name='PDM density window', family='Digital audio', wide=True, clock=24,
    url='https://invensense.tdk.com/wp-content/uploads/2016/05/AN-000111-PDM-Decimation-v1.0.pdf',
    scope='CLK samples 50 mono PDM bits on OUT at 2.4 MHz on rising edges for a 48 kHz window, omitting microphone startup, stereo multiplexing and audio filtering.',
    asm=_PDM, decode=_pdm,
    trials=[_trial('55 aa 55 aa 55 aa 40', 508, ('clk', 42), '19 55 aa 55 aa 55 aa 40'),
            _trial('dd ee 77 bb dd ee c0', 508, ('out', 225), '26 dd ee 77 bb dd ee c0')]))


def _keyboard_code():
    """Compute odd parity in RX before start, then return it to the host."""
    lines = ['X_PAYLOAD', 'ANDI 1', 'XORI 1', 'RX_X', 'PAYLOAD', 'DELAY 34']
    for i in range(1, 8):
        lines.extend(['X_PAYLOAD', f'ANDI {1 << i}', f'JXZ skip{i}', 'X_RX', 'XORI 1',
                      'RX_X', f'skip{i}:'])
    lines += ['PIN OUT LOW 20', 'PIN CLK HIGH 40', 'PIN CLK LOW 20',
              'symbol:', 'SEND OUT LSB 20', 'PIN CLK HIGH 40', 'PIN CLK LOW 18',
              'LOOP 8 symbol', 'TX_RX', 'SEND OUT LSB 20', 'PIN CLK HIGH 40',
              'PIN CLK LOW 20', 'PIN OUT HIGH 20', 'PIN CLK HIGH 40', 'HALT']
    return '\n'.join(lines)


def _keyboard(out, clk, aux):
    # CLK is active-high pull-down intent. Its rising edge is a bus fall.
    falls, rises = _pulses(clk, 11, (30, 50), (30, 50))
    _need(out[0] and out[-1] and falls[0] >= 50, 'initial or final idle')
    for t in _edges(out):
        _need(any(5 <= k-t <= 25 and (i == 0 or t-rises[i-1] >= 5)
                  for i, k in enumerate(falls)), 'clock-to-data spacing')
    bits = [_fixed(out, a-5, b+1) for a, b in zip(falls, rises)]
    _need(bits[0] == 0 and bits[-1] == 1 and sum(bits[1:10]) % 2 == 1, 'start, parity or stop')
    return _pack(bits[1:9][::-1])


CASES.append(dict(
    name='PS/2 device frame', family='Keyboard', wide=True, clock=1,
    url='https://www.burtonsys.com/ps2_chapweske.htm',
    scope='One 12.5 kHz device byte with computed odd parity uses OUT as data and inverted CLK for clock through ideal open-collector stages, omitting host inhibit and commands.',
    asm=_keyboard_code(), decode=_keyboard,
    trials=[_trial('1c', 1000, ('out', 900), rx=b'\x00'),
            _trial('1b', 1000, ('clk', 105), rx=b'\x01')]))


def _serial(fields, latch=False):
    """Emit fixed framing, payload bytes and optional 5-bit brightness fields.

    Within one byte each period is ten ticks. A byte boundary allows a longer
    low gap for the next load. No delay is inserted with the clock high.
    """
    lines = ['JMP main', 'byte:', 'SEND OUT MSB 3', 'PIN CLK HIGH 4', 'PIN CLK LOW 1',
             'LOOP 8 byte', 'RET', 'main:']
    started = False
    for field in fields:
        if isinstance(field, int):
            lines.append(f'BYTE {field}')
        else:
            if started:
                lines.append('NEXT')
            started = True
            if field == 'level':
                lines += ['X_PAYLOAD', 'ANDI 31', 'ADDI 224', 'TX_X']
            else:
                lines.append('PAYLOAD')
        lines.append('CALL byte')
    if latch:
        lines += ['PIN AUX HIGH 5', 'PIN AUX LOW 4']
    return '\n'.join(lines + ['HALT'])


def _read_serial(out, clk, n):
    # 10 MHz core. Capture on rising edges and check framing throughout.
    rise, fall = _pulses(clk, n*8, (4, 4), (6, 14))
    for i in range(1, len(rise)):
        _need(i % 8 == 0 or rise[i]-rise[i-1] == 10, 'intra-byte timing')
    bits = [_fixed(out, a-3, b) for a, b in zip(rise, fall)]
    return _pack(bits), rise[-1]


def _mdio(out, clk, aux):
    # The 400 ns high, 600+ ns low and 1 µs cycle exceed 160/160/400 ns.
    raw, _ = _read_serial(out, clk, 8)
    _need(raw[:4] == b'\xff'*4 and out[-1], 'preamble or idle')
    ctrl = int.from_bytes(raw[4:6], 'big')
    _need(ctrl >> 12 == 0b0101 and (ctrl & 3) == 2, 'start, write or turnaround')
    return bytes([(ctrl >> 7) & 31, (ctrl >> 2) & 31]) + raw[6:]


CASES.append(dict(
    name='Clause 22 MDIO write', family='PHY management', wide=True, clock=10,
    url='https://ww1.microchip.com/downloads/en/DeviceDoc/DS_LAN88730_60001256C.pdf',
    scope='A write to synthetic PHY 3 register 18 uses OUT through a pulled-up MDIO buffer and CLK as MDC at up to 1 MHz with 32 preamble bits, excluding reads and PHY effects.',
    asm=_serial([255]*4 + [0x51, 0xCA, 'data', 'data']), decode=_mdio,
    trials=[_trial('4b ed', 700, ('clk', 10), '03 12 4b ed'),
            _trial('a6 38', 700, ('out', 8), '03 12 a6 38')]))


def _pixels(out, clk, aux):
    raw, _ = _read_serial(out, clk, 13)
    _need(raw[:4] == bytes(4) and raw[-1] == 0, 'start or trailing clocks')
    colors = bytearray()
    for n in (4, 8):
        header, blue, green, red = raw[n:n+4]
        _need(header >> 5 == 7, 'invalid LED prefix')
        colors.extend([header & 31, red, green, blue])
    return bytes(colors)


CASES.append(dict(
    name='APA102C pixel chain', family='Lighting', wide=True, clock=10,
    url='https://www.pololu.com/product/2554',
    scope='Two 5-bit brightness and BGR frames on OUT use CLK at up to 1 MHz and eight zero trailer bits following the Pololu convention, excluding optical or downstream timing.',
    asm=_serial([0]*4 + ['level', 'data', 'data', 'data']*2 + [0]), decode=_pixels,
    trials=[_trial('05 10 60 80 1d 32 c2 a3', 1150, ('clk', 88), '05 80 60 10 1d a3 c2 32'),
            _trial('12 ff 00 7b 06 11 99 28', 1150, ('out', 8), '12 7b 00 ff 06 28 99 11')]))


def _latch(out, clk, aux):
    # At 10 MHz one tick is 100 ns. Allow at least 94 ns between rising
    # shift and storage clocks and at least 100 ns storage pulse width.
    serial, last = _read_serial(out, clk, 2)
    edges = _edges(aux)
    _need(not aux[0] and not aux[-1] and len(edges) == 2, 'single storage pulse')
    _need(edges[0]-last >= 1 and edges[1]-edges[0] >= 1 and not any(clk[edges[0]:]),
          'shift-to-storage handoff')
    return serial[::-1]  # Nearest register gets the last transmitted octet.


CASES.append(dict(
    name='SN74HC595 shift and latch', family='Logic interface', wide=True, clock=10,
    url='https://www.ti.com/lit/ds/symlink/sn74hc595.pdf',
    scope='Two chained registers sample OUT on rising CLK at up to 1 MHz and latch together on AUX per 2 V digital timing, assuming reset inactive and omitting output loading.',
    asm=_serial(['data', 'data'], latch=True), decode=_latch,
    trials=[_trial('a5 39', 200, ('aux', 173), '39 a5'),
            _trial('c2 58', 200, ('clk', 9), '58 c2')]))


# The responder calendars below specify the external fixtures. They do not
# generate or inspect expected output levels. Decoders sample only OUT.
_HX711 = """PIN OUT LOW 1
load:
PAYLOAD
read:
WAIT IN LOW 2
SEND OUT MSB 1
WAIT IN HIGH 2
LOOP 8 read
JLAST finish
NEXT
JMP load
finish:
WAIT IN LOW 2
PIN OUT HIGH 1
HALT"""


def _hx711(out, clk, aux):
    # Inverted input clock. 1 µs per cycle with 0.5 µs high. DOUT setup to
    # the first rise exceeds 0.1 µs. Every response must settle by 0.1 µs.
    _need(_fixed(out, 0, 48) == 0, 'missing data-ready low')
    bits = []
    for edge in range(48, 1200, 48):
        bits.append(_fixed(out, edge+4, edge+48))
    _need(_fixed(out, 1204, len(out)) == 1, 'DOUT did not return high after pulse 25')
    return _pack(bits)


def _hx_trial(tx, damage):
    # IN = inverse PD_SCK so that IN idles high.
    pulse = [(t, int(t % 48 != 0)) for t in range(48, 1225, 24)]
    return _trial(tx, 1300, ('out', damage), input=pulse)


CASES.append(dict(
    name='HX711 conversion readout', family='Sensor interface', clock=48,
    url='https://cdn.sparkfun.com/assets/0/2/7/d/1/HX711_datasheet.pdf',
    scope='OUT signals ready then shifts 24 conversion bits on a 1 MHz inverted-IN clock and rises on pulse 25, without modeling analog conversion, later gain or power-down.',
    asm=_HX711, decode=_hx711,
    trials=[_hx_trial('01 7e 82', 25), _hx_trial('fd 00 95', 1230)]))


_SSI = """WAIT IN LOW 2
PAYLOAD
bit:
WAIT IN HIGH 2
SEND OUT MSB 1
WAIT IN LOW 2
LOOP 8 bit
PIN OUT LOW 200
HALT"""


def _ssi(out, clk, aux):
    # Eight binary position bits on rising edges 80..640. The final
    # falling edge at 680 starts the 15–30 µs low pause before idle.
    _need(_fixed(out, 0, 80) == 1, 'SSI idle')
    bits = [_fixed(out, t+10, t+40) for t in range(80, 641, 80)]
    _need(_fixed(out, 690, 831) == 0 and len(out) - 720 >= 300, 'pause or restart interval')
    release = next((t for t in range(831, len(out)) if out[t]), len(out))
    _need(150 < release-680 < 300 and all(out[release:]), 'SSI release')
    return _pack(bits)


def _ssi_trial(tx, damage):
    pulse = [(t, int(t % 80 == 0)) for t in range(40, 721, 40)]
    return _trial(tx, 1080, ('out', damage), input=pulse)


CASES.append(dict(
    name='SSI absolute position', family='Encoder interface', clock=10,
    url='https://www.encoder.com/hubfs/tech-bulletin-500s/TB529-understanding-epcs-ssi-encoders.pdf',
    scope='IN clocks one 8-bit binary position at 125 kHz with an OUT pause near 20 µs after the final falling edge, excluding differential drivers and repeated reads.',
    asm=_SSI, decode=_ssi,
    trials=[_ssi_trial('59', 754), _ssi_trial('a6', 1000)]))
