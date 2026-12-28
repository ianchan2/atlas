# SPDX-License-Identifier: Apache-2.0
"""New decisions on overlapping input edges, without a scheduled output list."""
import cocotb

from tools import isa
from tools.host import Host
from m2_pins import Pins


@cocotb.test()
async def simultaneous_inputs(dut):
    p = Pins(dut)
    rows = [("WAIT", 0, 1, 64), ("PIN", 3, 0, 1), ("DLYREG",),
            ("PIN", 3, 1, 1), ("HALT",)]
    await p.reset()
    banks = tuple(isa.assemble(rows, lane) for lane in "ABC")
    await p.boot(banks, count=1)
    h = Host.from_image(isa.image(banks, (1, 1, 1)))

    async def exchange(word, *, lost=False, mask=0):
        reply, receipt = await p.shift(f"{word ^ mask:016b}")
        if lost:
            assert receipt == 1
        return h.receive(int(reply, 2), None if lost else receipt)

    async def write(lane, setting, lost=False):
        first = await exchange(h.configure(lane, setting), lost=lost)
        assert first.status == ("unknown" if lost else "verify")
        verified = await exchange(h.probe(same_session=True))
        assert verified.status == "configured"
        assert (verified.reply.lane, verified.reply.setting) == (lane, setting)

    configs = (0, 125, 511)
    for lane, setting in enumerate(configs):
        await write(lane, setting, lost=(lane == 1))

    for offsets in ((0, 0, 0), (2, 0, 1), (0, 1, 2)):
        for lane in range(3):
            assert (await exchange(h.send(lane, push=0))).pushed
        raw = p.now + 8
        for lane, (din, u) in enumerate(((3, 0), (5, 4), (7, 6))):
            trigger = raw + offsets[lane]
            p.edge(trigger, "ui", din, 1)
            p.edge(trigger + 1, "ui", din, 0)
            # Two clocks to see the new sample, one to issue PIN.
            p.edge(trigger + 3, "oe", u, 1)
            p.edge(trigger + 5 + configs[lane], "oe", u, 0)
        await p.until(raw + 3)
        await p.ticks(1)
        if not any(offsets):
            assert p.last_oe == 0x51
        # C halts at trigger+6+511. A config closing on that edge loses.
        await p.until(raw + offsets[2] + 517 - 168)
        assert (await exchange(h.configure(2, 0))).status == "unknown"
        probe = await exchange(h.probe(same_session=True))
        assert probe.status == "not_committed"
        assert not p.events
        for lane in range(3):
            result = await exchange(h.send(lane, pop=True))
            assert result.popped and not result.reply.fault and result.reply.data == 0

    # Two flipped data bits evade parity. The tagged echo catches this case.
    assert (await exchange(h.configure(1, 125), mask=6)).status == "verify"
    assert (await exchange(h.probe(same_session=True))).status == "unknown"
    try:
        h.send(1, push=0)
    except RuntimeError:
        pass
    else:
        raise AssertionError("continued with wrong setting")
    dut._log.info("All 3 lanes sink U0 at raw+3, release independently, bad echo blocks host")
