"""RXD edge displacement and an ideal peer's independent center sampler."""
CELL = 9
EARLY_BOUNDARY = 24  # Transition from preamble bit 23 to 24, zero-based.
EXTRA = [('dither-bad-fcs', 89), ('early-3', 89), ('early-4', 89), ('dither', 89)]
APPROVED = ('valid', 'dither', 'early-3')


def drive(bench, start, octets, kind):
    """Move internal edges only. RX_DV and packet boundaries stay fixed."""
    count = len(octets)*8

    def boundary(n):
        delta = 0
        if 0 < n < count:
            if kind.startswith('dither'):
                delta = (2, -2, 1, -1, 0)[n % 5]
            if kind.startswith('early-') and n == EARLY_BOUNDARY:
                delta = -int(kind[-1])
        return start + CELL*n + delta

    for i in range(count):
        if octets[i//8] & (1 << (i % 8)):
            a, b = boundary(i), boundary(i+1)
            bench.overlay(a, b-a, ui_mask=0x20, ui=0x20)


def recover(samples, kind):
    """Return bytes at center and receiver phase. Check all measured edge offsets."""
    if len(samples) % (CELL*8):
        raise ValueError('non-octet RX envelope', kind)
    middle = samples[CELL//2::CELL]
    ideal = [CELL*i for i in range(1, len(middle)) if middle[i] != middle[i-1]]
    edges = [t for t in range(1, len(samples)) if samples[t] != samples[t-1]]
    if len(ideal) != len(edges):
        raise ValueError('extra or missing RXD transition', kind)
    skew = {k//CELL: actual-k for k, actual in zip(ideal, edges) if actual != k}
    if kind.startswith('dither'):
        if set(skew.values()) != {-2, -1, 1, 2}:
            raise ValueError('wrong dither coverage', skew)
    elif kind.startswith('early-'):
        if skew != {EARLY_BOUNDARY: -int(kind[-1])}:
            raise ValueError('wrong early boundary', skew)
    elif skew:
        raise ValueError('unexpected RXD timing change', kind)

    def octets(bits):
        return bytes(sum(v << i for i, v in enumerate(bits[k:k+8]))
                     for k in range(0, len(bits), 8))

    return octets(middle), octets(samples[5::CELL]), len(skew)
