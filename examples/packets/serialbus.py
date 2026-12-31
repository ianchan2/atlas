"""Read-only digital exchanges. A parses the peer, B listens to A's wire.

The peer drives the exact nominal UART rate rounded at each edge. Programs
use integer cells at 0.16% above nominal and re-lock on every start. A valid
command must match in full. A mismatched byte suppresses the response.
"""
import re

CASES = []


def need(ok, why):
    if not ok:
        raise ValueError(why)


def edges(message, baud, mhz, first):
    """Asynchronous source, no inter-character padding or per-bit drift."""
    result = []
    last = 1
    for j, value in enumerate(message):
        word = (value << 1) | 512
        for i in range(10):
            level = (word >> i) & 1
            if level != last:
                result.append((first + round((10*j+i)*mhz*1_000_000/baud), level))
            last = level
    return result


def unpack(line, width):
    """Decode all edge-aligned characters without access to the queued data."""
    raw, starts = bytearray(), []
    pos = 0
    while True:
        start = line.find(b'\x00', pos)
        if start < 0:
            break
        starts.append(start)
        cells = []
        for b in range(10):
            left = start+b*width
            chunk = line[left:left+width]
            need(len(chunk) == width and chunk.count(chunk[0]) == width, 'split or short UART cell')
            cells.append(chunk[0])
        need(cells[0] == 0 and cells[9] == 1, '8N1 framing')
        raw.append(sum(bit << i for i, bit in enumerate(cells[1:9])))
        pos = start + 10*width
    need(starts and starts[0] > 0 and pos < len(line), 'missing message or idle')
    return bytes(raw), starts


def begin(width, listen=False):
    # Long wait only for the first edge. Later starts are reacquired after
    # the preceding stop midpoint. CALL / RET never nests.
    code = ['JMP entry', 'read:', 'WAIT IN LOW 5', f'DELAY {width//2-1}',
            f'TEST IN LOW {width}'] + [f'TAKE IN LSB {width}']*8 + ['TEST IN HIGH 1', 'RET']
    if not listen:
        code += ['write:', f'PIN OUT LOW {width}'] + [f'SEND OUT LSB {width}']*8
        code += [f'PIN OUT HIGH {width}', 'RET']
    return code + ['entry:'] + (['WAIT IN LOW 256'] if listen else [])


def check_bytes(data, label):
    code = []
    for i, byte in enumerate(data):
        code += ['CALL read', f'LDX {byte}', 'X_XOR_RX', f'JXZ {label}{i}', 'JMP reject', f'{label}{i}:']
    return code


def emit(data):
    return [op for byte in data for op in (f'BYTE {byte}', 'CALL write')]


def fields(n):
    return ['CALL read'] + ['NEXT', 'CALL read']*(n-1)


def listener(width, skip, count):
    # The observer returns raw fields. Discard only a known prefix whose
    # start and stop bits are still tested. Python checks every prefix bit.
    return begin(width, True) + ['CALL read']*skip + fields(count) + ['HALT']


def response(prefix, start, count, total, suffix, ascii_digits=False):
    """Select an interval of the shared queue, honoring every reservation."""
    code = emit(prefix) + ['NEXT']*start
    for i in range(count):
        if i:
            code += ['NEXT']
        code += ['X_PAYLOAD', 'ADDI 48', 'TX_X'] if ascii_digits else ['PAYLOAD']
        code += ['CALL write']
    return code + emit(suffix) + ['NEXT']*(total-start-count)


def responder(width, routes, selector, n):
    """Dispatch on one byte, require the entire remaining tail before replying."""
    first = routes[0][0]
    need(all(req[:selector] == first[:selector] for req, _ in routes), 'prefix disagreement')
    need(len({req[selector] for req, _ in routes}) == len(routes), 'ambiguous opcode')
    code = begin(width) + check_bytes(first[:selector], 'prefix')
    # Save the actual selector for host readback while checking the trailer.
    code += ['CALL read', 'X_RX', 'CRC_HI_X']
    for i, (req, _) in enumerate(routes):
        code += ['X_RX', f'XORI {req[selector]}', f'JXZ route{i}']
    code += ['JMP reject']
    for i, (req, send) in enumerate(routes):
        code += [f'route{i}:'] + check_bytes(req[selector+1:], f'tail{i}_')
        code += ['X_CRC_HI', 'RX_X', f'DELAY {width}'] + send + ['JMP done']
    return code + ['reject:', 'LDX 0', 'RX_X'] + ['NEXT']*(n-1) + ['done:', 'HALT']


def add(name, family, url, scope, clock, code, monitor, watch, listen_scope, decode, tests):
    CASES.append(dict(name=name, family=family, url=url, scope=scope, clock=clock,
                      asm='\n'.join(code), listener='\n'.join(monitor),
                      listen_expect=lambda t: watch(t['expected']), listen_scope=listen_scope,
                      decode=decode, trials=tests))


def reply_case(name, family, url, scope, routes, selector, samples, valid,
               skip, count, *, width=104, mhz=1, baud=9600, monitor=None, watch=None,
               listen_scope=None, return_check=False):
    n = len(samples[0][1])
    code = responder(width, routes, selector, n)

    def decode(out, clk, aux):
        raw, starts = unpack(out, width)
        need(all(10*width <= b-a <= 11*width for a,b in zip(starts, starts[1:])), 'extra idle cell')
        need(valid(raw), 'response grammar or check byte')
        return raw

    trials = []
    for i, (index, payload, answer) in enumerate(samples):
        req = routes[index][0]
        start = 63 if i < 2 else 177
        end = start + round(10*len(req)*mhz*1_000_000/baud)
        rx = bytes([req[selector]]) + bytes(n-1)
        if return_check:
            rx = rx[:1] + answer[-1:]
        trials.append(dict(tx=payload, rx=rx, expected=answer, input=edges(req, baud, mhz, start),
                           ticks=end+len(answer)*(10*width+12)+4*width,
                           damage=('out', end+10*width+16)))
    add(name, family, url, scope, mhz, code, monitor or listener(width, skip, count),
        watch or (lambda raw: raw[skip:skip+count]),
        listen_scope or f'B checks 8N1 framing and returns {count} consecutive bytes after {skip} prefix bytes. The pin decoder checks the full packet.',
        decode, trials)


# 1. Two complete controller exchanges. State 0 selects stored charge and
# capacity. State 2 selects voltage and current. A fresh sensor interval
# separates Sensors from Query List. Other states suppress the second request.
def oi():
    code = begin(52) + ['PAYLOAD', 'CALL write'] + emit([21])
    code += ['WAIT IN LOW 32', 'CALL read', 'JRXZ stored', 'X_RX', 'XORI 2', 'JXZ charging',
             'NEXT', 'NEXT', 'NEXT', 'NEXT', 'JMP done', 'stored:', 'LDX 25', 'JMP waitgap',
             'charging:', 'LDX 22', 'waitgap:'] + ['DELAY 4000']*4
    code += emit([149, 2]) + ['TX_X', 'CALL write', 'ADDI 1', 'TX_X', 'CALL write',
                             'NEXT', 'WAIT IN LOW 40'] + fields(4) + ['done:', 'HALT']
    monitor = begin(52, True) + fields(2) + ['NEXT'] + ['DELAY 4096']*3 + ['WAIT IN LOW 160']
    monitor += fields(4) + ['HALT']

    def decode(out, clk, aux):
        packet, starts = unpack(out, 52)
        need(len(packet) == 6 and packet[:4] == bytes([142, 21, 149, 2]), 'OI operation')
        need(packet[4:] in (b'\x16\x17', b'\x19\x1a'), 'OI packet order')
        need(starts[2]-starts[0] >= 15000, 'sensor update interval')
        need(all(520 <= starts[i]-starts[i-1] <= 532 for i in (1, 3, 4, 5)), 'OI byte gap')
        return packet

    tests = []
    for state, data, pair in [(0, '04790bb8', '191a'), (2, '3a98023a', '1617'),
                              (2, '3b10019e', '1617')]:
        data = bytes.fromhex(data)
        stim = edges([state], 19200, 1, 1351) + edges(data, 19200, 1, 20500 if state == 0 else 20730)
        tests.append(dict(tx=bytes([142, 0, 0, 0, 0]), rx=bytes([state])+data, input=stim,
                          ticks=23200, expected=bytes.fromhex('8e159502'+pair),
                          damage=('out', 499)))
    add('Create 2 OI adaptive Query List', 'Passive robot telemetry',
        'https://efcms.engr.utk.edu/ef230-2023-08/projects/roomba-s/create_2_Open_Interface_Spec.pdf#page=19',
        'At nominal 19,200 baud in an existing passive session, a charging-state read on IN selects one of two Query Lists on OUT after 16 ms and retrieves both 16-bit values without mode changes or streaming.',
        1, code, monitor, bytes, 'B receives all six outgoing bytes across the sensor update interval.',
        decode, tests)


oi()

# 2. Fixed snapshot, two inquiries, four nibbles each.
lens = bytes.fromhex('01030a0f 060b0204')
reply_case('VISCA lens position inquiries', 'Lens telemetry',
           'https://amber.co.nz/Documents/CAM-200-PTZ_ViscaAPI_210907.pdf#page=3',
           'On nominal 9,600-baud logic pins, address 1 answers either a zoom or focus position inquiry with four nibble bytes and FF termination, excluding motion commands and the electrical driver.',
           [(bytes([129, 9, 4, cmd, 255]), response(b'\x90\x50', offset, 4, 8, b'\xff'))
            for cmd, offset in [(71, 0), (72, 4)]], 3,
           [(0, lens, bytes.fromhex('905001030a0fff')), (1, lens, bytes.fromhex('9050060b0204ff'))],
           lambda b: len(b) == 7 and b[:2] == b'\x90\x50' and max(b[2:6]) < 16 and b[-1] == 255, 0, 7)

# 3. Immediate dynamic and stable snapshots of the same scale.
mass = bytes([3, 6, 0, 3, 6, 2])
reply_case('MT-SICS weighing replies', 'Laboratory balance',
           'https://www.mt.com/dam/product_organizations/industry/apw/generic/11781363_La_MAN_RM_MTSICS-APW_en.pdf#page=10',
           'S and SI on IN select stable or immediate dynamic snapshots with a ten-column gram value and CRLF on OUT at nominal 9,600 baud, excluding stabilization latency and scale hardware.',
           [(b'S\r\n', response(b'S S     14.', 0, 3, 6, b' g\r\n', True)),
            (b'SI\r\n', response(b'S D     14.', 3, 3, 6, b' g\r\n', True))], 1,
           [(0, mass, b'S S     14.360 g\r\n'), (1, mass, b'S D     14.362 g\r\n')],
           lambda b: len(b) == 18 and re.fullmatch(rb'S [SD]     [1-9]\d\.\d{3} g\r\n', b),
           6, 8, monitor=begin(104, True) + ['CALL read']*2 + ['CALL read', 'NEXT'] +
           ['CALL read']*5 + fields(6) + ['NEXT'] + ['CALL read']*4 + ['HALT'],
           watch=lambda b: b[2:3]+b[8:14]+b[-1:],
           listen_scope='B frames all 18 characters, returning status, the six visible weight characters and final LF.')

# 4. ADAM-4017 channel readings. The fixture is in engineering units and
# checksum mode is disabled. Four digits per channel are supplied numerically.
volts = bytes([2, 4, 6, 7, 8, 2, 1, 0])
reply_case('ADAM-4017 addressed analog input', 'Industrial analog inputs',
           'https://advdownload.advantech.com/productfile/Downloadfile3/1-2AZ5E3C/ADAM-4000_Series_User_manual_Ed.8_FINAL.pdf#page=113',
           'At nominal 9,600 baud on separate logic pins, module 12h answers channel 0 or 7 with signed engineering units and CR, with optional checksum disabled and no RS-485 direction control.',
           [(b'#120\r', response(b'>+1.', 0, 4, 8, b'\r', True)),
            (b'#127\r', response(b'>-2.', 4, 4, 8, b'\r', True))], 3,
           [(0, volts, b'>+1.2467\r'), (1, volts, b'>-2.8210\r')],
           lambda b: re.fullmatch(rb'>[+-]\d\.\d{4}\r', b), 1, 8)

# 5. The response prefix and length change with the requested property.
def projector_monitor():
    code = begin(104, True) + ['CALL read', 'X_RX', 'NEXT', 'XORI 80', 'JXZ power']
    return code + ['CALL read']*6 + ['JMP digits', 'power:'] + ['CALL read']*3 + ['digits:'] + fields(4) + ['HALT']


reply_case('ESC/VP21 projector status', 'Projection equipment',
           'https://download.epson.eu/pub/download/3211/epson321113eu.pdf#page=4',
           'At nominal 9,600 baud the IN query selects a power or input-source reply on OUT including equals, CR and the ready colon, excluding startup, error handling and RS-232 voltages.',
           [(b'PWR?\r', response(b'PWR=', 0, 2, 4, b'\r:', True)),
            (b'SOURCE?\r', response(b'SOURCE=', 2, 2, 4, b'\r:', True))], 0,
           [(0, b'\0\1\2\1', b'PWR=01\r:'), (1, b'\0\1\2\1', b'SOURCE=21\r:')],
           lambda b: re.fullmatch(rb'(PWR=0[0-5]|SOURCE=(1[014]|2[014]|4[012]))\r:', b),
           0, 5, monitor=projector_monitor(), watch=lambda b: b[:1]+b[-4:],
           listen_scope='B branches on the first reply byte, then returns that byte, both digits, CR and the ready colon.')

# 6. Query the instrument's two enable masks without modifying registers.
reply_case('SIM922 IEEE 488.2 enable queries', 'Instrument status',
           'https://www.thinksrs.com/downloads/pdfs/manuals/SIM922m.pdf#page=29',
           'The nominal 9,600-baud serial IN recognizes *ESE? or *SRE? and OUT returns the selected two-digit mask plus CRLF, assuming ready flow control and excluding the parallel bus and other commands.',
           [(b'*ESE?\n', response(b'', 0, 2, 4, b'\r\n', True)),
            (b'*SRE?\n', response(b'', 2, 2, 4, b'\r\n', True))], 1,
           [(0, bytes([1,6,3,2]), b'16\r\n'), (1, bytes([1,6,3,2]), b'32\r\n')],
           lambda b: re.fullmatch(rb'[1-9]\d\r\n', b), 0, 4)

# 7. SICK binary telegram. The fixed response body before state has XOR
# 0x1f, independent of the STX and length words. B folds the final two
# actual wire bytes into that seed and reports the residue as a third byte.
def cola_valid(raw):
    if len(raw) != 28 or raw[:4] != b'\x02'*4:
        return False
    if int.from_bytes(raw[4:8], 'big') != len(raw)-9:
        return False
    xor = 0
    for byte in raw[8:]:
        xor ^= byte
    return raw[8:-2] == b'sRA SCdevicestate ' and raw[-2] <= 3 and xor == 0


def cola_monitor():
    code = begin(52, True) + check_bytes(b'\x02'*4 + b'\0\0\0\x13sRA SCdevicestate ', 'lead')
    return code + ['CALL read', 'X_RX', 'XORI 31', 'NEXT', 'CALL read', 'X_XOR_RX',
                   'NEXT', 'RX_X', 'JMP finish', 'reject:', 'LDX 255', 'RX_X', 'NEXT', 'NEXT',
                   'finish:', 'HALT']


cola_send = emit(b'\x02'*4 + b'\0\0\0\x13sRA SCdevicestate ')
cola_send += ['X_PAYLOAD', 'TX_X', 'CALL write', 'XORI 31', 'TX_X', 'CALL write']
reply_case('CoLa-B device state', 'Industrial ranging sensor',
           'https://cdn.sick.com/media/docs/1/31/331/operating_instructions_lms1xx_2d_lidar_sensor_en_im0031331.pdf#page=153',
           'At nominal 57,600 baud an LMS1xx logic-side host port checks the complete binary sRN SCdevicestate on IN and emits the length-framed sRA reply with computed XOR on OUT, excluding scans and physical signaling.',
           [(b'\x02'*4+b'\0\0\0\x11sRN SCdevicestate\x30', cola_send)], 25,
           [(0, b'\x01', b'\x02\x02\x02\x02\0\0\0\x13sRA SCdevicestate \x01\x1e'),
            (0, b'\x03', b'\x02\x02\x02\x02\0\0\0\x13sRA SCdevicestate \x03\x1c')],
           cola_valid, 26, 2, width=52, mhz=3, baud=57600, monitor=cola_monitor(),
           watch=lambda b: b[-2:]+b'\0',
           listen_scope='B checks the full fixed prefix, captures state and checksum and returns the folded XOR residue.')


# 8. MH-Z19B. Compute -(0x86 + high + low) modulo 256. First form
# ~high + 123, then subtract each set bit of low from RX.
def co2_send():
    code = emit(b'\xff\x86') + ['PAYLOAD', 'CALL write', 'X_PAYLOAD', 'XORI 255', 'ADDI 123',
                               'CRC_LO_X', 'NEXT', 'PAYLOAD', 'CALL write', 'X_CRC_LO', 'RX_X']
    for i in range(8):
        code += ['X_PAYLOAD', f'ANDI {1<<i}', f'JXZ skip{i}', 'X_RX', f'ADDI {256-(1<<i)}',
                 'RX_X', f'skip{i}:']
    return code + emit(bytes(4)) + ['TX_RX', 'CALL write']


def co2_valid(raw):
    return (len(raw) == 9 and raw[:2] == b'\xff\x86' and raw[4:8] == bytes(4) and
            0 < int.from_bytes(raw[2:4], 'big') <= 5000 and sum(raw[1:]) % 256 == 0)


reply_case('MH-Z19B CO2 concentration', 'Gas sensor readout',
           'https://www.winsen-sensor.com/d/files/infrared-gas-sensor/ndir-co2-sensor/mh-z19b-co2-manual%28ver1_6%29.pdf#page=7',
           'At nominal 9,600 baud the digital IN checks the nine-byte 86h read, then OUT returns a 16-bit concentration with four reserved zero bytes and a computed additive check byte, excluding calibration and gas sensing.',
           [(bytes.fromhex('ff0186000000000079'), co2_send())], 2,
           [(0, b'\x01\xf4', bytes.fromhex('ff8601f40000000085')),
            (0, b'\x04\xd2', bytes.fromhex('ff8604d200000000a4')),
            (0, b'\x07\xff', bytes.fromhex('ff8607ff0000000074'))],
           co2_valid, 1, 8, return_check=True)
