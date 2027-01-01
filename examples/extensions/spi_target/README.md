# SPI target with live mode changes

One controller can change both clock polarity and phase while the target keeps the previous register value. For instance, send `02 96`, then `06 01` in mode 0. Switch the controller to mode 1 and send `03 00`. Expect `FF 96` on the return wire.

From the project root, replay the saved pins or request fresh RTL and functional gate simulations. For a fresh run, follow the [kit setup](../README.md#fresh-simulations) and choose a new output directory.

```sh
python3 -IB examples/extensions/run.py spi_target
python3 -IB examples/extensions/run.py spi_target --model both --kit "$KIT" --out "/tmp/atlas-spi_target"
```

## Connect and program

[Lane A](A.asm) uses 123 words. Load the assembled 6AD8 image once, verify the boot echo and ACK, then arm the A/B listener with UI3 high. B stays unused. After arming, the host link stays idle. The external SPI controller supplies all 57 selections.

| Wire | Atlas pin | Function |
|---|---|---|
| CS | UI3 | Active low, one command per selection |
| SCLK | UI4 | Controller clock |
| MOSI | UIO0 | Controller data, Atlas driver off |
| MISO | UO1 | Dedicated return, actively high when idle |

Send two bytes MSB first. Slot 0 holds the data and slot 1 holds the mode. Both start at zero. A completed store survives the end of a selection. Reset or loss of chip enable ends the session.

| Controller sends | Target returns | Effect |
|---|---|---|
| `02 dd` | `FF FF` | Write data byte dd |
| `03 xx` | `FF dd` | Read data, ignore xx |
| `06 mm` | `FF FF` | Use the low two bits of mm as the next mode |
| Other command | `FF FF` | End the job without a store |

## Read the trace

The [checker](case.py) derives select intervals and clock edges from the stimulus. It reads the captured output pins on every core tick, checks the boot and arm receipts, and follows the data and mode implied by completed wire commands. Each row reports the number of sampled bits and the two bit strings in time order. Ticks start at zero.

| Mode | SCLK idle | Sample edge | Enter with | Write and read back |
|---|---|---|---|---|
| 0 | Low | Rising | 00 | 96 |
| 1 | Low | Falling | 96 | 25 |
| 2 | High | Falling | 25 | 93 |
| 3 | High | Rising | 93 | 3C |

The last selection returns to mode 0 and checks for `3C`. In each mode, separate reads check retention after a truncated write (11 through 14 bits), an invalid `82 D5`, a write with the opposite idle polarity, and a 16-bit write whose CS rises just two core clocks after the final trailing edge. That last case cancels before the store. A normal write needs CS held low while the program finishes.

The interrupted read raises CS halfway through the tenth active half-cycle, with MISO low and SCLK held active for eight more core ticks. Modes 0 and 2 have sampled ten bits. Modes 1 and 3 have sampled nine. All four must park MISO high exactly two core ticks after deselection and answer the next read. Each mode also has three checker challenges. Flip a sampled bit, move a return transition before its launch without changing the sampled bits, and delay the abort response by one clock.

## Timing limits

This fixture uses a nominal 90 MHz core, 18 core clocks per half-cycle (2.5 MHz SCLK), and 18 clocks between select and the first edge and between the final edge and normal deselect. The controller sets the first MOSI bit at select for phase 0. For phase 1 it changes MOSI two clocks after each leading edge. These distinct launch times exercise the sampling choice. MISO changes must follow their launch and settle at least three clocks before the sample.

Use one dedicated MISO connection. The return stays driven between frames. There is no bus sharing, extra-clock recovery, or guarantee that an arbitrary phase mismatch will be detected. The checks cover the stated digital schedule only. Electrical margins, asynchronous timing tolerance and maximum rate need separate measurements.
