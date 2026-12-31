"""Decode package samples. Neither peer decoder sees a trial plan or host results."""
SDA = 0x2000
TX = 0x100000


def need(ok, reason, *context):
    if not ok:
        raise ValueError(reason, *context)


def i2c(stim, pins):
    # Driver codes 0=pull-up, 1=controller, 2=target. Observe every clock,
    # including the parts of each low phase invisible in a bit-only decoder.
    drive, edges, marks = bytearray(), [], []
    scl, owner = 1, 0
    for t, (s, p) in enumerate(zip(stim, pins)):
        clock = (s >> 3) & 1
        who = int(not s & 32) | ((p >> 12) & 2)
        need(who != 3, 'overlap', t)
        if clock != scl:
            need(who == owner, 'SDA on SCL edge', t)
            edges.append(t)
        elif clock and who != owner:
            need(2 not in (who, owner), 'target change high', t)
            marks.append((t, who))
        drive.append(who)
        scl, owner = clock, who
    need(scl and not owner, 'release')
    need([v for t, v in marks] in ([1, 0], [1, 1, 0]), 'START/Sr/STOP')
    need(marks[0][0] >= 78 and len(stim) - marks[-1][0] >= 78, 'bus free')
    need(edges and marks[0][0] < edges[0] < edges[-1] < marks[-1][0], 'idle clock')

    messages, cells, periods, delays, probes, stalls = [], [], [], [], [], []
    for (a, _), (z, sr) in zip(marks, marks[1:]):
        block = [t for t in edges if a < t < z]
        need(len(block) >= 20 and len(block) % 2 == 0, 'clock count')
        falls, rises = block[::2], block[1::2]
        need(42 <= falls[0] - a <= 73, 'START hold')
        setup = z - rises[-1]
        need((50 <= setup <= 79) if sr else (setup in (60, 1500)), 'Sr/STOP setup')
        need(drive[rises[-1]] == 1 - sr, 'boundary driver')
        for i, (f, r) in enumerate(zip(falls, rises)):
            low = r - f
            if low in (967, 968):
                need(not i and not messages, 'unexpected probe')
                probes.append(r - a)
            else:
                need(82 <= low <= 100 or low == 200, 'low width', f)
            if i + 1 < len(falls):
                period = falls[i + 1] - f
                need(50 <= period - low <= 79, 'high width')
                if low <= 100:
                    need(150 <= period <= 161, 'period')
                    periods.append(period)
            changed = 0
            for t in range(f + 1, r):
                delta = drive[t] ^ drive[t - 1]
                if not delta:
                    continue
                lag = t - f
                if low == 200 and lag > 54:
                    need(changed == 3 and drive[t-1] == 2 and not drive[t], 'stall owner')
                    stalls.append(t)
                    continue
                need(not changed & delta, 'low glitch', t)
                changed |= delta
                need(lag <= 54 and r - t >= 6, 'setup', t)
                if delta & 2:
                    delays.append(lag)
        cells.append(list(zip(falls, rises, falls[1:])))
        wire, acks, tail = bytearray(), '', ''
        for j, t in enumerate(rises[:-1]):
            sender = 2 if j >= 9 and wire[0] & 1 else 1
            ninth = j % 9 == 8
            need(drive[t] in (0, 3 - sender if ninth else sender), 'wrong driver', t)
            value = '0' if drive[t] else '1'
            if ninth:
                wire.append(int(tail, 2))
                acks += value
                tail = ''
            else:
                tail += value
        messages.append((bytes(wire), acks, tail))
    return dict(messages=messages, cells=cells, periods=periods, delays=delays,
                probes=probes, stalls=stalls, stop=setup)


def crc(byte):
    rem = byte << 8
    for i in range(15, 7, -1):
        if rem & (1 << i):
            rem ^= 0x107 << (i - 8)
    return rem


def serial(stim, pins):
    # Extract frames from actual falling edges. Every response tick, including
    # idle between frames and silence after rejection, is constrained.
    low = bytearray(not s & 0x2000 for s in stim)
    want = bytearray(len(stim))
    frames = []
    t = 0
    while True:
        at = low.find(b'\x01', t)
        if at < 0:
            break
        need(at > 0 and at + 1262 <= len(stim), 'UART length')
        x = sum((1 - low[at + 90 + i * 60]) << i for i in range(8))
        y = None
        if low[at + 30] and not low[at + 570]:
            y = crc(x)
            for j, v in enumerate([0] + [y >> i & 1 for i in range(8)] + [1]):
                start = at + 662 + j * 60
                want[start:start+60] = bytes([1 - v]) * 60
        frames.append((at, x, y))
        t = at + 605
    actual = bytearray(not p & TX for p in pins)
    if actual != want:
        raise ValueError('UART response', next(t for t in range(len(want)) if actual[t] != want[t]))
    return frames


def contract(page, op, ptr, arg):
    # One logical page, no scratch slots, physical bank or job model.
    head = bytes([0xa4, ptr])
    if op in ('read', 'watch', 'badSr'):
        parts = [(head, '00', '')]
        if op == 'badSr':
            return parts + [(b'\xa7', '1', '')]
        data = bytes(page[(ptr + i) % 2] for i in range(arg))
        last, tail = ('0', '1') if op == 'watch' else ('1', '')
        return parts + [(b'\xa5' + data, '0' * arg + last, tail)]
    if op in ('write', 'edge'):
        for i, v in enumerate(arg):
            page[(ptr + i) % 2] = v
    ack = ('1' if op == 'miss' else '0') * (len(arg) + 2)
    if op == 'over':
        ack = ack[:-1] + '1'
    return [(head + arg, ack, '101' if op == 'cut' else '')]


def compare(bus, expected, op):
    need(bus['messages'] == expected, 'bytes/ACK/tail', bus['messages'], expected)
    need(bus['probes'] == {'edge': [1027], 'miss': [1028]}.get(op, []), 'CAP phase')
    need(bus['stop'] == (1500 if op == 'late' else 60), 'STOP phase')
    release = []
    if op == 'watch':
        # Pointer bit 0 rising edge, job 1 launch, watchdog expiration.
        release = [bus['cells'][0][16][1] + 11 + 65536]
        need(bus['cells'][1][-1][0] == release[0] - 128, 'stall position')
    need(bus['stalls'] == release, 'watchdog release', bus['stalls'], release)


def controls(stim, pins, bus, expected, op, frames):
    def reject(reason, start, end, mask=SDA):
        bad = pins[:]
        for t in range(start, end):
            bad[t] ^= mask
        try:
            compare(i2c(stim, bad), expected, op)
            serial(stim, bad)
        except ValueError as err:
            need(err.args[0] == reason, 'unexpected rejection', err, reason)
            return
        raise AssertionError(('missed mutation', reason))

    f, r, z = bus['cells'][0][8]
    if op == 'watch':
        d, = bus['stalls']
        reject('watchdog release', d - 1, d)
        return 1
    # The first read is 00 00. Erase an isolated address ACK, flip a
    # complete read bit, and test one-clock changes away from bit centers.
    on = next(t for t in range(f, r) if pins[t] & SDA)
    off = next(t for t in range(z, z + 55) if not pins[t] & SDA)
    reject('bytes/ACK/tail', on, off)
    reject('low glitch', f + 38, f + 39)
    reject('target change high', r + 5, r + 6)
    t = bus['cells'][0][1][1]
    reject('overlap', t, t + 1)
    f, r, z = bus['cells'][1][11]
    reject('bytes/ACK/tail', f + 15, z + 15)
    reject('UART response', frames[0][0] + 663, frames[0][0] + 664, TX)
    return 6


def review(stim, pins, spans, plan):
    need(len(stim) == len(pins) and len(spans) == len(plan), 'length')
    need(all(p & ~(TX | SDA | 0x10000) == 0xe20000 for p in pins), 'other outputs')
    last = good = bad = negative = 0
    periods, delays = [], []
    page = bytearray(2)
    print('window action wire/ACK[+tail] page UART(in/out, ! = silent) F-fault')
    for j, ((lo, hi), (op, ptr, arg, mode)) in enumerate(zip(spans, plan)):
        need(all((p & (TX | SDA)) == TX for p in pins[last:lo]), 'idle', last)
        last = hi
        s, p = stim[lo:hi], pins[lo:hi]
        bus = i2c(s, p)
        expected = contract(page, op, ptr, arg)
        compare(bus, expected, op)
        frames = serial(s, p)
        failed = int(mode in ('short', 'stop+1'))
        need(len(frames) == (7 if op == 'watch' else 1), 'UART count')
        need(sum(y is None for _, x, y in frames) == failed, 'UART fault')
        if op == 'watch':
            need(frames[-1][0] + 662 == bus['stalls'][0], 'concurrent edge')
            print('SDA released and UART start at tick', lo + bus['stalls'][0])
        if not j or op == 'watch':
            negative += controls(s, p, bus, expected, op, frames)
        good += len(frames) - failed
        bad += failed
        periods.extend(bus['periods'])
        delays.extend(bus['delays'])
        data = ' Sr '.join(x.hex() + '/' + a + ('+' + t if t else '')
                           for x, a, t in bus['messages'])
        codes = ' '.join(f'{x:02x}/' + ('!' if y is None else f'{y:02x}') for _, x, y in frames)
        print(j, op, data, page.hex(), codes,
              dict(miss=1, partial=1, cut=1, over=2, late=1, watch=3).get(op, '-'))
    need(all((p & (TX | SDA)) == TX for p in pins[last:]), 'final idle')
    print('SCL ordinary periods', min(periods), max(periods), 'SDA target lags',
          min(delays), max(delays), 'ticks')
    print('PASS', len(plan), 'windows, UART', good, 'replies,', bad, 'silent,',
          negative, 'mutations rejected')
