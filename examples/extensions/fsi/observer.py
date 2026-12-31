"""Pin-only TI FSI ping observer. One sample per wrapper tick, START at index 0."""

WINDOW = 1200


def _check(ok, why):
    if not ok:
        raise AssertionError(why)


def _changes(samples):
    """Both polarities, with high idle immediately before the window."""
    return [i for i, (old, new) in enumerate(zip([1] + samples, samples))
            if old != new]


def _decode(bits):
    # All fields except the four-bit tag are fixed. Partial frames never count.
    if len(bits) == 24:
        frame = int(bits, 2)
        if frame & 0xFFF0FF == 0xF9006F:
            return (frame >> 8) & 15
    return None


def observe(row, stim, pins):
    """Validate A only. Return times in ticks and None for missing reply fields."""
    name, first, gaps, tag, flip, count = row
    _check(len(stim) == len(pins) == WINDOW, f"{name}: window length")
    for t, (s, p) in enumerate(zip(stim, pins)):
        _check(s & 1, f"{name}: external drive on UIO0 at {t}")
        _check(not (p & 1), f"{name}: nonzero UIO0 output at {t}")
        _check(not (p & (12 << 16)), f"{name}: UO2/3 active at {t}")

    # Compare clock and data transition lists, including all idle periods.
    rx = _changes([(s >> 11) & 1 for s in stim])
    schedule = [first]
    for i in range(count - 1):
        schedule.append(schedule[-1] + gaps[i % len(gaps)])
    _check(rx == schedule, f"{name}: request edge times {rx}")
    data = [(s >> 12) & 1 for s in stim]
    bits = ''.join(str(data[t]) for t in rx)
    intended = 0xF9006F | (tag << 8)
    if flip is not None:
        intended ^= 1 << (23 - flip)
    _check(bits == f"{intended:024b}"[:count], f"{name}: request {bits}")
    updates = [t - 7 for t, a, b in zip(rx, '1' + bits, bits) if a != b]
    if bits[-1] == '0':
        updates.append(rx[-1] + 7)
    _check(_changes(data) == updates, f"{name}: request data timing")
    received = _decode(bits)

    # An ideal pull-up resolves a released line high. Drive data was checked above.
    tx = _changes([(p >> 17) & 1 for p in pins])
    line = [1 - ((p >> 8) & 1) for p in pins]
    moves = _changes(line)
    result = dict(rx_edges=rx, rx_bits=bits, rx_tag=received, edges=tx,
                  first_edge=None, tag=None, latency=None, min_setup=None, min_hold=None)
    if received is None:
        _check(not tx and not moves, f"{name}: activity on rejected request")
        return result

    _check(len(tx) == 24, f"{name}: reply edge count {len(tx)}")
    latency = tx[0] - rx[-1]
    _check(1 <= latency <= 64, f"{name}: reply latency {latency}")
    _check(tx == list(range(tx[0], tx[0] + 384, 16)), f"{name}: reply spacing")
    reply = ''.join(str(line[t]) for t in tx)
    echoed = _decode(reply)
    _check(echoed == received, f"{name}: reply {reply}, expected tag {received}")
    # Each unequal sample pair requires at least one change between it.
    # Equality with that lower bound rules out glitches and all extra activity.
    _check(len(moves) == sum(a != b for a, b in zip(reply, reply[1:])),
           f"{name}: extra data transitions")
    # Count consecutive unchanged samples strictly before/after each clock edge.
    setup = min(t - max((m for m in moves if m <= t), default=0) for t in tx)
    hold = min(min((m for m in moves if m > t), default=WINDOW) - t - 1 for t in tx)
    _check(min(setup, hold) >= 4, f"{name}: reply setup {setup}, hold {hold}")
    result.update(first_edge=tx[0], tag=echoed, latency=latency,
                  min_setup=setup, min_hold=hold)
    return result
