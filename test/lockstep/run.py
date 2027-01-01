# SPDX-License-Identifier: Apache-2.0
"""Compare the documented instruction timeline with one ordinary A lane."""
import argparse
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from random import Random
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "src"

# Programs are tuples in assembly notation. The model executes the tuples.
# Only the DUT's memory and issue-word check use the encoder.
SCALAR = "PIN SEND TAKE TEST WAIT".split()
BRANCH = "J1 JMP JLAST JRXZ JXZ".split()
IMM = "LDX XORI ANDI ADDI".split()
MOVES = "TX_RX TX_X X_RX RX_X X_XOR_RX X_PAYLOAD".split()
CONTROL = "RESET_CODEC CRC_LO_X CRC_HI_X X_CRC_LO X_CRC_HI LINE_X POLY_LO_X POLY_HI_X".split()
BITS = "CRCP CRC8 CRC16 NRZI MANCHESTER STUFF STUFF_NRZI".split()
FIXED = {
    "HALT": 0, "RET": 0xa000, "PAYLOAD": 0xc000, "NEXT": 0xc001,
    "DLYREG": 0xc0d0, "STAMP": 0xc720, "X_TLO": 0xc721, "X_THI": 0xc722,
    **dict(zip(MOVES, range(0xc010, 0xc016))),
    **dict(zip(CONTROL, range(0xc600, 0xc608))),
}
BASE = {"BYTE": 0x7000, "CALL": 0x9000, "PLOAD": 0xc700, "PSTORE": 0xc710,
        "BAD": 0}


def encode(ins):
    op, *a = ins
    if op in FIXED:
        return FIXED[op]
    if op in BASE:
        return BASE[op] + a[0]
    if op in SCALAR:
        p, v, n = a
        return (1 + SCALAR.index(op)) * 4096 + p * 512 + v * 256 + n - 1
    if op in BRANCH:
        return 0xb000 + BRANCH.index(op) * 256 + a[0]
    if op in IMM:
        return 0xc100 + IMM.index(op) * 256 + a[0]
    if op in BITS:
        return 0xc608 + BITS.index(op) * 8 + a[0]
    if op == "DELAY":
        return 0x6000 + a[0] - 1
    if op == "LOOP":
        return 0x8000 + (a[0] - 1) * 256 + a[1]
    if op == "MODE":
        return 0xd000 + a[0] * 512 + a[1] * 128
    if op == "MASK":
        g, m, d, n = a
        return 0xe000 + g * 2048 + m * 128 + d * 8 + n - 1
    if op == "CAP":
        p, v, s, e, n = a
        return 0xf000 + p * 512 + v * 256 + s * 32 + e * 16 + n - 1
    raise ValueError(ins)


@dataclass
class Job:
    name: str
    code: list
    data: tuple = (0,)
    entry: int = 0
    cfg: int | None = None
    deadline: int = 0
    levels: tuple = (0,)
    reset: bool = True
    anchor: tuple | None = None  # documented (terminal tick, published records)

    def image(self):
        if self.entry + len(self.code) > 256:
            raise ValueError(self.name)
        words = [("BAD", 0xffff)] * 256
        words[self.entry:self.entry + len(self.code)] = self.code
        return words


class Lane:
    """Absolute issue dates, a saved return address and one counted loop."""
    def __init__(self, job, private, counts):
        self.job, self.mem, self.private, self.counts = job, job.image(), private, counts
        self.pc, self.due = job.entry, 2
        self.expiry = self.ret = self.loop = None
        self.busy, self.fault, self.index = 1, 0, 0
        self.staged, self.published = [], []
        self.x = self.tx = self.rx = self.stamp = 0
        self.crc = self.poly = self.line = self.ones = 0
        self.mode, self.dout, self.udata, self.oe = 1, 1, 0, 0

    def codec(self, op, k=0):
        bit = (self.x >> k) & 1
        if op == "RESET_CODEC":
            self.crc = self.poly = self.line = self.ones = 0
        elif op == "CRC_LO_X":
            self.crc = (self.crc & 0xff00) | self.x
        elif op == "CRC_HI_X":
            self.crc = self.x * 256 + self.crc % 256
        elif op == "X_CRC_LO":
            self.x = self.crc % 256
        elif op == "X_CRC_HI":
            self.x = self.crc // 256
        elif op == "LINE_X":
            self.line, self.ones = self.x % 2, 0
        elif op == "POLY_LO_X":
            self.poly = (self.poly & 0xff00) | self.x
        elif op == "POLY_HI_X":
            self.poly = self.x * 256 + self.poly % 256
        elif op in ("CRC8", "CRC16", "CRCP"):
            width, poly = {"CRC8": (8, 7), "CRC16": (16, 0x1021),
                           "CRCP": (16, self.poly)}[op]
            feedback = bit ^ ((self.crc >> (width - 1)) & 1)
            self.crc = (self.crc * 2) % (1 << width) ^ (poly if feedback else 0)
        else:
            symbols = [bit]
            if op == "MANCHESTER":
                symbols.append(1 - bit)
            if op in ("STUFF", "STUFF_NRZI"):
                self.ones = self.ones + 1 if bit else 0
                if self.ones == 5:
                    symbols.append(0)
                    self.ones = 0
                    self.counts["insertions"] += 1
            self.tx, self.rx = 0, len(symbols) - 1
            for i, symbol in enumerate(symbols):
                self.line = self.line ^ (1 - symbol) if op in ("NRZI", "STUFF_NRZI") else symbol
                self.tx |= self.line << (7 - i)

    def drive(self, uio, mask, data):
        if not mask or data & ~mask:
            return False
        if not uio:
            if mask > 7:
                return False
            self.dout = (self.dout & ~mask) | data
        elif mask != 1 or self.mode == 0:
            return False
        elif self.mode == 1:
            self.udata, self.oe = 0, 1 - data
        elif not self.oe and data != self.mode - 2:
            return False
        else:
            self.udata, self.oe = data, 1
        return True

    def finish(self, fault=0):
        self.fault, self.busy, self.dout, self.oe = fault, 0, 1, 0
        self.published = [0x100 | fault] if fault else self.staged + [self.rx]
        self.staged = []
        self.events = fault or 8
        self.counts[f"fault{fault}" if fault else "success"] += 1

    def issue(self, t, pins, prev):
        op, *a = self.mem[self.pc]
        last = self.index == len(self.job.data) - 1
        target, duration = None, 1
        if op == "BAD":
            return self.finish(4)
        if op in ("HALT", "PSTORE"):
            if not last:
                return self.finish(4)
            if op == "PSTORE":
                self.private[a[0]] = self.x
            self.counts[op] += 1
            return self.finish()
        if op in ("PIN", "SEND"):
            p, v, duration = a
            bit = v if op == "PIN" else (self.tx >> (0 if v else 7)) & 1
            mask = 1 << (p if p < 3 else p - 3)
            if not self.drive(p >= 3, mask, bit * mask):
                return self.finish(4)
            if op == "SEND":
                self.tx = self.tx >> 1 if v else (self.tx * 2) % 256
        elif op == "MODE":
            p, mode = a
            if p != 3 or (mode and self.oe):
                return self.finish(4)
            self.oe, self.mode = 0, mode
            if mode:
                self.udata = int(mode == 3)
        elif op == "MASK":
            g, m, d, duration = a
            if not self.drive(g, m, d):
                return self.finish(4)
        elif op in ("TAKE", "TEST", "WAIT", "CAP"):
            p, v, *args = a
            if p not in (0, 1, 3):
                return self.finish(4)
            bit = (pins >> p) & 1
            if op == "TAKE":
                self.rx = (self.rx >> 1) + bit * 128 if v else (2 * self.rx + bit) % 256
                duration = args[0]
            elif op == "TEST":
                if bit != v:
                    return self.finish(2)
                duration = args[0]
            else:
                source, edge, blocks = args if op == "CAP" else (p, 0, args[0])
                if source not in (0, 1, 3) or (p == 3) != (source == 3):
                    return self.finish(4)
                if bit != v or (edge and bit == ((prev >> p) & 1)):
                    self.expiry = self.expiry or t + 64 * blocks
                    self.counts["poll_miss"] += 1
                    return
                self.expiry = None
                if op == "CAP":
                    self.rx = (self.rx * 2 + ((pins >> source) & 1)) % 256
        elif op == "DELAY":
            duration = a[0]
        elif op == "DLYREG":
            if self.job.cfg is None:
                return self.finish(4)
            duration = self.job.cfg + 1
        elif op == "LOOP":
            n, begin = a
            if begin >= self.pc or (self.loop and self.loop[1] != self.pc):
                return self.finish(4)
            passes = self.loop[2] if self.loop else 1
            self.loop = None
            if passes < n:
                target, self.loop = begin, (begin, self.pc, passes + 1)
        elif op == "CALL":
            if self.ret is not None or self.pc == 255:
                return self.finish(4)
            self.ret, target = self.pc + 1, a[0]
        elif op == "RET":
            if self.ret is None:
                return self.finish(4)
            target, self.ret = self.ret, None
        elif op in BRANCH:
            taken = {"J1": self.rx & 1, "JMP": True, "JLAST": last,
                     "JRXZ": self.rx == 0, "JXZ": self.x == 0}[op]
            self.counts[f"{op}_{int(taken)}"] += 1
            if taken:
                target = a[0]
                if self.loop and not self.loop[0] <= target <= self.loop[1]:
                    self.loop = None
        elif op == "NEXT":
            if last:
                return self.finish(4)
            self.events = 16
            self.staged.append(self.rx)
            self.rx, self.index = 0, self.index + 1
        elif op == "BYTE":
            self.tx = a[0]
        elif op == "PAYLOAD":
            self.tx = self.job.data[self.index]
        elif op == "X_PAYLOAD":
            self.x = self.job.data[self.index]
        elif op == "TX_RX":
            self.tx = self.rx
        elif op == "TX_X":
            self.tx = self.x
        elif op == "X_RX":
            self.x = self.rx
        elif op == "RX_X":
            self.rx = self.x
        elif op == "X_XOR_RX":
            self.x ^= self.rx
        elif op == "PLOAD":
            self.x = self.private[a[0]]
        elif op == "STAMP":
            self.stamp = t - 1
        elif op == "X_TLO":
            self.x = self.stamp % 256
        elif op == "X_THI":
            self.x = self.stamp // 256
        elif op in IMM:
            self.x = {"LDX": a[0], "XORI": self.x ^ a[0], "ANDI": self.x & a[0],
                      "ADDI": (self.x + a[0]) % 256}[op]
        elif op in CONTROL or op in BITS:
            self.codec(op, *a)
        else:
            raise ValueError(op)
        self.counts[op] += 1
        self.pc = self.pc + 1 if target is None else target
        self.due = t + duration if target is None else t + 2
        self.counts["redirect"] += int(target is not None)

    def edge(self, t):
        # Pre-edge bits: START, NEXT stage, terminal done, three-bit fault.
        # At issue, bit 16 distinguishes an attempted HALT from a bubble.
        self.events = 32 if t == 0 else 0
        attempt = 0
        if not self.busy:
            self.published.pop(0)
        elif t:
            ready = t >= self.due
            if ready:
                attempt = 0x10000 | (encode(self.mem[self.pc]) if self.pc < 256 else 0)
            if t == 65536:
                self.finish(3)
            elif self.job.deadline and t > self.job.deadline:
                self.finish(5)
            elif t == self.expiry:
                self.finish(1)
            elif ready and self.pc == 256:
                self.finish(4)
            elif ready:
                levels = self.job.levels
                self.issue(t, levels[t % len(levels)], levels[(t - 1) % len(levels)])
            else:
                self.counts["nonissue"] += 1
        left = len(self.job.data) - self.index
        # The output head carries two flags above the byte, 01 good or 10 error.
        head = (self.published[0] + 256) if self.published else 0
        return (self.events, attempt, self.busy, self.pc % 256, self.tx, self.rx, self.x,
                self.job.data[self.index], left, self.stamp, self.dout, self.udata, self.oe,
                self.crc, self.poly, self.line, self.ones, (left - 1) if self.busy else 0,
                len(self.staged), len(self.published), int(bool(self.fault)), head,
                int.from_bytes(bytes(self.private), "little"))


def boundaries():
    # The first hold forces a prefetched successor to survive idle SRAM cycles.
    yield Job("saved", [("DELAY", 3), ("LDX", 90), ("RX_X",), ("NEXT",),
                        ("X_PAYLOAD",), ("RX_X",), ("PSTORE", 3)], (0, 123))
    yield Job("readback", [("PLOAD", 3), ("RX_X",), ("HALT",)], reset=False)
    # Independent numeric anchors from the lane programming guide and ISA.
    yield Job("capture", [("CAP", 0, 1, 1, 1, 16), ("STAMP",), ("NEXT",),
                          ("X_TLO",), ("RX_X",), ("NEXT",), ("X_THI",),
                          ("RX_X",), ("HALT",)], (0, 0, 0),
              levels=(0,) * 258 + (3,), anchor=(266, [1, 2, 1]))
    crc = [("LDX", 255), ("CRC_HI_X",), ("CRC_LO_X",)]
    for byte in b"123456789":
        crc.append(("LDX", byte))
        crc.extend(("CRC16", k) for k in reversed(range(8)))
    crc.extend([("X_CRC_HI",), ("RX_X",), ("NEXT",), ("X_CRC_LO",), ("RX_X",), ("HALT",)])
    yield Job("check-crc16", crc, (0, 0), anchor=(91, [0x29, 0xb1]))
    for delay in (2, 3):
        yield Job(f"store@{6+delay}", [("X_PAYLOAD",), ("RX_X",), ("NEXT",),
                  ("X_PAYLOAD",), ("DELAY", delay), ("PSTORE", 3)],
                  (67, 70 + delay), deadline=8, reset=(delay == 2))
    yield Job("hold@1017", [("PIN", 3, 0, 1), ("DELAY", 4096)], deadline=1016)
    yield Job("poll-versus-deadline", [("DELAY", 7), ("WAIT", 0, 1, 1)], deadline=72)
    for tick in (65, 66):
        yield Job(f"cap@{tick}", [("CAP", 0, 1, 1, 1, 1), ("STAMP",), ("HALT",)],
                  levels=(0,) * tick + (3,))
    yield Job("stale-edge", [("CAP", 0, 1, 1, 1, 1), ("HALT",)], levels=(3,))
    yield Job("512", [("DLYREG",), ("STAMP",), ("X_THI",), ("RX_X",),
                      ("X_TLO",), ("TEST", 3, 1, 256), ("HALT",)], cfg=511, levels=(8,))
    yield Job("mismatch", [("TEST", 1, 1, 1)])
    yield Job("overflow", [("DELAY", 1)] * 63 + [("PIN", 0, 0, 4)], entry=192)
    yield Job("call@255", [("DELAY", 1)] * 63 + [("CALL", 0)], entry=192)
    yield Job("loop-16", [("BYTE", 129), ("SEND", 0, 0, 1), ("LOOP", 16, 1),
                          ("HALT",)])
    yield Job("watchdog", [("DELAY", 4096)] * 15 + [("DELAY", 4094), ("HALT",)])
    yield Job("cancel", [("J1", 4), ("LDX", 1), ("RX_X",), ("LOOP", 3, 0),
                         ("BYTE", 3), ("LOOP", 2, 4), ("HALT",)])
    yield Job("nested-loop", [("J1", 3), ("LDX", 1), ("JMP", 4), ("LOOP", 2, 0),
                              ("RX_X",), ("LOOP", 3, 0), ("HALT",)])
    yield Job("early-store", [("NEXT",), ("PSTORE", 0)], (0, 1, 2, 3))
    yield Job("staged-fault", [("NEXT",)] * 7 + [("TEST", 0, 1, 1)], tuple(range(8)))
    yield Job("stuff", [("LDX", 255), ("LINE_X",)] +
              [(op, k % 8) for op in ("STUFF_NRZI", "STUFF") for k in range(5)] + [("HALT",)])
    for name, code in {
        "bad": [("BAD", 0xc5ff)], "no-cfg": [("DLYREG",)], "ret": [("RET",)],
        "nested-call": [("CALL", 1), ("CALL", 0)], "forward": [("LOOP", 2, 1)],
        "cross": [("CAP", 0, 0, 3, 1, 1)], "invalid-test": [("TEST", 2, 1, 2)],
        "next": [("NEXT",)], "mask": [("MASK", 0, 1, 3, 1)],
        "mode": [("PIN", 3, 0, 1), ("MODE", 3, 1)],
        "z": [("MODE", 3, 0), ("SEND", 3, 0, 1)],
        "preset": [("MODE", 3, 3), ("MASK", 1, 1, 0, 1)],
    }.items():
        yield Job(name, code)


def random_job(r, i):
    # Build well-formed, bounded programs so randomness reaches deep into jobs.
    def bit():
        return r.randrange(2)

    def byte():
        return r.randrange(256)

    def hold():
        return r.randint(1, 6)

    base = r.randrange(4) * 64
    data = tuple(byte() for _ in range(r.randint(1, 8)))
    code = [("PAYLOAD",), ("X_PAYLOAD",)]
    for _ in range(14):
        mask = r.randint(1, 7)
        code.append(r.choice([
            (r.choice(IMM + ["BYTE"]), byte()), (r.choice(MOVES + CONTROL),),
            (r.choice(BITS), r.randrange(8)), ("MASK", 0, mask, byte() & mask, hold()),
            ("TAKE", r.choice((0, 1, 3)), bit(), hold()), ("PLOAD", r.randrange(8)),
            (r.choice(("PIN", "SEND")), r.randrange(4), bit(), hold()),
            (r.choice(("STAMP", "X_TLO", "X_THI", "DLYREG")),),
        ]))
    for condition in ("J1", "JRXZ", "JXZ"):
        code.extend([(condition, base + len(code) + 2), (r.choice(IMM), byte())])
    preset = bit()
    code.extend([("MODE", 3, 0), ("MODE", 3, 2 + preset), ("PIN", 3, preset, hold()),
                 ("SEND", 3, bit(), hold()), ("MODE", 3, 0), ("MODE", 3, 1),
                 ("MASK", 1, 1, bit(), hold()), ("WAIT", 3, bit(), 1),
                 ("CAP", 0, bit(), 1, bit(), 1), ("STAMP",)])
    # CALL's subroutine starts just beyond the terminal. LOOP must survive
    # the call and return, then JLAST either finishes or feeds the next byte.
    body = base + len(code)
    code.extend([("CALL", body + 6), ("LOOP", r.randint(2, 5), body),
                 ("JLAST", body + 5), ("NEXT",), ("JMP", base),
                 r.choice([("HALT",), ("PSTORE", r.randrange(8))]),
                 ("ADDI", byte()), (r.choice(BITS), r.randrange(8)),
                 ("SEND", r.randrange(3), bit(), hold()), ("RET",)])
    return Job(f"random-{i}", code, data, base, r.randrange(18),
               r.randint(1, 50) * 8 if i % 4 == 0 else 0,
               tuple(byte() & 11 for _ in range(113)))


FIELDS = ("events attempt busy pc tx rx x payload left stamp dout u_data u_oe "
          "crc poly line ones queued staged published stopped head private").split()


def generate(folder, jobs):
    counts, private, expected = Counter(), bytearray(8), []
    with (folder / "vectors").open("w") as f:
        print(len(jobs), file=f)
        for job in jobs:
            if job.reset:
                private = bytearray(8)
            lane = Lane(job, private, counts)
            t = 0
            while lane.busy:
                expected.append((job.name, t, lane.edge(t)))
                t += 1
            if job.anchor and job.anchor != (t - 1, lane.published):
                raise ValueError(f"{job.name} reference failed its published example")
            drains = len(lane.published)
            for k in range(drains):
                expected.append((job.name, t + k, lane.edge(t + k)))
            counts["setup"] += len(job.data) + 1
            counts["ticks"] += t
            if job.name.startswith("random-"):
                counts["random_ticks"] += t
            counts["pops"] += drains
            print(int(job.reset), len(job.data), job.entry, int(job.cfg is not None),
                  job.cfg or 0, job.deadline // 8 - 1 if job.deadline else 127,
                  t, drains, file=f)
            print(*(f"{encode(ins):04x}" for ins in lane.mem), file=f)
            print(*(f"{v:x}" for v in job.data), file=f)
            print(" ".join(f"{job.levels[k % len(job.levels)]:x}" for k in range(t)), file=f)
    return expected, counts


def simulate(folder, expected, control=False):
    engine = SRC / "engine.v"
    if control:
        # A wrong source mux saves the current instruction instead of the next.
        text = engine.read_text()
        site = "saved <= instruction;"
        if text.count(site) != 1:
            raise ValueError("control edit site changed")
        engine = folder / "engine.v"
        engine.write_text(text.replace(site, "saved <= issue_word;"))
    subprocess.run(["iverilog", "-g2012", "-s", "lane", "-o", "lane.vvp", HERE / "lane.sv",
                    engine, SRC / "queue.v", SRC / "codec.v", SRC / "word_legal.v"],
                   cwd=folder, check=True, timeout=20)
    subprocess.run(["vvp", "lane.vvp"], cwd=folder, check=True, timeout=90)
    first = None
    with (folder / "trace").open() as trace:
        for name, tick, values in expected:
            try:
                line = trace.readline()
                if "x" in line.lower() or "z" in line.lower():
                    raise ValueError("unknown trace")
                row = tuple(int(v, 16) for v in line.split())
                if len(row) != len(FIELDS):
                    raise ValueError("incomplete trace")
            except ValueError as exc:
                raise ValueError(f"{name} +{tick} invalid or unknown trace") from exc
            if row != values and first is None:
                first = (name, tick, {k: (e, a) for k, e, a in zip(FIELDS, values, row) if e != a})
                if not control:
                    raise ValueError(f"first difference (expected, actual) {first}")
        if trace.read():
            raise ValueError("extra trace rows")
    if control:
        witness = ("saved", 6, {"attempt": (0x1c013, 0x1c15a), "rx": (90, 0)})
        if first != witness:
            raise ValueError(f"wrong control witness {first}")
        print("Control detected at saved +6, RX expected 5A, observed 00")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=lambda s: int(s, 0), default=0x6ad8)
    parser.add_argument("--jobs", type=int, default=192, help="random jobs in addition to boundaries")
    parser.add_argument("--control", action="store_true", help="also challenge the saved-word mux")
    args = parser.parse_args()
    if args.jobs < 0:
        parser.error("--jobs must be nonnegative")
    r = Random(args.seed)
    jobs = list(boundaries()) + [random_job(r, i) for i in range(args.jobs)]
    print(f"seed={args.seed} directed={len(jobs)-args.jobs} random={args.jobs}", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        expected, counts = generate(folder, jobs)
        simulate(folder, expected)
        if args.control:
            witness, _ = generate(folder, jobs[:1])
            simulate(folder, witness, control=True)
    names = set(FIXED) | (set(BASE) - {"BAD"}) | set(SCALAR + BITS + IMM + BRANCH)
    names.update(("LOOP", "DELAY", "MODE", "MASK", "CAP"))
    retired = {op: counts[op] for op in names if counts[op]}
    print(f"PASS {len(expected)} compared edges, {sum(retired.values())} retired words, "
          f"{len(retired)} mnemonics")
    print(" ".join(f"{k}={counts[k]}" for k in sorted(counts)))


if __name__ == "__main__":
    main()
