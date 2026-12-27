"""Check the visible pins of the stock adder, including when reset is low."""
import csv
from pathlib import Path
from random import Random

import cocotb
from cocotb.triggers import Timer

from model import baseline


@cocotb.test()
async def compare_pins(dut):
    rng = Random(cocotb.RANDOM_SEED)
    with Path(__file__).with_name("vectors.csv").open() as stream:
        cases = [tuple(map(int, row)) for row in list(csv.reader(stream))[1:]]
    assert cases, "missing directed vectors"
    for a, b, total in cases:
        assert baseline(a, b) == (total, 0, 0)
    vectors = [(a, b) for a, b, _ in cases]
    vectors += [(rng.randrange(256), rng.randrange(256)) for _ in range(256)]
    for index, (a, b) in enumerate(vectors):
        dut.ena.value = index % 2
        dut.rst_n.value = index % 4 >= 2
        dut.clk.value = index % 8 >= 4
        dut.ui_in.value = a
        dut.uio_in.value = b
        await Timer(100, unit="ns")
        pins = (dut.uo_out, dut.uio_out, dut.uio_oe)
        got = tuple(int(pin.value) for pin in pins)
        expected = baseline(a, b)
        assert got == expected, (index, a, b, got, expected)
    dut._log.info("Checked %d vectors with all three output buses", len(vectors))
