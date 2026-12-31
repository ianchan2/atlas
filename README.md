# Atlas

Atlas is a six-lane programmable I/O engine for Tiny Tapeout. Each lane runs a program of up to 256 words. The host can replace one program while the other five keep running.

Suppose six ports are due to change their outputs on the same clock. If a framing error cancels the UART reply, what happens to the other five?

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

In the [routed delay model](timed/README.md), the six transitions at tick 214342 span 1,161 ps. Static timing analysis gives the 90 MHz result. All measurements here come from digital models. No fabricated chip was tested.

## Check the result

Run this command from the project root with Python 3.10 or later. It decodes the saved gate capture using only the standard library.

```sh
python3 -IB examples/extensions/run.py mixed
```

Look for `mixed saved 360000`. Under `windows`, the `lanes` entries for `control`, `bad_stop` and `one_bit` should be `ABCDEF`, `ACDEF` and `BCDEF`.

For a test that changes the program itself, run `python3 -IB examples/extensions/run.py switch`. The host first sends a damaged replacement. B continues to answer UART requests. A valid 31-instruction program turns the same pin into a Joybus responder. The host then switches back to UART without rebooting. In the [routed comparison](examples/extensions/switch/README.md), all 218 nonserial transitions match the host-idle run to the picosecond in each of the three cases.

## Further reading

- [Write a first program](docs/pulse.md) or [follow a byte through a lane](docs/guide.md).
- [Recover a drifting clock](examples/extensions/ether_sync/README.md), [retry a USB transfer](examples/extensions/usb_ep0/README.md) or [relay an FSI tag](examples/extensions/fsi/README.md).
- [Browse the catalogue](docs/catalogue.md) and [compare protocol exchanges](docs/protocols.md).
- [Reproduce the checks](docs/verification.md), [inspect the layout](docs/physical.md) or [rebuild it from source](docs/hardening.md).

[Design history](docs/history.md) · [Development and review](docs/method.md) · [Credits](docs/credits.md) · [Notice](NOTICE) · [License](LICENSE)
