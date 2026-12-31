"""Single-message digital transmitters with independent receive-side checks.

OUT is the high-idle logic input of an external line driver. All timings are in
core clocks. Each layout byte is an Atlas literal or Q for a queued field.
The host supplies the variable fields and integrity bytes shown in the trials.
The receiver sees only sampled pins. It validates the chosen contiguous-slot
profile, then returns decoded fields in a compact form for comparison.
"""
from functools import reduce
from operator import xor
import re
from struct import pack, unpack

Q = None
from loopback import receiver as listener_program
CASES = []


def require(ok, why):
    if not ok:
        raise ValueError(why)


def transmitter(layout, bit, stops, even, brk, mark, lead, tail):
    """Account for every instruction between adjacent start bits."""
    code = ['JMP begin']
    # RET, NEXT (or one idle tick), load and CALL fit under the stop bits.
    high = bit * stops - 6
    require(1 <= high <= 256 and 3 <= bit <= 256, 'slot duration')
    forms = ('plain',) if not even else ('p0', 'p1', 'variable')
    for form in forms:
        code += [form + ':', f'PIN OUT LOW {bit}'] + [f'SEND OUT LSB {bit}'] * 7
        if form == 'variable':
            # The host queued this byte's parity in the next payload's bit 0.
            code += [f'SEND OUT LSB {bit-2}', 'NEXT', 'PAYLOAD', f'SEND OUT LSB {bit}']
        else:
            code += [f'SEND OUT LSB {bit}']
            if even:
                code += [f"PIN OUT {'HIGH' if form == 'p1' else 'LOW'} {bit}"]
        code += [f'PIN OUT HIGH {high}', 'RET']
    code += ['begin:']
    if lead:
        code += [f'DELAY {lead}']
    if brk:
        code += ['PIN OUT LOW 1', f'DELAY {brk-1}', f'PIN OUT HIGH {mark-4}']
    used = False
    for field in layout:
        code += ['NEXT' if used and field is Q else 'DELAY 1']
        code += ['PAYLOAD' if field is Q else f'BYTE {field}']
        form = 'plain'
        if even:
            form = 'variable' if field is Q else 'p' + str(bin(field).count('1') & 1)
        code += ['CALL ' + form]
        used |= field is Q
    code += ['DELAY 4']  # finish the last stop interval
    if tail:
        code += [f'DELAY {tail}']
    return '\n'.join(code + ['HALT'])


def receiver(parse, count, bit, stops, even, break_min, mark_min, guard, period_min):
    """Find the first edge and check every sample, including both idle guards."""
    def decode(out, clk, aux):
        first = pos = out.index(0)
        require(first >= guard and all(out[:first]), 'leading silence')
        if break_min:
            release = out.index(1, first)
            pos = out.index(0, release)
            require(release-first >= break_min and pos-release >= mark_min, 'break or mark')
        require(len(out)-first >= period_min, 'insufficient frame period')
        data = bytearray()

        def cell():
            nonlocal pos
            samples = out[pos:pos+bit]
            pos += bit
            require(len(samples) == bit and samples.count(samples[0]) == bit, 'short bit or glitch')
            return samples[0]

        for _ in range(count):
            require(cell() == 0, 'start')
            octet = sum(cell() << i for i in range(8))
            if even:
                require((bin(octet).count('1') + cell()) % 2 == 0, 'even parity')
            for _ in range(stops):
                require(cell() == 1, 'stop')
            data.append(octet)
        require(len(out)-pos >= guard and all(out[pos:]), 'trailing silence')
        return parse(bytes(data))
    return decode


def card(name, family, url, description, clock, baud, layout, vectors, parse, *,
         stops=1, even=False, brk=0, mark=0, break_min=0, mark_min=0, guard=0, tail=0, period_min=0):
    """Nearest integer divider. Report the quantization alongside the wire format."""
    bit = round(clock * 1_000_000 / baud)
    drift = clock * 1_000_000 / (bit * baud) - 1
    require(abs(drift) <= 0.002, 'baud drift')
    fmt = f"8{'E' if even else 'N'}{stops}"
    timing = f'{clock} MHz, {baud:,} baud {fmt}, {bit} ticks/bit'
    if drift:
        timing += f', {drift:+.3%} rate error'
    start = 2 + guard + (brk + mark if brk else 4)
    width = 9 + int(even) + stops
    ticks = start + len(layout) * width * bit + guard + tail + 8
    trials = []
    for i, (tx, expected) in enumerate(vectors):
        require(len(tx) == layout.count(Q), 'field count')
        if even:
            tx = bytes(b for v in tx for b in (v, bin(v).count('1') & 1))
        # Flip a physical sample inside the first or final stop interval.
        cell = width - 1 if not i else len(layout) * width - 1
        trials.append(dict(tx=tx, expected=expected, ticks=ticks,
                           damage=('out', start + cell * bit + bit//2)))
    CASES.append(dict(name=name, family=family, url=url, clock=clock, trials=trials,
                      scope=f'{description} ({timing}).',
                      listener=listener_program(layout,Q,bit,even,break_min,mark_min,stops),
                      first_stop=start+(9+int(even))*bit+bit//2,stop_count=stops,bit_period=bit,
                      asm=transmitter(layout, bit, stops, even, brk, mark, guard, guard + tail),
                      decode=receiver(parse, len(layout), bit, stops, even,
                                      break_min, mark_min, guard, period_min)))


def midi(msg):
    require(msg[0] >> 4 == 0xB and max(msg[1:]) < 128, 'MIDI CC or data bit')
    require(msg[1] < 120 and msg[3] < 120, 'channel mode reserved')
    return bytes([msg[0] & 15]) + msg[1:]


card('MIDI 1.0', 'Instrument control',
     'https://midi.org/summary-of-midi-1-0-messages',
     'Atlas sends pan and volume controls under one running status byte from host values, without notes or a DIN current loop',
     1, 31250, [0xB0, 10, Q, 7, Q],
     [(bytes([12, 94]), bytes([0, 10, 12, 7, 94])),
      (bytes([100, 35]), bytes([0, 10, 100, 7, 35]))], midi)


def lin(msg):
    sync, pid, a, b, checksum = msg
    ident = pid & 63
    require(sync == 0x55 and ident < 60, 'LIN sync or signal identifier')
    # P0 covers identifier bits 0,1,2,4. Inverted P1 covers 1,3,4,5.
    require(bin(pid & 0x57).count('1') % 2 == 0 and bin(pid & 0xBA).count('1') % 2 == 1,
            'protected ID parity')
    total = pid + a + b + checksum
    while total > 255:
        total -= 255
    require(total == 255, 'enhanced LIN checksum')
    return bytes([ident, a, b])


card('LIN 2.x', 'Automotive link',
     'https://forums.ni.com/attachments/ni/30/3619/1/LIN.pdf#page=24',
     'One publisher sends break, sync and a two-byte response with host PID and enhanced checksum, excluding bus scheduling and transceiver',
     2, 19200, [0x55, Q, Q, Q, Q],
     [(bytes.fromhex('92 12 5a 01'), bytes.fromhex('12 12 5a')),
      (bytes.fromhex('6a d2 ff c2'), bytes.fromhex('2a d2 ff'))], lin,
     brk=14*104, mark=2*104, break_min=13*104, mark_min=104)


def dmx(msg):
    require(msg[0] == 0 and 2 <= len(msg) <= 513, 'DMX start code or slot count')
    return msg[1:]


card('DMX512-A', 'Lighting control',
     'https://support.etcconnect.com/ETC/Getting_Started_with_ETC_and_FAQ/DMX_Speed',
     'Atlas generates break, mark and a zero start code for four host dimmer slots followed by idle, excluding RS-485 drive and RDM',
     1, 250000, [0, Q, Q, Q, Q],
     [(v, v) for v in (bytes([255, 90, 0, 5]), bytes([0, 72, 185, 100]))], dmx,
     stops=2, brk=100, mark=16, break_min=92, mark_min=12, tail=1000, period_min=1204)


def modbus(msg):
    # Zero residue over the entire RTU packet, including the low-first CRC.
    remainder = 0xFFFF
    for byte in msg:
        remainder ^= byte
        for _ in range(8):
            remainder = (remainder >> 1) ^ (0xA001 if remainder & 1 else 0)
    unit, fn, addr, count = unpack('>BBHH', msg[:-2])
    require(remainder == 0 and 1 <= unit <= 247 and fn == 3, 'RTU CRC, unit or function')
    require(1 <= count <= 125 and addr + count <= 65536, 'register interval')
    return bytes([unit]) + msg[2:6]


card('Modbus RTU', 'Industrial request',
     'https://www.modbus.org/docs/Modbus_over_serial_line_V1.pdf#page=12',
     'Atlas frames a read-holding-registers request with host address, range and CRC between idle gaps, excluding RS-485 turnaround and response',
     1, 9600, [Q, 3, Q, Q, Q, Q, Q, Q],
     [(bytes.fromhex('01 0000 0002 c40b'), bytes.fromhex('01 0000 0002')),
      (bytes.fromhex('11 006b 0003 7687'), bytes.fromhex('11 006b 0003'))], modbus,
     stops=2, guard=39*104)  # 3.5 characters at 11 bits each require 38.5 bit times.


def dynamixel(msg):
    require(msg[:2] == b'\xff\xff' and msg[2] < 254 and msg[3] == len(msg)-4, 'DXL envelope')
    require(msg[4] == 2 and 0 < msg[6] <= 256-msg[5], 'DXL read interval')
    require(sum(msg[2:]) % 256 == 255, 'DXL checksum')
    return bytes([msg[2], msg[5], msg[6]])


card('DYNAMIXEL 1.0', 'Actuator register read',
     'https://emanual.robotis.com/docs/en/dxl/protocol1/',
     'Atlas emits a READ instruction with host ID, register range and checksum, excluding half-duplex switching and status reception',
     12, 1000000, [255, 255, Q, 4, 2, Q, Q, Q],
     [(bytes.fromhex('01 24 02 d2'), bytes.fromhex('01 24 02')),
      (bytes.fromhex('07 2a 01 c7'), bytes.fromhex('07 2a 01'))], dynamixel)


def sbus(msg):
    require(msg[0] == 0x0F and msg[24] == 0 and msg[23] < 16, 'SBUS flags or envelope')
    channels = int.from_bytes(msg[1:23], 'little')
    values = [(channels >> (11*i)) & 2047 for i in range(16)]
    # This profile leaves channels 3–16 at the programmed neutral position.
    require(all(v == 1024 for v in values[2:]), 'fixed SBUS channels')
    return pack('>HHB', values[0], values[1], msg[23])


card('SBUS', 'Radio receiver output',
     'https://github.com/bolderflight/sbus#sbus',
     'Atlas sends one 25-byte frame before external inversion, using host-packed channels 1–2, flags and their parity while 3–16 remain centered, excluding repeat cadence',
     1, 100000, [15, Q, Q, Q, *bytes.fromhex('00 01 08 40 00 02 10 80 00 04 20 00 01 08 40 00 02 10 80'), Q, 0],
     [(bytes.fromhex('2c e1 2e 01'), pack('>HHB', 300, 1500, 1)),
      (bytes.fromhex('f4 c6 12 02'), pack('>HHB', 1780, 600, 2))], sbus,
     stops=2, even=True)


def cctalk(msg):
    dst, length, src, header, _ = msg
    require(dst == 2 and length == 0 and src == 1, 'ccTalk envelope')
    require(header in (244, 246) and sum(msg) % 256 == 0, 'ccTalk query or checksum')
    return bytes([header])


card('ccTalk', 'Peripheral identification',
     'https://www.coinoperatorshop.com/media/products/manual/cctalk/cctalk44-2.pdf#page=8',
     'Atlas sends a product or manufacturer query to address 2 using the host header and additive check byte, excluding the shared-wire driver and reply',
     1, 9600, [2, 0, 1, Q, Q],
     [(bytes([244, 9]), bytes([244])), (bytes([246, 7]), bytes([246]))], cctalk)


def maestro(msg):
    op, ch, low, high = msg
    require(op == 0x84 and ch < 6 and max(low, high) < 128, 'compact target')
    return pack('>BH', ch, low + 128*high)


card('Maestro Compact', 'Servo target',
     'https://www.pololu.com/docs/0j40/all',
     'Atlas sends a six-channel Maestro Set Target command with host channel and two 7-bit fields in quarter microseconds at fixed baud, excluding optional CRC and servo outputs',
     1, 9600, [0x84, Q, Q, Q],
     [(bytes.fromhex('00 08 27'), pack('>BH', 0, 5000)),
      (bytes.fromhex('05 58 36'), pack('>BH', 5, 7000))], maestro)


def ubx(msg):
    require(msg[:3] == b'\xb5\x62\x0a' and msg[3] in (4, 0x27), 'UBX monitor poll')
    require(int.from_bytes(msg[4:6], 'little') == 0, 'nonempty poll')
    a = b = 0
    for field in msg[2:-2]:
        a = (a + field) & 255
        b = (b + a) & 255
    require(msg[-2:] == bytes([a, b]), 'UBX checksum')
    return msg[2:4]


card('u-blox UBX', 'GNSS receiver query',
     'https://content.u-blox.com/sites/default/files/documents/u-blox-M10-SPG-5.30_InterfaceDescription_UBXDOC-304424225-20395.pdf#page=96',
     'Atlas sends empty MON-VER or MON-PATCH polls using host message ID and two checksum bytes at a configured rate, excluding receiver responses',
     4, 38400, [0xB5, 0x62, 10, Q, 0, 0, Q, Q],
     [(bytes.fromhex('04 0e 34'), bytes.fromhex('0a 04')),
      (bytes.fromhex('27 31 9d'), bytes.fromhex('0a 27'))], ubx)


def xbee(msg):
    require(msg[0] == 0x7E and int.from_bytes(msg[1:3], 'big') == len(msg)-4, 'API length')
    require(msg[3] == 8 and msg[4] != 0 and msg[5:7] in (b'VR', b'HV'), 'local AT query')
    require(sum(msg[3:]) % 256 == 255, 'API data checksum')
    return msg[4:7]


card('XBee API', 'Module identification',
     'https://docs.digi.com/resources/documentation/digidocs/pdfs/90002180.pdf#page=121',
     'Atlas sends an unescaped local version query from a host frame ID, command and checksum, excluding RF traffic and response parsing',
     1, 9600, [0x7E, 0, 4, 8, Q, Q, Q, Q],
     [(b'\x01VR\x4e', b'\x01VR'), (b'\x02HV\x57', b'\x02HV')], xbee)


def tfmini(msg):
    require(msg[:2] == b'\x59\x59' and sum(msg[:-1]) % 256 == msg[-1], 'TFmini envelope')
    distance, strength, raw = unpack('<HHH', msg[2:8])
    # The temperature field has an offset of 256 degrees, in eighths of a degree.
    require(raw - 8*256 <= 32767, 'unrepresentable temperature')
    return pack('>HHh', distance, strength, raw - 8*256)


card('TFmini Plus', 'Range sensor report',
     'https://en.benewake.com/uploadfiles/2023/03/20230331102835251.pdf#page=12',
     'Atlas prefixes synthetic host data and checksum with the sensor header for a single distance, strength and chip temperature report, excluding optical measurement',
     12, 115200, [0x59, 0x59] + [Q]*7,
     [(bytes.fromhex('8700 cc01 9808 a6'), pack('>HHh', 135, 460, 19*8)),
      (bytes.fromhex('cf03 0a0e 3809 dd'), pack('>HHh', 975, 3594, 39*8))], tfmini)


def hdt(msg):
    match = re.fullmatch(rb'\$GPHDT,([0-9]{3})\.([0-9]),T\*([A-F0-9]{2})\r\n', msg)
    require(match and int(match[1]) < 360, 'true heading or sentence terminator')
    require(reduce(xor, msg[1:msg.index(b'*')]) == int(match[3], 16), 'NMEA XOR')
    return pack('>H', int(match[1])*10 + int(match[2]))


card('NMEA 0183', 'True heading report',
     'https://receiverhelp.trimble.com/oem-gnss/nmea0183-messages-hdt.html',
     'Atlas formats a GPHDT sentence around five host heading characters and two host checksum digits, excluding differential signaling and positioning',
     1, 4800, [*b'$GPHDT,', Q, Q, Q, Q, Q, *b',T*', Q, Q, 13, 10],
     [(b'123.4' + b'31', pack('>H', 1234)), (b'359.9' + b'33', pack('>H', 3599))], hdt)
