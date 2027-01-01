"""Export sampled Atlas wrapper pins to an IEEE VCD file, using only Python."""
from pathlib import Path
import argparse
import gzip
import hashlib
import io
import json
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
EXT = ROOT / "examples/extensions"
PORTS = ["enable", "reset_n", "ui", "external", "uo", "oe", "drive", "pad"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load(which):
    if which == "peers":
        sys.path.insert(0, str(ROOT))
        import replay
        run, samples = replay.load()
        return run.packed(), b"".join(b"%06x\n" % v for v in samples)
    case = EXT / which
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "input"
        subprocess.run([sys.executable, "-IB", case / "case.py", "make", dest],
                       cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
        stim = (dest / "stim.txt").read_bytes()
    records = case / "capture"
    receipt = json.loads((records / "receipt.json").read_bytes())
    pins = gzip.decompress((records / "pins.hex.gz").read_bytes())
    clocks = sum(int(row.split()[0]) for row in stim.splitlines())
    if (receipt["capture"]["rtl"] != digest(pins)
            or receipt["capture"]["gate"] != digest(pins)
            or receipt["inputs"]["stim.txt"] != digest(stim)
            or receipt["clocks"] != clocks or len(pins) != clocks * 7):
        raise ValueError("receipt does not match stimulus and capture")
    return stim, pins


def signals():
    for name in PORTS:
        if name in ("enable", "reset_n"):
            yield name
        else:
            for bit in range(8):
                yield name + str(bit)


def project(vector, sample, jumpers=False):
    ui, external = (vector >> 8) & 255, vector & 255
    uo, oe, drive = sample >> 16, (sample >> 8) & 255, sample & 255
    if jumpers:
        # Mirror usb_enum/pins.sv at the sample time, including the shared D− sinks.
        ui = ui & 63 | (192 if uo & 2 else 0)
        external = external & 0xf6 | (uo & 2) << 2 | (uo >> 4 & 1)
    pads = external & (~oe | drive)
    if jumpers and pads & 0x24 != 0x24:
        pads &= ~0x24
    yield (vector >> 17) & 1
    yield (vector >> 16) & 1
    for byte in (ui, external, uo, oe, drive, pads):
        yield from ((byte >> bit) & 1 for bit in range(8))


def save(out, stim, pins, first, limit, jumpers=False):
    if first < 0 or first >= limit or limit * 7 > len(pins):
        raise ValueError("select a nonempty interval within the capture")
    names = list(signals())
    symbols = [f"p{i}" for i in range(len(names))]
    print("$timescale 1ps $end\n$scope module atlas $end", file=out)
    for code, name in zip(symbols, names):
        print(f"$var wire 1 {code} {name} $end", file=out)
    print("$upscope $end\n$enddefinitions $end", file=out)
    last = [None] * len(names)
    rate = carry = tick = elapsed = start = 0
    for line in io.BytesIO(stim):
        count, value = line.split()
        vector = int(value, 16)
        mhz = 90 if vector >> 18 else 60
        if rate != mhz:
            if vector & 0x30000:
                raise ValueError("clock changed while live")
            rate, carry = mhz, mhz // 2
        stop = min(limit, tick + int(count))
        if tick < first:
            skip = min(stop, first) - tick
            delta, carry = divmod(carry + skip * 1_000_000, rate)
            elapsed += delta
            tick += skip
        while tick < stop:
            delta, carry = divmod(carry + 1_000_000, rate)
            elapsed += delta
            if tick == first:
                start = elapsed
            sample = int(pins[7*tick:7*tick+6], 16)
            values = list(project(vector, sample, jumpers))
            if values != last:
                print("#" + str(elapsed - start), file=out)
                for key, old, new in zip(symbols, last, values):
                    if old != new:
                        print(str(new) + key, file=out)
                last = values
            tick += 1
        if tick == limit:
            print("#" + str(elapsed - start + 1), file=out)
            return
    raise ValueError("truncated stimulus")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choices = ["peers"] + sorted(d.parent.name for d in EXT.glob("*/case.py"))
    parser.add_argument("case", choices=choices)
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument("output", nargs="?", type=Path, help="new VCD file")
    destination.add_argument("--temp", action="store_true", help="export to a fresh temporary directory")
    parser.add_argument("--start", type=int, default=0, help="first sample, inclusive")
    parser.add_argument("--stop", type=int, help="last sample, exclusive")
    a = parser.parse_args()
    stim, pins = load(a.case)
    end = len(pins) // 7 if a.stop is None else a.stop
    vcd = io.StringIO()
    save(vcd, stim, pins, a.start, end, a.case == "usb_enum")
    if a.temp:
        parent = Path(tempfile.gettempdir()).resolve()
        if parent.is_relative_to(ROOT):
            parser.error("choose a temporary directory outside the checkout")
        folder = Path(tempfile.mkdtemp(prefix="atlas-", dir=parent))
        a.output = folder / f"{a.case}-{a.start}.vcd"
    with a.output.open("x", encoding="ascii") as file:
        file.write(vcd.getvalue())
    print(f"{a.case} samples [{a.start}, {end}) in {a.output}")


if __name__ == "__main__":
    main()
