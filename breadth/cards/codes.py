"""Clock recovery, pulse intervals and compact wire formats.

Digital fixtures only. Capture begins at the first firmware instruction.
OUT idles high. CLK and AUX are low when the lane parks. Time constants
are in core clocks. Independent decoders see no instructions or job data.
"""
CASES = []


def _case(name, family, rate, url, scope, code, decode, *trials, wide=False):
    CASES.append(dict(name=name, family=family, clock=rate, url=url, scope=scope,
                      asm='\n'.join(code + ['HALT']), decode=decode, trials=list(trials), wide=wide))


def _trial(data, ticks, index, result=None, line='out', **kw):
    tx = bytes.fromhex(data)
    return dict(tx=tx, ticks=ticks, damage=(line, index),
                expected=tx if result is None else bytes.fromhex(result), **kw)


def _require(value, error):
    if not value:
        raise ValueError(error)


def _edges(pin):
    return [k for k in range(1, len(pin)) if pin[k] != pin[k-1]]


def _low(out, count):
    edges = _edges(out)
    _require(out[0] and out[-1] and len(edges) == 2*count, 'framing')
    starts = edges[::2]
    return starts, [b-a for a, b in zip(starts, edges[1::2])]


def _stable(pin, k, n):
    values = pin[k:k+n]
    _require(len(values) == n and min(values) == max(values), 'unstable cell')
    return values[0]


def _uint(bits):
    v = 0
    for x in bits:
        v = (v << 1) | x
    return v


def _bytes(bits, lsb=False):
    _require(len(bits) % 8 == 0, 'partial byte')
    return bytes(_uint(bits[j:j+8][::-1] if lsb else bits[j:j+8])
                 for j in range(0, len(bits), 8))


def _hold(level, ticks):
    lines = [f'PIN OUT {level} {min(ticks, 256)}']
    for left in range(ticks-256, 0, -4096):
        lines.append(f'DELAY {min(left, 4096)}')
    return lines


def _arinc_code():
    lines = ['DELAY 180', 'byte:']
    # In each 40-tick cell assert one leg for 20, then return both to zero.
    # Pack the label in reverse bit order in the first queued byte.
    for i in range(8):
        lines += ['X_PAYLOAD', f'ANDI {1 << i}', f'JXZ zero{i}', 'DELAY 1',
                  'PIN CLK HIGH 18', f'JMP off{i}', f'zero{i}:', 'PIN AUX HIGH 20',
                  f'off{i}:', 'MASK UO 6 0 8', f'DELAY {4 if i == 7 else 8}']
    return lines + ['JLAST done', 'NEXT', 'JMP byte', 'done:', 'DELAY 180']


def _arinc(out, clk, aux):
    high = bytes(x | y for x,y in zip(clk, aux))
    starts = _edges(high)
    _require(len(starts) == 64 and starts[0] >= 160 and len(out)-starts[-1] >= 160,
             'ARINC word or interword idle')
    bits = []
    for j,k in enumerate(starts[::2]):
        _require(k == starts[0]+j*40 and starts[2*j+1]-k == 20, 'return to zero')
        pos, neg = _stable(clk,k,20), _stable(aux,k,20)
        _require(pos != neg, 'both legs asserted')
        bits.append(pos)
    _require(sum(bits)%2 == 1, 'ARINC odd parity')
    return _bytes(bits[:8])+_bytes(bits[8:], True)


_case('ARINC 429 bipolar word', 'Avionics framing', 4,
      'https://sitaltech.com/wp-content/uploads/2020/09/ARINC-429-IP-v11.pdf',
      'CLK and AUX represent the two active polarities of one synthetic 100 kbit/s return-to-zero word with reversed label and host parity, excluding bus voltage and label semantics.',
      _arinc_code(), _arinc, _trial('41 21 58 42', 1700, 192, '82 21 58 42', 'clk'),
      _trial('65 47 89 a3', 1700, 232, 'a6 47 89 a3', 'aux'), wide=True)


def _vpw_code():
    lines = ['DELAY 320', 'PIN OUT LOW 196', 'byte:']
    # After SOF the passive and active symbols alternate. A one is long
    # on the passive level and short on the active level.
    for i in range(8):
        level = 'HIGH' if i%2 == 0 else 'LOW'
        gap = 4 if i == 7 else 0  # JLAST, NEXT and JMP before the next byte
        one = 128 if i%2 == 0 else 64
        lines += ['X_PAYLOAD', f'ANDI {128 >> i}', f'JXZ zero{i}', 'DELAY 1',
                  f'PIN OUT {level} {one-6-gap}', f'JMP end{i}', f'zero{i}:',
                  f'PIN OUT {level} {192-one-4-gap}', f'end{i}:']
    return lines + ['JLAST last', 'NEXT', 'JMP byte', 'last:', 'DELAY 6', 'PIN OUT HIGH 200', 'DELAY 128']


def _vpw(out, clk, aux):
    edges = _edges(out)
    _require(len(edges) == 50 and out[0] and out[-1] and edges[1]-edges[0] == 200
             and len(out)-edges[-1] >= 300, 'VPW delimiters')
    widths = [b-a for a,b in zip(edges[1:],edges[2:])]
    _require(set(widths) <= {64,128}, 'VPW symbol duration')
    frame = _bytes([int((w == 128) != bool(i%2)) for i,w in enumerate(widths)])
    crc = 255
    for byte in frame[:-1]:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) & 255) ^ (0x1d if crc & 128 else 0)
    _require(frame[-1] == (crc ^ 255), 'J1850 check octet')
    return frame[:-1]


_case('J1850 VPW symbols', 'Automotive framing', 1,
      'https://www.nxp.com/docs/en/data-sheet/HC705V8GRS.pdf',
      'Inverted OUT carries six synthetic bytes including CRC using 64 and 128 µs active/passive symbols after SOF, excluding bus arbitration and application semantics.',
      _vpw_code(), _vpw, _trial('68 5a f1 59 aa 0f', 7100, 380, '68 5a f1 59 aa'),
      _trial('68 70 50 41 ce 8f', 7100, 548, '68 70 50 41 ce'))


def _dcc_code():
    lines = ['DELAY 16', 'pre:', 'PIN OUT LOW 58', 'PIN OUT HIGH 56',
             'LOOP 14 pre', 'DELAY 1', 'separator:', 'PIN OUT LOW 100', 'PIN OUT HIGH 96']
    for i in range(8):
        lines += ['X_PAYLOAD', f'ANDI {128 >> i}', f'JXZ zero{i}', 'DELAY 1',
                  'PIN OUT LOW 58', 'PIN OUT HIGH 52', f'JMP end{i}', f'zero{i}:',
                  'PIN OUT LOW 100', 'PIN OUT HIGH 96', f'end{i}:']
    return lines + ['JLAST stop', 'NEXT', 'JMP separator', 'stop:', 'DELAY 2',
                    'PIN OUT LOW 58', 'PIN OUT HIGH 58', 'PIN OUT LOW 58', 'PIN OUT HIGH 58']


def _dcc(out, clk, aux):
    starts, widths = _low(out, 43)
    bits = []
    for i, w in enumerate(widths[:-1]):
        _require(w in (58,100) and starts[i+1]-starts[i] == 2*w, 'DCC half-period')
        bits.append(int(w == 58))
    _require(all(bits[:14]) and bits[-1] and not any(bits[14:41:9]), 'DCC delimiters')
    frame = _bytes(sum((bits[i:i+8] for i in (15,24,33)), []))
    _require(frame[0] ^ frame[1] == frame[2], 'DCC XOR')
    return frame[:2]


_case('NMRA DCC baseline packet', 'Track signaling', 1,
      'https://www.nmra.org/sites/default/files/standards/sandrp/DCC/S/s-92-2004-07.pdf#page=3',
      'OUT is a logic polarity signal for a baseline packet with 58 or 100 µs half-bits and XOR byte, with no track driver or equipment attached.',
      _dcc_code(), _dcc, _trial('03 60 63', 7300, 40, '03 60'),
      _trial('55 40 15', 7300, 906, '55 40'))


def _sir(out, clk, aux):
    changes = _edges(out)
    _require(changes and out[0] and out[-1], 'idle or start pulse')
    start = changes[0]
    bits = []
    for j in range(10):
        k = start+j*625
        bits.append(_stable(out, k, 117))
        _require(_stable(out, k+117, 508), 'SIR return to idle')
    _require(bits[0] == 0 and bits[-1] == 1 and all(out[start+6250:]), 'SIR character')
    return _bytes(bits[1:9], True)


_case('IrDA SIR baseband', 'Optical line coding', 12,
      'https://onlinedocs.microchip.com/oxy/GUID-527A0A5A-0B8A-4DBE-8749-5C9AF0D6E363-en-US-4/GUID-089D25FC-4C2C-4D1E-AF95-9C2ECF1992FC.html',
      'Inverted OUT emits one 19,200 bit/s 8N1 character with 3/16 pulses rounded to 117 of 625 ticks, excluding optical hardware and IrLAP framing.',
      ['DELAY 29', 'PAYLOAD', 'PIN OUT LOW 117', 'PIN OUT HIGH 254', 'DELAY 254',
       'bit:', 'SEND OUT LSB 117', 'PIN OUT HIGH 254', 'DELAY 252', 'LOOP 8 bit',
       'DELAY 626'], _sir, _trial('03', 6400, 55), _trial('b2', 6400, 880))


def _spw_code():
    # Data and strobe XOR alternate 1,0. Branches select the pair atomically.
    lines = ['DELAY 12', 'MASK UO 6 2 8', 'DELAY 1', 'MASK UO 6 0 5']
    for i in range(9):
        n = 4 if i == 7 else 5
        lines += ['X_PAYLOAD', f'ANDI {1 << (i%8)}', f'JXZ zero{i}', 'DELAY 1',
                  f'MASK UO 6 {6 if i%2 else 2} {n-2}', f'JMP end{i}', f'zero{i}:',
                  f'MASK UO 6 {0 if i%2 else 4} {n}', f'end{i}:']
        if i == 7:
            lines.append('NEXT')
    return lines + ['DELAY 4', 'MASK UO 6 6 8', 'DELAY 1', 'MASK UO 6 4 8',
                    'DELAY 1', 'MASK UO 6 0 8', 'DELAY 1']


def _spw(out, clk, aux):
    phase = bytes(d ^ s for d,s in zip(clk,aux))
    edges = _edges(phase)
    _require(len(edges) == 14 and not any(clk[:edges[0]]+aux[:edges[0]]), 'data/strobe start')
    bits = []
    for i,k in enumerate(edges):
        _require(k == edges[0]+9*i, 'recovered clock')
        bits.append(_stable(clk,k,9))
        _stable(aux,k,9)
    _require(bits[:2] == [1,0] and bits[11:] == [1,0,0], 'character type or FCT')
    _require(sum(bits[2:12])%2 == 1, 'SpaceWire parity')
    return _bytes(bits[2:10], True)


_case('SpaceWire data and strobe', 'Spacecraft links', 90,
      'https://www.star-dundee.com/spacewire/spacewire-users-guide/spacewire-links/character-level/spacewire-characters/',
      'At 10 Mbit/s CLK carries data and AUX strobe for one byte between assumed and emitted flow-control tokens with host-supplied parity, omitting LVDS and link startup.',
      _spw_code(), _spw, _trial('96 00', 150, 17, '96', 'clk'),
      _trial('31 01', 150, 50, '31', 'aux'), wide=True)


def _ccsds_code():
    code = ['JMP main', 'octet:', 'SEND OUT MSB 4', 'PIN CLK HIGH 4',
            'PIN CLK LOW 2', 'LOOP 8 octet', 'RET', 'main:']
    for v in [0x1a, 0xcf, 0xfc, 0x1d]:
        code += [f'BYTE {v}', 'DELAY 3', 'CALL octet']
    for i,mask in enumerate([0xff, 0x48, 0x0e, 0xc0, 0x9a]):
        code.append('NEXT' if i else 'DELAY 1')
        code += ['X_PAYLOAD', f'XORI {mask}', 'TX_X', 'CALL octet']
    return code


def _ccsds(out, clk, aux):
    edges = _edges(clk)
    _require(not clk[0] and len(edges) == 144, 'clock count')
    bits = []
    for i,k in enumerate(edges[::2]):
        _require(edges[2*i+1] == k+4, 'clock width')
        if i:
            _require(k-edges[i*2-2] == (12 if i%8 else 19),
                     'clock or byte gap')
        bits.append(_stable(out,k-4,8))
    _require(_uint(bits[:32]) == 0x1acffc1d, 'attached sync marker')
    pn = [1]*8
    for i in range(32):
        pn.append(pn[i]^pn[i+3]^pn[i+5]^pn[i+7])
    return _bytes([x^y for x,y in zip(bits[32:],pn)])


_case('CCSDS sync and randomization', 'Space telemetry', 12,
      'https://ccsds.org/Pubs/101x0b6s.pdf#page=39',
      'OUT sends the unrandomized 32-bit marker and first five randomized octets on a bench clock CLK with byte gaps, excluding full transfer frames, error correction and modulation.',
      _ccsds_code(), _ccsds, _trial('00 21 03 74 00', 1000, 14, line='clk'),
      _trial('04 31 78 81 06', 1000, 16, line='clk'), wide=True)


def _manchester(first, last, half):
    words = []
    for i in range(first, last-1, -1):
        words += [f'MANCHESTER {i}', f'SEND OUT MSB {half}', f'SEND OUT MSB {half-(i!=last)}']
    return words


def _rising_ones(pin, k, n, half):
    bits = []
    for i in range(n):
        start = k+i*2*half
        a,b = _stable(pin,start,half), _stable(pin,start+half,half)
        _require(a!=b, 'missing Manchester transition')
        bits.append(b)
    return bits


def _unio_code():
    # The master releases SCIO during both slave slots via an assumed buffer.
    # Test the idle level in the first slot and both halves of SAK in the second.
    pair = ['PIN OUT HIGH 20', 'PIN OUT LOW 20', 'PIN OUT LOW 20', 'PIN OUT HIGH 20']
    mak = ['PIN OUT LOW 20', 'PIN OUT HIGH 20']
    return (['DELAY 650', 'PIN OUT LOW 5'] + pair*4 + mak +
            ['TEST IN HIGH 37', 'X_PAYLOAD', 'XORI 255'] + _manchester(7,0,20) + mak +
            ['DELAY 10', 'TEST IN LOW 20', 'TEST IN HIGH 10', 'LDX 0', 'RX_X'])


def _unio(out, clk, aux):
    edges = _edges(out)
    _require(edges and edges[0]>=600 and not _stable(out,edges[0],5), 'standby or header pulse')
    k = edges[0]+5
    _require(_uint(_rising_ones(out,k,9,20))==0xab, 'start header or MAK')
    _require(_stable(out,k+360,40), 'header NoSAK slot')
    address = _rising_ones(out,k+400,9,20)
    _require(address[8] and all(out[k+760:]), 'address MAK or release')
    return _bytes(address[:8])


_case('UNI/O address handshake', 'Single-wire memory', 1,
      'https://ww1.microchip.com/downloads/en/devicedoc/22076d.pdf',
      'At 25 kbit/s OUT sends standby, header and an eight-bit address with MAKs while IN checks NoSAK and SAK, assuming an external buffer releases both slave slots and omitting memory commands.',
      _unio_code(), _unio,
      _trial('a0', 1460, 671, input=[(1415,0),(1435,1)]),
      _trial('a3', 1460, 1276, input=[(1419,0),(1437,1)]))


def _asi(out, clk, aux):
    edges = _edges(out)
    _require(edges and edges[0]>=12, 'missing start')
    k = edges[0]-12
    bits = _rising_ones(out,k,7,12)
    _require(bits[0]==0 and bits[-1]==1 and all(out[k+168:]), 'slave response framing')
    _require(sum(bits[:-1])%2==0, 'AS-i parity')
    return bytes([_uint(bits[1:5])])


_case('AS-Interface slave response', 'Industrial line coding', 4,
      'https://cache.industry.siemens.com/dl/files/840/26250840/att_109960/v1/AS-Interface_System-Manual_2008-11_X-2010-09_en-US.pdf#page=68',
      'OUT carries a packed seven-bit slave reply with 6 µs Manchester cells and host parity before pulse shaping, omitting the master call and analog interface.',
      ['DELAY 40','X_PAYLOAD','XORI 255'] + _manchester(6,0,12) + ['LDX 0','RX_X'],
      _asi, _trial('25', 236, 92, '09'), _trial('1f', 236, 145, '07'))


def _mfm_code():
    # Missing-clock A1 words followed by normal FE, then a live cylinder byte.
    sync = '0100010010001001'*3 + '0101010101010100'
    pulses = [16*i for i,v in enumerate(sync) if v=='1']
    code = [f'DELAY {12+pulses[0]}']
    for a,b in zip(pulses, pulses[1:]+[1024-5]):
        code += ['PIN OUT LOW 2', f'PIN OUT HIGH {b-a-2}']
    for j in range(16):
        # A clock pulse requires two adjacent zeros. FE leaves a trailing zero.
        shift = 7-j//2
        mask = ((3 if j%2==0 else 1) << shift) & 255
        code += ['X_PAYLOAD', 'DELAY 1' if j%2==0 else 'XORI 255', f'ANDI {mask}',
                 f'JXZ pulse{j}', 'DELAY 1', 'PIN OUT HIGH 9', f'JMP done{j}',
                 f'pulse{j}:', 'PIN OUT LOW 2', 'PIN OUT HIGH 9', f'done{j}:']
    return code + ['DELAY 5']


def _mfm(out, clk, aux):
    edges = _edges(out)
    _require(edges and edges[0]>=16, 'first flux pulse')
    begin = edges[0]-16
    slots = []
    for i in range(80):
        k = begin+16*i
        slots.append(1-_stable(out,k,2))
        _require(_stable(out,k+2,14), 'flux pulse position or width')
    _require(all(out[begin+1280:]), 'additional flux pulses')
    _require(_uint(slots[:48])==0x448944894489, 'missing-clock A1 marks')
    prev = 1
    for clock,bit in zip(slots[48::2],slots[49::2]):
        _require(clock == (not (prev or bit)), 'MFM clock rule')
        prev = bit
    _require(_uint(slots[49:64:2])==0xfe, 'ID address mark')
    return _bytes(slots[65::2])


_case('IBM System 34 MFM ID prefix', 'Magnetic recording', 8,
      'https://www.cpcwiki.eu/index.php/IBM_System_34_double_density_format',
      'Active-low OUT pulses mark flux transitions for three special A1 words, FE and a cylinder at 250 kbit/s, excluding the remaining ID fields, CRC and analog channel.',
      _mfm_code(), _mfm, _trial('0a', 1310, 29), _trial('37', 1310, 1069))
