"""Exercise all one-byte contents with a separate waveform and bytecode model.

This optional test covers the specific instruction subset in A.asm. It
models one isolated job, relative to its launch. It does not model queues,
host traffic, gates, analog levels or a CPU running on real hardware.
"""
from binascii import crc_hqx
from pathlib import Path
from struct import unpack
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from fixture import join


def waveform(byte, period, jitter, damage):
    """Construct crossing times directly from framed 8N1 cells."""
    h = b'A\x00' + bytes.fromhex('0019ffff 0019ffff 0000 0100 80 00000000')
    data = bytes([byte])
    contents = (b'*' + h + crc_hqx(h, 0).to_bytes(2, 'big') +
                bytes([byte ^ damage]) + crc_hqx(data, 0).to_bytes(2, 'big'))
    line = bytearray([1]) * (24 + byte % 71)
    end = len(line)
    edge = level = 0
    symbols = '1' * 18 + ''.join('0' + f'{v:08b}'[::-1] + '1'
                                 for v in contents)
    for symbol in symbols:
        count = 4 if symbol == '1' else 2
        for _ in range(count):
            end += period // count
            # Shift crossings by +j, -j, 0 repeatedly. Idle follows the last positive half-cycle.
            shift = (jitter, -jitter, 0)[edge % 3]
            line.extend([level] * (end + shift - len(line)))
            edge += 1
            level ^= 1
    line.extend([1] * 512)
    return line


def execute(words, line):
    """Advance by instruction cost. Sample UI3 two clocks after the pad."""
    t = 2
    pc = x = tx = rx = crc = 0
    ret = loop = None
    pins = 1
    sent = []
    while t <= 65535:
        w = words[pc]
        op, a, b = w >> 12, (w >> 8) & 15, w & 255
        n, dest = 1, pc + 1
        if not w:
            return rx, False, sent
        if op == 1:
            mask = 1 << (a >> 1)
            prev = pins
            pins = (pins & ~mask) | mask * (a & 1)
            if pins & 4 and pins & ~prev & 1:
                sent.append((pins >> 1) & 1)
            n = b + 1
        elif w == 0x2302:
            pins = (pins & ~2) | ((tx & 1) << 1)
            tx >>= 1
            n = 3
        elif w == 0x3000:
            rx = (2 * rx + line[t-2]) & 255
        elif op == 4:
            if line[t-2] != a:
                return 2, True, sent
            n = b + 1
        elif op == 5:
            deadline = t + 64 * (b + 1)
            while t < deadline and line[t-2] != a:
                t += 1
            if t == deadline:
                return 1, True, sent
        elif op == 6:
            n = (w & 4095) + 1
        elif op == 8:
            if loop is None:
                loop = [pc, a]
            assert loop[0] == pc
            if loop[1]:
                loop[1] -= 1
                dest, n = b, 2
            else:
                loop = None
        elif op == 9:
            assert ret is None
            ret, dest, n = pc + 1, b, 2
        elif w == 0xa000:
            assert ret is not None
            dest, ret, n = ret, None, 2
        elif op == 11:
            if {0: rx & 1, 1: True, 4: x == 0}[a]:
                dest, n = b, 2
        elif w == 0xc010:
            tx = rx
        elif w == 0xc012:
            x = rx
        elif w == 0xc013:
            rx = x
        elif w >> 8 == 0xc1:
            x = b
        elif w >> 8 == 0xc2:
            x ^= b
        elif w == 0xc600:
            crc = 0
        elif w == 0xc603:
            x = crc & 255
        elif w == 0xc604:
            x = crc >> 8
        elif 0xc618 <= w <= 0xc61f:
            feedback = (crc >> 15) ^ ((x >> (w & 7)) & 1)
            crc = ((crc << 1) & 65535) ^ (0x1021 if feedback else 0)
        elif w == 0xe389:
            pins, n = 1, 2
        else:
            raise AssertionError((pc, hex(w)))
        pc, t = dest, t + n
    raise AssertionError('watchdog')


def main():
    _, (image, _) = join({'A': (HERE/'A.asm').read_text()})
    words = unpack('>256H', image[6:518])
    for period, jitter in [(128, 0), (124, 2), (132, 2)]:
        for byte in range(256):
            wire = waveform(byte, period, jitter, 0)
            expected = [int(ch) for ch in f'{byte:08b}']
            assert execute(words, wire) == (0, False, expected), (period, byte)
        print('Model only, all 256 bytes, period', period, 'jitter', jitter)
    for byte in range(256):
        wire = waveform(byte, 128, 0, 1 << (byte % 8))
        assert execute(words, wire) == (3, False, []), byte
    print('Model only, 256 payload changes with stale checks rejected')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Enable assertions')
    main()
