# SPDX-License-Identifier: Apache-2.0
"""Assemble and list the three resident examples for the 60 MHz profile."""
import argparse
from pathlib import Path

from . import isa

COUNTS = (8, 1, 1)

# A. Mode 0 SPI. Read the rate once. X=0 skips the 30-tick extensions.
# The last bit leaves room for NEXT and the jump back to PAYLOAD.
MISO, RATE = 0, 1
CS, SCK, MOSI = 0, 1, 2
SPI = (
    ("TAKE", RATE, 0, 9), ("X_RX",), ("PIN", CS, 0, 7),
    "byte:", ("PAYLOAD",),
    "bit:", ("SEND", MOSI, 0, 21),
    ("JXZ", "rise"), ("DELAY", 30),
    "rise:", ("PIN", SCK, 1, 2), ("TAKE", MISO, 0, 27),
    ("JXZ", "fall"), ("DELAY", 30),
    "fall:", ("PIN", SCK, 0, 7), ("LOOP", 7, "bit"),
    ("SEND", MOSI, 0, 21), ("JXZ", "last_rise"), ("DELAY", 30),
    "last_rise:", ("PIN", SCK, 1, 2), ("TAKE", MISO, 0, 27),
    ("JXZ", "last_fall"), ("DELAY", 30),
    "last_fall:", ("PIN", SCK, 0, 4),
    ("JLAST", "tail"), ("NEXT",), ("JMP", "byte"),
    "tail:", ("DELAY", 24), ("JXZ", "release"), ("DELAY", 30),
    "release:", ("PIN", CS, 1, 12), ("HALT",),
)

# B. 8N1 UART TX. Each data bit lasts 256 + 264 + one LOOP tick.
TX = 0
UART = (
    ("PAYLOAD",), ("DELAY", 18),
    ("PIN", TX, 0, 256), ("DELAY", 265),
    "bit:", ("SEND", TX, 1, 256), ("DELAY", 264), ("LOOP", 8, "bit"),
    ("PIN", TX, 1, 256), ("DELAY", 265), ("HALT",),
)

# C. Open-drain write. Logical one releases the line. Each WAIT checks SCL.
# Sample the data ACK twice so address and data NACKs return 1 and 3.
SCL, SDA = 3, 4
I2C = (
    ("BYTE", 0x52 << 1), ("DELAY", 19), ("PIN", SDA, 0, 59),
    ("CALL", "send"), ("J1", "stop"),
    ("PAYLOAD",), ("CALL", "send"), ("TAKE", SDA, 0, 1),
    "stop:", ("DELAY", 2),
    ("PIN", SCL, 0, 15), ("PIN", SDA, 0, 73),
    ("PIN", SCL, 1, 1), ("WAIT", SCL, 1, 5), ("DELAY", 58),
    ("PIN", SDA, 1, 80), ("HALT",),
    "send:",
    ("PIN", SCL, 0, 15), ("SEND", SDA, 0, 73),
    ("PIN", SCL, 1, 1), ("WAIT", SCL, 1, 5), ("DELAY", 57),
    ("LOOP", 8, "send"),
    ("PIN", SCL, 0, 15), ("PIN", SDA, 1, 73),
    ("PIN", SCL, 1, 1), ("WAIT", SCL, 1, 5), ("DELAY", 27),
    ("TAKE", SDA, 0, 27), ("RET",),
)

EXAMPLES = (("A", "SPI", SPI), ("B", "UART", UART), ("C", "I2C", I2C))


def spi_ticks(setting, count):
    """HALT tick of rate_spi, measured from START."""
    isa.require(type(setting) is int and 0 <= setting <= 511, "setting must be 0..511")
    isa.require(type(count) is int and 1 <= count <= 8, "job length must be 1..8")
    ticks = 23 + (16 * count + 1) * (10 + setting)
    isa.require(ticks < 65536, "SPI job would hit watchdog")
    return ticks


def spi_setting(max_hz, count):
    """Fastest digital schedule at 60 MHz that does not exceed the given limit."""
    isa.require(type(max_hz) is int and max_hz > 0, "expected a positive integer Hz limit")
    setting = max(0, (30_000_000 + max_hz - 1) // max_hz - 10)
    spi_ticks(setting, count)
    return setting


def rate_spi():
    """A, mode 0. Each half-cycle is 9 fixed clocks + one DLYREG."""
    def bit(low):
        return [("SEND", MOSI, 0, 1), ("DLYREG",), ("PIN", SCK, 1, 2),
                ("TAKE", MISO, 0, 7), ("DLYREG",), ("PIN", SCK, 0, low)]

    rows = [("DELAY", 10), ("PIN", CS, 0, 7), "load:", ("PAYLOAD",), "bit:",
            *bit(7), ("LOOP", 7, "bit"), *bit(4), ("JLAST", "end"),
            ("NEXT",), ("JMP", "load"), "end:", ("DELAY", 4), ("DLYREG",),
            ("PIN", CS, 1, 12), ("HALT",)]
    return isa.assemble(rows, "A")


def banks():
    return tuple(isa.assemble(rows, lane) for lane, _, rows in EXAMPLES)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, help="write 388 bytes of S")
    parser.add_argument("--boot", type=Path, help="write offline S, ~S, GO fixture (no timing)")
    args = parser.parse_args()
    if args.image and args.boot and args.image.resolve() == args.boot.resolve():
        parser.error("use different paths for image and boot")
    code = banks()
    for (lane, name, rows), words, count in zip(EXAMPLES, code, COUNTS):
        print(f"{lane} {name}  {len(words)}/64 words  {count} byte(s) per job")
        pc = 0
        for row in rows:
            if isinstance(row, str):
                print("         " + row)
            else:
                print(f"{pc:02d} {words[pc]:04X}    " + " ".join(map(str, row)))
                pc += 1
    if args.image:
        args.image.write_bytes(isa.image(code, COUNTS))
    if args.boot:
        args.boot.write_bytes(isa.boot(code, COUNTS))


if __name__ == "__main__":
    main()
