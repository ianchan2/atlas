# Atlas

On clock **214342**, six pins change. With routed delays, the first and last changes fall 1,161 ps apart. One sends a UART start bit. One releases an I²C clock. Another carries the first bit of a reply that depends on the SPI command we just received.

What happens if we break the UART request?

![Three eight-microsecond windows from the same gate simulation. A bad stop bit removes B’s edge. A new command removes A’s edge.](docs/simultaneous.svg)

Read down the middle of each window. In the second window the UART lane stays silent. Its five neighbors keep their deadlines. The host reads the fault and clears the stopped lane. In the last window we restore the UART input and change one SPI bit instead.

Atlas is a programmable I/O engine for Tiny Tapeout. Six lanes each have 256 instruction words, their own queues and a direct path to the pins. The host can replace one program while the others run. All three windows above use **the same program image**.

## Try it

Run the experiment from the repository root with Python 3.10 or newer. It uses only the standard library.

```sh
python3 -IB examples/extensions/run.py mixed
```

This checks 360,000 saved clocks. Find `windows` in the output. The lanes that change at the center of each window are `ABCDEF`, `ACDEF` and `BCDEF` in the first three trials.

## Change what one wire means

Run `python3 -IB examples/extensions/run.py switch`. B answers a UART byte on UIO4. Damage a load and it still speaks UART. Install 31 different instructions and the same pin becomes a bidirectional Joybus ID line. Roll back the change and the UART reply returns without rebooting.

[Compare each host operation with an idle control](examples/extensions/switch/README.md). During each 32,928-clock comparison, five other lanes handle SPI, I²C, quadrature, Manchester and MDIO. Their pin data and enables match on every sampled clock. In the final transfer a single management frame rolls back B while all five lanes change pins.

## Read memory during an update

Write two bytes, then delay STOP on a different write until the target times out. While the host transfers a new UART program to B, ask F to read the page with a repeated START.

```sh
python3 -IB examples/extensions/run.py live_memory
```

![Lane F returns AD 36 both with the host quiet and during B's program change. The 512-byte echo overlaps both data bytes and STOP.](docs/live.svg)

Both traces show SDA on the same time scale. The green bytes come from F. The host bar applies to the live read only.

F returns the old page, `AD 36`. During all 32,928 clocks of the update the other pins, including every bidirectional enable, match a quiet-host run. A, C, D and E each send 16 pulses. B sends `53` before the update and `AC` afterwards for the same request. See [the clock-by-clock comparison](examples/extensions/live_memory/README.md) and [what happens when the host cannot keep up](examples/extensions/recovery/README.md).

## Change the program

Give lane F a byte. It sends the byte back. What if we replace one instruction while the other lanes are busy?

```sh
python3 -IB replay.py
```

This assembles both versions, checks the recorded gate output against the RTL capture digest and compares all five unaffected lanes.

```text
Loaded two images. Checked 325,966 sampled clocks.
F returned 0x96 before the change and 0x69 after it.
A-E matched the control for 41,000 clocks, including 32,922 during the update.
Rejected 5 deliberate errors.
```

Open [Atlas.html](Atlas.html#interactive) locally after extracting the repository. **Interactive** lets you step through the program, zoom into the placed design and inspect individual transitions in the saved simulations. Keep the `guide` folder next to the HTML file for the full-resolution GDS view. The whole guide works offline.

## Read on

- [Six at once](docs/experiment.md) follows the experiment above, including a memory readback during a program change.
- [A new protocol](docs/challenge.md) asks how far a programmer can get with the chip frozen.
- [How it works](docs/guide.md) follows an edge into the machine. [Write your first program](docs/pulse.md) or [browse the examples](docs/catalogue.md).
- [More protocols](docs/protocols.md) covers arbitration, a USB descriptor read and a four-lane Ethernet reply.
- [Verification](docs/verification.md), [physical results](docs/physical.md), [design history](docs/history.md) and [AI disclosure](docs/method.md) describe the evidence and its limits.

The [routed propagation experiment](timed/README.md) resolves six changes on clock 214342 over 1,161 ps. The captures come from digital simulation. The 90 MHz timing result comes from the routed design. No fabricated chip has been measured.
