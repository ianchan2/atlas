# SPDX-License-Identifier: Apache-2.0
"""One-byte SPI controller jobs on lane A. Only the TT pins are observable."""
import cocotb

from isa import assemble
from m2_pins import Pins, READY, START, VALID


def controller(mode):
    """D0=CS_n, D1=SCK, D2=MOSI. Inputs D0=MISO, D1=rate."""
    idle, phase = divmod(mode, 2)
    rows = [
        ("PIN", 1, idle, 7), ("TAKE", 1, 0, 1), ("J1", "slow"),
    ]
    for name, half in (("fast", 30), ("slow", 60)):
        loop = name + "_bit"
        rows += [name + ":", ("PAYLOAD",)]
        # SEND follows launch by two ticks. TAKE reads the synchronized
        # pin two ticks after the sample edge. LOOP itself costs one tick.
        if phase == 0:
            rows += [
                ("PIN", 0, 0, 2),
                loop + ":",
                ("SEND", 2, 0, half - 2),
                ("PIN", 1, 1 - idle, 2),
                ("TAKE", 0, 0, half - 2),
                ("PIN", 1, idle, 1),
                ("LOOP", 8, loop),
                ("DELAY", half - 2),
            ]
        else:
            rows += [
                ("PIN", 0, 0, half),
                loop + ":",
                ("PIN", 1, 1 - idle, 2),
                ("SEND", 2, 0, half - 2),
                ("PIN", 1, idle, 2),
                ("TAKE", 0, 0, half - 3),
                ("LOOP", 8, loop),
            ]
        rows += [("PIN", 0, 1, 12), ("HALT",)]
    return assemble(rows)


def peer(p, mode, slow, tx, rx):
    """Specify the full waveform independently of the instruction schedule."""
    start = p.now + START
    select = start + 11
    half = 60 if slow else 30
    idle = int(mode in (2, 3))
    p.edge(p.now, "ui", 4, int(slow))
    p.edge(start + 1, "uo", 2, idle)
    p.edge(select, "uo", 1, 0)
    for i in range(8):
        leading = select + (2 * i + 1) * half
        trailing = leading + half
        p.edge(leading, "uo", 2, 1 - idle)
        p.edge(trailing, "uo", 2, idle)
        sample = leading if mode in (0, 2) else trailing
        launch = sample - half  # First CPHA=0 launch is CS assertion.
        p.edge(launch + 2, "uo", 3, (tx >> (7 - i)) & 1)
        bit = (rx >> (7 - i)) & 1
        # A synthetic peer invalidates data four ticks after sampling.
        # On the wrong phase, D3 becomes 2C (CPHA=0) or 16 (CPHA=1).
        p.edge(launch + 4, "ui", 3, bit)
        p.edge(sample + 4, "ui", 3, 1 - bit)
    release = select + 17 * half
    halt = release + 12
    p.edge(release, "uo", 1, 1)
    p.edge(release, "ui", 3, 0)
    # CPOL=1 is guaranteed around selection, then HALT parks SCK low.
    p.edge(halt, "uo", 2, 0)
    p.edge(halt, "uo", 3, 0)
    return halt


@cocotb.test()
async def all_modes(dut):
    p = Pins(dut)
    for mode in range(4):
        await p.reset()
        await p.boot((controller(mode), (0,), (0,)), count=1)
        for slow, tx, rx in ((False, 0xA5, 0xD3), (True, 0xCB, 0x96)):
            halt = peer(p, mode, slow, tx, rx)
            await p.frame(0, push=tx)
            await p.until(halt - 29)  # POP snapshot coincides with HALT.
            await p.frame(0, pop=True, expect=READY | VALID | rx << 1)
            await p.frame(0, pop=True)  # Exactly one result.
            assert not p.events
            dut._log.info("SPI mode %d half=%d ticks MOSI=%02x MISO=%02x",
                          mode, 60 if slow else 30, tx, rx)
