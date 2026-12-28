# SPDX-License-Identifier: Apache-2.0
"""Boot through the pins and exercise all three lanes on one resident image."""
import cocotb

from tools import programs
from m2_examples import BANKS, i2c, spi, uart
from m2_pins import Pins, READY, VALID


@cocotb.test()
async def test_project(dut):
    p = Pins(dut)
    await p.reset()
    code = programs.banks()
    assert code == BANKS and programs.COUNTS == (8, 1, 1)
    await p.boot(code, count=programs.COUNTS[0])
    tx = [(0x96 + 37 * i) & 255 for i in range(8)]
    rx = [(0x69 + 13 * i) & 255 for i in range(8)]
    for byte in tx[:-1]:
        await p.frame(0, push=byte)
    end_b = uart(p, 0x96)
    await p.frame(1, push=0x96)
    end_c = i2c(p, 0x39)
    await p.frame(2, push=0x39)
    end_a = spi(p, tx, rx)
    await p.frame(0, push=tx[-1])
    assert (end_a, end_b, end_c) == (5682, 6659, 4639)

    # Snapshot at select+29, even when HALT occurs before frame commit.
    await p.until(end_a - 30)
    await p.frame(0, pop=True)
    for byte in rx:
        await p.frame(0, pop=True, expect=READY | VALID | byte << 1)
    await p.frame(2, pop=True, expect=READY | VALID)
    await p.frame(1, pop=True, expect=READY | VALID)

    # Switch rate in place. Check an attempted pop after the first NEXT.
    for byte in tx[:-1]:
        await p.frame(0, push=byte)
    done = spi(p, tx, rx, slow=True)
    await p.frame(0, push=tx[-1])
    await p.until(done - 6000)
    await p.frame(0, pop=True)
    await p.until(done - 29)
    for byte in rx:
        await p.frame(0, pop=True, expect=READY | VALID | byte << 1)
    await p.frame(0, pop=True)
    assert not p.events
    dut._log.info("A 8-byte SPI at both rates, B UART TX, C I2C write, atomic replies")
