# SPDX-License-Identifier: Apache-2.0
"""Optional M2 schedule sweep. One boot, 24 successive three-lane jobs."""
from itertools import product
from types import SimpleNamespace

import cocotb

from tools.programs import banks
from m2_examples import START, i2c, spi, uart
from m2_pins import CS_N, Pins, READY, VALID


class Trace(Pins):
    samples = None

    async def ticks(self, n, host=CS_N):
        if self.samples is None:
            return await super().ticks(n, host)
        for _ in range(n):
            await super().ticks(1, host)
            self.samples.append((int(self.dut.uo_out.value), int(self.dut.uio_in.value)))


def stretch_ack(p, extra):
    # First ACK is pulse 9. OD release is sampled one tick later and passes
    # three input stages. Each ordinary SCL period is 151 ticks, not 150.
    low = p.now + START + 81 + 8 * 151
    release = low + 88
    if extra:
        p.edge(low + 6, "peer", 6, 1)
        p.edge(release + 1 + extra, "peer", 6, 0)

    def edge(t, *signals):
        p.edge(t + (extra if t > release else 0), *signals)

    return i2c(SimpleNamespace(now=p.now, edge=edge), 0x39) + extra


def check_overlap(trace, tx, byte, extra):
    """Decode observed edges independently of launch and completion times."""
    uo, raw = zip(*trace)
    # The fixture feeds each resolved level into the next raw input sample.
    bus = raw[1:]
    select, release = [t for t in range(1, len(uo)) if (uo[t] ^ uo[t-1]) & 2]
    clocks = [t for t in range(1, len(uo)) if uo[t] & 4 and not uo[t-1] & 4]
    assert len(clocks) == 64 and select < clocks[0] < clocks[-1] < release
    assert bytes(int("".join(str(uo[t] >> 3 & 1) for t in clocks[i:i+8]), 2)
                 for i in range(0, 64, 8)) == bytes(tx)
    start = next(t for t, pins in enumerate(uo) if not pins & 16)
    centers = [start + 521 * i + 260 for i in range(1, 9)]
    assert sum(((uo[t] >> 4) & 1) << i for i, t in enumerate(centers)) == byte
    begin, stop = [t for t in range(1, len(bus))
                   if bus[t] & 64 and (bus[t] ^ bus[t-1]) & 128]
    rises = [t for t in range(1, len(bus)) if bus[t] & 64 and not bus[t-1] & 64]
    assert len(rises) == 19 and begin < rises[0] < rises[-1] < stop
    assert [b-a for a, b in zip(rises, rises[1:])] == [151]*7 + [151+extra] + [151]*10
    assert "".join(str(bus[t] >> 7) for t in rises) == "10100100" "0" "00111001" "0" "0"
    left = max(select, start, begin)
    right = min(release, start + 5210, stop)
    for points in (clocks, centers, rises[:-1]):
        assert any(left <= t < right for t in points), "no data sample in common window"
    return right - left


async def run_job(p, value, slow, stride):
    async def frame(lane, **request):
        target = p.now + stride
        await p.frame(lane, **request)
        await p.until(target)

    p.samples = []
    tx = [(value + 37 * i) & 255 for i in range(8)]
    rx = [(255 - value + 13 * i) & 255 for i in range(8)]
    for byte in tx[:-1]:
        await frame(0, push=byte)
    b = uart(p, value)
    await frame(1, push=value)
    c = stretch_ack(p, value % 4)
    await frame(2, push=0x39)
    a = spi(p, tx, rx, slow=slow)
    await frame(0, push=tx[-1])

    # Poll throughout execution. The snapshot at select+29 must see every
    # byte of a finished group in order and none of a partially staged one.
    pending = [rx, [0], [0]]
    for lane in (0, 1, 0, 2) * 20:
        expect = READY
        if pending[lane] and p.now + 29 >= (a, b, c)[lane]:
            expect |= VALID | (pending[lane].pop(0) << 1)
        await frame(lane, pop=True, expect=expect)
        if not any(pending):
            break
    assert not any(pending) and not p.events
    for lane in range(3):
        await frame(lane, pop=True)  # Every queue must now report empty.
    return check_overlap(p.samples, tx, value, value % 4)


@cocotb.test()
async def schedule_sweep(dut):
    p = Trace(dut)
    await p.reset()
    await p.boot(banks())
    overlap = []
    for slow, stride, value in product((False, True), (180, 230), (0, 1, 0x55, 0x96, 0xa5, 0xff)):
        dut._log.info("start=%d slow=%d stride=%d value=%02x", p.now, slow, stride, value)
        overlap.append(await run_job(p, value, slow, stride))
    assert len(overlap) == 24
    dut._log.info("24 jobs, 240 ordered replies, overlap %d..%d clocks", min(overlap), max(overlap))
