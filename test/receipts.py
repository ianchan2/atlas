# SPDX-License-Identifier: Apache-2.0
"""Lose a PUSH receipt while a single master demonstrably keeps the session."""
import cocotb

from tools.host import Host
from tools.programs import banks
from m2_pins import Pins
from m2_examples import spi


@cocotb.test()
async def lost_receipt(dut):
    p = Pins(dut)
    await p.reset()
    await p.boot(banks(), count=1)
    h = Host()

    async def transfer(request, *, drop=False):
        bits, ack = await p.shift(f"{request:016b}")
        assert ack == 1
        return h.receive(int(bits, 2), None if drop else ack)

    end = spi(p, [0x99], [0x56])
    lost = await transfer(h.send(0, push=0x99), drop=True)
    assert lost.status == "unknown" and lost.pushed is None
    recovered = await transfer(h.probe(same_session=True))
    assert recovered.status == "accepted" and recovered.pushed
    await p.until(end - 29)
    result = await transfer(h.send(0, pop=True))
    assert result.popped and result.reply.data == 0x56 and not result.reply.fault
    empty = await transfer(h.send(0, pop=True))
    assert empty.status == "refused" and not empty.popped
    assert not p.events
