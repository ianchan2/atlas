# Did the write actually happen?

An SPI transfer finished. The caller got success. The register stayed at **72** instead of changing to **D6**.

That was the desired outcome. A successful write has two effects in this program. It updates a register and sends a UART event. Stop the event consumer, queue two writes and attempt a third. If Atlas changed the register on that third attempt, the observer would never hear about the change.

## The shortest check

Run this in the project root with Python 3.10 or newer.

```sh
python3 -IB test/adc/case.py
```

Look at the last six transfers in [the record](receipt.json). Both the event list and the transfer log start each entry with a core tick. Numbers in the table below are hexadecimal except for timestamps.

| Tick | Action | Result |
|---:|---|---|
| 435700 | Block B and write 11 to 0A | First event waits |
| 440300 | Write 72 | Second event waits |
| 444900 | Write D6 | No room for the event. No commit |
| 449500 | Enable B and read 0A | The read returns 8072. B sends 11 and 72 in order |
| 454100 | Retry D6 | B sends D6 |
| 458700 | Read 0A | The read returns 80D6 |

A's [138 instructions](A.asm) implement the transaction. Only a successful `SLOT_SEND` in the [listener](../../docs/isa.md#listener) can change a slot. The [state port](../../src/state_port.v) checks room for B and commits both effects on the same rising edge. When chip select goes high early, the listener cancels execution. The next falling edge starts a fresh transaction.

## What the driver does

I ran the register routines from [Analog Devices no-OS](driver.md) against the RTL and functional gate simulations. The platform adapter passes the driver's SPI bytes to a [wire model](case.py). Each read blocks until the simulation returns its sampled MISO bytes. The upstream code builds commands and write CRCs and checks the returned CRC. Python chooses which call to make, injects faults on the link and checks the register value independently. On a cut write the adapter fills the missing return bits high. Only readback can establish which writes reached the device.

The test includes 57 transfers per run. It cuts writes at bit 13 and just before the last CRC bit, flips a CRC bit and sends a wrong upper byte with a **valid** CRC. After each, a read must recover the old value without reset. Four damaged read replies must produce CRC errors at the client. A fresh read follows each one.

This is a **register subset** of the AD7124 wire protocol. Addresses 09 and 0A take two bytes, 29 and 2A take three. The programs model a configuration with fixed upper bytes 80 or 8000 and one writable low byte per address. The test uses SPI mode 3 at 600 kHz with a 60 MHz core. UI3 is chip select, UI4 is SCLK, UIO0 is MOSI and UO1 is a dedicated MISO parked high. Transfers have no interbyte gaps. It does not implement ADC conversion, power-up defaults, arbitrary upper bits or a shared tri-state MISO.

## A write that fooled the CRC

I first tested every single-bit change in four writes. All 144 changes were rejected. Trying different values exposed a hole in that test.

Take a long write whose first four bytes are `29 80 00 8C`. Change one address bit on the wire. The listener now sees `09 80 00 8C`. Those four bytes alone are a valid short write of 8000. The last byte of the real frame is still coming. The [first program](A-first.asm) committed early and overwrote the wrong slot. The same problem occurs for `2A 80 00 31` becoming `0A 80 00 31`.

The [current program](A.asm) checks SCLK before committing. With continuous 50-tick half-cycles, another byte would already have pulled SCLK low. Both altered writes now leave the short register untouched and produce no UART event. A correct transfer keeps chip select low for 70 ticks after the last rising edge. At this cadence the first successful release moved from tick 11 to tick 54 after that edge. A longer gap before a trailing byte could fool this check. Keep the specified cadence.

## Change another lane

In one run the host spends 32,928 clocks installing a [stuffed NRZI responder](../round/7.asm) on F. In the other it waits. The same seven SPI transfers fall inside that interval, including a truncated write and the read that follows it. A handles SPI and B forwards successful writes at 2.5 Mbaud. C, D and E run the [I²C, Manchester and pulse-width jobs](../round/README.md#one-boot-at-60-mhz) once per SPI exchange. Only the replacement run exercises the eight new F jobs.

The two runs agree on all 19 A–E output and enable bits for 463,888 clocks. Each checks all 23 nonserial outputs per tick against its own predictions and checks serial receipts. SPI response bits change three clocks after SCLK falls. With the event consumer ready, the first UART start is 59 clocks after the final write clock rises.

## Reproduce

Follow the [IHP setup](../../examples/extensions/README.md#fresh-simulations). Python is the default client. Set VENDOR to the flat directory containing the seven [pinned source files](driver.md#build-from-a-local-checkout) to run the outside client. Omit the last two arguments of the second command to use Python.

```sh
work=$(mktemp -d)
python3 -IB test/adc/case.py --out "$work/fresh" --kit "$KIT" --vendor "$VENDOR"
python3 -IB test/adc/case.py --vendor "$VENDOR"
```

The last command passes the recorded responses to a newly compiled upstream driver. Only the fresh command starts HDL simulators.

## Where does a write become visible?

Run `python3 -IB test/adc/cut.py` with Verilator, make and a C++ compiler. This separate two-state RTL test builds the wrapper once with a behavioral SRAM. The [pin driver](cut.cpp) boots each program, checks the UART and reads the registers back through SPI. It uses no internal state from the simulator.

For each program, four example frames give 144 incomplete prefixes and 144 single-bit changes. All are rejected. The driver also tries chip-select release delays from 0 through 70 ticks, then tests both sides of the transition for every writable byte at all four addresses. That’s 1,024 adjacent pairs per program. Both extra-byte cases above change a short register in the first program. Neither does in the current one. The current program passes 4,376 readbacks in 27,781,372 wrapper clocks. These supplemental clocks are separate from the RTL and gate comparison.
