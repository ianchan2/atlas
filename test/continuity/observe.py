"""Decode the two buses and the five serial outputs from package pins."""
from itertools import groupby


def require(condition, reason, *detail):
    if not condition:
        raise ValueError(reason, *detail)


def bit(column, n):
    return column.translate(bytes((x >> n) & 1 for x in range(256)))


def peers(control, current):
    # Map zero. Exclude UO0 (host) and both F pads. Include released data.
    for offset, mask, field in [(1, 0xfe, 'UO'), (2, 0xd7, 'OE'), (3, 0xd7, 'DATA')]:
        table = bytes(x & mask for x in range(256))
        a = control[offset::4].translate(table)
        b = current[offset::4].translate(table)
        require(len(a) == len(b), 'duration')
        if a != b:
            t = next(i for i in range(len(a)) if a[i] != b[i])
            raise ValueError('peer ' + field, t, a[t], b[t])


def uart(raw, starts, packets):
    """Decode every byte. Check every tick of every cell and busy signal."""
    uo, oe, data = (raw[i::4] for i in (1, 2, 3))
    n = len(uo)
    require(all(x & 0x0c == 0 for x in uo) and not any(bit(oe, 7)), 'unused pins')
    require(not any(data), 'open drain data')
    for lane, (tx, pad, packet) in packets.items():
        line, busy = bit(uo, tx), bit(oe, pad)
        last = 0
        for j, expected in enumerate(bytes.fromhex(packet)):
            first = line.find(b'\x00', last)
            require(first == starts[lane] + 33337 * j, 'UART start', lane, j, first)
            end = first + 33330
            require(end <= n and not any(busy[last:first-1]) and all(busy[first-1:end]),
                    'UART enable', lane, j)
            bits = [line[first + i * 3333 + 1666] for i in range(10)]
            require(bits[0] == 0 and bits[9] == 1, '8N1 framing', lane, j)
            require(sum(v << i for i, v in enumerate(bits[1:9])) == expected, 'payload', lane, j)
            for i, v in enumerate(bits):
                p = first + 3333 * i
                require(line[p:p+3333] == bytes([v]) * 3333, 'UART cell', lane, p)
            last = end
        require(all(line[last:]) and not any(busy[last:]), 'UART idle', lane)


def i2c(ext, oe, read, expected):
    # 0 means released, 1 controller low, 2 target low.
    scl = bit(ext, 3)
    owners = [int(not x & 32) + (2 if y & 32 else 0) for x, y in zip(ext, oe)]
    require(3 not in owners, 'I2C contention')
    falls, rises, edges = [], [], []
    for t in range(1, len(scl)):
        if scl[t] != scl[t-1]:
            (rises if scl[t] else falls).append(t)
            require(owners[t] == owners[t-1], 'SDA change on clock edge', t)
        elif scl[t] and owners[t] != owners[t-1]:
            edges.append((t, owners[t-1], owners[t]))

    require(len(rises) == len(falls) == 19, 'I2C clocks')
    require(edges == [(48, 0, 1), (len(scl) - 48, 1, 0)] and falls[0] == 88
            and rises[-1] == len(scl) - 88, 'START/STOP')
    for i, (f, r) in enumerate(zip(falls, rises)):
        require(r - f == 42 and (i == 18 or falls[i+1] - r == 38), 'SCL timing', i)
        changed = 0
        for t in range(f+1, r):
            delta = owners[t] ^ owners[t-1]
            if delta:
                require(not changed & delta and t - f <= 27 and r - t >= 2, 'SDA timing', t)
                changed |= delta

    sample = [owners[t] for t in rises]
    require(sample[8] == 2 and sample[17] == (0 if read else 2)
            and sample[18] == 1, 'I2C ACK/NACK/STOP')
    for i in range(8):
        require(sample[i] in (0, 1) and sample[i+9] in (0, 2 if read else 1),
                'I2C owner', i)
    address, data = [sum(int(sample[j+i] == 0) << (7-i) for i in range(8)) for j in (0, 9)]
    require(address == 0xa4 + read, 'I2C address', address)
    require(data == expected, 'I2C byte', data, expected)
    return data


def lows(column, level):
    t = 0
    for value, group in groupby(bit(column, 5)):
        width = sum(1 for _ in group)
        if value == level:
            yield t, width
        t += width


def decode(pulses, sender):
    """TI SLUA408A Table 1, conservative intersection in 8 MHz ticks."""
    value = 0
    for i, (t, width) in enumerate(pulses):
        if 256 <= width <= 400:
            value |= 1 << i
        else:
            require((800 if sender == 'client' else 640) <= width <= 1160,
                    'HDQ pulse width', sender, i, width)
        if i:
            period = t - pulses[i-1][0]
            require(period >= 1520 and (sender == 'client' or period <= 2000),
                    'HDQ period', sender, i, period)
    return value


def hdq(ext, oe, action, expected):
    client = list(lows(ext, 0))
    target = list(lows(oe, 1))
    require(all(bit(ext, 3)), 'SCL during HDQ')
    require(all(x & 32 or not y & 32 for x, y in zip(ext, oe)), 'HDQ contention')
    breaks = [i for i, (_, width) in enumerate(client) if width > 1520]
    require(breaks == {'recover': [0, 13], 'foreign read': [0, 4]}.get(action, [0]),
            'BREAK count', breaks)
    for j in breaks:
        t, width = client[j]
        require(client[j+1][0] - (t + width) >= 320, 'BREAK recovery', t)
    if action == 'recover':
        require(decode(client[1:13], 'client') == 0x6ad, 'partial data')
    if action == 'foreign read':
        require(decode(client[1:4], 'client') == 5, 'partial command')
    request = client[breaks[-1]+1:]
    cmd = {'foreign write': 0xac, 'foreign read': 0x2c, 'write': 0xad}.get(action, 0x2d)
    require(len(request) == (16 if cmd & 128 else 8), 'command length')
    value = decode(request, 'client')
    require(value & 255 == cmd, 'HDQ command', value)
    if cmd != 0x2d:
        require(not target, 'unexpected HDQ drive')
        if cmd & 128:
            require(value >> 8 == (0x6b if cmd == 0xac else expected), 'HDQ write', value >> 8)
        return None

    require(len(target) == 8, 'HDQ reply length')
    delay = target[0][0] - request[7][0]  # Measured from the R/W falling edge
    require(1520 <= delay <= 2560, 'HDQ response time', delay)
    result = decode(target, 'target')
    require(result == expected, 'HDQ byte', result, expected)
    # This particular program promises tighter timing than the wire limits.
    require(all(t == target[0][0] + 1680 * i and width in (320, 960)
                for i, (t, width) in enumerate(target)), 'HDQ nominal timing')
    return result, delay, target


def bus(raw, spans, pair):
    ext, oe = raw[::4], raw[2::4]
    require(not any(bit(oe, 3)), 'target drove SCL')
    end = 0
    for start, stop in spans.values():
        require(not any(bit(oe[end:start], 5)), 'F drove outside transfer', end)
        end = stop
    require(not any(bit(oe[end:], 5)), 'F drove outside transfer', end)
    if pair is None:
        return

    def window(name):
        a, b = spans[name]
        return ext[a:b], oe[a:b]

    initial, mask = pair
    seed = i2c(*window('seed'), False, initial)
    i2c(*window('survivor'), True, seed)
    for name in ('foreign write', 'foreign read'):
        hdq(*window(name), name, None)
    received, delay, _ = hdq(*window('recover'), 'recover', seed)
    new = received ^ mask
    hdq(*window('write'), 'write', new)
    _, second, pulses = hdq(*window('read'), 'read', new)
    restored = i2c(*window('restored'), True, new)
    require(delay == second == 1683, 'response repeatability')
    return seed, restored, pulses
