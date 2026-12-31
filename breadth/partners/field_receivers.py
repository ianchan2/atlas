"""Pin-sampling counterparts. The only data input to these programs is lane B's UI5."""


def rail():
    seq = []
    for i in range(2):
        if i:
            seq.append('NEXT')
        seq += ['WAIT IN LOW 8', 'DELAY 5'] + ['TAKE IN LSB 4']*8 + ['TEST IN HIGH 1']
    return seq


def carrier():
    seq = []
    for i in range(4):
        if i:
            seq.append('NEXT')
        seq += [f'b{i}:', 'WAIT IN LOW 12', 'DELAY 727', 'TAKE IN MSB 1', 'DELAY 582', f'LOOP 8 b{i}']
        seq += ['WAIT IN LOW 8', 'DELAY 1310', 'TEST IN HIGH 1']
    return seq


def boiler():
    seq = ['WAIT IN LOW 8', 'DELAY 749', 'TEST IN HIGH 1', 'DELAY 999']
    for i in range(4):
        seq += [f'b{i}:', 'TAKE IN MSB 1', 'DELAY 997', f'LOOP 8 b{i}']
        seq.append('NEXT' if i < 3 else 'DELAY 1')
    return seq + ['TEST IN HIGH 1']


def building():
    seq = ['WAIT IN LOW 128', 'DELAY 1150', 'TEST IN HIGH 1']
    for i in range(6):
        seq += ['WAIT IN LOW 6', 'DELAY 1150', 'TEST IN HIGH 1']
    for i in range(2):
        if i:
            seq.append('NEXT')
        seq += ['WAIT IN LOW 6', 'DELAY 119'] + ['TAKE IN LSB 104']*8
        seq += ['DELAY 108', 'TEST IN HIGH 1']
    return seq


def heartbeat():
    fields = (253, 9, 0, 0, None, None, 1, 0, 0, 0, 0, 0, 0, 0, 2, 3, 0, None, 3, None, None)
    seq = []
    for i, value in enumerate(fields):
        seq += ['WAIT IN LOW 8', 'DELAY 155']
        if value is None:
            seq += ['TAKE IN LSB 104']*8
        else:
            seq += [f'TEST IN {(value>>k)&1} 104' for k in range(8)]
        seq.append('TEST IN HIGH 1')
        if value is None and i + 1 < len(fields):
            seq.append('NEXT')
    return seq


def sport():
    seq = ['WAIT IN LOW 192', 'CALL sample']
    for i in range(7):
        seq += ['NEXT', 'WAIT IN LOW 4', 'CALL sample']
    seq += ['JMP end', 'sample:', 'DELAY 311'] + ['TAKE IN LSB 208']*8
    seq += ['TEST IN HIGH 1', 'X_RX', 'XORI 125', 'JXZ escaped', 'RET',
            'escaped:', 'WAIT IN LOW 4', 'DELAY 311']
    seq += ['TAKE IN LSB 208']*8 + ['TEST IN HIGH 1', 'X_RX', 'XORI 32', 'RX_X', 'RET', 'end:']
    return seq


def heartbeat_fields(t):
    sequence, system, state = t['tx']
    stream = bytes([9, 0, 0, sequence, system, 1, 0, 0, 0, 0, 0, 0, 0, 2, 3, 0, state, 3, 50])
    check = 0xffff
    for b in stream:
        x = (check ^ b) & 255
        x ^= (x << 4) & 255
        check = (check >> 8) ^ (x << 8) ^ (x << 3) ^ (x >> 4)
    return t['tx'] + (check ^ 65535).to_bytes(2, 'little')


def attach(card):
    entries = {
        'MAVLink 2 HEARTBEAT': (heartbeat, heartbeat_fields,
            'B validates the fixed bytes and returns sequence, system, state and both checksum bytes for host comparison.'),
        'FrSky S.Port altitude': (sport, lambda t: t['tx'],
            'B reverses byte stuffing and returns all eight octets. Software checks the sum and quote rules.'),
        'RailCom channel 1 address': (rail, lambda t: t['tx'],
            'B resynchronizes to both start bits and returns the two encoded symbols. Software checks the constant weight and ID.'),
        'DiSEqC committed switch': (carrier, lambda t: t['expected'],
            'B reacquires each burst, samples a possible late carrier pulse and recovers the four bytes. Software checks the parity and periods.'),
        'OpenTherm temperature reply': (boiler, lambda t: t['tx'],
            'B samples the second half of each bit after the start transition and returns the four raw bytes including the parity bit.'),
        'KNX TP1 group write': (building, lambda t: t['tx'][::2],
            'B locks to each start pulse and returns the value octet and check octet. Software checks their parity.')
    }
    if card['name'] in entries:
        make, expect, summary = entries[card['name']]
        card.update(listener='\n'.join(make()+['HALT']), listen_expect=expect, listen_scope=summary)
