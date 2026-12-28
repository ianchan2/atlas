# SPDX-License-Identifier: Apache-2.0
"""Lane B, 60 MHz UART RX. Drive only ui[5] and the serial host pins."""
import cocotb

from isa import assemble
from m2_pins import Pins, FAULT, READY, START, VALID

RX = 0  # Lane B dedicated input 0 is physical ui[5].
WAIT_UNITS = 96


def receive_rows(baud):
    """One 8N1 byte per admission. Arm with RX idle high before the start."""
    bit = {115200: 521, 9600: 6250}[baud]

    def delay(n):
        return [("DELAY", min(4096, n - i)) for i in range(0, n, 4096)]

    # WAIT first issues at +1. The last matching edge is +6144, leaving
    # room for stop-center TEST and HALT at +65520 even at 9600 baud.
    assert WAIT_UNITS * 64 + bit // 2 + 9 * bit + 1 < 65536
    return [
        ("WAIT", RX, 0, WAIT_UNITS),
        *delay(bit // 2 - 1),
        ("TEST", RX, 0, 256), *delay(bit - 256),
        "bit:",
        ("TAKE", RX, 1, 256), *delay(bit - 257), ("LOOP", 8, "bit"),
        ("TEST", RX, 1, 1), ("HALT",),
    ]


async def receive(p, baud, byte, *, bad_stop=False):
    launch = p.now + START
    # The slow job arrives at the last legal raw tick before WAIT expires.
    start = launch + (6142 if baud == 9600 else 37)
    cells = [0] + [(byte >> i) & 1 for i in range(8)] + [int(not bad_stop), 1]
    for i, value in enumerate(cells):
        # Independent transmitter. Round each edge up, never accumulate
        # the receiver's rounded integer bit length.
        tick = start + (i * 60_000_000 + baud - 1) // baud
        p.edge(tick, "ui", 5, value)
    await p.frame(1, push=0)  # The queued token arms RX, it carries no data.
    bit = round(60_000_000 / baud)
    check = start + 2 + 9 * bit + bit // 2  # Dedicated input age is two.
    result = VALID | (FAULT | (2 << 1) if bad_stop else READY | (byte << 1))
    await p.until(check + int(not bad_stop) - 29)  # Snapshot on fault or HALT.
    await p.frame(1, pop=True, expect=result)
    await p.frame(1, pop=True, expect=0 if bad_stop else READY)
    await p.until(max(p.now, tick + 1))
    assert not p.events


@cocotb.test()
async def receive_8n1(dut):
    p = Pins(dut)
    for baud in (115200, 9600):
        code = assemble(receive_rows(baud), lane="B")
        for missing in (False, True):
            await p.reset()
            p.edge(p.now, "ui", 5, 1)
            await p.boot(((0,), code, (0,)), count=1)
            if missing:
                # Hold idle for the whole receive window. A fault stops B.
                deadline = p.now + START + 1 + 64 * WAIT_UNITS
                await p.frame(1, push=0)
                await p.until(deadline - 29)
                await p.frame(1, pop=True, expect=VALID | FAULT | (1 << 1))
                await p.frame(1, pop=True, expect=0)
            else:
                await receive(p, baud, 0xd3)
                await receive(p, baud, 0x96, bad_stop=True)
        dut._log.info("B RX %d baud, %d words, byte D3, bad stop fault 2, idle fault 1",
                      baud, len(code))
