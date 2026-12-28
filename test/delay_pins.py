# SPDX-License-Identifier: Apache-2.0
"""A636 delay writes, echoes and pin timing through the public TT interface."""
import cocotb

from tools.programs import rate_spi
from m2_pins import Pins, START, READY, VALID, FAULT


def protect(word, bit):
    return word | ((bin(word).count("1") & 1) << bit)


async def wire(p, word, reply, ack=1):
    """Raw 16-strobe oracle, with the pre-close phase and separate receipt."""
    expected = protect((p.phase << 13) | reply, 12)
    answer, receipt = await p.shift(f"{word:016b}")
    assert (int(answer, 2), receipt) == (expected, ack), (
        f"select {p.now - 180}, DIN {word:04x}, DOUT {int(answer, 2):04x}/{receipt}, "
        f"expected {expected:04x}/{ack}")


async def configure(p, lane, setting, *, accept=True, flip=0):
    assert 0 <= setting <= 511 and (not flip or not accept)
    request = lane << 14 | 0x0801 | (setting >> 8) << 10 | (setting & 255) << 1
    # A CFG returns the prior cache. Even an identical cached echo is stale
    # unless the following probe observes the expected phase change.
    await wire(p, protect(request, 9) ^ flip, p.saved, int(accept))
    if accept:
        p.phase ^= 1
        p.saved = lane << 10 | setting << 1 | 1
    await wire(p, 0x0201, p.saved)


async def queue(p, lane, *, push=None, expect=READY):
    op = 0x1001 if push is None else 0x2001 | push << 1
    await wire(p, protect(lane << 14 | op, 9), expect)
    p.phase ^= 1
    p.saved = expect


def result(byte):
    return READY | VALID | (byte << 1)


def spi_job(p, half, tx, rx):
    """Predict every output edge from the requested half-period."""
    assert len(tx) == len(rx)
    start = p.now + START
    select = start + 11
    p.edge(select, "uo", 1, 0)
    for i in range(8 * len(tx)):
        base = select + 2 * i * half
        bit = 7 - i % 8
        p.edge(base + 4 if i else start, "ui", 3, rx[i // 8] >> bit & 1)
        p.edge(base + 8, "uo", 3, tx[i // 8] >> bit & 1)
        p.edge(base + half, "uo", 2, 1)
        p.edge(base + 2 * half, "uo", 2, 0)
    release = select + (16 * len(tx) + 1) * half
    # At H=508, N=8 the watchdog strikes after the final SCK fall
    # but before software can deassert CS. It discards all staged RX.
    deadline = start + 65536
    end = min(release + 12, deadline)
    p.edge(min(release, deadline), "uo", 1, 1)
    p.edge(end, "uo", 3, 0)
    return end


async def singleton(p):
    await configure(p, 0, 290)  # H=300, 100 kHz
    await configure(p, 0, 290, flip=1 << 10, accept=False)
    end = spi_job(p, 300, [0x97], [0x69])
    await queue(p, 0, push=0x97)
    await configure(p, 0, 0, accept=False)  # Busy with no TX queued.

    # Configure B while A clocks. Its independent pulse lasts 2+511 ticks.
    await configure(p, 1, 511)
    b = p.now + START
    p.edge(b + 1, "uo", 4, 0)
    p.edge(b + 514, "uo", 4, 1)
    await queue(p, 1, push=0)
    await p.until(b + 515 - 29)
    await queue(p, 1, expect=result(0))

    await p.until(end - 168)
    await configure(p, 0, 50, accept=False)  # Close coincides with HALT.
    await configure(p, 0, 50)  # Idle with an unread RX byte, now 500 kHz.
    end = spi_job(p, 60, [0x52], [0xa7])
    await queue(p, 0, push=0x52, expect=result(0x69))
    await queue(p, 0, expect=result(0x69))
    await p.until(end - 29)
    await queue(p, 0, expect=result(0xa7))

    # 1 MHz, 1.25 MHz, 833.333 kHz, both field extremes, then 1 MHz.
    for half in (30, 24, 36, 10, 521, 30):
        await configure(p, 0, half - 10)
        end = spi_job(p, half, [0x96], [0xd3])
        await queue(p, 0, push=0x96)
        await p.until(end - 29)
        await queue(p, 0, expect=result(0xd3))
    assert not p.events


async def burst(p, half):
    tx = [(0x96 + 37 * i) & 255 for i in range(8)]
    rx = [(0x69 + 13 * i) & 255 for i in range(8)]
    await configure(p, 0, half - 10)
    await queue(p, 0, push=tx[0])
    await configure(p, 0, 1, accept=False)  # Idle, partial TX reservation.
    for byte in tx[1:-1]:
        await queue(p, 0, push=byte)
    start = p.now + START
    end = spi_job(p, half, tx, rx)
    await queue(p, 0, push=tx[-1])
    await p.until(start + 16 * half + 16 - 29)
    await queue(p, 0)  # Exact first NEXT snapshot, still nothing published.
    if half == 508:
        assert end - start == 65536
        await p.until(end - 168)
        await configure(p, 0, 0, accept=False)  # Close on fault.
        await queue(p, 0, expect=VALID | FAULT | (3 << 1))
        await queue(p, 0, expect=0)
    else:
        assert end - start == 23 + 129 * half
        await p.until(end - 29)
        for byte in rx:
            await queue(p, 0, expect=result(byte))
        await queue(p, 0)
    assert not p.events


@cocotb.test()
async def reconfigure(dut):
    p = Pins(dut)
    a = rate_spi()
    assert len(a) == 23 and a.count(0xc0d0) == 5
    banks = (a, (0x1000, 0xc0d0, 0x1100, 0), (0,))
    await p.reset()
    await p.boot(banks, count=1)
    await singleton(p)

    await p.reset()
    await p.boot(banks, count=1)
    await wire(p, 0x0201, 0)  # Cache and phase must be fresh.
    # Configuration was lost. CS falls and MOSI rises BEFORE the first
    # unset DLYREG faults. Neither fault nor reset undoes these wire effects.
    t = p.now + START
    p.edge(t + 11, "uo", 1, 0)
    p.edge(t + 19, "uo", 3, 1)
    p.edge(t + 20, "uo", 1, 1)
    p.edge(t + 20, "uo", 3, 0)
    await queue(p, 0, push=0x80)
    await queue(p, 0, expect=VALID | FAULT | (4 << 1))
    await configure(p, 0, 20, accept=False)  # Stopped until reload.
    assert not p.events

    await p.reset()
    await p.boot(banks, count=8)
    for half in (30, 507, 508):
        await burst(p, half)
    dut._log.info("A636 rate changes, rejection, echo, reset and 8-byte watchdog boundary passed")
