# Atlas

Atlas is a programmable I/O engine for Tiny Tapeout. Six lanes can respond on the same clock, each running a different program.

## Overview

The host loads a program of up to 256 words per lane. It can [replace the program on a paused, unlinked lane](docs/host.md#replacing-one-program) while the other five keep running.

[Download the ZIP](https://github.com/ianchan2/atlas/archive/refs/heads/main.zip), extract it and open **Atlas.html** in a browser. The guide runs offline.

## Capabilities

These [six programs](examples/extensions/mixed/six.asm) run SPI, UART, I²C, quadrature decoding, Manchester transmission and MDIO concurrently.

### Six at once

In the [90 MHz functional gate simulation](docs/experiment.md), all six output changes fall on [tick **214342**](Atlas.html#signals). Repeat the test with a bad stop bit and the UART stays silent. The other five lanes [match the control](docs/experiment.md#take-one-away) for **22,672 clocks**, including their output enables.

![All six pins change in the first trial. B stays high in the second and A stays high in the third.](docs/simultaneous.svg)

### Change one lane

Lane B [switches protocols on the same pin](examples/extensions/switch/README.md). It rejects a damaged update and keeps answering UART requests. A valid 31-word program turns it into a Joybus ID responder. The host then restores UART without rebooting.

### Try a new protocol

The [FlySky iBus temperature sensor](docs/challenge.md) was chosen after the hardware was frozen. The 111-word program and its timing predictions were fixed before the 15 test polls were revealed. In simulation the sensor answered seven and correctly ignored the other eight. When a second lane sent 390 UART frames, every sensor output edge stayed on the same clock.

The [Delta exercise](test/delta/README.md) changes the job on F while five UARTs run. The programmer saw the rules for a contact bank but none of its 20 requests. A 29-word replacement sent nine changes, suppressed four repeats and rejected seven bad strobes. All 19 neighboring output and enable bits matched the control for 311,491 clocks.

Try it from the extracted folder with Python 3.10 or later. The first command checks recordings from one boot with rejection, replacement and rollback. The second checks the contact bank against an idle control and an earlier host read.

```sh
python3 -IB examples/extensions/run.py switch
python3 -IB test/delta/case.py
```

To change the program yourself, [edit the SPI clock and bit order](docs/peripherals.md#edit-an-spi-controller), assemble the image and load it into an RTL simulation with Icarus. Then try the [thermocouple reader](test/max31855/README.md). Changing one instruction can preserve every returned byte while raising a false alarm.

## Architecture

Each lane has its own sequencer and a 512 × 16 SRAM. One half holds the active program. The host can write a replacement into the other half without taking a fetch cycle from another lane. [Follow a byte through lane F](docs/guide.md) or [step through the data path](Atlas.html#interactive).

## Design process

I started with [three lanes](docs/history.md#three-lanes-then-six) and 192 words of program storage. An early six-lane version had only 176 words in total. I [gave each lane its own SRAM](docs/method.md#testing-the-design) to make room for six full-length programs. A taken branch now costs [one refill clock](docs/history.md#the-next-address-matters).

After routing, one data path needed less delay and thirteen inputs needed more. The [timing repair](docs/physical.md#a-route-that-missed-timing) added 19 cells without moving any of the 34,476 already in the [layout](Atlas.html#placement).

## Verification

A pull-up can hide the moment a lane releases a pin. I [checked the output enables](docs/verification.md) alongside the pin levels. All results come from digital models. No fabricated chip was tested. The [90 MHz timing result](docs/physical.md#at-90-mhz) applies to the block.

### Compare the three traces

In [Interactive → Protocols](Atlas.html#signals), find **Six lanes** in the **Capture** menu. Select a trace and press **−1** and **+1** to step across the marked clock. The programs are identical in all three trials.

| Capture | Tick | What changes at the marker |
|---|---:|---|
| Six edges | 214342 | All six pins change. B starts a UART reply by pulling PAD4 low. |
| A bad stop bit | 237686 | After a bad stop bit, B suppresses its reply. PAD4 stays high. |
| Change one bit | 261606 | B replies normally. A different SPI command changes the first reply bit on A, so UO1 stays high. |

The [routed delay model](timed/README.md) puts 1,161 ps between the first and last transitions at tick 214342.

### Check the result

From the project root, check the saved functional and routed results with Python 3.10 or later.

```sh
python3 -IB examples/extensions/run.py mixed
python3 -IB examples/extensions/run.py switch
python3 -IB timed/extend.py switch --saved
```

- **Six lanes.** Look for `mixed saved 360000`. Under `windows`, the `lanes` entries for `control`, `bad_stop` and `one_bit` should be `ABCDEF`, `ACDEF` and `BCDEF`.
- **Protocol switch.** The second command checks 568,544 clocks of functional gate simulation. The third checks [routed delays](timed/README.md#did-the-edges-move) and prints `switch PASS 5576 transitions`. During rejection, installation and rollback, all 218 nonserial transitions in each window match the quiet run to the picosecond.

The [isolation proof](test/isolation/README.md) covers each unlinked target on all eight pin maps. It assumes matching peer state, inputs and memory responses. The received address matters. A [two-bit error](test/isolation/README.md#a-reachable-check) can preserve parity and pause A instead.

Run `python3 -IB ci/verify.py --replay` in a clean checkout for the [full replay](docs/verification.md). [Read the pins](docs/inspection.md) or [compare response times](Atlas.html#trace).

For a fresh check of instruction timing, [compare a queued lane with a Python model](test/lockstep/README.md) on every clock. The [verification guide](docs/verification.md#choose-a-check) distinguishes saved observations, new simulations and formal proofs.

The [hosted rebuild of f019a125](docs/hardening.md#hosted-rebuild-result) reproduced the layout from RTL and passed all ten Tiny Tapeout checks. The remaining Magic markers lie inside the SRAMs.

## Programming

[Write a five-word program](docs/pulse.md) to generate a 100 ns pulse, then try [UART, SPI and I²C](docs/peripherals.md) or [build a USB token](docs/usb.md). With Icarus Verilog you can [edit an SPI controller and check its pins](docs/peripherals.md#edit-an-spi-controller). Use a separate copy for exercises. The inventory check rejects extra files.

### Further reading

[Compare protocol exchanges](docs/protocols.md), [recover a drifting clock](examples/extensions/ether_sync/README.md), [enumerate a USB device](examples/extensions/usb_enum/README.md) or [relay an FSI tag](examples/extensions/fsi/README.md). The [catalogue](docs/catalogue.md) includes more firmware examples.

## Reference

[Pin map and assembly](docs/lanes.md) · [Instruction set](docs/isa.md) · [Host interface](docs/host.md) · [Layout inputs](docs/hardening.md)

[Credits](docs/credits.md) · [Notice](NOTICE) · [License](LICENSE)
