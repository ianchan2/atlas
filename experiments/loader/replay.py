#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Rebuild an alternative Atlas link experiment from the pinned tree and IHP SRAM models."""
import argparse
from binascii import crc_hqx
import gzip
from hashlib import sha256
from itertools import groupby
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

if not __debug__:
    raise SystemExit("Enable Python assertions")
p = argparse.ArgumentParser(description=__doc__)
p.add_argument("tree", type=Path)
p.add_argument("tests", nargs="*", help="choose recovery, load, burst, abort or publish (default all)")
capture = p.add_mutually_exclusive_group()
capture.add_argument("--save", type=Path, help="also keep compressed load/burst captures in a new directory")
capture.add_argument("--read", type=Path, help="check saved load/burst pins with no simulator")
args = p.parse_args()
if args.read or args.save:
    args.tests = args.tests or ("load", "burst")
    if set(args.tests) - {"load", "burst"}:
        p.error("capture options apply only to load and burst")
if args.save:
    args.save.mkdir()
R = args.tree.resolve()
HERE = Path(__file__).resolve().parent
KIT = None if args.read else Path(os.environ["KIT"]).resolve()
PROFILE = json.loads((R / "examples/extensions/profile.json").read_bytes())
REC = R / "examples/extensions/recovery"
sys.path.insert(0, str(R))
from fixture import Bench, asm, bits, host

PEERS = range(5)
OUT = (1, 4, 6, 7, 5)
SPAN = 64 * (736 + 5 * 96) + 96
assert SPAN == 77920


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def firmware():
    # Execute all five peers with the same nine-tick job strobe as recovery A/B.
    peers = ".pinmap 0\n" + "".join(
        f".lane {chr(65+i)}\nPIN UO{OUT[i]} LOW 7\nX_PAYLOAD\nRX_X\nHALT\n"
        for i in PEERS)
    old = peers + ".lane F\nX_PAYLOAD\nRX_X\nHALT\n"
    # Different payload in every chunk. Page probes exercise four distant rows.
    new = peers + ".lane F\n" + "".join(
        f"X_PAYLOAD\nXORI {255-i}\nRX_X\nHALT\n" for i in range(64))
    image, _ = asm.compile_source(old)
    update, _ = asm.compile_source(new)
    bank = host.extract_bank("F", image, update)
    assert len(set(bank[k:k+8] for k in range(0, 512, 8))) == 64
    return image, bank


IMAGE, BANK = firmware()


def segment(index, lane=5, bank=BANK):
    """Generate a single 178-bit window. Cumulative CRC includes *this* chunk."""
    block = bits(bank[index*8:index*8+8])
    tag = crc_hqx(bank[:index*8+8], 0xffff) ^ (0x5ab0 + lane)
    return (host.Frame(7, 0, 1, 2, 0xe0 + lane).bits() + f"{0x5a00+index:016b}"
            + block + block.translate(str.maketrans("01", "10")) + f"{tag:016b}")


def publish(lane=5):
    return host.Frame(7, 0, 1, 3, 0xf0 + lane)


def compile_model(d, prototype):
    if args.read:
        return
    mem = [KIT / name for name in PROFILE["models"] if "sram/" in name]
    src = [HERE / "candidate.v.in" if prototype and name == "src/link.v" else R / name
           for name in PROFILE["files"] if name.startswith("src/")]
    sp.run(["iverilog", "-g2012", "-DFUNCTIONAL", "-s", "cold", "-o", "sim",
            *mem, *src, R / "test/pins.sv"], cwd=d, check=True,
           env=dict(os.environ, TMPDIR=str(d)))


def simulate(d, b, label=None):
    with (d / "stim.txt").open("w") as f:
        for v, run in groupby(b.stim):
            f.write(f"{sum(1 for _ in run)} {v:05x}\n")
    if args.read:
        record = json.loads((args.read / (label + ".json")).read_text())
        raw = gzip.decompress((args.read / (label + ".hex.gz")).read_bytes())
    else:
        sp.run(["vvp", "-N", "./sim"], cwd=d, check=True, stdout=sp.PIPE)
        raw = (d / "out.hex").read_bytes()
    if args.read or args.save:
        manifest = dict(clocks=len(b), stimulus=digest(d / "stim.txt"),
                        pins=sha256(raw).hexdigest(), candidate=digest(HERE / "candidate.v.in"))
        if args.read:
            assert manifest == record, ("capture mismatch", label)
        else:
            (args.save / (label + ".hex.gz")).write_bytes(gzip.compress(raw, mtime=0))
            (args.save / (label + ".json")).write_text(json.dumps(manifest, indent=2)+"\n")
    assert len(raw) == len(b) * 7
    print(f"{len(b)} clocks  stimulus {digest(d/'stim.txt')}  pins {sha256(raw).hexdigest()}",
          flush=True)
    pins = bytes.fromhex(raw.decode("ascii"))
    assert len(pins) == len(b) * 3 and not any(pins[1::3]) and not any(pins[2::3])
    return pins[::3]


def recovery(d):
    sp.run([sys.executable, "-IB", REC / "case.py", "make", d / "in"], cwd=d, check=True)
    ref = json.loads((REC / "capture/receipt.json").read_bytes())
    for model in (False, True):
        compile_model(d, model)
        shutil.copyfile(d / "in/stim.txt", d / "stim.txt")
        sp.run(["vvp", "-N", "./sim"], cwd=d, check=True, stdout=sp.PIPE)
        result = sp.check_output([sys.executable, "-IB", REC / "case.py", "check",
                                  d / "in", d / "out.hex"], cwd=d)
        assert digest(d / "out.hex") == ref["capture"]["rtl"]
        assert sha256(result).hexdigest() == ref["decision"]
        print("prototype" if model else "original", digest(d / "out.hex"), flush=True)
        print("\n".join(result.decode().splitlines()[-5:]), flush=True)


class Experiment(Bench):
    def __init__(self):
        super().__init__(90)
        self.epoch = self.boot(IMAGE) + 1

    def status(self, lane, expected):
        self.cmd(host.diagnostic(lane))
        self.cmd(host.transaction(lane), snapshot=expected)

    def echo(self, xor=0):
        self.cmd(host.debug(5, "resume"))
        self.cmd(host.transaction(5, tx=0x96), snapshot=0x800)
        self.cmd(host.transaction(5, pop=True), snapshot=0xc00 | ((0x96 ^ xor) << 1))
        self.cmd(host.debug(5, "pause"))

    def trial(self):
        self.status(5, 0x35)
        self.cmd(host.debug(5, "resume"))
        for page in range(4):
            self.cmd(host.page(5, page))
            self.cmd(host.transaction(5, tx=0x96), snapshot=0x800)
            self.cmd(host.transaction(5, pop=True),
                     snapshot=0xc00 | ((0x96 ^ (255 - 16 * page)) << 1))
        self.cmd(host.page(5, 0))
        self.cmd(host.debug(5, "pause"))
        self.cmd(host.rollback(5))
        self.status(5, 5)
        self.echo()

    def chunk(self, index):
        self._exchange(segment(index), "chunk", index=index)

    def raw(self, s, *, gap=None):
        # Rejected frame. The observer checks close ACK and phase continuity.
        start = len(self)
        self._exchange(s, "bad", ack=False)
        if gap is not None:
            at = start + 6 + 4*gap
            self.stim[at:at] = self.stim[at-1:at]*70
            self.calls[-1]["close"] += 70

    def inspect(self, pins):
        phase = cache = 0
        for j, c in enumerate(self.calls):
            first, end = c["first"], c["close"]
            kind = c["op"]
            ack = pins[end] & 1
            assert ack == c.get("ack", True), ("ACK", j, c, ack)
            if kind == "bad":
                continue
            s = "".join(str(x & 1) for x in pins[first:first+4*c["n"]:4])
            if kind == "cold":
                phase = cache = 0
                assert s == "0"*24624 + bits(IMAGE) + "0"*16, "boot echo"
                continue
            reply = int(s[:18], 2)
            assert reply >> 14 == phase and reply.bit_count() % 2 == 0, ("reply", j, c)
            value = reply & 8191
            c["observed"] = value
            if kind != "frame" or not c["frame"]["rw"]:
                assert value == cache, ("cached reply", j, c, cache)
            if kind == "swap":
                assert s[18:] == "0"*4096 + bits(BANK) + "0"*16, "legacy echo"
                cache = 0x1ad5
            elif kind == "chunk":
                k = c["index"]
                assert s[18:] == "0"*80 + bits(BANK[k*8:k*8+8]) + "0"*16, ("echo", j, k)
                cache = 0x1200 | (5 << 6) | k
            else:
                assert kind == "frame"
                f = host.Frame(**c["frame"])
                if c["snapshot"] is not None:
                    assert value == c["snapshot"], ("snapshot", j, c, value)
                if not f.updates_phase:
                    continue
                if ack:
                    if f.rw:
                        cache = value
                    elif f == publish():
                        cache = 0x1ad5
                    elif f.lane == 7 and f.op == 3 and 0xd0 <= f.payload <= 0xd5:
                        cache = self.calls[j+1]["snapshot"]
                        assert cache & 7 == f.payload - 0xd0
                    else:
                        cache = (f.lane << 10) | (f.op << 8) | f.payload
            phase ^= ack


def pulse_runs(pins, bit):
    pos = 0
    for level, run in groupby(bool(x & (1 << bit)) for x in pins):
        stop = pos + sum(1 for _ in run)
        if not level:
            assert stop - pos == 9, (pos, stop)
            yield pos
        pos = stop


def schedule(mode, offset, period):
    """Number of chunks completed before each five-POP sweep."""
    if mode == "paired":
        return list(range(2, 65, 2))
    if mode != "phase":
        return list(range(1, 65))
    # This option requires advance knowledge of the periodic ingress phase.
    # The last ACK in a sweep occurs 4*96 + 85 ticks after sweep start.
    # Allow 96 + 480 for commit, status/cache, resume, PUSH and POP of F.
    tick, k, sweep_at = 0, 0, []
    while k < 64:
        edge = offset + len(sweep_at)*period
        latest = edge + period - 469 - 32  # reserve 32 clocks of phase margin
        while k < 64 and tick + 736 <= latest:
            tick += 736
            k += 1
        if k == 64 and tick + 576 <= latest:
            break
        assert edge + 32 <= tick <= latest
        assert not sweep_at or k > sweep_at[-1]
        sweep_at.append(k)
        tick += 480
    return sweep_at


def workload(b, mode, offset, period):
    b.echo()
    for i in PEERS:
        b.cmd(host.service(i, 1))
    start = len(b)
    reads = [[] for i in PEERS]

    def sweep():
        for i in PEERS:
            b.cmd(host.transaction(i, pop=True))
            reads[i].append(b.calls[-1])

    pace = mode.removeprefix("quiet-")
    quiet = mode.startswith("quiet")
    if mode == "legacy":
        b.replace("F", BANK)
        assert len(b) - start == 32928
        while len(b) + 480 <= start + SPAN:
            sweep()
        # Spend remaining complete frames on the earliest peers.
        for i in PEERS:
            if len(b) + 96 <= start + SPAN:
                b.cmd(host.transaction(i, pop=True))
                reads[i].append(b.calls[-1])
        if len(b) < start + SPAN:
            b.tick(start + SPAN - len(b))
    else:
        sweep_at = schedule(pace, offset, period)
        for k in range(64):
            if not quiet:
                b.chunk(k)
            else:
                b.tick(736)
            if k + 1 in sweep_at:
                sweep()
        if not quiet:
            b.cmd(publish())
        else:
            b.tick(96)
        if pace in ("phase", "paired"):
            clocks = len(b) - start
            assert clocks == 64*736 + len(sweep_at)*480 + 96
            b.status(5, 5 if quiet else 0x35)
            b.cmd(host.debug(5, "resume"))
            b.cmd(host.transaction(5, tx=0x96), snapshot=0x800)
            b.cmd(host.transaction(5, pop=True), snapshot=0xd2c if quiet else 0xcd2)
            assert len(b) == start + clocks + 480
            while len(b) + 480 <= start + SPAN:
                sweep()
            if len(b) < start + SPAN:
                b.tick(start + SPAN - len(b))
    assert len(b) == start + SPAN
    edges = list(range(offset, SPAN - 24, period))
    assert edges[-1] + period >= SPAN
    for t in edges:
        b.overlay(start + t, 24, ui_mask=0xe8, pad_mask=2)
    # Two more sweeps immediately, then quiesce and drain even an overloaded lane.
    sweep()
    sweep()
    for i in PEERS:
        b.cmd(host.service(i, 8))
    for _ in range(18):
        sweep()
    stop = len(b)
    for i in PEERS:
        b.status(i, i + (512 if mode == "legacy" or period < 1000 else 0))
        b.cmd(host.transaction(i, pop=True), snapshot=0x800)
        b.cmd(host.service(i, 0))
        b.status(i, i)
    if not quiet:
        b.trial()
    else:
        b.status(5, 5)
        b.echo()
    return mode, start, stop, reads, edges, period


def analyze(b, pins, row, verbose=True):
    mode, start, stop, reads, edges, period = row
    view = pins[start:stop].translate(bytes(i & 254 for i in range(256)))
    assert all((x & 12) == 0 for x in view), "unexpected UO2/UO3 drive"
    good = mode != "legacy" and period == 1601
    totals = []
    for i in PEERS:
        sync = 2 if i < 4 else 3
        stamps = [(start + t + sync - b.epoch) % 256 for t in edges]
        assert len(set(stamps)) == len(stamps)
        results = []
        for c in reads[i]:
            value = c["observed"]
            assert value & 0x1201 == 0, ("RX fault or reserved", i, c)
            if value & 0x400:
                results.append((value >> 1 & 255, c["close"] - start))
            else:
                assert value == 0x800, c
        order = [stamps.index(v) for v, t in results]
        assert order == sorted(set(order)), ("wrong order or duplicate", i, order)
        pulses = list(pulse_runs(view, OUT[i]))
        assert len(pulses) == len(results)
        delay = [t - edges[k] for k, (_, t) in zip(order, results)]
        issue = [t - edges[k] for k, t in zip(order, pulses)]
        assert min(issue) >= sync + 4 and min(delay) > 0
        if good:
            assert order == list(range(len(edges)))
            pace = mode.removeprefix("quiet-")
            bound = {"paired": 16010, "phase": 1601}.get(pace, 1300)
            if pace == "paired":
                # Deliberate queueing. Count delayed pulses and require that
                # this sparse schedule actually misses a one-period host limit.
                assert max(delay) > period and max(issue) < period
            else:
                assert max(issue) <= sync + 5
            assert max(delay) <= bound, (i, max(issue), max(delay))
        else:
            assert len(order) < len(edges)
            if mode == "legacy":
                assert order[:17] == list(range(17)) and order[17] > 17
                assert sum(t < 32928 for t in pulses) == 8
        totals.append((len(results), max(issue), max(delay)))
    if verbose:
        print(mode, "offset", edges[0], "spacing", period, "edges/lane", len(edges),
              "A-E (results, max edge-to-pulse, max edge-to-POP ACK)", totals, flush=True)
    return view


def challenge(b, pins, row, quiet):
    """Independent mutations of valid sampled pins, including parity-preserving errors."""
    _, start, _, reads, _, _ = row
    first_chunk = next(c for c in b.calls if c["op"] == "chunk")
    granted = [c for c in reads[0] if c["observed"] & 0x400]
    # 18 wire bits. Byte low bit is bit 1, parity is bit 13.
    last = granted[-1]["first"]
    changes = [
        [(first_chunk["first"] + 4*98, 4, 1)],
        [(first_chunk["close"], 11, 1)],
        [(last + 4*16, 4, 1), (last + 4*4, 4, 1)],
        [(start + 6, 9, 2)],
        [(start + 6, 1, 2), (start + 15, 1, 2)],
    ]
    for edit in changes:
        altered = bytearray(pins)
        for at, count, mask in edit:
            for t in range(at, at + count):
                altered[t] ^= mask
        try:
            b.inspect(altered)
            measured = analyze(b, altered, row, verbose=False)
            assert measured == quiet
        except (AssertionError, ValueError):
            continue
        raise AssertionError(("undetected pin change", edit))
    b.inspect(pins)
    print("Five changes rejected including parity-preserving POP corruption and delayed pulse")


def load(d):
    # Original wrapper runs both equal-budget controls. Candidate runs the
    # segmented transfer. They see identical relative ingress on all five pins.
    controls = {}
    for model in (False, True):
        compile_model(d, model)
        b = Experiment()
        rows = []
        for offset in (0, 300, 817, 1600):
            for mode in (("staged",) if model else ("quiet", "legacy")):
                rows.append(workload(b, mode, offset, 1601))
        if model:
            rows.append(workload(b, "staged", 300, 901))
        pins = simulate(d, b, "load-staged" if model else "load-control")
        b.inspect(pins)
        for row in rows:
            view = analyze(b, pins, row)
            if row[0] == "quiet":
                controls[row[4][0]] = view
            if row[0] == "staged" and row[-1] == 1601:
                assert controls[row[4][0]] == view
                print("peer pins identical to quiet control for", len(view), "ticks", flush=True)
        if model:
            challenge(b, pins, rows[0], controls[0])


def burst(d):
    counts = [len(schedule("phase", offset, 1601)) for offset in range(1601)]
    print("Schedule arithmetic only over 1,601 offsets, sweeps", min(counts), max(counts))
    controls = {}
    for model in (False, True):
        compile_model(d, model)
        b = Experiment()
        rows = []
        for offset in (0, 300, 817, 1600):
            for pace in ("phase", "paired"):
                mode = pace if model else "quiet-" + pace
                rows.append(workload(b, mode, offset, 1601))
        pins = simulate(d, b, "burst-staged" if model else "burst-control")
        b.inspect(pins)
        for row in rows:
            view = analyze(b, pins, row)
            pace, offset = row[0].removeprefix("quiet-"), row[4][0]
            n = len(schedule(pace, offset, 1601))
            clocks = 64*736 + 480*n + 96
            if model:
                assert controls[pace, offset] == view
                print(n, "sweeps,", clocks, "transfer ticks, first new F POP ACK at",
                      clocks+469, "peer pins match for", len(view), "ticks", flush=True)
            else:
                controls[pace, offset] = view


def invert(s, *positions):
    return "".join(str(int(v) ^ (i in positions)) for i, v in enumerate(s))


def aborts(d):
    compile_model(d, True)
    b = Experiment()
    b.raw(segment(0))  # F is running.
    b.echo()
    b.cmd(host.debug(4, "pause"))

    def abandoned():
        # An interrupted next chunk cannot leave a resumable counter.
        b.raw(segment(1))
        b.cmd(publish(), ack=False)
        b.status(5, 5)

    for length in range(178):
        b.chunk(0)
        b.raw(segment(1)[:length])
        abandoned()
    b.echo()
    for at in (5, 22, 51, 123, 172, 178):
        b.chunk(0)
        b.raw(segment(1), gap=at)
        abandoned()
    step = segment(1)
    for broken in (
        segment(0), segment(2), segment(1, 4), invert(step, 8),
        invert(step, 18), invert(step, 40), invert(step, 104),
        invert(step, 40, 104), invert(step, 175), step + "0",
        host.replacement(5, BANK)[:130],
    ):
        b.chunk(0)
        b.raw(broken)
        abandoned()
    # The second tag must cover the bytes already read back, not just itself.
    prefix = bytes([BANK[0] ^ 128]) + BANK[1:]
    b.chunk(0)
    b.raw(segment(1, bank=prefix))
    abandoned()
    b.chunk(0)
    b.cmd(publish(), ack=False)
    abandoned()
    b.chunk(0)
    b.cmd(host.transaction(5, pop=True), snapshot=0x800)
    abandoned()
    b.chunk(0)
    b.cmd(host.debug(5, "resume"))
    b.cmd(host.debug(5, "pause"))
    abandoned()
    b.chunk(0)
    b.raw(segment(1))
    c = b.calls[-1]["close"] - 3  # STB high on CS rising edge
    b.stim[c] |= 1 << 8
    abandoned()
    b.echo()
    # A legacy transfer must explicitly reseed the CRC even if staging was live.
    b.chunk(0)
    b.replace(5, BANK)
    b.raw(segment(0))  # backup reserved
    b.cmd(publish(), ack=False)
    b.trial()
    # Interrupted staged update, deselect/reset, complete boot required again.
    b.chunk(0)
    b.raw(segment(1)[:115])
    # Hold CS low, remove ena before the window closes.
    c = b.calls[-1]["close"] - 3
    for t in range(c-2, len(b)):
        b.stim[t] &= ~(1 << 17)
    b.boot(IMAGE)
    b.cmd(host.debug(5, "pause"))
    abandoned()
    b.echo()
    for i in range(64):
        b.chunk(i)
    b.cmd(publish())
    b.cmd(publish(), ack=False)
    b.raw(segment(0))
    b.trial()
    pins = simulate(d, b)
    b.inspect(pins)
    assert all(v & 0xfe == 0xf2 for v in pins)
    print("178/178 truncated second chunks refused. Six timeouts, duplicate, gap, lane,"
          " parity, prefix, body, complement, paired, CRC, extra bit, partial legacy,"
          " prior CRC, early commit, target POP, resume, dirty close and deselect checked.")
    print("Fresh complete legacy and staged updates after failures, backup protection,"
          " four new pages, rollback and old code execution verified.")


def interrupted(d):
    compile_model(d, True)
    b = Experiment()
    b.echo()
    candidate = publish().bits()
    cases = [candidate[:n] for n in range(18)] + [
        candidate + "0", invert(candidate, 8), publish(4).bits(), segment(63), segment(0)]
    for broken in cases:
        for i in range(64):
            b.chunk(i)
        b.raw(broken)
        b.cmd(publish(), ack=False)
        b.status(5, 5)
        b.echo()
    pins = simulate(d, b)
    b.inspect(pins)
    assert all(v & 0xfe == 0xf2 for v in pins)
    print("All 18 truncated commit lengths, extra bit, parity, wrong target and two"
          " excess chunks abandon the complete bank. A later commit is refused and"
          " the old program still runs in all 23 cases.")
for name, expected in PROFILE["files"].items():
    assert digest(R / name) == expected, name
for name, expected in PROFILE["models"].items():
    if not args.read and "sram/" in name:
        assert digest(KIT / name) == expected, name
print("RTL input hashes match", digest(R / "examples/extensions/profile.json"),
      "candidate link", digest(HERE / "candidate.v.in"), flush=True)
if args.read:
    print("Saved traces only")
else:
    print("IHP SRAM hashes match")
    print(sp.run(["iverilog", "-V"], stdout=sp.PIPE, stderr=sp.STDOUT,
                 text=True, check=True).stdout.splitlines()[0], flush=True)
for test in args.tests or ("recovery", "load", "burst", "abort", "publish"):
    print("running", test, flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        {"recovery": recovery, "load": load, "burst": burst,
         "abort": aborts, "publish": interrupted}[test](Path(tmp))
    print("PASS", test, flush=True)
