# SPDX-License-Identifier: Apache-2.0
"""Five independently triggered services. No host credits or drains after arming."""
from array import array


def source():
    # SPI mode 3, active-low select, one command followed by a one-byte reply.
    a = ['.lane A', 'rx:', 'WAIT UI4 LOW 16', 'WAIT UI4 HIGH 16', 'TAKE UIO0 MSB 1', 'LOOP 8 rx',
         'X_RX', 'XORI 0xa5', 'TX_X', 'tx:', 'WAIT UI4 LOW 16',
         'SEND UO1 MSB 1', 'WAIT UI4 HIGH 16', 'LOOP 8 tx', 'WAIT UI3 HIGH 16', 'HALT']
    # A separate enable falling edge arms a 1 Mbaud 8N1 transponder.
    b = ['.lane B', 'WAIT UIO4 LOW 16', 'DELAY 89', 'rx:', 'TAKE UIO4 LSB 58',
         'LOOP 8 rx', 'DELAY 1', 'TEST UIO4 HIGH 1', 'X_RX', 'ADDI 1', 'TX_X',
         'DELAY 83', 'PIN UO4 LOW 60', 'tx:', 'SEND UO4 LSB 58', 'LOOP 8 tx',
         'DELAY 1', 'PIN UO4 HIGH 60', 'HALT']
    # A transaction-select edge arms a single-byte I2C read. Address 48 or 49 hex.
    c = ['.lane C', 'WAIT UIO6 LOW 16', 'rx:', 'CAP UIO7 HIGH UIO6 EDGE 16',
         'LOOP 8 rx', 'X_RX', 'ANDI 0xfd', 'XORI 0x91', 'JXZ match', 'HALT',
         'match:', 'X_RX', 'XORI 0xc9', 'TX_X', 'WAIT UIO7 LOW 16',
         'PIN UIO6 LOW 1', 'WAIT UIO7 HIGH 16']
    for _ in range(8):
        c += ['WAIT UIO7 LOW 16', 'SEND UIO6 MSB 1', 'WAIT UIO7 HIGH 16']
    c += ['WAIT UIO7 LOW 16', 'PIN UIO6 HIGH 1', 'CAP UIO7 HIGH UIO6 EDGE 16',
          'J1 end', 'TEST UIO6 HIGH 1', 'end:', 'HALT']
    # UI6 frames the input. Sample the first half-cell of each Manchester bit.
    d = ['.lane D', 'DELAY 87'] + ['TAKE UIO2 MSB 40'] * 8
    d += ['X_RX', 'XORI 0xff', 'DELAY 64']
    for k in range(7, -1, -1):
        d += [f'MANCHESTER {k}', 'SEND UO7 MSB 20', f'SEND UO7 MSB {19 if k else 20}']
    d += ['HALT']
    # Measure an incoming low pulse by threshold. Report its bin as a pulse count.
    e = ['.lane E', 'DELAY 60']
    for i in range(1, 4):
        e += ['TAKE UIO1 MSB 1', f'J1 bin{i}']
        if i != 3:
            e += ['DELAY 62']
    for i in (4, 3, 2, 1):
        e += [f'bin{i}:', f'DELAY {256-(7+64*min(i,3)-4+(3 if i<4 else 2))}']
        e += ['PIN UO5 LOW 16', 'PIN UO5 HIGH 16'] * i + ['HALT']
    return {name:'\n'.join(lines)+'\n' for name, lines in zip('ABCDE', (a,b,c,d,e))}


def bits(v):
    return [int(x) for x in f'{v:08b}']


def exchange(bench, start, index):
    """A frame of five simultaneous inputs. Return expected pulls at physical pins."""
    pulls = []

    def ui(p, t, n):
        bench.overlay(start+t, n, ui_mask=1 << p)

    def pad(p, t, n):
        bench.overlay(start+t, n, pad_mask=1 << p)

    def reply(bit, t, n):
        pulls.append((bit, start+t, n))

    # UI3 is SPI select. Rising samples occur halfway through each 30-clock cell.
    ui(3, 0, 540)
    command = (index * 73 + 0x53) & 255
    for j, value in enumerate(bits(command) + 8*[1]):
        t = 32 + j*30
        ui(4, t, 15)
        if not value:
            pad(0, t, 30)
    for j, value in enumerate(bits(command ^ 0xa5)):
        if not value:
            reply(17, 275 + 30*j, 30 if j < 7 else 58)

    # Asynchronous byte, least significant bit first. Include carry out of FF.
    ui(5, 0, 12)
    request = (255 - 113*index) & 255
    for j, value in enumerate([0] + bits(request)[::-1]):
        if not value:
            pad(4, 50 + 60*j, 60)
    for j, value in enumerate([0] + bits((request+1) % 256)[::-1]):
        if not value:
            reply(20, 710 + 60*j, 60)

    # The controller supplies START, address, clocks, NACK and STOP.
    ui(7, 0, 12)
    pad(6, 40, 80)
    address = (0x48 + (index % 2)) * 2 + 1
    for j in range(18):
        edge = 100 + 150*j
        pad(7, edge, 84)
        if j < 8 and not bits(address)[j]:
            pad(6, edge+20, 150)
    pad(7, 2800, 84)
    pad(6, 2820, 144)
    reply(14, 1304, 150)
    for j, value in enumerate(bits((0x58, 0x5a)[index % 2])):
        if not value:
            reply(14, 1454 + 150*j, 150)

    # Manchester input on UIO2, complemented reply on UO7.
    ui(6, 0, 12)
    for j, value in enumerate(bits((0x71 + 61*index) & 255)):
        pad(2, 80 + 40*j + 20*value, 20)
        reply(23, 480 + 40*j + 20*(1-value), 20)

    # Exercise both edges of each pulse-width bin.
    width = (64, 65, 128, 129, 192, 193, 32, 224)[index % 8]
    pad(1, 0, width)
    for j in range(1 + (width-1)//64):
        reply(21, 256 + 32*j, 16)
    return pulls


def expected(size, traffic):
    gold = array('I', [0xf20000]) * size
    for bit, first, n in traffic:
        for t in range(first, first+n):
            gold[t] ^= 1 << bit
    return gold
