"""TT-pin harness. Tick zero is the first sampled edge of a selected frame."""
from collections import defaultdict

from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge

from m2_examples import START


READY, VALID, FAULT = 0x800, 0x400, 0x200
PUSH, POP = 0x2000, 0x1000
CS_N = 4


def parity(word, bit):
    return word | ((bin(word).count("1") % 2) << bit)


def image(banks, count):
    if len(banks) == 3:
        banks = (*banks, (0,))
    assert len(banks) == 4 and 1 <= count <= 8
    words = [0xFF04, count << 12 | 0x111]
    for bank in banks:
        assert 1 <= len(bank) <= 64
        words.extend(bank)
        words.extend([0xffff] * (64 - len(bank)))
    stream = "".join(f"{w:016b}" for w in words)
    assert len(stream) == 4128
    return stream


class Pins:
    """Drive during clk low. Observe settled outputs at every falling edge."""

    def __init__(self, dut):
        self.dut = dut
        self.clock = Clock(dut.clk, 16666, unit="ps")
        self.clock.start(start_high=False)

    async def reset(self, *, disable=False):
        self.now = self.phase = self.saved = self.last_oe = 0
        self.events = defaultdict(list)
        self.level = {"ui": 0, "uo": 0xD2, "oe": 0, "peer": 0}
        self.driven = None
        self.dut.ena.value = int(not disable)
        self.dut.rst_n.value = int(disable)
        await self.ticks(6)
        self.dut.ena.value = self.dut.rst_n.value = 1
        await self.ticks(10)

    def edge(self, tick, bus, bit, value):
        assert tick >= self.now and value in (0, 1)
        self.events[tick].append((bus, 1 << bit, value << bit))

    async def ticks(self, n, host=CS_N):
        d, lines = self.dut, self.level
        for _ in range(n):
            for bus, mask, data in self.events.pop(self.now, ()):
                lines[bus] = (lines[bus] & ~mask) | data
            # Ideal pull-ups. The previous edge's OD outputs become visible
            # to the first input flop now. Any driven high fails below.
            pins = (host | lines["ui"], 0xff ^ (self.last_oe | lines["peer"]))
            if pins != self.driven:
                d.ui_in.value, d.uio_in.value = pins
                self.driven = pins
            await RisingEdge(d.clk)
            await FallingEdge(d.clk)
            uo = int(d.uo_out.value)
            self.last_oe = int(d.uio_oe.value)
            got = (uo & 0xfe, int(d.uio_out.value), self.last_oe)
            want = (lines["uo"], 0, lines["oe"])
            assert got == want, f"tick {self.now} (uo[7:1]<<1, data, oe) {got} != {want}"
            self.dout = uo & 1
            if not d.ena.value or not d.rst_n.value:
                assert not self.dout, "stale receipt during reset or disable"
            self.now += 1

    async def until(self, tick):
        assert tick >= self.now
        await self.ticks(tick - self.now)

    async def shift(self, bits, *, close=True):
        """MSB-first, 10 clocks/bit. Sample bit i at raw rise i+1."""
        samples = []
        for bit in bits:
            din = int(bit) << 1
            await self.ticks(5, din)
            await self.ticks(1, din | 1)
            samples.append(str(self.dout))
            await self.ticks(4, din | 1)
        await self.ticks(5, 0)
        await self.ticks(1, CS_N if close else 0)
        samples.append(str(self.dout))
        if close:
            await self.ticks(10)
            receipt = self.dout
            await self.ticks(4)
        else:
            # Two extra bit periods before GO, still selected.
            await self.ticks(14, 0)
            receipt = None
        return "".join(samples[1:]), receipt

    async def boot(self, banks, count=8, *, corrupt=False):
        src = image(banks, count)
        check = src.translate(str.maketrans("01", "10"))
        if corrupt:
            # Last complementary bit only. Send GO anyway to test device veto.
            check = check[:-1] + src[-1]
        origin = self.now
        readback, _ = await self.shift(src + check, close=False)
        expected = "0" * len(src) + src
        if readback != expected:
            i = next(i for i, x in enumerate(readback) if x != expected[i])
            raise AssertionError(f"readback mismatch at bit {i} of {len(expected)}")
        guard, ack = await self.shift(f"{0x5ad0:016b}")
        assert guard == "0" * 16 and ack == int(not corrupt), (guard, ack)
        assert self.now - origin == 82760
        self.now = self.phase = self.saved = 0

    async def frame(self, lane=0, *, push=None, pop=False, expect=READY, flip=0):
        """Check the full protected reply, including a delayed cached probe."""
        mutation = push is not None or pop
        req = lane << 14 | (PUSH if push is not None else 0) | (POP if pop else 0)
        word = parity(req | ((push or 0) << 1) | 1, 9) ^ flip
        start = self.now
        answer, ack = await self.shift(f"{word:016b}")
        snap = expect if mutation else self.saved
        want = parity(self.phase << 13 | snap, 12)
        assert (int(answer, 2), ack) == (want, int(not flip)), (
            f"select {start}, DIN {word:04x}, DOUT {int(answer,2):04x}/{ack}, "
            f"expected {want:04x}/{int(not flip)}")
        assert self.now == start + START + 11
        if ack and mutation:
            self.saved = snap
            self.phase ^= 1
