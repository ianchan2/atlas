"""Packet examples, malformed controls and independent serial traffic."""
from dataclasses import dataclass
from hashlib import sha256
from fixture import Bench, host

# UI numbers are offset by eight in the stimulus word. UIO numbers are direct.
INPUT = dict(A=11, B=13, C=15, D=14, E=1, F=3)
PERIOD = dict(A=64, B=768, C=64, D=16, E=768, F=64)
COUNT = dict(A=5, B=4, C=3, D=3, E=3, F=3)
ROWS = (
    # Wasp mm, MaxSonar inches, then four cm fields.
    (1234, 42, 127, 198, 99, 154),
    (2051, 123, 129, 99, 247, 222),
    (2051, 123, 129, 99, 247, 222),
    (2559, 255, 255, 255, 255, 255),
    (2560, 200, 256, 256, 256, 256),
    (2560, 200, 13000, 256, 256, 256),
    (5876, 109, 10233, 4725, 400, 4461),
    (989, 7, 67, 53, 55, 65),
    (2037, 199, 200, 201, 202, 203),
)
FAULTS = {
    2: ('end', 'end', 'tag', 'crc', 'sum', 'sum'),
    5: ('digit', 'digit', 'lost', 'tracking', 'type', 'version'),
    7: ('', 'prefix', '', 'header', '', 'prefix'),
}


def x25(payload):
    reg = 0xffff
    for b in payload:
        reg ^= b
        for _ in range(8):
            reg = (reg >> 1) ^ (0x8408 if reg & 1 else 0)
    return (reg ^ 0xffff).to_bytes(2, 'little')


def flip(data, pos=-1, mask=1):
    copy = bytearray(data)
    copy[pos] ^= mask
    return bytes(copy)


def packet(lane, d, fault, nonce):
    if lane == 'A':
        msg = f'< {d//1000}.{d%1000:03d}\n'.encode()
        if fault == 'digit':
            return msg[:5] + b'X' + msg[6:]
    elif lane == 'B':
        msg = f'R{d:03d}\r'.encode()
        if fault == 'digit':
            return msg[:3] + b':' + msg[4:]
    elif lane == 'C':
        msg = bytes([128 | d >> 7, d & 127])
        if fault == 'tag':
            return flip(msg, 1, 128)
    elif lane == 'D':
        flags = 2 if fault == 'tracking' else 0
        head = b'RX' if fault == 'header' else b'RA'
        data = (head + bytes([1, nonce]) + d.to_bytes(2, 'big') +
                b'\0'*4 + bytes([12, 80, 0, flags]))
        msg = data + x25(data)
    elif lane == 'E':
        data = bytes([90, 90, 68 if fault == 'type' else 69, 2]) + d.to_bytes(2, 'big')
        msg = data + bytes([sum(data) & 255])
    else:
        data = bytes([2 if fault == 'version' else 1]) + d.to_bytes(2, 'little') + bytes([nonce])
        msg = bytes([254]) + data + bytes([sum(data) & 255])
    if fault in ('end', 'sum', 'crc'):
        return flip(msg)
    return flip(msg, 0) if fault == 'prefix' else msg


@dataclass(frozen=True)
class Job:
    lane: str
    index: int
    fault: str
    value: int
    message: bytes
    launch: int
    start: int
    pop: int


def cases(seed):
    if seed is None:
        return ROWS
    # Hold the clipping and recovery controls fixed. In the first pair
    # change every reading *and* its compact display byte.
    def pick(i, j, low, high):
        h = sha256(f'{seed}/{i}/{j}'.encode()).digest()
        return low + int.from_bytes(h[:4], 'big') % (high-low+1)
    rows = list(ROWS)
    for i in (0, 1):
        rows[i] = tuple(pick(i, j, 55+100*i, 149+100*i) * (10 if j == 0 else 1)
                        for j in range(6))
    rows[2] = rows[1]
    for i in (6, 8):
        rows[i] = tuple(pick(i, j, 50 if j else 500, m)
                        for j, m in enumerate([9999, 255, 11999, 5000, 400, 4500]))
    return rows


def schedule(folder, image, seed=None):
    assert x25(b'123456789') == bytes.fromhex('6e90')
    bench = Bench(60)  # Only the host waveform encoding. pins.sv supplies the actual clock.
    bench.boot(image)
    jobs = []
    for i, readings in enumerate(cases(seed)):
        launch = {}
        for lane, count in COUNT.items():
            for _ in range(count):
                launch[lane] = bench.cmd(host.transaction(lane, tx=0)) + 3
        base = bench.tick(59000) + 3600
        phase = max(0, i-2)
        for j, (lane, d) in enumerate(zip(COUNT, readings)):
            fault = FAULTS.get(i, ('',)*6)[j]
            msg = packet(lane, d, fault, 37+phase)
            start = base + (17*j + 79*phase) % 239
            n = PERIOD[lane]
            mask = 1 << INPUT[lane]
            tick = start
            for b in msg:
                for bit in [0] + [(b >> k) & 1 for k in range(8)] + [1]:
                    if bit == 0:
                        bench.overlay(tick, n, ui_mask=mask>>8, pad_mask=mask&255)
                    tick += n
            jobs.append(Job(lane, i, fault, d, msg, launch[lane], start, len(bench.calls)-1))
            for _ in range(COUNT[lane]+1):
                bench.cmd(host.transaction(lane, pop=True))
    bench.tick(12, enable=False, rst_n=False)
    bench.save(folder)
    return jobs, len(bench)
