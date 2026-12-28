"""Malformed boot and frame controls, fresh jobs, stalled peer and late trap."""
import cocotb

from m2_examples import BANKS, SPI, UART, I2C, spi, i2c, uart
from m2_pins import Pins, READY, VALID, FAULT, image


async def unarmed(p):
    # Valid resident push (A, 0x01). Cold link must reject, with no action.
    assert await p.shift(f"{0x2203:016b}") == ("0" * 16, 0)
    await p.ticks(40)


@cocotb.test()
async def compare_pins(dut):
    p = Pins(dut)
    await p.reset()
    await p.shift(image(BANKS, 1)[:67], close=False)
    await p.reset()
    await unarmed(p)
    await p.boot(BANKS, count=1, corrupt=True)
    await unarmed(p)
    await p.boot(BANKS, count=1)

    # A singleton would immediately launch if the corrupted push committed.
    await p.frame(0, push=0x99, flip=2)
    await p.frame()  # unchanged empty cache and phase
    for slow in (False, True):
        end = spi(p, [0x99], [0x56], slow=slow)
        await p.frame(0, push=0x99)
        await p.until(end - 29)
        await p.frame(0, pop=True, expect=READY | VALID | 0x56 << 1)
        await p.frame()  # prior POP response with the new phase
        await p.frame(0, pop=True)  # probe did not republish a byte

    # Distinguish the two NACK locations, then stop clock progression at ACK.
    for nack, result in (("address", 1), ("data", 3)):
        end = i2c(p, 0x39, nack=nack)
        await p.frame(2, push=0x39)
        await p.until(end - 29)
        await p.frame(2, pop=True, expect=READY | VALID | result << 1)
    timeout = i2c(p, 0x39, stuck=True)
    await p.frame(2, push=0x39)
    await p.until(timeout - 29)
    await p.frame(2, pop=True, expect=VALID | FAULT | 1 << 1)
    await p.frame(2, push=0x12, pop=True, expect=0)
    assert not p.events

    # Readback is correct, but address 23 faults just after the first NEXT.
    # One fault replaces the staged byte. A stops while B keeps executing.
    await p.reset()
    bad = SPI[:23] + (0xffff,) + SPI[24:]
    await p.boot((bad, UART, I2C))
    for _ in range(7):
        await p.frame(0, push=0x97)
    stop = uart(p, 0x55)
    await p.frame(1, push=0x55)
    fault = spi(p, [0x97] * 8, [0xab] * 8, trap=True)
    await p.frame(0, push=0x97)
    await p.until(fault - 29)
    await p.frame(0, pop=True, expect=VALID | FAULT | 4 << 1)
    await p.frame(0, push=0x99, pop=True, expect=0)
    await p.until(stop)
    await p.frame(1, pop=True, expect=READY | VALID)
    assert not p.events

    # Lose ena while actively sinking SDA. Release now and invalidate GO.
    i2c(p, 0x39)
    await p.frame(2, push=0x39)
    await p.ticks(30)
    assert p.last_oe == 0x80
    await p.reset(disable=True)
    await unarmed(p)
    dut._log.info("Boot cuts, parity, probe, singleton SPI, NACKs, WAIT, NEXT trap and disable")
