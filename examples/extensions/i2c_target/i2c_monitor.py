"""Decode one 60 MHz ideal-digital I²C target transaction from wrapper pins.

NXP UM10204 Rev. 7 §§3.1.3–6, Table 11
https://www.nxp.com/docs/en/user-guide/UM10204.pdf
Timing units are core ticks. These are sampled logic levels, with no analog
thresholds, pull-up RC, filtering, pad delays or metastability model.
"""
from itertools import zip_longest


def require(ok, problem, *detail):
    if not ok:
        raise ValueError(problem, *detail)


def bounds(times):
    return [min(times), max(times)] if times else []


def monitor(stim, pins, expect, rate):
    """Check one complete STOP-delimited transfer including idle margins.

    stim and pins are equal-length integer sequences, input and corresponding
    output in the same tick. expect contains actual wire octets, address first.
    A 1 on external SDA denotes release. Only UIO3 and UIO5 are decoded.
    """
    require(rate in (100, 400), 'nominal kHz', rate)
    low, high, free, boundary, setup, valid = (
        (306, 294, 282, 240, 15, 207) if rate == 100
        else (90, 60, 78, 36, 6, 54))
    falls, rises, drivers, boundaries = [], [], [], []
    last_scl, last_drive = 1, 0
    for t, (s, p) in enumerate(zip_longest(stim, pins)):
        require(s is not None and p is not None, 'different trace lengths', t)
        require(s >> 16 == 3 and 0 <= p < 1 << 24,
                'expected enabled 60 MHz transaction, reset released', t)
        oe = p >> 8
        require(not oe & 8, 'target drove SCL', t)
        require(not (oe & p & 32), 'target drove SDA high', t)
        scl = s >> 3 & 1
        # Independent pull-down flags. 0 = idle, 1 = controller, 2 = target.
        # Require non-overlapping ownership even during low-phase turnaround.
        drive = int((s & 32) == 0) | ((oe & 32) >> 4)
        require(drive != 3, 'simultaneous SDA pull-downs', t)
        drivers.append(drive)
        if scl != last_scl:
            require(drive == last_drive, 'SDA drive coincident with SCL edge', t)
            (rises if scl else falls).append(t)
        elif scl and drive != last_drive:
            boundaries.append((t, last_drive, drive))
        last_scl, last_drive = scl, drive

    require(len(boundaries) == 2 and boundaries[0][1:] == (0, 1)
            and boundaries[1][1:] == (1, 0), 'START/STOP or unstable high', boundaries[:4])
    start, stop = boundaries[0][0], boundaries[1][0]
    require(start >= free and len(drivers) - stop >= free, 'idle margins', start, len(drivers) - stop)
    require(len(falls) == len(rises) and len(rises) in (10, 19),
            'clock count including STOP', len(falls), len(rises))
    hold_start, setup_stop = falls[0] - start, stop - rises[-1]
    require(min(hold_start, setup_stop) >= boundary, 'START hold/STOP setup', hold_start, setup_stop)

    # The last rise prepares STOP, it does not carry a data bit.
    lows, highs, periods = [], [], []
    target_edges, controller_edges, setups = [], [], []
    for i, (f, r) in enumerate(zip(falls, rises)):
        lows.append(r - f)
        require(abs(r - f - low) <= 2, 'SCL low ticks', i, r - f)
        if i + 1 < len(falls):
            width = falls[i + 1] - r
            highs.append(width)
            periods.append(falls[i + 1] - f)
            require(0 <= width - high <= 2, 'SCL high ticks', i, width)
            require(0 <= periods[-1] - low - high <= 2, 'SCL period', i, periods[-1])
        # Check both drivers during turnaround, including releases.
        # One change per driver per low phase permits clean ACK handovers.
        changed, stable_from = 0, f
        for t in range(f + 1, r):
            delta = drivers[t] ^ drivers[t - 1]
            if delta:
                require(not (changed & delta), 'SDA drive glitch', t)
                require(t - f <= valid, 'SDA valid too late', t, t - f)
                changed |= delta
                stable_from = t
                if delta & 1:
                    controller_edges.append(t - f)
                if delta & 2:
                    target_edges.append(t - f)
        setups.append(r - stable_from)
        require(setups[-1] >= setup, 'SDA setup', i, setups[-1])

    # Decode first, then check the actual driver for every zero and release
    # by both parties for every one. High phases were checked in full above.
    samples = [drivers[r] for r in rises[:-1]]
    bits = [int(d == 0) for d in samples]
    octets = [sum(bits[k + b] << (7 - b) for b in range(8))
              for k in range(0, len(bits), 9)]
    require(tuple(octets) == tuple(expect), 'wire bytes', octets, expect)
    addressed, read = octets[0] >> 1 == 0x52, octets[0] & 1
    require(len(octets) == 1 + addressed, 'length for address', octets)
    ack_bits = bits[8::9]
    require(ack_bits == ([0, read] if addressed else [1]), 'ACK/NACK', ack_bits)
    # Controller sends address. Target answers and either returns its byte
    # or ACKs a write. The controller terminates a read with a released NACK.
    for i, d in enumerate(samples):
        owner = 2 if i == 8 or (9 <= i < 17 and read) or (i == 17 and not read) else 1
        require(d in (0, owner), 'wrong SDA owner', i, d, owner)
    require(drivers[rises[-1]] == 1, 'STOP must be controller-driven')
    return dict(kHz=rate, wire=octets, ack_bits=ack_bits, start=start, stop=stop,
                start_hold=hold_start, stop_setup=setup_stop, scl_low=bounds(lows),
                scl_high=bounds(highs), scl_period=bounds(periods),
                sda_setup_min=min(setups), target_after_fall=bounds(target_edges),
                controller_after_fall=bounds(controller_edges))
