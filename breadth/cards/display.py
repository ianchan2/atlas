"""Display-driver transactions and a monochrome scan line, digital pins only.

CLK and AUX are the idle-low outputs. OUT idles high. A serial example with
selection uses OUT as active-low select, AUX as data and CLK as the clock,
unless its scope specifies another mapping. Every check samples actual edges.
"""
CASES = []


def _case(name, family, mhz, url, scope, code, decode, *trials, wide=True):
    CASES.append(dict(name=name, family=family, clock=mhz, url=url, scope=scope, wide=wide,
                      asm='\n'.join(code + ['HALT']), decode=decode, trials=list(trials)))


def _t(data, ticks, line, k, expected=None, **extra):
    tx = bytes.fromhex(data)
    return dict(tx=tx, expected=tx if expected is None else bytes.fromhex(expected),
                ticks=ticks, damage=(line, k), **extra)


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _edges(pin):
    return [i for i in range(1, len(pin)) if pin[i] != pin[i-1]]


def _span(pin, start, stop):
    _need(0 <= start < stop <= len(pin) and min(pin[start:stop]) == max(pin[start:stop]),
          'missing or unstable level')
    return pin[start]


def _uint(bits):
    value = 0
    for b in bits:
        value = (value << 1) | b
    return value


def _octets(bits, lsb=False):
    _need(len(bits) % 8 == 0, 'short octet')
    return bytes(_uint(bits[k:k+8][::-1] if lsb else bits[k:k+8])
                 for k in range(0, len(bits), 8))


def _send(tag, n=8, line='AUX', order='MSB'):
    """Each cell within the field takes 12 ticks, the last takes 11."""
    return [tag + ':', f'SEND {line} {order} 4', 'PIN CLK HIGH 4', 'PIN CLK LOW 2',
            f'LOOP {n} {tag}']


def _read(data, clk, n):
    edges = _edges(clk)
    _need(not clk[0] and not clk[-1] and len(edges) == 2*n, 'clock count or idle')
    rise, fall = edges[::2], edges[1::2]
    _need(all(b-a == 4 for a, b in zip(rise, fall)), 'high time')
    _need(all(b-a >= 6 for a, b in zip(fall, rise[1:])), 'low time')
    bits = [_span(data, a-3, b) for a, b in zip(rise, fall)]
    return bits, rise, fall


def _selected(out, clk, aux, n, guard=4):
    bits, rise, fall = _read(aux, clk, n)
    edges = _edges(out)
    _need(out[0] and out[-1] and len(edges) == 2 and rise[0]-edges[0] >= guard
          and edges[1]-fall[-1] >= guard, 'select framing')
    return bits


_BEGIN = ['DELAY 12', 'PIN OUT LOW 12']
_END = ['DELAY 12', 'PIN OUT HIGH 12']


def _svga(out, clk, aux):
    # Horizontal timing from the 40 MHz 800×600 modeline.
    edges = _edges(clk)
    _need(not clk[0] and len(edges) == 4, 'two complete positive syncs')
    first, end, second, last = edges
    _need(end-first == last-second == 128 and second-first == 1056, 'line geometry')
    start = end+88
    _need(not any(aux[:start]) and not any(aux[second-40:]), 'blanking')
    return _octets([_span(aux, k, k+100) for k in range(start, second-40, 100)])


_case('SVGA monochrome line', 'Raster timing', 40,
      'https://projectf.io/posts/video-timings-vga-720p-1080p/',
      'At 40 MHz CLK marks two positive horizontal syncs around 800 AUX pixels in eight runs with 88 back and 40 front blank pixels, excluding vertical timing and analog levels.',
      ['DELAY 16', 'PIN CLK HIGH 128', 'PIN CLK LOW 87', 'PAYLOAD']
      + ['SEND AUX MSB 100']*8 + ['PIN AUX LOW 40', 'PIN CLK HIGH 128', 'PIN CLK LOW 24'],
      _svga, _t('ba', 1250, 'aux', 245), _t('4d', 1250, 'clk', 106))


def _oled(out, clk, aux):
    bits = _selected(out, clk, aux, 45)
    words = [_uint(bits[i:i+9]) for i in range(0, 45, 9)]
    _need(words[:3] == [0xb1, 0, 0x10] and min(words[3:]) >= 256, 'page or D/C bit')
    return bytes(v & 255 for v in words[3:])


def _oled_code():
    lines = ['JMP main'] + _send('byte') + ['RET', 'main:'] + _BEGIN
    for v in [0xb1, 0, 0x10]:
        lines += ['PIN AUX LOW 4', 'PIN CLK HIGH 4', 'PIN CLK LOW 2',
                  f'BYTE {v}', 'CALL byte']
    return lines + ['data:', 'PIN AUX HIGH 4', 'PIN CLK HIGH 4', 'PIN CLK LOW 2',
                    'PAYLOAD', 'CALL byte', 'JLAST done', 'NEXT', 'JMP data', 'done:'] + _END


_case('SSD1306 three-wire OLED', 'Display RAM', 12,
      'https://cdn-shop.adafruit.com/datasheets/SSD1306.pdf',
      'OUT selects five nine-bit AUX words on CLK up to 1 MHz to set page 1 and write two columns, assuming page addressing and omitting initialization.',
      _oled_code(), _oled, _t('3c 81', 640, 'out', 60), _t('e7 5a', 640, 'aux', 30))


def _sharp(out, clk, aux):
    # SCS is inverted OUT. This fixture uses external common inversion.
    bits = _selected(out, clk, aux, 160, guard=36)
    data = _octets(bits, lsb=True)
    _need(data[0] == 1 and 1 <= data[1] <= 128 and data[-2:] == bytes(2),
          'mode, row address or trailer')
    pixels = data[2:18]
    _need(len(set(pixels[:8])) == 1 and len(set(pixels[8:])) == 1, 'tile repetition')
    return bytes([data[1], pixels[0], pixels[8]])


_case('Sharp LS013B7DH03 line', 'Memory LCD', 12,
      'https://www1.futureelectronics.com/doc/SHARP/LS013B7DH03.pdf',
      'Inverted OUT selects a 128-pixel AUX row with two repeating tiles, LSB-first address and 16 trailer clocks on CLK up to 1 MHz, assuming external COM inversion.',
      ['JMP main', 'tile:', 'PAYLOAD'] + _send('bits', order='LSB') + ['RET', 'main:',
       'DELAY 72', 'PIN OUT LOW 72', 'BYTE 1', 'CALL bits', 'CALL tile',
       'NEXT'] + ['CALL tile']*8 + ['NEXT'] + ['CALL tile']*8
      + ['BYTE 0', 'CALL bits', 'CALL bits', 'DELAY 72', 'PIN OUT HIGH 72'],
      _sharp, _t('01 aa 33', 2400, 'out', 187), _t('80 7e 24', 2400, 'clk', 291))


def _ht(out, clk, aux):
    bits = _selected(out, clk, aux, 17)
    addr = _uint(bits[3:9])
    _need(bits[:3] == [1, 0, 1] and addr <= 30, 'write ID or address range')
    return bytes([addr]) + _octets(bits[9:], lsb=True)


_case('HT1621 segment RAM', 'Segment LCD', 1,
      'https://www.holtek.com/webapi/116711/HT1621_21Gv340.pdf',
      'OUT selects a six-bit address and two adjacent four-bit RAM writes on AUX with CLK as WR at up to 83.3 kHz, assuming RD inactive and omitting LCD bias control.',
      _BEGIN + ['BYTE 160'] + _send('mode', 3) + ['PAYLOAD', 'SEND AUX MSB 1', 'SEND AUX MSB 1']
      + _send('addr', 6) + ['NEXT', 'PAYLOAD'] + _send('pair', order='LSB') + _END,
      _ht, _t('0b e5', 300, 'out', 73), _t('1e 1c', 300, 'clk', 50))


def _max(out, clk, aux):
    words = _octets(_selected(out, clk, aux, 32))
    _need(all(1 <= reg <= 8 for reg in words[::2]), 'digit register')
    return words[2:] + words[:2]  # Nearest first, farthest second.


_case('MAX7219 cascaded digits', 'LED display', 12,
      'https://www.analog.com/media/en/technical-documentation/data-sheets/max7219-max7221.pdf',
      'Two 16-bit digit writes enter AUX at up to 1 MHz on CLK before a shared OUT load rise, without decode-mode setup or LED scanning.',
      _BEGIN + ['octet:', 'PAYLOAD'] + _send('tx')
      + ['JLAST done', 'NEXT', 'JMP octet', 'done:'] + _END,
      _max, _t('01 33 07 49', 490, 'clk', 50, '07 49 01 33'),
      _t('08 f0 02 67', 490, 'out', 100, '02 67 08 f0'))


def _m5451(out, clk, aux):
    bits, rise, _ = _read(out, clk, 36)
    _need(bits[0] and min(b-a for a, b in zip(rise, rise[1:])) >= 8, 'start or clock')
    return _octets(bits[1:33], lsb=True) + bytes([_uint(bits[33:][::-1])])


_case('M5451 35-output word', 'LED display', 4,
      'https://www.st.com/resource/en/datasheet/m5451.pdf',
      'A start one and 35 output flags shift on OUT at up to 333 kHz on CLK, assuming a synchronized driver and omitting current control.',
      ['DELAY 12', 'PIN CLK HIGH 4', 'PIN CLK LOW 4', 'group:', 'PAYLOAD',
       'JLAST last'] + _send('full', line='OUT', order='LSB') + ['NEXT', 'JMP group', 'last:']
      + _send('partial', 3, 'OUT', 'LSB'), _m5451,
      _t('f0 7d 55 aa 05', 500, 'out', 11), _t('01 02 04 08 03', 500, 'clk', 14))


def _tlc5940(out, clk, aux):
    bits, _, fall = _read(out, clk, 192)
    edges = _edges(aux)
    _need(not aux[0] and len(edges) == 2 and edges[0] > fall[-1] and edges[1]-edges[0] >= 1,
          'XLAT boundary')
    values = [_uint(bits[k:k+12]) for k in range(0, 192, 12)]
    _need(values[::2] == values[1::2] and all(v % 16 == 0 for v in values), 'paired levels')
    return bytes(v >> 4 for v in values[::2])


_case('TLC5940 grayscale load', 'LED current driver', 12,
      'https://www.ti.com/lit/ds/symlink/tlc5940.pdf',
      'OUT shifts 192 grayscale bits as eight pairs of identical 12-bit levels on CLK up to 1 MHz and AUX latches after the last bit, assuming blanking and omitting GSCLK.',
      ['JMP main', 'word:', 'PAYLOAD'] + _send('bit', 12, 'OUT') + ['RET', 'main:',
       'CALL word', 'CALL word', 'JLAST done', 'NEXT', 'JMP main', 'done:',
       'PIN AUX HIGH 8', 'PIN AUX LOW 8'], _tlc5940,
      _t('00 10 20 40 70 8c f0 ff', 2500, 'clk', 12), _t('ff dd bb 99 77 55 33 11', 2500, 'aux', 900))


def _ws2801(out, clk, aux):
    bits, rise, fall = _read(out, clk, 24)
    _need(min(rise[0], len(out)-fall[-1]) > 2000, 'clock-low latch')
    return _octets(bits)


_case('WS2801 clock-gap latch', 'Lighting', 4,
      'https://cdn-shop.adafruit.com/datasheets/WS2801.pdf',
      'CLK stays low for over 500 µs around a 24-bit MSB-first RGB word on OUT at up to 333 kHz, excluding relay and PWM output.',
      ['DELAY 2100', 'color:', 'PAYLOAD'] + _send('rgb', line='OUT')
      + ['JLAST done', 'NEXT', 'JMP color', 'done:', 'DELAY 2100'],
      _ws2801, _t('47 52 9b', 4530, 'clk', 502), _t('fe 0d 23', 4530, 'clk', 3500))


def _lcd_code():
    # Latched Q0..3 = D4..7, Q4 = RS, Q5 = E, R/W fixed low.
    lines = ['JMP main'] + _send('quad', 4, 'OUT') + ['RET', 'main:']
    for low in (False, True):
        for ctrl in (0x10, 0x30, 0x10):
            lines += [f'BYTE {ctrl}', 'CALL quad', 'PAYLOAD']
            if low:
                lines += ['SEND OUT MSB 1']*4  # No shift clock while skipping.
            lines += ['CALL quad', 'PIN AUX HIGH 6', 'PIN AUX LOW 4']
    return lines + ['DELAY 240']


def _lcd(out, clk, aux):
    bits, rise, fall = _read(out, clk, 48)
    latches = _edges(aux)
    _need(not aux[0] and len(latches) == 12, 'six register updates')
    for i, edge in enumerate(latches[::2]):
        _need(edge > fall[i*8+7] and (i == 5 or latches[2*i+1] < rise[(i+1)*8]),
              'storage update alignment')
    ports = _octets(bits)
    _need([b >> 4 for b in ports] == [1, 3, 1]*2, 'RS or enable')
    _need(all(ports[i] == ports[i+2] == ports[i+1]-32 for i in (0, 3)), 'nibble hold')
    _need(all(b-a >= 2 for a, b in zip(latches[::2], latches[2::2])), 'enable width')
    _need(len(clk)-latches[-2] >= 148, 'write waits less than 37 µs')
    return bytes([(ports[0] & 15)*16 + (ports[3] & 15)])


_case('HD44780 four-bit character', 'Character LCD', 4,
      'https://cdn.sparkfun.com/assets/9/5/f/7/b/HD44780.pdf',
      'OUT, CLK and AUX feed an ideal 8-bit shift latch at up to 333 kHz to write two LCD nibbles with RS set, assuming four-bit mode and no busy polling.',
      _lcd_code(), _lcd, _t('41', 1020, 'aux', 93), _t('7a', 1020, 'clk', 174))


def _tm(out, clk, aux):
    # CLK is inverted, OUT high releases DIO. The sensor pin samples ACK.
    edges = _edges(clk)
    _need(not clk[0] and not clk[-1] and len(edges) == 20, 'start, eight bits, ACK, stop')
    down, up = edges[::2], edges[1::2]
    _need(all(b-a >= 4 for a, b in zip(edges, edges[1:])), 'clock width')
    _need([k for k in _edges(out) if clk[k] == 0] == [down[0]-4, up[-1]+4], 'start/stop')
    bits = [_span(out, a-3, b) for a, b in zip(up[:8], down[1:9])]
    _need(_span(out, up[8]-2, down[9]) and not out[up[-1]], 'ACK release or end')
    ctrl = _uint(bits[::-1])
    _need(ctrl & 0xf8 == 0x88, 'display-on command')
    return bytes([ctrl & 7])


_case('TM1637 display control', 'Segment display', 1,
      'https://files.seeedstudio.com/wiki/Grove-4-Digit_Display/res/TM1637_datasheet.pdf',
      'An LSB-first brightness command on open-drain OUT with inverted CLK up to 83.3 kHz waits on IN for ACK and release, excluding display RAM and keypad scans.',
      ['DELAY 10', 'X_PAYLOAD', 'ANDI 7', 'ADDI 136', 'TX_X', 'PIN OUT LOW 4', 'PIN CLK HIGH 2',
       'bit:', 'SEND OUT LSB 4', 'PIN CLK LOW 4', 'PIN CLK HIGH 2', 'LOOP 8 bit',
       'PIN OUT HIGH 4', 'WAIT IN LOW 1', 'PIN CLK LOW 4', 'TEST IN LOW 2', 'PIN CLK HIGH 3',
       'WAIT IN HIGH 1', 'PIN OUT LOW 4', 'PIN CLK LOW 4', 'PIN OUT HIGH 8'], _tm,
      _t('02', 180, 'clk', 106, input=[(113, 0), (127, 1)]),
      _t('07', 180, 'out', 121, input=[(114, 0), (131, 1)]))


def _easy(out, clk, aux):
    edges = _edges(out)
    _need(out[0] and out[-1] and len(edges) == 36, 'two framed octets')
    falls, rises = edges[::2], edges[1::2]
    bits = []
    for k in range(18):
        low = rises[k] - falls[k]
        if k in (8, 17):
            _need(2 <= low <= 360, 'end of stream')
        else:
            high = falls[k+1]-rises[k]
            _need(min(low, high) >= 2 and max(low, high) <= 360
                  and 2*min(low, high) <= max(low, high), 'EasyScale duty ratio')
            bits.append(int(high > low))
    addr, control = _octets(bits)
    _need(falls[0] >= 2 and falls[9]-rises[8] >= 2 and addr == 0x72 and control <= 31,
          'address, dimming data or start')
    return bytes([control])


_case('TPS61165 EasyScale', 'Backlight', 1,
      'https://www.ti.com/lit/ds/symlink/tps61165.pdf',
      'OUT emits address 0x72 and a five-bit level in nominal 32 µs duty-coded cells, assuming prior EasyScale selection and omitting ACK and power-up.',
      ['DELAY 10', 'BYTE 114', 'addr:', 'PIN OUT LOW 8', 'SEND OUT MSB 16',
       'PIN OUT HIGH 6', 'LOOP 8 addr', 'PIN OUT LOW 5', 'PIN OUT HIGH 10',
       'X_PAYLOAD', 'ANDI 31', 'TX_X', 'data:', 'PIN OUT LOW 8', 'SEND OUT MSB 16',
       'PIN OUT HIGH 6', 'LOOP 8 data', 'PIN OUT LOW 5'], _easy,
      _t('07', 580, 'out', 16), _t('1d', 580, 'out', 402), wide=False)


def _easyset_code():
    # First two zero cells establish the 1 µs clock. Queue the complete
    # packet so the fixture can exercise arbitrary 12-bit channel boundaries.
    lines = ['DELAY 288', 'load:', 'X_PAYLOAD', 'XORI 255', 'TX_X']
    for j in range(8):
        lines += ['PIN OUT LOW 3', 'PIN OUT HIGH 4', 'SEND OUT MSB 3',
                  f'PIN OUT HIGH {7 if j == 7 else 14}']
    return lines + ['JLAST latch', 'NEXT', 'JMP load', 'latch:', 'DELAY 288']


def _easyset(out, clk, aux):
    edges = _edges(out)
    _need(out[0] and out[-1] and len(edges) >= 96, 'SDI pulse count')
    rise, fall = edges[::2], edges[1::2]
    _need(all(b-a == 3 for a, b in zip(rise, fall)), 'pulse duration')
    cycle = rise[1] - rise[0]
    _need(cycle == 24 and len(out)-fall[-1] >= 8*cycle, 'calibration or latch')
    cursor = 0
    bits = []
    for i in range(48):
        k = rise[0] + i*cycle
        _need(cursor < len(rise) and rise[cursor] == k, 'missing cell start')
        cursor += 1
        second = cursor < len(rise) and rise[cursor] < k + cycle
        if second:
            _need(3 < rise[cursor]-k < cycle//2, 'second edge timing')
            cursor += 1
        bits.append(int(second))
    _need(cursor == len(rise) and _uint(bits[:12]) == 0x3aa, 'write prefix or extra pulse')
    return b''.join(_uint(bits[i:i+12]).to_bytes(2, 'big') for i in (12, 24, 36))


_case('TLC5973 EasySet', 'LED current driver', 24,
      'https://www.ti.com/lit/ds/symlink/tlc5973.pdf',
      'Inverted OUT sends the 0x3AA write prefix and three 12-bit values in single or double pulses at 1 Mbit/s plus latch idle, excluding cascade and PWM outputs.',
      _easyset_code(), _easyset,
      _t('3a a1 23 45 67 89', 1780, 'out', 292, '0123 0456 0789'),
      _t('3a af fc 81 10 ff', 1780, 'out', 316, '0ffc 0811 00ff'), wide=False)
