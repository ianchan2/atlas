# SPDX-License-Identifier: Apache-2.0
"""A table split across two lanes. The program contains no address or answer table."""


def directory():
    # Each falling UI7 edge marks a new START about to appear on the bus.
    c = ['.lane C', '.pin CLK UIO7', '.pin DATA UIO6',
         'WAIT DATA LOW 32', 'TEST CLK HIGH 1',
         'address:', 'WAIT CLK LOW 128', 'WAIT CLK HIGH 128', 'TAKE DATA MSB 1', 'LOOP 8 address',
         'J1 read', 'JMP skip', 'read:']
    # Zero is an empty slot. Each valid read address has bit 0 set.
    for i in range(8):
        c += [f'PLOAD {i}', f'JXZ free{i}', 'X_XOR_RX', f'JXZ hit{i}']
    c += ['skip:', 'LDX 0', 'RX_X', 'HALT']
    for i in range(8):
        # Only reserve after a device actually acknowledges.
        c += [f'free{i}:', 'X_RX', 'WAIT CLK LOW 128', 'WAIT CLK HIGH 128',
              'TAKE DATA MSB 1', 'J1 skip',
              'CRC_LO_X', f'LDX {0x80+i}', 'RX_X', 'X_CRC_LO', f'PSTORE {i}',
              f'hit{i}:', f'LDX {i+1}', 'RX_X', 'HALT']
    return '\n'.join(c)+'\n'


def responder():
    f = ['.lane F', '.pin CLK UIO3', '.pin DATA UIO5', 'X_PAYLOAD',
         'JXZ done', 'ANDI 128', 'JXZ send', 'receive:',
         'WAIT CLK LOW 128', 'WAIT CLK HIGH 128', 'TAKE DATA MSB 1', 'LOOP 8 receive', 'X_RX', 'CRC_LO_X',
         'WAIT CLK LOW 128', 'WAIT CLK HIGH 128', 'TAKE DATA MSB 1', 'TEST DATA HIGH 1', 'X_PAYLOAD']
    # Accept a single byte only. The controller must NACK the byte.
    for i in range(8):
        f += [f'XORI {128 if i == 0 else i^(i-1)}', f'JXZ write{i}']
    f += ['done:', 'HALT']
    for i in range(8):
        f += [f'write{i}:', 'X_CRC_LO', f'PSTORE {i}']
    # A hit is enough to ACK. Resolve its slot during SCL low.
    f += ['send:', 'WAIT CLK LOW 16', 'PIN DATA LOW 1', 'X_PAYLOAD']
    for i in range(1, 9):
        f += [f'XORI {i^(i-1)}', f'JXZ serve{i-1}']
    f += ['JMP done']
    for i in range(8):
        f += [f'serve{i}:', f'PLOAD {i}', 'TX_X', 'JMP reply']
    f += ['reply:', 'WAIT CLK HIGH 16']
    for _ in range(8):
        f += ['WAIT CLK LOW 16', 'SEND DATA MSB 1', 'WAIT CLK HIGH 16']
    f += ['WAIT CLK LOW 16', 'PIN DATA HIGH 1', 'WAIT CLK HIGH 16',
          'TEST DATA HIGH 1', 'HALT']
    return '\n'.join(f)+'\n'


def lanes():
    return {'C': directory(), 'F': responder()}
