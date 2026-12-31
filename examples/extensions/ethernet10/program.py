"""Build a synchronous serial Ethernet ARP responder in four lane programs."""
from itertools import groupby


def body(peer, reply=False):
    """One family of Ethernet frames. The peer number is the sole free octet."""
    pmac = bytes([2, 0, 0, 0, 0, peer])
    amac = bytes.fromhex('02 00 00 00 00 01')
    pip, aip = bytes([192, 0, 2, peer]), bytes([192, 0, 2, 1])
    hdr = bytes.fromhex('08 06 00 01 08 00 06 04 00')
    if reply:
        data = pmac + amac + hdr + b'\x02' + amac + aip + pmac + pip
    else:
        data = b'\xff'*6 + pmac + hdr + b'\x01' + pmac + pip + bytes(6) + aip
    return data + bytes(18)


def fcs(data):
    # Bit-serial recurrence used at assembly time. Independent peer uses zlib.
    state = 0xffffffff
    for byte in data:
        for k in range(8):
            fb = (state ^ (byte >> k)) & 1
            state = (state >> 1) ^ (0xedb88320 if fb else 0)
    return (state ^ 0xffffffff).to_bytes(4, 'little')


def fold(j, reply):
    # CRC of a fixed-length family is affine over GF(2). Compute the
    # image of zero and eight differences. The lane combines them from the
    # received peer number at run time. X_CRC_LO holds that number, not a CRC.
    seed = fcs(body(0, reply))[j]
    ops = [f'# Combine peer contributions for FCS octet {j}', f'LDX {seed}', 'RX_X']
    for k in range(8):
        delta = seed ^ fcs(body(1 << k, reply))[j]
        label = f'f{j}_{k}'
        ops += ['X_CRC_LO', f'ANDI {1<<k}', f'JXZ {label}',
                'X_RX', f'XORI {delta}', 'RX_X', label+':']
    return ops


def parser():
    # UIO4 has a three-tick delay, UI5 two. A DV rise on edge e puts
    # the first TAKE at e+7, sampling e+5. Thereafter 72 ticks per byte.
    p = ['.lane B 8', '.pin DV UIO4', '.pin RXD UI5',
         'WAIT DV HIGH 64', 'DELAY 1']
    template = b'\x55'*7 + b'\xd5' + body(0)
    variable = {19, 35, 39, 68, 69, 70, 71}
    i = 0
    while i < 72:
        tag = f'octet{i}'
        if i in variable:
            p += [f'# Capture octet {i}', 'CALL read', 'NEXT']
            if i != 71:
                p += ['DELAY 3']
            i += 1
            continue
        v = template[i]
        count = 1
        if not v:
            while count < 16 and i+count < 68 and i+count not in variable and not template[i+count]:
                count += 1
        p += [tag+':', 'CALL read']
        if v:
            p += ['X_RX', f'XORI {v}', f'JXZ good{i}', 'JMP reject', f'good{i}:']
        else:
            p += [f'JRXZ good{i}', 'JMP reject', f'good{i}:']
            if count > 1:
                p += [f'LOOP {count} {tag}', 'DELAY 1']
            else:
                p += ['DELAY 2']
        i += count
    # Last octet's last bit starts at e+5175. Check DV at +8 and +13.
    p += ['TAKE DV MSB 5', 'TAKE DV MSB 1', 'X_RX', 'XORI 2', 'JXZ accept',
          'reject:', 'JLAST bad', 'NEXT', 'JMP reject', 'bad:', 'LDX 0', 'RX_X',
          'HALT', 'accept:', 'HALT',
          'read:'] + ['TAKE RXD LSB 9']*7 + ['TAKE RXD LSB 1', 'RET']
    return '\n'.join(p)


def check_rx():
    p = ['.lane C 8', '# Save peer, pass candidate to D, verify range 2..254',
         'X_PAYLOAD', 'CRC_LO_X', 'RX_X', 'NEXT', 'JXZ reject',
         'ADDI 1', 'JXZ reject', 'XORI 2', 'JXZ reject']
    for field in ('sha', 'spa'):
        p += ['X_CRC_LO', 'RX_X', 'X_PAYLOAD', 'X_XOR_RX', f'JXZ {field}', 'JMP reject',
              field+':', 'NEXT']
    for j in range(4):
        p += fold(j, False)
        p += ['X_PAYLOAD', 'X_XOR_RX', f'JXZ ok{j}', 'JMP reject', f'ok{j}:', 'NEXT']
    p += ['X_PAYLOAD', 'XORI 2', 'JXZ accept',
          'reject:', 'JLAST bad', 'NEXT', 'JMP reject', 'bad:', 'LDX 0', 'RX_X', 'HALT',
          'accept:', 'X_CRC_LO', 'RX_X', 'HALT']
    return '\n'.join(p)


def compute_tx():
    p = ['.lane D 8', 'X_PAYLOAD', 'CRC_LO_X']
    for j in range(4):
        if j == 3:
            p += ['NEXT']*3
        p += fold(j, True) + ['NEXT']
    p += ['X_PAYLOAD', 'RX_X', 'HALT']
    return '\n'.join(p)


def serializer():
    # Leave all four FCS bytes buffered in TX, CRC_LO, CRC_HI, RX.
    # Final payload is the approved peer, or zero. Do not enable TX before
    # checking it. Send only during the fourth job of the chain.
    p = ['.lane A 8', '.pin TXD UO2', '.pin EN UO3', 'PAYLOAD', 'NEXT',
         'X_PAYLOAD', 'CRC_LO_X', 'NEXT', 'X_PAYLOAD', 'CRC_HI_X', 'NEXT',
         'NEXT', 'NEXT', 'NEXT', 'X_PAYLOAD', 'NEXT', 'RX_X',
         'X_PAYLOAD', 'JXZ reject', 'DELAY 512',
         '# Preamble and SFD', 'MASK UO 6 6 8', 'DELAY 1', 'PIN TXD LOW 9',
         'preamble:', 'PIN TXD HIGH 9', 'PIN TXD LOW 9',
         'PIN TXD HIGH 9', 'PIN TXD LOW 7', 'LOOP 15 preamble', 'DELAY 1',
         'PIN TXD HIGH 18']
    data = body(0, True)

    def fixed(octets, trim):
        for bit, run in groupby((v >> k) & 1 for v in octets for k in range(8)):
            ticks = len(list(run))*9
            while ticks > 252:
                p.append(f'PIN TXD {bit} 252')
                ticks -= 252
            p.append(f'PIN TXD {bit} {ticks}')
        prefix, ticks = p.pop().rsplit(' ', 1)
        p.append(f'{prefix} {int(ticks)-trim}')

    # Dynamic octets: destination, target hardware address, target IPv4.
    a = 0
    for index in (5, 37, 41):
        fixed(data[a:index], 6)
        p += ['CALL peer']
        a = index+1
    fixed(data[a:], 2)
    p += ['CALL send', 'X_CRC_LO', 'TX_X', 'CALL send', 'X_CRC_HI', 'TX_X', 'CALL send',
          'TX_RX', 'X_PAYLOAD', 'DELAY 2', 'SEND TXD LSB 9']
    p += ['SEND TXD LSB 9']*6 + ['SEND TXD LSB 8', 'RX_X', 'HALT',
          'reject:', 'RX_X', 'HALT',
          'send:'] + ['SEND TXD LSB 9']*7 + ['SEND TXD LSB 3', 'RET',
          'peer:']
    for k in range(8):
        n = 5 if k == 7 else 3
        p += ['X_PAYLOAD', f'ANDI {1<<k}', f'JXZ low{k}', 'DELAY 1',
              f'PIN TXD HIGH {n}', f'JMP done{k}', f'low{k}:', f'PIN TXD LOW {n+2}',
              f'done{k}:']
    p += ['RET']
    return '\n'.join(p)


def lanes():
    return dict(A=serializer(), B=parser(), C=check_rx(), D=compute_tx())
