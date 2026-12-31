"""Independent lane B observer for 90 MHz fixture slices.

Request and response intervals are [start, end) in slice ticks. The endpoint
must start in the first two request bit periods after the complete stop cell.
This bound is an exercise criterion. See Jeff Longo for the Joybus wire format
https://jefflongo.dev/posts/gc-controller-reverse-engineering-part-1/
"""


def _idle(low, label, start=0):
    tick = low.find(b'\x01', start)
    if tick >= 0:
        raise ValueError(f'{label} unexpected low at tick {tick}')


def _frame(low, label, period, expected):
    """Decode a complete frame from an active-low line (one means pulled low)."""
    start = low.find(b'\x01')
    uart = period == 180
    count = len(expected) * 8 + (2 if uart else 1)
    end = start + period * count
    if start < 0 or end > len(low):
        raise ValueError(f'{label} missing or truncated')
    _idle(low, label, end)

    zero, one = {180: (180, 0), 450: (338, 112), 360: (270, 90)}[period]
    bits = []
    for t in range(start, end, period):
        cell = low[t:t+period]
        width = cell.count(1)
        # A split low pulse with the correct total width is also invalid.
        if width not in (zero, one) or cell != b'\x01' * width + bytes(period - width):
            raise ValueError(f'{label} malformed bit at tick {t}')
        bits.append(int(width == one))

    if bits.pop() != 1:
        raise ValueError(f'{label} stop bit')
    if uart:
        if bits.pop(0) != 0:
            raise ValueError(f'{label} start bit')
        bits.reverse()  # The single UART payload byte arrived LSB first.
    value = int(''.join(map(str, bits)), 2).to_bytes(len(expected), 'big')
    if value != expected:
        raise ValueError(f'{label} got {value.hex()}, expected {expected.hex()}')
    return dict(start=start, end=end, bit_ticks=period, hex=value.hex())


def decode(stim, pins, mode, status):
    """Inspect UI5, outside UIO4 and the DUT's UIO4 OE and DATA even when idle."""
    if mode not in ('uart', 'id', 'bad', 'quiet'):
        raise ValueError('unknown mode')
    legal = (3, 35) if mode == 'id' else (None,)
    if status not in legal or (status is not None and type(status) is not int):
        raise ValueError('unexpected status')
    n = len(stim)
    if not n or n != len(pins):
        raise ValueError('empty or mismatched trace')
    ui5, console, target = bytearray(n), bytearray(n), bytearray(n)
    for t, (s, p) in enumerate(zip(stim, pins)):
        if not 0x40000 <= s < 0x80000 or not 0 <= p < 0x1000000:
            raise ValueError(f'invalid 90 MHz fixture sample at tick {t}')
        if p & 0x10:
            raise ValueError(f'UIO4 DATA high at tick {t}')
        ui5[t] = not (s & 0x2000)
        console[t] = not (s & 0x10)
        target[t] = bool(p & 0x1000)
        if console[t] and target[t]:
            raise ValueError(f'UIO4 simultaneous owners at tick {t}')

    result = dict(mode=mode, ticks=n, request=None, response=None, gap_ticks=None)
    if mode != 'uart':
        _idle(ui5, 'UI5')
    if mode in ('uart', 'quiet'):
        _idle(console, 'outside UIO4')
    if mode in ('quiet', 'bad'):
        _idle(target, 'target UIO4')
    if mode == 'quiet':
        return result
    if mode == 'uart':
        req = _frame(ui5, 'UI5', 180, b'\x69')
    else:
        req = _frame(console, 'outside UIO4', 450, bytes([int(mode == 'bad')]))
    result['request'] = req
    bound = 2 * req['bit_ticks']
    if mode == 'bad':
        if n - req['end'] < bound:
            raise ValueError('insufficient post-command silence observed')
        return result

    if mode == 'uart':
        reply = _frame(target, 'target UIO4', 180, b'\x96')
    else:
        reply = _frame(target, 'target UIO4', 360, bytes([9, 0, status]))
    gap = reply['start'] - req['end']
    if not 0 <= gap <= bound:
        raise ValueError(f'turnaround {gap} ticks outside [0, {bound}]')
    result.update(response=reply, gap_ticks=gap)
    return result
