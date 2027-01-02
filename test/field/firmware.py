"""Generate one six-lane Atlas image. No samples or test vectors enter this module."""


class Lane:
    def __init__(self, name, count, bit, sensor, display):
        self.bit = bit
        self.n = 0
        self.code = [f'.lane {name} {count}', f'.pin INPUT {sensor}', f'.pin DISPLAY {display}']

    def put(self, *lines):
        self.code.extend(lines)

    def label(self):
        self.n += 1
        return f'L{self.n}'

    def require_zero(self):
        ok = self.label()
        self.put('JXZ '+ok, 'JMP invalid', ok+':')

    def fixed(self, value, ascii_line=False):
        self.put('CALL read', 'X_RX', f'XORI {value}')
        self.require_zero()
        if ascii_line:
            self.put('CALL stop')

    def poll(self, port, text):
        self.put('.pin QUERY '+port)
        for c in text:
            self.put(f'BYTE {c}', 'CALL command')

    def uart(self, port):
        self.put(f'PIN {port} LOW 64', *([f'SEND {port} LSB 64']*8),
                 f'PIN {port} HIGH 64')

    def finish(self, poll=False):
        # Commit one range record. Discard the entire prefix if the final
        # status is zero, even when an early field is a plausible value.
        self.put('good:')
        self.uart('DISPLAY')
        self.put('LDX 1', 'RX_X', 'HALT',
                 'invalid:', 'LDX 0', 'RX_X', 'fill:', 'JLAST done',
                 'NEXT', 'JMP fill', 'done:', 'HALT')
        if poll:
            self.put('command:')
            self.uart('QUERY')
            self.put('RET')
        return '\n'.join(self.code)

    def receiver(self, mode='read'):
        n = self.bit
        self.put(('sum' if mode == 'sum' else 'read')+':', 'WAIT INPUT LOW 256',
                 f'DELAY {n//2 - 1}', 'TEST INPUT LOW 1', f'DELAY {n - 1}')
        for k in range(8):
            if mode == 'sum':
                # Each TAKE leaves the new bit at RX[7]. Use the codec's
                # low byte as an accumulator, balancing both branches.
                self.put('TAKE INPUT LSB 1', 'X_RX', 'ANDI 128', f'JXZ zero{k}',
                         'X_CRC_LO', f'ADDI {1<<k}', 'CRC_LO_X', f'DELAY {n-9}',
                         f'JMP next{k}', f'zero{k}:', f'DELAY {n-5}', f'next{k}:')
            elif mode == 'crc':
                # Reflect the byte by consuming the wire in arrival order.
                self.put('TAKE INPUT LSB 1', 'X_RX', 'CRC16 7',
                         f'DELAY {n-3 if k<7 else n-7}')
            elif mode == 'ascii' and k == 7:
                # Use the remainder of the (zero) MSB for conversion.
                self.put('TAKE INPUT LSB 1', 'RET', 'stop:', 'WAIT INPUT HIGH 16',
                         f'DELAY {n//4 - 1}')
            elif n > 256:
                self.put('TAKE INPUT LSB 1', f'DELAY {n-1}')
            else:
                self.put(f'TAKE INPUT LSB {n}')
        self.put('TEST INPUT HIGH 1', 'RET')


def decimal(wasp):
    a = Lane('A', 5, 64, 'UI3', 'UIO0') if wasp else Lane('B', 4, 768, 'UI5', 'UO4')
    if wasp:
        a.poll('UO1', b'>RNG\n')
        a.fixed(60, True)
        a.fixed(32, True)
    else:
        a.fixed(82, True)
    # Keep the original digits in the host record. Build the local display
    # byte in CRC_LO, saturating at the first out-of-range prefix.
    for w in (100, 10, 1):
        if wasp and w == 10:
            a.fixed(46, True)
        a.put('CALL read', 'CALL digit')
        end = f'place{w}'
        if w == 100:
            a.put('X_RX', 'ADDI 205', 'ANDI 128', 'JXZ saturated100')
        else:
            a.put('X_CRC_LO', 'XORI 255', 'JXZ '+end, 'X_CRC_LO',
                  f'XORI {200 if w == 10 else 250}', f'JXZ limit{w}', f'JMP add{w}',
                  f'limit{w}:', 'X_RX', 'ADDI 202', 'ANDI 128', f'JXZ saturated{w}')
        a.put(f'add{w}:')
        for bit in (1, 2, 4, 8):
            if bit*w > 255:
                break
            skip = a.label()
            a.put('X_RX', f'ANDI {bit}', 'JXZ '+skip, 'X_CRC_LO', f'ADDI {bit*w}',
                  'CRC_LO_X', skip+':')
        a.put('JMP '+end, f'saturated{w}:', 'LDX 255', 'CRC_LO_X',
              end+':', 'NEXT', 'CALL stop')
    if wasp:
        a.put('CALL read', 'CALL digit', 'NEXT', 'CALL stop')
    a.fixed(10 if wasp else 13, True)
    a.put('X_CRC_LO', 'TX_X', 'JMP good', 'digit:', 'X_RX', 'ANDI 240', 'XORI 48')
    a.require_zero()
    a.put('X_RX', 'ADDI 214', 'ANDI 240')
    a.require_zero()
    a.put('RET')
    a.receiver('ascii')
    return a.finish(wasp)


def lightware():
    a = Lane('C', 3, 64, 'UI7', 'UIO7')
    a.poll('UO6', b'd')
    a.put('CALL read', 'X_RX', 'ANDI 128', 'JXZ invalid',
          # Reject the top 4096 counts including 13000 and 16000 lost-signal codes.
          'X_RX', 'ANDI 96', 'XORI 96', 'JXZ invalid',
          'X_RX', 'CRC_LO_X', 'NEXT', 'CALL read', 'X_RX', 'ANDI 128')
    a.require_zero()
    a.put('X_CRC_LO', 'XORI 128', 'JXZ bottom', 'XORI 1', 'JXZ second',
          'BYTE 255', 'JMP stage', 'bottom:', 'TX_RX', 'JMP stage',
          'second:', 'X_RX', 'ADDI 128', 'TX_X', 'stage:', 'NEXT', 'JMP good')
    a.receiver()
    return a.finish(True)


def jre():
    a = Lane('D', 3, 16, 'UI6', 'UO7')
    a.put('LDX 255', 'CRC_LO_X', 'CRC_HI_X')
    a.fixed(82)
    a.fixed(65)
    a.put('CALL read', 'CALL read', 'CALL read', 'JRXZ small',
          'NEXT', 'CALL read', 'BYTE 255', 'JMP low',
          'small:', 'NEXT', 'CALL read', 'TX_RX',
          'low:', 'NEXT', *(['CALL read']*8), 'X_RX', 'ANDI 2')
    a.require_zero()
    # CRC-16/IBM-SDLC with both check bytes included. The reflected
    # residue F0B8 appears as 1D0F in the left-shifting hardware.
    a.put('CALL read', 'CALL read', 'X_CRC_LO', 'XORI 15')
    a.require_zero()
    a.put('X_CRC_HI', 'XORI 29')
    a.require_zero()
    a.put('JMP good')
    a.receiver('crc')
    return a.finish()


def binary(sonar):
    if sonar:
        a = Lane('E', 3, 768, 'UIO1', 'UO5')
        for b in (0x5a, 0x5a, 0x45, 2):
            a.fixed(b)
        a.put('LDX 251', 'CRC_LO_X', 'CALL sum', 'JRXZ small',
              'NEXT', 'CALL sum', 'BYTE 255', 'JMP low', 'small:',
              'NEXT', 'CALL sum', 'TX_RX', 'low:', 'NEXT')
    else:
        a = Lane('F', 3, 64, 'UIO3', 'UIO5')
        a.fixed(254)
        a.fixed(1)
        a.put('LDX 1', 'CRC_LO_X', 'CALL sum', 'TX_RX', 'NEXT',
              'CALL sum', 'JRXZ small', 'BYTE 255', 'small:', 'NEXT', 'CALL sum')
    a.put('CALL read', 'X_CRC_LO', 'X_XOR_RX')
    a.require_zero()
    a.put('JMP good')
    a.receiver()
    a.receiver('sum')
    return a.finish()


def source():
    return '\n\n'.join(['.pinmap 0', decimal(True), decimal(False), lightware(),
                        jre(), binary(True), binary(False)]) + '\n'
