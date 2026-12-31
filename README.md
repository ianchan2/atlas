# Atlas

Atlas is a six-lane programmable I/O engine for Tiny Tapeout. The host can replace one lane’s 256-word program while the other five run.

[Download the ZIP](https://github.com/ianchan2/jane-street-asic/archive/refs/heads/main.zip), extract it and open **Atlas.html** in a browser. Choose **Interactive → Protocols**. No server or installation needed.

If the UART sees a bad stop bit, do the other five lanes still switch on time?

We scheduled six pin changes for tick **214342** in a 90 MHz gate simulation. We kept the programs fixed and changed one input at a time.

![At the center of each window, all six pins change, then all except B, then all except A.](docs/simultaneous.svg)

## Follow one edge in 90 seconds

Open [the pin viewer](Atlas.html#signals). Choose each trial below from **Capture** under **Six lanes**. Press **−1** then **+1** to cross the marker.

| Capture | Tick | What changes at the marker |
|---|---:|---|
| Six edges | 214342 | All six rows change. B starts a UART reply by pulling PAD4 low. |
| A bad stop bit | 237686 | PAD4 stays high. The other five rows still change. |
| Change one bit | 261606 | B replies again. A new SPI command changes the first reply bit, so UO1 stays high. |

In each altered trial, the other five lanes [match the control](docs/experiment.md#take-one-away) for **22,672 clocks**, including their output enables.

## Check a result

This command decodes a saved gate capture. Run it from the project root with Python 3.10+ and its standard library.

```sh
python3 -IB examples/extensions/run.py mixed
```

Expect `mixed saved 360000`. Under `windows`, check `lanes` for `control` (`ABCDEF`), `bad_stop` (`ACDEF`) and `one_bit` (`BCDEF`).

Now try `python3 -IB examples/extensions/run.py switch`. A damaged replacement leaves B speaking UART. Install 31 instructions and the same wire answers a Joybus request. Roll back without rebooting. [Check all five neighbors](examples/extensions/switch/README.md) while the host changes B. In each comparison, all 218 nonserial transitions also match their quiet control down to the picosecond in the typical delay model.

## Where to look next

- [Write your first program](docs/pulse.md) or follow [a signal through a lane](docs/guide.md).
- [Change the receive clock](examples/extensions/ether_sync/README.md), [lose two USB acknowledgements](examples/extensions/usb_ep0/README.md) or [try a blind programming exercise](examples/extensions/fsi/README.md).
- [Browse the catalogue](docs/catalogue.md) and [compare full exchanges](docs/protocols.md).
- [Verify a claim](docs/verification.md), inspect [physical results](docs/physical.md) or [repeat the layout work](docs/hardening.md).

In the [routed delay model](timed/README.md), the six edges at tick 214342 span 1,161 ps. The 90 MHz timing result comes from extracted static analysis. All experiments are digital. No fabricated chip was tested.

[Design history](docs/history.md) · [AI disclosure](docs/method.md) · [Credits](docs/credits.md) · [Notice](NOTICE) · [License](LICENSE)
