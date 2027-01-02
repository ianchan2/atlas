# SPDX-License-Identifier: Apache-2.0
"""Offline model limited to the compiled Draw instruction subset and host schedule."""
from struct import unpack
from fixture import Bench, asm

READ = (8 << 8, 32 << 8, 128 << 8, 64 << 8, 2, 8)
WRITE = (2, 16, 64, 128, 32, 32)


class MemoryBench(Bench):
    """Use Draw's actual frames and peer stimuli. Skip cold DIN expansion and RLE."""

    def _exchange(self, s, op, **info):
        if op != 'cold':
            return super()._exchange(s, op, **info)
        # Same length, sample and ACK dates as fixture.Bench._exchange.
        start = self.tick(6 + 4*len(s) + 4 + 14) + 10
        close = start + 4*len(s) + 3
        self.calls.append(dict(op=op, first=start, close=close, n=len(s), **info))
        return close

    def save(self, folder):
        pass


def execute(bank, lane, stim, pushed, last):
    """Run a zero-payload job. WAIT is already polling before the first low."""
    mask = READ[lane]
    lag = 2 if lane < 4 else 3
    request_pin = 0 if lane < 4 else 3
    reply_pin = 0 if lane < 5 else 4
    wait, pin, high, blocks = asm.decode(bank[0])
    assert (wait, pin, high) == ('WAIT', request_pin, 0)
    t = next(k for k in range(pushed, pushed+64*blocks) if not stim[k] & mask)
    assert 32 <= t - pushed <= 2048
    t += lag + 1
    pc, x, rx, tx, saved = 1, 0, 0, 0, 0
    edges = []
    previous = 1
    takes = 0
    for _ in range(64):
        op, *args = asm.decode(bank[pc])
        pc += 1
        duration = 1
        if op == 'DELAY':
            duration, = args
        elif op == 'TAKE':
            pin, lsb, duration = args
            assert pin == request_pin
            bit = int(bool(stim[t-lag] & mask))
            rx = (rx >> 1 | bit << 7) if lsb else ((2*rx + bit) & 255)
            takes += 1
            if takes == 8:
                stimulus = rx
        elif op in ('SEND', 'PIN'):
            pin, flag, duration = args
            assert pin == reply_pin
            if op == 'SEND':
                level = tx & 1 if flag else tx >> 7
                tx = tx >> 1 if flag else (tx << 1) & 255
            else:
                level = flag
            if level != previous:
                edges.append(t)
                previous = level
        elif op == 'X_RX':
            x = rx
        elif op == 'RX_X':
            rx = x
        elif op == 'TX_X':
            tx = x
        elif op == 'CRC_LO_X':
            saved = x
        elif op == 'X_CRC_LO':
            x = saved
        elif op == 'X_XOR_RX':
            x ^= rx
        elif op == 'XORI':
            x ^= args[0]
        elif op == 'JXZ':
            if not x:
                pc, duration = args[0], 2
        elif op == 'PLOAD':
            assert args == [0]
            x = last
        elif op in ('PSTORE', 'HALT'):
            assert takes == 16 and len(edges) % 2 == 0
            if op == 'PSTORE':
                assert args == [0]
                last = x
            return t, edges, stimulus, rx, last
        else:
            raise ValueError(f'unexpected opcode {op}')
        t += duration
    raise ValueError('no terminal')


# Each boot echo bit occupies four ticks on UO0.
ECHO = [b''.join(bytes([int(bit)]) * 4 for bit in f'{x:08b}') for x in range(256)]


def predict(image, stim, frames):
    """Use only firmware bytes, digital inputs, command fields and clock dates."""
    assert image[:6] == bytes.fromhex('6ad811111100')
    banks = [unpack('>256H', image[k:k+512]) for k in range(6, len(image), 512)]
    lows = []
    last = [0]*6
    seen = [set() for _ in banks]
    pending = {}
    finishes = []
    phase = 0
    ack = None
    serial = bytearray(len(stim))
    for first, close, frame in frames:
        if frame is None:
            # First half and tag return zero. The second half echoes the image.
            start = first + 32*len(image)
            serial[start:start+32*len(image)] = b''.join(ECHO[v] for v in image)
        else:
            serial[ack:first] = b'\1'*(first-ack)
            i = frame['lane']
            snapshot = 1 << 11  # TX space
            if frame['rw'] == 2:
                assert i not in pending and frame['payload'] == 0
                end, edges, value, rx, last[i] = execute(banks[i], i, stim, close, last[i])
                seen[i].add(value)
                pending[i] = end, rx
                finishes.append((end, i))
                lows.extend((i, a, b) for a, b in zip(edges[::2], edges[1::2]))
            else:
                assert frame['rw'] == 1
                if i in pending:
                    end, rx = pending.pop(i)
                    assert end < first
                    snapshot |= (1 << 10) | (rx << 1)
            word = (phase << 14) | snapshot
            word |= (bin(word).count('1') % 2) << 13
            serial[first:first+72] = b''.join(bytes([int(bit)])*4 for bit in f'{word:018b}')
            phase ^= 1
        ack = close
    assert not pending
    serial[ack:-12] = b'\1'*(len(serial)-12-ack)  # final reset
    raw = bytearray(3*len(stim))  # UO, OE, UIO
    raw[::3] = serial.translate(bytes.maketrans(b'\0\1', b'\xf2\xf3'))
    # F releases high and enables open drain only for the low spans.
    for i, a, b in lows:
        for k in range(3*a + int(i == 5), 3*b, 3):
            raw[k] ^= WRITE[i]
    return raw, finishes, seen
