"""Six timed lanes on one 90 MHz clock, with a fault and a live replacement."""
from itertools import groupby
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from fixture import Bench, asm, host, receive

if not __debug__:
    raise SystemExit("Assertions required")

# Window coordinates relative to the receipt of the second F push.
# The selected tick also samples echo bit 24 in the live replacement.
EDGE = 16573
SPI = EDGE - 8 * 180 - 15
I2C = EDGE - 9 * 450 - 225       # First SCL fall
QUAD = EDGE - 3 * 480 - 240 - 5
CODE = EDGE - 4 * 360
MDIO = EDGE - 48 * 90 - 45       # First MDC fall
DIRECTION = 0xa5
UART_BYTE = 0x69
PHY_WORD = 0xbeef
PAUSED = ("quiet", "swap")
WINDOWS = ("control", "bad_stop", "one_bit", *PAUSED, "fast")


def msb(x, width=8):
    return [(x >> j) & 1 for j in reversed(range(width))]


def serial(x, stop=1):
    return [0, *reversed(msb(x)), stop]


def firmware():
    source = (HERE / "six.asm").read_text()
    fast = (HERE / "fast.asm").read_text()
    image, _ = asm.compile_source(source)
    update, _ = asm.compile_source(source[:source.index(".lane B")] +
                                   fast + source[source.index(".lane C"):])
    bank = host.extract_bank("B", image, update)
    assert image[:6].hex() == "6ad811111200" and bank != image[518:1030]
    assert image[:518] == update[:518] and image[1030:] == update[1030:]
    return image, bank


def peers(b, base, name, command):
    """Drive only the remote ends. The host's UI0..2 remain independent."""
    def low(pin, t, n, *, pad=False):
        if pad:
            b.overlay(base + t, n, pad_mask=1 << pin)
        else:
            b.overlay(base + t, n, ui_mask=1 << pin)

    # A. Select for 16 clocks. MOSI settles on each preceding falling edge.
    low(3, SPI, 16 * 180 + 90)
    low(4, SPI - 90, 90)
    for j, bit in enumerate(msb(command << 8, 16)):
        low(4, SPI + 180 * j, 90)
        if not bit:
            low(0, SPI + 180 * j, 180, pad=True)
    low(4, SPI + 16 * 180, 180)

    # B. Damage only the stop bit in one run.
    if name not in PAUSED:
        bit_ticks = 90 if name == "fast" else 180
        for j, bit in enumerate(serial(UART_BYTE, int(name != "bad_stop"))):
            if not bit:
                low(5, EDGE - 2 - (11 - j) * bit_ticks, bit_ticks)

    # C. The target acknowledges both bytes, with a gap on each handoff.
    for j in (8, 17):
        low(7, I2C + 450 * j + 60, 414, pad=True)

    # D. Full quadrature cycles, idle 11. Either X or Y can lead.
    for j, bit in enumerate(msb(DIRECTION)):
        low(6, QUAD + 480 * j + (120 if bit else 240), 240)
        low(2, QUAD + 480 * j + (240 if bit else 120), 240, pad=True)

    # F. First turnaround slot released, then PHY drives zero and 16 bits.
    for j, bit in enumerate([0, *msb(PHY_WORD, 16)], start=47):
        if not bit:
            low(5, MDIO + 90 * j + 18, 90, pad=True)


def schedule():
    image, bank = firmware()
    b = Bench(90)
    b.boot(image)

    def status(value):
        b.cmd(host.diagnostic("B"))
        b.cmd(host.transaction("B"), snapshot=value)

    windows = {}
    for name in WINDOWS:
        if name == "quiet":
            b.cmd(host.debug("B", "pause"))
            status(0x001)
        if name == "fast":
            b.cmd(host.debug("B", "resume"))

        cmd = 0x56 if name == "one_bit" else 0x76
        first = len(b)
        # A cache read in the paused trials preserves every other launch time.
        for lane, byte in zip("FABDECF", [0, 0, 0, 0, 0x43, 0x39, 0]):
            if lane == "B" and name in PAUSED:
                b.cmd(host.transaction(lane))
            else:
                close = b.cmd(host.transaction(lane, byte), snapshot=0x800)
        assert len(b) == close + 11
        if name == "swap":
            b.replace("B", bank)
            assert b.calls[-1]["first"] + 4 * (4114 + 24) == close + EDGE
        else:
            b.tick(32928 if name == "quiet" else 22000)
        peers(b, close, name, cmd)
        windows[name] = (first, close, len(b))

        if name == "swap":
            status(0x031)  # Image and backup bits, lane B, no busy or fault
        for lane, expected in zip("ABCDEFF", [cmd, UART_BYTE, 0, DIRECTION, 0x43, 0xbe, 0xef]):
            if lane == "B" and name in PAUSED:
                continue
            bad = lane == "B" and name == "bad_stop"
            value = 2 if bad else expected
            b.cmd(host.transaction(lane, pop=True), byte=value, error=bad,
                  snapshot=(0x600 if bad else 0xc00) | (value << 1))
        if name == "bad_stop":
            b.cmd(host.transaction("B", pop=True), snapshot=0)
            status(0x801)  # Still stopped with fault 2 after its sole record
            b.cmd(host.service("B", 9))
            status(0x001)
    b.tick(12, enable=False, rst_n=False)
    return b, windows, {"image.bin": image, "B.bin": bank}


def run():
    if len(sys.argv) < 3 or (sys.argv[1], len(sys.argv)) not in (("make", 3), ("check", 4)):
        raise SystemExit("case.py make NEW_DIR | case.py check DIR TRACE")
    folder = Path(sys.argv[2])
    b, windows, files = schedule()
    if sys.argv[1] == "make":
        folder.mkdir()
        for name, data in files.items():
            (folder / name).write_bytes(data)
        b.save(folder)
        print(len(b), "ticks")
        return

    for name, data in files.items():
        assert (folder / name).read_bytes() == data, name
    assert json.loads((folder / "calls.json").read_bytes()) == dict(clocks=len(b), calls=b.calls)
    expected = "".join(f"{sum(1 for _ in g)} {w:05x}\n" for w, g in groupby(b.stim))
    assert (folder / "stim.txt").read_text() == expected
    trace = Path(sys.argv[3])
    answers = receive(folder, trace)
    sys.path.insert(0, str(HERE))
    from observe import inspect
    print(json.dumps(inspect(b, windows, trace, answers), indent=2))


if __name__ == "__main__":
    run()
