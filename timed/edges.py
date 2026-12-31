"""Check wrapper transitions against falling samples from a fixed-speed pins.sv run.

Both inputs are uncompressed bytes. Tick 10 seeds the comparison. The edge
logger is enabled from tick 11 onwards. Delays describe recorded digital
events at 1 ps precision. Events coalesced by the simulator are unobservable.
"""
import re

_WORD = re.compile(rb'[0-9a-fA-F]{6}')
_EVENT = re.compile(rb'([0-9]+)[ \t]+([0-9]+)[ \t]+([0-9a-fA-F]{6})')
_NAMES = [f'{group}[{bit}]' for group in ('uio_out', 'uio_oe', 'uo_out') for bit in range(8)]


def _high_ps(tick, mhz):
    # carry starts at hz/2, with two calls to half() per tick. The
    # posedge occurs after 2*tick+1 calls, the falling edge one call later.
    carry = (mhz // 2 + (2*tick + 1)*500_000) % mhz
    return (carry + 500_000) // mhz


def _events(edges):
    prior = (10, 0)
    for line, row in enumerate(edges.splitlines(), 1):
        m = _EVENT.fullmatch(row)
        if not m:
            raise ValueError(f'edge line {line}: malformed or unknown value {row!r}')
        tick, delay = int(m[1]), int(m[2])
        if tick < 11 or (tick, delay) < prior:
            raise ValueError(f'edge line {line}: early or unordered event at {tick} +{delay} ps')
        prior = tick, delay
        yield tick, delay, int(m[3], 16)


def _bits(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def late_reference(golden, stimulus):
    """Predict the low phase after reset and deselect are both asserted.

    The bench changes the inputs immediately after sampling on the falling
    edge. The clear signal combinationally selects parked pins. Both fixed
    cases end with active inputs followed by 12 clocks held clear.
    """
    total = 0
    clear = []
    for line in stimulus.splitlines():
        n, data = line.split()
        ctrl = (int(data, 16) >> 16) & 3
        if ctrl not in (0, 3) or int(n) < 1:
            raise ValueError('unexpected select/reset sequence')
        if not clear or clear[-1][1] != ctrl:
            clear.append((total-1, ctrl))
        total += int(n)
    if total*7 != len(golden) or [v for _,v in clear] != [0,3,0] or clear[-1][0] != total-13:
        raise ValueError('unexpected clear schedule')
    tick = clear[-1][0]
    start = tick*7
    parked = b'f20000\n'
    if golden[start:] != b'f30000\n' + parked*12:
        raise ValueError('unexpected final reply or parked value')
    return tick, golden[:start] + parked*13


def inspect(edges: bytes, golden: bytes, mhz: int, clear_tick=None) -> dict:
    """Require exactly the predicted bit transitions, inside each high phase and at the specified clear.

    High-phase extrema exclude the asynchronous terminal clear.
    min_hold_ps is the earliest observed change after the rising edge.
    min_before_fall_ps is the shortest observed settling margin before
    falling. Neither estimates cell setup or hold slack. A constant trace
    has no timing observations and returns None for these extrema.
    """
    if type(mhz) is not int or mhz not in (60, 90):
        raise ValueError('expected 60 or 90 MHz')
    pins = golden.splitlines()
    if len(pins) < 12:
        raise ValueError('missing reference samples through tick 11')
    records = iter(_events(edges))
    event = next(records, None)
    clear_event = None
    counts = [0] * 24
    earliest = latest = margin = None
    changed = multi = skewed = widest = updates = duplicates = instants = 0
    for tick, word in enumerate(pins):
        if not _WORD.fullmatch(word):
            raise ValueError(f'golden tick {tick}: malformed or unknown value {word!r}')
        target = int(word, 16)
        if tick <= 10:
            state = target
            continue
        remaining = state ^ target
        if remaining:
            changed += 1
            multi += bool(remaining & (remaining - 1))
        first = last = None
        while event is not None and event[0] == tick:
            _, delay, new = event
            before_fall = _high_ps(tick, mhz) - delay
            if tick == clear_tick and before_fall < 0:
                if (remaining or state != 0xf30000 or new != 0xf20000 or
                        clear_event or delay >= (11000 if mhz == 90 else 16550)):
                    raise ValueError('unexpected low-phase transition on terminal clear')
                clear_event = dict(tick=tick, rise_ps=delay, after_fall_ps=-before_fall)
                state = new
                counts[16] += 1
                updates += 1
                instants += 1
                event = next(records, None)
                continue
            if delay <= 0 or before_fall <= 0:
                raise ValueError(f'tick {tick} +{delay} ps: outside open high phase')
            delta = state ^ new
            if not delta and last == delay:
                duplicates += 1
            else:
                if not delta or delta & ~remaining:
                    raise ValueError(f'tick {tick} +{delay} ps: unexpected update '
                                     f'{state:06x}->{new:06x}, expected {target:06x}')
                for bit in _bits(delta):
                    counts[bit] += 1
                remaining ^= delta
                state = new
                updates += 1
                instants += last != delay
                if first is None:
                    first = delay
                last = delay
                earliest = delay if earliest is None else min(earliest, delay)
                latest = delay if latest is None else max(latest, delay)
                margin = before_fall if margin is None else min(margin, before_fall)
            event = next(records, None)
        if remaining:
            raise ValueError(f'tick {tick}: missing changes on mask {remaining:06x}')
        if first is not None and last != first:
            skewed += 1
            widest = max(widest, last - first)
    if event is not None:
        raise ValueError(f'tick {event[0]}: event beyond reference')
    if clear_tick is not None and not clear_event:
        raise ValueError('missing asynchronous clear')
    return dict(mhz=mhz, ticks=len(pins), checked_ticks=len(pins)-11, clear_event=clear_event,
                changed_ticks=changed, multi_bit_ticks=multi, skewed_ticks=skewed,
                max_vector_skew_ps=widest, min_hold_ps=earliest, latest_delta_ps=latest,
                min_before_fall_ps=margin, vector_updates=updates, duplicate_records=duplicates,
                distinct_instants=instants, bit_transitions=sum(counts),
                transitions_by_pin=dict(zip(_NAMES, counts)))


def compare_live(edges: bytes, golden: bytes) -> dict:
    """Check live_memory and compare non-UO0 edge sets relative to each posedge.

    Different times within the same clock are measured, not rejected.
    The result covers the output pins only. The case decoder checks stimuli.
    """
    inspect(edges, golden, 60, len(golden)//7-13)
    return _compare(edges, golden, 216191, 250847, 32928)


def _compare(edges, golden, quiet, swap, length):
    mask = 0xfeffff
    pins = golden.splitlines()
    if len(pins) < swap + length:
        raise ValueError('truncated swap window')
    for i in range(-1, length):
        if (int(pins[quiet+i], 16) ^ int(pins[swap+i], 16)) & mask:
            raise ValueError(f'non-host output mismatch at window offset {i}')
    q, s = {}, {}
    prior = int(pins[10], 16)
    for tick, delay, new in _events(edges):
        change = (prior ^ new) & mask
        prior = new
        for start, times in ((quiet, q), (swap, s)):
            if start <= tick < start + length:
                for bit in _bits(change):
                    times[tick-start, bit, (new >> bit) & 1] = delay
    if not q or q.keys() != s.keys():
        raise ValueError('non-host transition sets differ or empty')
    skew = [abs(q[key] - s[key]) for key in q]
    return dict(quiet_start=quiet, swap_start=swap, window_ticks=length, compared_bits=23,
                bit_transitions_per_window=len(q), different_delta_count=sum(bool(x) for x in skew),
                max_abs_skew_ps=max(skew))
