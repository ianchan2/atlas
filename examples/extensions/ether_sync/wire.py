"""External station. Digital Manchester input and an unencoded serial reply."""
import struct
import zlib

LEAD = b'\x55'*7 + b'\xd5'
LOCAL = bytes.fromhex('020000000001')
TARGET = bytes([192, 0, 2, 1])
FORMAT = '!6s6sHHHBBH6s4s6s4s18s'

# Kind, station, period offset in ppm, fractional launch phase in eighths
# of a clock. A pair changes period halfway through the packet.
TRIALS = [
    ('good', 2, 0, 0),
    ('good', 89, -100, 7),
    ('good', 89, 100, 1),
    ('good', 37, -2500, 5),
    ('good', 37, 2500, 2),
    ('good', 170, -20000, 6),
    ('good', 170, 20000, 3),
    ('good', 89, (10000, -10000), 4),
    ('good', 89, (-10000, 10000), 0),
    ('fcs0', 89, (10000, -10000), 4),
    ('fcs11', 37, -2500, 5),
    ('fcs19', 37, 2500, 2),
    ('fcs31', 170, 20000, 3),
    ('stale', 170, -20000, 6),
    ('other-ip', 37, 2500, 2),
    ('sender', 37, -2500, 5),
    ('sfd', 89, 100, 1),
    ('missing-edge', 89, -100, 7),
    ('short-dv', 89, (10000, -10000), 4),
    ('extra', 89, (-10000, 10000), 0),
    ('reserved', 255, -20000, 5),
    ('good', 254, 20000, 7),
]


def request(kind, station):
    mac = LOCAL[:-1] + bytes([station])
    ip = TARGET[:-1] + bytes([station])
    sender = mac[:-1]+b'\x23' if kind == 'sender' else mac
    target = TARGET[:-1]+b'\x63' if kind == 'other-ip' else TARGET
    body = struct.pack(FORMAT, b'\xff'*6, mac, 0x806, 1, 0x800, 6, 4, 1,
                       sender, ip, bytes(6), target, bytes(18))
    data = bytearray(LEAD + body + struct.pack('<I', zlib.crc32(body)))
    if kind.startswith('fcs'):
        k = int(kind[3:])
        data[68+k//8] ^= 1 << (k % 8)
    elif kind == 'stale':
        for i in (19, 35, 39):
            data[i] ^= 1
    elif kind == 'sfd':
        data[7] ^= 128
    elif kind == 'extra':
        data.append(0)
    return bytes(data)


def boundary(i, period, phase, jitter=True):
    # Index half bits on a continuous time axis before quantization.
    left, right = period if isinstance(period, tuple) else (period, period)
    offset = min(i, 576)*left + max(0, i-576)*right
    ripple = (0, 1, 2, 3, 2, 1, 0, -1, -2, -3, -2, -1)[i % 12] if jitter else 0
    return (9*(1000000*i + offset) + 250000*(phase + ripple)) // 2000000


def drive(bench, start, trial):
    kind, station, period, phase = trial
    data = request(kind, station)
    # The short envelope leaves all data levels intact.
    count = len(data) - (kind == 'short-dv')
    bench.overlay(start, boundary(16*count, period, phase), pad_mask=16, outside=16)
    for i in range(8*len(data)):
        bit = (data[i//8] >> (i % 8)) & 1
        high = 2*i + bit
        if kind == 'missing-edge' and i == 12:
            continue
        a = boundary(high, period, phase)
        b = boundary(high+1, period, phase)
        bench.overlay(start+a, b-a, ui_mask=32, ui=32)
