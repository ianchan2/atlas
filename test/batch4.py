# SPDX-License-Identifier: Apache-2.0
import csv
import json
import os
from pathlib import Path
from types import SimpleNamespace

import cocotb
from four import Capture
from m2_examples import BANKS, START, UART, i2c, spi, uart
from m2_pins import READY, VALID
from tools.programs import banks


async def exercise(p, plan):
    tx = []
    next_launch = {1: 0, 3: 0}
    for f in plan["frames"]:
        await p.until(f["start"])
        lane, byte = f["lane"], f["data"]
        if f["op"] == "pop":
            await p.frame(lane, pop=True, expect=READY | VALID | byte << 1)
            continue
        if lane == 0:
            tx.append(byte)
            if len(tx) == 8:
                spi(p, tx, [(0x69 + 13*i) % 256 for i in range(8)])
        elif lane == 2:
            i2c(p, byte)
        else:
            def edge(t, bus, bit, value):
                assert (bus, bit) == ("uo", 4)
                p.edge(t, bus, 7 if lane == 3 else 4, value)
            origin = max(p.now, next_launch[lane] - START)
            next_launch[lane] = uart(SimpleNamespace(now=origin, edge=edge), byte) + 1
        await p.frame(lane, push=byte)
    assert not p.events


@cocotb.test()
async def six_jobs(dut):
    out = Path(os.environ["OUTPUT"])
    p = Capture(dut)
    assert banks() == BANKS
    for gap, plan in json.loads((out / "plans.json").read_text()).items():
        await p.reset()
        await p.boot((*BANKS, UART))
        p.samples = []
        try:
            await exercise(p, plan)
        finally:
            with (out / f"gap{gap}.csv").open("w", newline="") as f:
                rows = csv.writer(f)
                rows.writerow("tick ui uo uio_in uio_out uio_oe".split())
                rows.writerows(p.samples)
            p.samples = None
