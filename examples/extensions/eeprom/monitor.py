"""Decode one exchange from external pull-downs and actual wrapper output enables.

No program, pointer, controller plan, expected bytes or host replies are inputs.
Timing is in sampled 60 MHz clocks. Driver 1 is the controller, 2 the target.
"""


def require(condition, problem, *context):
    if not condition:
        raise ValueError(problem, *context)


def decode(stim, pins, rate):
    require(len(stim) == len(pins) and rate in (100, 400), 'input')
    low, high, free, hold, setup, valid = (
        (306, 294, 282, 240, 15, 207) if rate == 100 else
        (90, 60, 78, 36, 6, 54))
    drive = bytearray()
    edges, marks = [], []
    scl, last = 1, 0
    for t, (s, p) in enumerate(zip(stim, pins)):
        require(s >> 8 == 0x3fc, 'host active or clock/reset changed', t)
        require(not p & 0x0800, 'target SCL drive', t)
        require(not (p & 0x2000 and p & 32), 'target SDA high drive', t)
        owner = int(not (s & 32)) + ((p >> 12) & 2)
        require(owner != 3, 'dual drive', t)
        drive.append(owner)
        clock = (s >> 3) & 1
        if clock != scl:
            require(last == owner, 'SDA changed at SCL edge', t)
            edges.append(t)
        elif clock and owner != last:
            require(2 not in (owner, last), 'unstable target while SCL high', t)
            marks.append((t, owner))
        scl, last = clock, owner
    require(scl and not last, 'bus not released')
    require([v for _, v in marks] in ([1, 0], [1, 1, 0]), 'START/Sr/STOP', marks)
    require(marks[0][0] >= free and len(drive) - marks[-1][0] >= free, 'idle margins')
    require(edges and marks[0][0] < edges[0] and edges[-1] < marks[-1][0], 'idle clock')

    messages, periods, delays, windows, margins = [], [], [], [], []
    for (start, _), (end, sr) in zip(marks, marks[1:]):
        block = [e for e in edges if start < e < end]
        require(len(block) >= 20 and len(block) % 18 == 2, 'clock count', len(block))
        falls, rises = block[::2], block[1::2]
        require(falls[0] - start >= hold, 'START hold')
        require(end - rises[-1] >= (282 if sr and rate == 100 else hold), 'Sr/STOP setup')
        require(drive[rises[-1]] == 1 - sr, 'Sr/STOP owner')
        for i, (f, r) in enumerate(zip(falls, rises)):
            require(r - f == low, 'SCL low', f)
            if i + 1 < len(falls):
                width = falls[i + 1] - r
                require(high <= width <= high + 2, 'SCL high', r)
                periods.append(falls[i + 1] - f)
            # Each party can change its drive once per low phase. This catches
            # a short release/reassertion even when every sampled bit is right.
            changed, stable = 0, f
            for t in range(f + 1, r):
                delta = drive[t] ^ drive[t - 1]
                if delta:
                    require(not (delta & changed), 'SDA glitch', t)
                    require(t - f <= valid, 'late SDA change', t)
                    if delta & 2:
                        delays.append(t - f)
                    stable = t
                    changed |= delta
            margins.append(r - stable)
            require(r - stable >= setup, 'SDA setup', r)

        samples = [drive[t] for t in rises[:-1]]  # discard boundary preparation
        wire, ack = bytearray(), ''
        for pos in range(0, len(samples), 9):
            sender = 2 if pos and wire[0] & 1 else 1
            value = 0
            for i in range(8):
                owner = samples[pos + i]
                require(owner in (0, sender), 'data owner', pos, i)
                value = value * 2 + (owner == 0)
            wire.append(value)
            owner = samples[pos + 8]
            require(owner in (0, 3 - sender), 'ACK owner', pos)
            ack += '0' if owner else '1'
        messages.append((bytes(wire), ack))
        windows.append(list(zip(falls, rises, falls[1:])))
    return dict(messages=messages, cells=windows,
                period=(min(periods), max(periods)), setup=min(margins),
                target=(min(delays), max(delays)) if delays else (),
                stop=marks[-1][0] - edges[-1])
