"""Manchester receive + byte reordering for the existing Ethernet ARP firmware."""
from examples.extensions.ethernet10.program import body, check_rx, compute_tx, serializer


def raw(byte):
    # First halves carry complemented data. MSB shifting reverses LSB-first input.
    return int(f'{byte ^ 255:08b}'[::-1], 2)


def slicer():
    fixed = b'\x55'*7 + b'\xd5' + body(0) + bytes(4)
    dynamic = {19, 35, 39, 68, 69, 70, 71}
    # UI5 arrives one tick before UIO4. Sample the initial low half at DV+2.
    # CALL into iteration one at the expected rising midpoint (poll at DV+5).
    p = ['.lane B 8', '.pin MD UI5', '.pin DV UIO4', '.pin LOCK UO4',
         'WAIT DV HIGH 64', 'TAKE MD MSB 1', 'CALL first']
    for i, byte in enumerate(fixed[1:], 1):
        name = 'variable' if i in dynamic else f'octet_{byte:02x}'
        p += [f'CALL {name}  # byte {i}']
    # Last WAIT at t, RET at t+1. With UIO's extra delay, check DV at
    # package offsets +2 and +6 from the matched level. Require high then low.
    p += ['TAKE DV MSB 4', 'TAKE DV MSB 1', 'X_RX', 'XORI 2', 'JXZ accept',
          'reject:', 'JLAST bad', 'NEXT', 'JMP reject',
          'bad:', 'LDX 0', 'RX_X', 'HALT', 'accept:', 'HALT']
    for value in sorted(set(fixed)) + [None]:
        name = 'variable' if value is None else f'octet_{value:02x}'
        p += [name+':', 'TAKE MD MSB 1', f'J1 fall_{name}']
        if value == 0x55:
            p += ['first:']
        p += ['WAIT MD HIGH 1', f'JMP step_{name}', f'fall_{name}:',
              'WAIT MD LOW 1', 'PIN LOCK LOW 1', 'PIN LOCK HIGH 1',
              f'step_{name}:', f'LOOP 7 {name}']
        # A match at t puts the next TAKE at t+5 on both paths.
        # On the eighth bit the fall-through LOOP buys a spare tick.
        # Match by level so a poll one clock after a transition can still
        # succeed. RET and the following CALL restore the five-clock spacing.
        if value is None:
            p += ['DELAY 1', 'TAKE MD MSB 1', 'J1 falling',
                  'NEXT', 'WAIT MD HIGH 1', 'RET',
                  'falling:', 'NEXT', 'WAIT MD LOW 1', 'RET']
        else:
            p += [f'LDX {raw(value)}', 'TAKE MD MSB 1', 'X_XOR_RX',
                  f'JXZ end_{name}', 'JMP reject', f'end_{name}:',
                  f'WAIT MD {value >> 7} 1', 'RET']
    return '\n'.join(p)


def reorder():
    # Seven received bytes are reversed and complemented. The last byte
    # carries the envelope check unchanged, even on an early rejection.
    p = ['.lane E 8', 'again:', 'LDX 255', 'RX_X']
    for k in range(8):
        p += ['X_PAYLOAD', f'ANDI {1 << k}', f'JXZ skip{k}',
              'X_RX', f'XORI {128 >> k}', 'RX_X', f'skip{k}:']
    p += ['NEXT', 'JLAST marker', 'JMP again', 'marker:', 'X_PAYLOAD', 'RX_X', 'HALT']
    return '\n'.join(p)


def lanes():
    return dict(A=serializer(), B=slicer(), E=reorder(), C=check_rx(), D=compute_tx(),
                F='.lane F\nPIN UIO5 LOW 17\nHALT')
