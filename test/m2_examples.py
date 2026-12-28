"""Review vectors and hand-scheduled pin changes, independent of RTL decode."""
from typing import NamedTuple


START = 169  # Last STB rise 155, release 165, synchronized commit 168.

# Lane A, rate sampled once, then mode 0 SPI, NEXT between payload bytes.
SPI = (
    0x3208, 0xc012, 0x1006, 0xc000, 0x2414, 0xb407, 0x601d, 0x1301,
    0x301a, 0xb40b, 0x601d, 0x1206, 0x8604, 0x2414, 0xb410, 0x601d,
    0x1301, 0x301a, 0xb414, 0x601d, 0x1203, 0xb218, 0xc001, 0xb103,
    0x6017, 0xb41b, 0x601d, 0x110b, 0x0000,
)
# Lane B, 8N1 UART transmitter.
UART = (
    0xc000, 0x6011, 0x10ff, 0x6108, 0x21ff, 0x6107, 0x8704, 0x11ff,
    0x6108, 0x0000,
)
# Lane C, open-drain write of address 0x52 and one payload byte.
I2C = (
    0x70a4, 0x6012, 0x183a, 0x9010, 0xb008, 0xc000, 0x9010, 0x3800,
    0x6001, 0x160e, 0x1848, 0x1700, 0x5704, 0x6039, 0x194f, 0x0000,
    0x160e, 0x2848, 0x1700, 0x5704, 0x6038, 0x8710, 0x160e, 0x1948,
    0x1700, 0x5704, 0x601a, 0x381a, 0xa000,
)
BANKS = (SPI, UART, I2C)

# Standard-mode, 287-tick entry DELAY. This 32-word variant reports 1 for
# either NACK, unlike the 29-word example's duplicated data-ACK sample.
I2C_STANDARD = (
    0x70a4, 0x611e, 0x18f8, 0x9011, 0xb008, 0xc000, 0x9011, 0x6000,
    0x6001, 0x160e, 0x18ff, 0x601c, 0x1700, 0x5704, 0x6127, 0x194f,
    0x0000, 0x160e, 0x28ff, 0x601c, 0x1700, 0x5704, 0x6126, 0x8711,
    0x160e, 0x19ff, 0x601c, 0x1700, 0x5704, 0x6091, 0x3891, 0xa000,
)
# Guarded Fast-mode, 23-tick entry DELAY and 24 ticks before each SDA
# decision. No new instructions. The unmodified example is tested separately.
I2C_FAST = tuple({1: 0x6016, 9: 0x1617, 16: 0x1617, 22: 0x1617}.get(i, word)
                 for i, word in enumerate(I2C))


class I2CTiming(NamedTuple):
    start: int
    hold: int
    lead: int
    low: int
    high: int

    @property
    def period(self):
        return self.low + self.high


ORIGINAL = I2CTiming(21, 60, 15, 88, 63)
STANDARD = I2CTiming(289, 250, 15, 300, 301)
FAST = I2CTiming(25, 60, 24, 97, 63)


def msb(data):
    return [byte >> i & 1 for byte in data for i in reversed(range(8))]


def spi(p, tx, rx, *, slow=False, trap=False):
    """Schedule at select of the final payload frame. Return HALT/fault tick."""
    assert len(tx) == len(rx) and len(tx) in (1, 8)
    t, half = p.now + START, 60 if slow else 30
    p.edge(p.now, "ui", 4, int(slow))
    p.edge(t + 50, "ui", 4, int(not slow))  # Must not retime this job.
    p.edge(t + 11, "uo", 1, 0)
    bits = 8 if trap else len(tx) * 8
    for i, (a, b) in enumerate(zip(msb(tx)[:bits], msb(rx))):
        base = t + 11 + 2 * half * i
        p.edge(base + 4, "ui", 3, b)
        p.edge(base + 8, "uo", 3, a)
        p.edge(base + half, "uo", 2, 1)
        p.edge(base + 2 * half, "uo", 2, 0)
    last = t + 11 + 2 * half * bits
    deselect = last + (6 if trap else half)
    done = deselect + (0 if trap else 12)
    p.edge(deselect, "uo", 1, 1)
    p.edge(done, "uo", 3, 0)
    return done


def uart(p, byte):
    start = p.now + START + 20
    frame = [0] + [byte >> i & 1 for i in range(8)] + [1]
    for i, value in enumerate(frame):
        p.edge(start + 521 * i, "uo", 4, value)
    return start + 5210


def i2c(p, byte, *, nack=None, stuck=False, launch=None, timing=ORIGINAL):
    """Ideal OD peer sinks ACK. nack selects 'address' or 'data'."""
    t = p.now + START if launch is None else launch
    p.edge(t + timing.start, "oe", 7, 1)  # START, SDA sinks with SCL released.
    data = msb([0xa4]) + [1]  # Release SDA for both ACK slots.
    if nack != "address":
        data += msb([byte]) + [1]
    data += [0]  # STOP preparation
    # Feedback takes one tick to the next sample plus three stages.
    # Each expected high includes the corresponding WAIT delay.
    for i, bit in enumerate(data):
        low = t + timing.start + timing.hold + i * timing.period
        p.edge(low, "oe", 6, 1)
        p.edge(low + timing.lead, "oe", 7, 1 - bit)
        p.edge(low + timing.low, "oe", 6, 0)
        if i == 8 and stuck:
            p.edge(low + 6, "peer", 6, 1)
            return low + timing.low + 1 + 320  # WAIT deadline, no STOP.
        if (i == 8 and nack != "address") or (i == 17 and nack != "data"):
            p.edge(low + timing.lead + 1, "peer", 7, 1)
            p.edge(low + timing.period + timing.lead + 1, "peer", 7, 0)
    stop = low + timing.period
    p.edge(stop, "oe", 7, 0)
    return stop + 80
