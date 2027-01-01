# Read a thermocouple and raise a fault pin

The first word is `01901900`. The device reports 25 °C at the probe and 25 °C at the reference junction. Change the word to `00010001` and the probe is open. Before the host reads a single byte, UO3 goes high for 12 clocks.

The [26-word program](max31855.asm) reads a [MAX31855](https://www.analog.com/media/en/technical-documentation/data-sheets/max31855.pdf) on lane A. A separate Codex session received the wire contract, timing and pin assignment. The [64 inputs](words.txt), checker, RTL and results were withheld from that session. Its first assembled image ran unchanged. This is a new use of SPI on the frozen design.

## Repeat the experiment

From the repository root with Python 3.10 or later, the first command checks a stored capture. The second builds the program, clocks a full boot stream through the wrapper and reruns RTL with the [lab SRAM](../../examples/lab_memory.sv). It needs Icarus Verilog on PATH.

```sh
python3 -IB test/max31855/read.py
work=$(mktemp -d "${TMPDIR:-/tmp}/atlas-sensor.XXXXXX")
python3 -IB test/max31855/read.py --rtl --out "$work/rtl"
```

To simulate both RTL and functional gates with the [pinned IHP models](../../docs/verification.md#run-the-simulator), run this in the same shell.

```sh
python3 -IB test/max31855/read.py --kit "$KIT" --out "$work/pair"
```

All three simulations gave the same 304,896 wrapper samples. The host queues four dummy bytes per job, reads all four result bytes in order and checks that the next POP finds no result. The 64 jobs include one set bit at every possible position, signed fields, fault codes and deliberately inconsistent patterns. They exercise the digital interface. They do not represent 64 independent temperature conversions.

## Check the timing

The [checker](read.py) predicts pins directly from the wire contract, without interpreting the instructions. Take the first issue as tick 0 at 60 MHz.

| Signal | Expected observation |
|---|---|
| UO1, chip select | Low from tick 0 until 780. |
| UO2, clock | For bit index i from 0 through 31, rise at 12 + 24i, fall at 24 + 24i. Each half period is 200 ns. |
| UI3, serial data | The fixture presents D31 one to six ticks after selection, then D30 through D0 one or two ticks after each preceding fall. The lane samples two clocks after each rise to account for synchronization. |
| UO3, alert | D16 drives this output from tick 781 until 793. Twenty jobs raise it. |
| Result | NEXT stages three bytes. HALT publishes all four. The assembler predicts tick 796 from launch. The host checks availability later. |

The test rejects a one-tick change in select, clock, alert, quiet output or driver enable. Try changing `SEND FAULT LSB 12` to `SEND FAULT MSB 12` in a scratch copy and run the RTL command with a fresh output path. All result bytes still match. The first word now raises a false alarm at wrapper clock 198265 because D23 is high and D16 is low.

## Check the returned bytes with a second implementation

The optional [driver check](driver.py) compiles the unmodified [Adafruit library](https://github.com/adafruit/Adafruit-MAX31855-library/tree/249c8f8913d3a47237f8130d443798c735ca0e38) at the linked revision. Set `DRIVER` to a local directory containing its `Adafruit_MAX31855.h` and `Adafruit_MAX31855.cpp`. The script checks both hashes and supplies an in-memory SPI adapter. It needs a C++11 compiler named `c++`.

```sh
python3 -IB test/max31855/driver.py "$DRIVER" "$work/rtl/returned.txt"
```

The driver and the test decoder agree on the two signed fields or fault indication and the detail bits for all 64 words. The driver invalidates the probe temperature when D2–D0 contain a fault. The lane signals D16. **Seven synthetic words disagree on those two conditions.** For example, `00010000` triggers the alert with no detail bits. A host can check both fields in the returned word. The driver comparison covers parsing only. The input generator uses a fixed schedule and ideal edges. It does not model a transducer, electrical levels or the time required for a new conversion.
