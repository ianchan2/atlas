# Atlas

Atlas is a programmable I/O engine for Tiny Tapeout. Six lanes share a clock. Each has its own memory and runs a program of up to 256 words. The host can [replace the program on a paused, unlinked lane](docs/host.md#replacing-one-program) while the other five keep running.

Could Atlas emulate a [FlySky iBus temperature sensor](docs/challenge.md)? The task was chosen after the hardware was frozen. The 111-word program answered seven of fifteen previously unseen polls in simulation and correctly ignored the other eight. When a second lane sent 390 UART frames, every sensor output edge stayed on the same clock.

## Six at once

Six ports are due to change their outputs on the same clock. A UART framing error cancels one reply. What happens to the other five?

In the [90 MHz gate simulation](docs/experiment.md), all six pins change at tick **214342**. Repeat the test with a bad stop bit and the UART stays silent. The other five lanes [match the control](docs/experiment.md#take-one-away) for **22,672 clocks**, including their output enables.

![All six pins change in the first trial. B stays high in the second and A stays high in the third.](docs/simultaneous.svg)

## Compare the three traces

[Download the ZIP](https://github.com/ianchan2/jane-street-asic/archive/refs/heads/ci/atlas-hosted-rebuild.zip), extract it and open **Atlas.html** in a browser. The guide runs offline.

In [Interactive → Protocols](Atlas.html#signals), find **Six lanes** in the **Capture** menu. Select a trace and press **−1** and **+1** to step across the marked clock. The programs are identical in all three trials.

| Capture | Tick | What changes at the marker |
|---|---:|---|
| Six edges | 214342 | All six pins change. B starts a UART reply by pulling PAD4 low. |
| A bad stop bit | 237686 | B detects a framing error. PAD4 stays high. |
| Change one bit | 261606 | B replies normally. A different SPI command changes the first reply bit on A, so UO1 stays high. |

The [routed delay model](timed/README.md) puts 1,161 ps between the first and last transitions. The [90 MHz timing result](docs/physical.md#at-90-mhz) applies to the block. All results come from digital models. No fabricated chip was tested.

## Check the result

From the project root, decode the saved gate capture with Python 3.10 or later.

```sh
python3 -IB examples/extensions/run.py mixed
```

Look for `mixed saved 360000`. Under `windows`, the `lanes` entries for `control`, `bad_stop` and `one_bit` should be `ABCDEF`, `ACDEF` and `BCDEF`.

To [change protocols on the same pin](examples/extensions/switch/README.md), run `python3 -IB examples/extensions/run.py switch`. B rejects a damaged update and continues answering UART requests. A valid 31-word program turns B into a Joybus ID responder. The host then restores UART without rebooting. In the [routed comparison](timed/README.md), all 218 nonserial transitions in each case match the quiet run to the picosecond.

Run `python3 -IB ci/verify.py --replay` in a clean checkout. Use a separate copy for exercises. The inventory check rejects extra files.

The [hosted rebuild of f019a125](docs/hardening.md#hosted-rebuild-result) reproduced the layout from RTL and passed all ten Tiny Tapeout checks. The remaining Magic markers lie inside the SRAMs.

## Further reading

- [Follow a byte through a lane](docs/guide.md) or try [UART, SPI and I²C](docs/peripherals.md).
- [Write a first program](docs/pulse.md), [assemble it](docs/lanes.md#assembly) or look up an [instruction](docs/isa.md).
- [Recover a drifting clock](examples/extensions/ether_sync/README.md), [retry a USB transfer](examples/extensions/usb_ep0/README.md) or [relay an FSI tag](examples/extensions/fsi/README.md).
- [Browse the catalogue](docs/catalogue.md) and [compare protocol exchanges](docs/protocols.md).
- [Check the results](docs/verification.md), [inspect the layout](docs/physical.md) or [rebuild it from source](docs/hardening.md).

[Design history](docs/history.md) · [Development and review](docs/method.md) · [Credits](docs/credits.md) · [Notice](NOTICE) · [License](LICENSE)
