"""Two queued writes using each guarded image, with ideal digital pull-ups."""
import cocotb

from m2_examples import FAST, STANDARD, I2C_FAST, I2C_STANDARD, START, i2c
from m2_pins import Pins, READY, VALID


@cocotb.test()
async def both_rates(dut):
    p = Pins(dut)
    for name, code, timing, length, gap, nack in (
        ("Standard", I2C_STANDARD, STANDARD, 12038, 370, 1),
        ("Fast", I2C_FAST, FAST, 3205, 106, 3),
    ):
        await p.reset()
        await p.boot(((0,), (0,), code), count=1)
        first = i2c(p, 0x39, timing=timing)
        await p.frame(2, push=0x39)
        # Queue another payload while this lane is running. Its launch at
        # HALT+1 exercises the shortest possible STOP to next START interval.
        second = i2c(p, 0xb9, timing=timing, launch=first + 1, nack="data")
        await p.frame(2, push=0xb9)
        assert first - START == second - first - 1 == length
        assert (first + 1 + timing.start) - (first - 80) == gap
        for end, result in ((first, 0), (second, nack)):
            await p.until(end - 29)
            await p.frame(2, pop=True, expect=READY | VALID | result << 1)
        await p.frame(2, pop=True)
        assert not p.events
        dut._log.info("%s I2C SCL %d ticks (%.3f kHz at 60 MHz), gap %d ticks",
                      name, timing.period, 60000 / timing.period, gap)
