# SPDX-License-Identifier: Apache-2.0
"""One 6AD8 image per clock. Each payload goes through all three formats."""
def receive(lane, bit):
    pin = dict(A='UI4', C='UIO6', F='UIO5')[lane]
    # The event wakes the receiver. Sample after 2 training periods.
    # UART also has a start bit. Manchester samples in the first half.
    at = bit*(3 if lane=='C' else 2) + bit//(4 if lane=='A' else 2)
    flag = 'LSB' if lane=='C' else 'MSB'
    lines = [f'.lane {lane}', f'DELAY {at-4}']
    for j in range(16):
        width = bit
        if j==7:
            width += (2*bit if lane=='C' else 0)-2
        if j==15:
            width = 1
        lines.append(f'TAKE {pin} {flag} {width}')
        if j==7:
            lines.extend(['X_RX','CRC_LO_X'])
    lines.extend(['X_XOR_RX','XORI 255','JXZ valid','LDX 0','RX_X','HALT',
                  'valid:', 'X_CRC_LO','RX_X','HALT'])
    return '\n'.join(lines)+'\n'


def transmit(lane, bit):
    strobe, pad = dict(B=('UO4','UIO4'),D=('UO7','UIO2'),E=('UO5','UIO1'))[lane]
    lines = [f'.lane {lane}', 'X_PAYLOAD','JXZ end','ADDI 37','JXZ end','TX_X',
             f'PIN {strobe} LOW {bit}', f'PIN {strobe} HIGH {bit-int(lane=="E")}']
    for second in (0, 1):
        if second:
            lines.extend(['XORI 255','TX_X'])
        if lane=='B':
            lines.extend([f'PIN {pad} LOW {bit}']+[f'SEND {pad} LSB {bit}']*8+
                         [f'PIN {pad} HIGH {bit-2*(1-second)}'])
        if lane=='D':
            for i in range(8):
                lines.extend([f'PIN {pad} LOW {bit//4}',f'SEND {pad} MSB {bit//2}',
                              f'PIN {pad} HIGH {bit//4-(2 if i==7 and not second else 0)}'])
        if lane=='E':
            for i in range(8):
                lines.extend([f'MANCHESTER {7-i}',f'SEND {pad} MSB {bit//2}',
                              f'SEND {pad} MSB {bit//2-(0 if second and i==7 else 3 if i==7 else 1)}'])
    lines.extend([f'PIN {pad} HIGH {bit}', 'end:', 'HALT'])
    return '\n'.join(lines)+'\n'
