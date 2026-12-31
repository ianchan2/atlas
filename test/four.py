import csv
import os
from pathlib import Path
from struct import pack

import cocotb
from concurrency import check_overlap
from delay_pins import configure
from m2_examples import START, i2c, spi, uart
from m2_pins import CS_N, Pins, READY, VALID, FAULT, image
from uart_rx import receive_rows
from vectors import BANKS, SETTING, STAMP, RX

OUT = Path(os.environ["OUTPUT"])


class Capture(Pins):
    samples = None

    async def ticks(self, n, host=CS_N):
        if self.samples is None:
            return await super().ticks(n, host)
        for _ in range(n):
            await super().ticks(1, host)
            d = self.dut
            self.samples.append((self.now - 1, int(d.ui_in.value), int(d.uo_out.value),
                                 int(d.uio_in.value), int(d.uio_out.value), self.last_oe))


@cocotb.test()
async def loader_edges(dut):
    p = Pins(dut)
    src = image(STAMP, 1)
    assert src == "".join(f"{w:016b}" for w in [0xff04, 0x1111, *range(0x6a00, 0x6b00)])
    for counts in (0x1110, 0x1119):
        await p.reset()
        bad = src[:16] + f"{counts:016b}" + src[32:]
        assert await p.shift(bad + f"{0x00fb:016b}") == ("0" * (len(src)+16), 0)
    for corrupt in (True, False):
        await p.reset()
        check = src.translate(str.maketrans("01", "10"))
        if corrupt:
            check = check[:-1] + src[-1]
        got, _ = await p.shift(src + check, close=False)
        assert got[:len(src)] == "0"*len(src)
        words = [int(got[i:i+16], 2) for i in range(len(src), len(got), 16)]
        (OUT / ("corrupt.bin" if corrupt else "readback.bin")).write_bytes(pack(">258H", *words))
        assert words == [0xff04, 0x1111, *range(0x6a00, 0x6b00)]
        assert await p.shift(f"{0x5ad0:016b}") == ("0"*16, int(not corrupt))
        if corrupt:
            assert await p.shift(f"{0xe001:016b}") == ("0"*16, 0)
        else:
            for lane in range(4):
                await p.frame(lane, pop=True)
        dut._log.info("256 unique words, D[62:64]=%04x %04x corrupt=%s GO=%d",
                      *words[-2:], corrupt, int(not corrupt))


def arm_d(p, byte):
    launch = p.now + START
    start = launch + 37
    for i, level in enumerate([0] + [byte >> j & 1 for j in range(8)] + [1]):
        p.edge(start + (i * 60_000_000 + 115199) // 115200, "ui", 6, level)
    stop_test = start + 2 + 9*521 + 260
    halt = stop_test + 4 + SETTING
    p.edge(launch+1, "uo", 7, 0)
    p.edge(launch+2, "oe", 2, 1)
    p.edge(launch+8, "oe", 3, 1)
    p.edge(stop_test+1, "oe", 2, 0)
    p.edge(halt, "oe", 3, 0)
    p.edge(halt, "uo", 7, 1)
    return halt


def audit(samples, tx, byte):
    abc = [(r[2], r[3]) for r in samples]
    span = check_overlap(abc, tx, 0x96, 0)
    _, ui, uo, bus, _, oe = zip(*samples)
    edges = lambda seq, bit: [t for t in range(1,len(seq)) if (seq[t]^seq[t-1]) & (1<<bit)]
    first, last = edges(uo, 7)
    low2, high2 = edges(oe, 2)
    low3, high3 = edges(oe, 3)
    assert (low2, low3, last, high3) == (first+1, first+7, high2+3+SETTING, last)
    start = next(t for t in edges(ui, 6) if not ui[t] & 64)
    centers = [start + 260 + 521*i for i in range(1,9)]
    assert sum(((ui[t]>>6)&1)<<i for i,t in enumerate(centers)) == byte
    sel, rel = edges(uo, 1)
    tx_start = edges(uo, 4)[0]
    begin, stop = [t-1 for t in edges(bus, 7) if bus[t] & 64]
    left, right = max(sel, tx_start, begin, start), min(rel, tx_start+5210, stop, start+5210)
    assert start < sel < stop < last and right-left == span
    assert any(left <= t < right for t in centers)
    return left, right


@cocotb.test()
async def concurrent_receive(dut):
    assert RX == receive_rows(115200)
    p = Capture(dut)
    await p.reset()
    p.edge(p.now, "ui", 6, 1)
    await p.boot(BANKS)
    p.samples = []
    await configure(p, 3, SETTING)
    tx = [(0x96 + 37*i) & 255 for i in range(8)]
    rx = [(0x69 + 13*i) & 255 for i in range(8)]
    for byte in tx[:-1]:
        await p.frame(0, push=byte)
    d = arm_d(p, 0xd3)
    await p.frame(3, push=0)
    b = uart(p, 0x96)
    await p.frame(1, push=0x96)
    c = i2c(p, 0x39)
    await p.frame(2, push=0x39)
    a = spi(p, tx, rx)
    await p.frame(0, push=tx[-1])
    await configure(p, 3, 0, accept=False)
    assert c < a < d < b
    await p.until(c-29)
    await p.frame(2, pop=True, expect=READY|VALID)
    await p.until(a-29)
    await p.frame(0, pop=True, expect=READY|VALID|rx[0]<<1)
    await p.until(d-30)
    await p.frame(3, pop=True)
    await p.frame(3, pop=True, expect=READY|VALID|0xd3<<1)
    await p.frame(1, pop=True, expect=READY|VALID)
    for byte in rx[1:]:
        await p.frame(0, pop=True, expect=READY|VALID|byte<<1)
    for lane in range(4):
        await p.frame(lane, pop=True)
    assert not p.events
    with (OUT/"pins.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["tick","ui","uo","uio_in","uio_out","uio_oe"])
        writer.writerows(p.samples)
    left, right = audit(p.samples, tx, 0xd3)
    dut._log.info("SPI 8B, UART TX 96, I2C 39, UART RX D3. Common window [%d,%d) = %d ticks",
                  left, right, right-left)


@cocotb.test()
async def removed_selectors(dut):
    p = Pins(dut)
    await p.reset()
    await p.boot(((0x1a00,0), (0x3200,0), (0,), (0x1200,0)), count=1)
    for lane in (0,1,3):
        await p.frame(lane, push=0)
        await p.frame(lane, pop=True, expect=VALID|FAULT|8)
        await p.frame(lane, pop=True, expect=0)
    await p.frame(2, push=0)
    await p.frame(2, pop=True, expect=READY|VALID)
