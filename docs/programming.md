# Programming the three lanes

Run these commands from the checkout with Python 3.9 or later. They use only the standard library.

```sh
python3 -B test/toolchain_test.py
python3 -B -m tools.programs
mkdir -p build
python3 -B -m tools.programs --image build/image.bin --boot build/boot.bin
```

The listing shows each local PC in decimal, the 16-bit word in hex and the source instruction. [The example programs](../tools/programs.py) reproduce the [independent test vectors](../test/m2_examples.py) for the local 60 MHz profile.

| Lane | Job | Words | Dedicated inputs / outputs | Bidirectional |
|---|---|---:|---|---|
| A | Eight SPI mode 0 bytes. ui4 low selects 1 MHz, high selects 500 kHz at entry | 29 | ui3–4 / uo1–3 | uio0–3 |
| B | One 8N1 UART TX byte, 521 clocks per bit | 10 | ui5–6 / uo4–5 | uio4–5 |
| C | One open-drain write to address 0x52. SCL on uio6, SDA on uio7 | 29 | ui7 / uo6 | uio6–7 |

## Write a program

Use tuples and string labels. Dedicated selectors start at 0 in each direction. Bidirectional selectors start at 3 in each lane. For example, selector 2 on A writes uo3. The same selector cannot read a dedicated input on A.

```python
from tools import isa, programs

a = isa.assemble([
    ("PAYLOAD",),
    "bit:", ("SEND", 2, 0, 21), ("LOOP", 8, "bit"),
    ("HALT",),
], lane="A")
_, b, c = programs.banks()
source = isa.image((a, b, c), (1, 1, 1))
```

This replaces SPI with a simple bit stream. `SEND 2 0 21` encodes as `2414` and drives TX bit 7 for 21 clocks. LOOP takes one more clock, so bits begin 22 clocks apart. The first instruction issues one tick after START. A duration includes its issue tick.

| Instruction operands | Meaning |
|---|---|
| PIN pin level ticks, TEST pin level ticks | Write a level or fault on a mismatch. Ticks are 1–256 |
| SEND pin order ticks, TAKE pin order ticks | Shift a TX bit out or an input bit into RX. Order 0 is MSB first, 1 LSB first. Ticks are 1–256 |
| WAIT pin level units, CAP trigger level source edge units | Poll for a level. CAP also shifts one bit into RX from the same input bank. Edge 1 requires a fresh transition. Units are 64 clocks, 1–256 for WAIT and 1–16 for CAP. Timeout wins at equality |
| DLYREG | Wait for 1 + the local nine-bit setting in core ticks. Set and verify the delay before pushing a job. See [the rate example](decisions/004-programmed-delay.md) |
| DELAY ticks, BYTE value | Wait 1–4096 clocks or load TX with an 8-bit constant |
| LOOP passes target, CALL target, RET | Repeat a backward region 2–16 times total. One active loop and one saved return address |
| J1, JMP, JLAST, JRXZ, JXZ followed by target | Branch on RX bit 0, always, final payload, RX zero or X zero |
| PAYLOAD, NEXT, HALT | Copy current payload to TX. NEXT stages RX, clears RX and advances the payload. HALT publishes the group on the last byte |
| TX_RX, TX_X, X_RX, RX_X, X_XOR_RX | Copy source into destination, named destination first. X_XOR_RX XORs RX into X |
| LDX, XORI, ANDI, ADDI followed by byte | Load or modify the 8-bit scratch register X. Addition wraps |
| MODE pin mode | U only. Z disables, OD releases in open drain, PP0 or PP1 presets disabled data. Release before changing mode, then write the matching first push-pull bit |
| MASK bank mask value ticks | Write selected outputs together for 1–8 ticks. Bank 0 is dedicated, 1 is U. Bit 0 means the first local output. Set no bits outside the mask |

[The assembler](../tools/isa.py) checks sizes, selectors and branch targets. The raw image packer checks bank lengths and integer widths. Neither proves dynamic control flow, deadlines or electrical safety. Dedicated inputs arrive two ticks late and U inputs three. U starts released in open drain, where 0 sinks and 1 releases. A job reaching tick 65,536 faults.

## Load and run

**Keep GO conditional on readback.** `image.bin` is S, 388 bytes, beginning with A636 and job counts 8110. Each bank has 64 big-endian words with FFFF trap padding. `boot.bin` is a 778-byte test fixture containing S, its bitwise complement and 5AD0. A file cannot supply timing, conditional GO or receipt checks.

1. After reset hold CS_n high and STB low. Select with ui2 low. Shift MSB first on ui1 at rising ui0, ten core ticks per bit. Sample uo0 one bit late.
2. Keep selected through S and its complement. Expect zeros during S and exactly S during the complement. On any mismatch deselect and withhold GO. Otherwise extend STB low by 20 ticks before GO. A selected gap of 64 ticks aborts boot.
3. Shift 5AD0, expect zeros, then deselect with STB low one bit after the final rise. Sample a high receipt one bit later. GO opens empty queues. A lost receipt leaves the outcome unknown.
4. Follow the [pin harness](../test/m2_pins.py) for resident push, pop and probe frames. A lane starts with enough TX bytes and free RX slots for its entire job. A fault can discard staged results after external effects. After reset or uncertain session continuity, reconcile with the peer before replaying a write.

The I²C example assumes ideal pull-ups and stable ACKs. A timeout can release the lines without a valid STOP. Board timing and safe recovery need separate verification.

## Scheduling limits

The [host codec](host.md) protects one outstanding request across all lanes. A result with fault set uses code 1 for WAIT or CAP timeout, 2 for failed TEST, 3 for the job watchdog and 4 for an illegal instruction or state. Faults block new jobs on that lane. Reset clears **all** lanes and requires another verified load. The host must decide how to reconcile any peer state.

The raw U input seen at tick n is from n−3. A registered change made by this lane at tick n cannot reach the pad receiver before the next rising edge. With ideal feedback, allow **at least four clocks** to test the new level, as shown in the [paired pass and fault](../test/feedback.py). A real board can take longer. Input history continues across jobs, so a fresh job can see levels produced by the previous one.

The [SPI walkthrough](decisions/003-three-lanes.md) covers timing and the [pin tests](../test/README.md) include the other three SPI modes, UART RX programs and two I²C timing variants. The default write is a digital reference. Use the longer Fast-mode delays when studying finite pull-up and fall times. Neither image is cleared for physical operation.
