# SPDX-License-Identifier: Apache-2.0
"""Distinguish pin sample age from issue-to-observation time."""
import cocotb

from m2_pins import Pins, START, READY, VALID, FAULT


@cocotb.test()
async def pin_history(dut):
    p = Pins(dut)
    await p.reset()
    # A and B sink U0 on tick 1, then TEST low. The first raw sample of
    # that low is tick 2. The first instruction that sees it issues at 5.
    # C uses a rising CAP on DIN0 and reads the bit from that same edge.
    await p.boot(((0x1602, 0x4600, 0), (0x1603, 0x4600, 0),
                  (0xf110, 0)), count=1)
    for lane, bit, end, expected in (
            (0, 0, 4, VALID | FAULT | (2 << 1)),
            (1, 4, 6, READY | VALID)):
        t = p.now + START
        p.edge(t + 1, "oe", bit, 1)
        p.edge(t + end, "oe", bit, 0)
        await p.frame(lane, push=0)
        await p.frame(lane, pop=True, expect=expected)

    # A high level long before START is stale. A level-only implementation
    # would finish before the first POP snapshot. A fresh edge arrives later.
    p.edge(p.now, "ui", 7, 1)
    t = p.now + START
    p.edge(t + 43, "ui", 7, 0)
    p.edge(t + 48, "ui", 7, 1)
    await p.frame(2, push=0)
    await p.frame(2, pop=True)
    await p.frame(2, pop=True, expect=READY | VALID | (1 << 1))
    assert not p.events
