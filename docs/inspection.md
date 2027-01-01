# Read the pins

Open [Interactive](../Atlas.html#signals) in the local guide. Choose **Protocols** to step through a saved transaction. Each view uses the same sampled bytes as the checkers. A transition shows the first sample at the new level.

From a trusted checkout, run `node ci/viewer.js` with Node 18 or newer to compare the displayed output and enable bits with stored wrapper samples. The test exercises all 44 selections, steps across each marker and injects a one-clock error. It uses simulated controls and leaves browser layout untested.

## Compare two captures

Choose these views in the **Capture** menu. Ticks are zero-based within each experiment. Click a sample to center the zoom on it. **Reset** returns to the original window.

| Experiment | Views | What to check |
|---|---|---|
| [Change B](../examples/extensions/switch/README.md) | After a bad tag → One wire, two owners → Back to UART | EXT4 is the external pull-up level or console drive. OE4 is the target enable. See both change ownership on the middle read. |
| [EEPROM](../examples/extensions/eeprom/README.md) | Five ACKs, late STOP → Read after timeout | Count five OE5 pulses. SCL rises at 266,625 but SDA stays low until 268,125. On the next read, sample PAD5 from 287,976 on SCL rises. Read eight bits then skip the ninth. The volatile page still gives `AD 36 AD` in hex. |
| [USB IN](../examples/extensions/usb_enum/README.md) | Already configured → Lost report ACK → Same report again → One address bit → Retry DATA0 | Compare OE5 in the second and third views. The same packet returns. UO6 stays high on the wrong address and goes low again on the retry. |
| [Sign](../examples/extensions/curtain/README.md) | Withdraw permission → Cut the reply | OE4 stays high after grant falls. The console reads zero at tick 202,315 but ends the request before completing the reply. |
| [USB OUT](../examples/extensions/usb_retry/README.md) | First delivery → Retry after lost ACK → Damaged retry | UO3 rises at 202,280 and 209,203 for 1,140 clocks each time. At 216,089 it stays low. The peer repeats DATA0 as if it missed an ACK. The first two USB replies look alike, but the [host replies](host.md#reading-a-frame) on UO0 carry different results. |
| [Retry ledger](../examples/extensions/ledger/README.md) | Discarded reply → Slower retry → Damaged checksum | Step across 480,346 and 485,026. OE0 rises and PAD0 falls while OE4 and OE2 are already high. At 489,598 only B and D drive. OE0 stays low and PAD0 stays high. |
| [Recovery](../examples/extensions/recovery/README.md) | Ninth event → Drain the backlog | At 414,914 only B responds. A can still act later. At 436,160 it starts nine queued pulses while both inputs stay high. Three of the twenty events were lost on A in this test. |
| [Live I²C](../examples/extensions/live_memory/README.md) | Quiet read → Read during update | F pulls SDA low at 233,506 and 268,162. Both edges occur 17,315 clocks into their trial. Look just left of the marker for B’s echo on UO0 in the second view. The checker compares all 23 nonserial output bits over both 32,928-clock trials. |

To see why the USB retry matters, select the UO0 transitions at the right end of each good response and zoom in. Sample the first 18-bit UO0 reply every four clocks starting at **203,670** or **210,593**. Start the next reply 96 clocks later. Bits 8–1 of each reply give one byte. Treat the two bytes together as one record. The first contains `5A 01`, the retry `00 81`. The high bit in `81` tells the application to ignore the padding byte. The firmware uses the packet toggle to identify retries and cannot tell whether the payload was identical.

## One small edit

The [old](../examples/before.asm) and [new](../examples/after.asm) programs give F the same input, `96` in hexadecimal. Change one operand.

```diff
 X_PAYLOAD
-XORI 0
+XORI 255
 RX_X
 TX_X
```

![The C response is three clocks after its input with or without the update](first.svg)

F returns `69` after the change. In [Timing](inspect.html), select C and then **Later inputs**. Moving its input by 21 clocks moves its output by 21 clocks. Replacing F leaves the delay alone.

## Use a waveform viewer

From the repository root, write a small VCD outside the checkout. Open it in [GTKWave](https://gtkwave.github.io/gtkwave/). The exporter uses Python’s standard library. It refuses to overwrite a file. The viewer uses `--temp` to create a fresh directory and print the full output path on every run.

```sh
waves=$(mktemp -d)
python3 -IB wave.py peers "$waves/peers.vcd" --start 299408 --stop 299430
gtkwave "$waves/peers.vcd"
```

Add `ui7` and `uo6`. The first rises at 77,777 ps and the second falls at 111,111 ps. That is three 90 MHz clock intervals, rounded at the endpoints.

| Capture | First sample | Stop before | Look for |
|---|---:|---:|---|
| mixed | 213982 | 214703 | Six transitions 360 clocks into the window. |
| ibus | 1319136 | 1379900 | The first assertion of `oe0` at 463.2 µs. Decode `pad0` as 8N1 at 115,200 bit/s. |
| usb_ls | 197300 | 203640 | One assertion of the response enable on `uo3`. |
| spi_target | 197210 | 231840 | 57 selections on active-low `ui3`. |

```sh
python3 -IB wave.py mixed "$waves/six.vcd" --start 213982 --stop 214703
python3 -IB wave.py ibus "$waves/sensor.vcd" --start 1319136 --stop 1379900
```

Time starts at the first sample of each exported interval. The files record pin levels once per clock. A high `external` bit lets the ideal pulled-up line rise. The `drive` bit contributes only while `oe` is asserted. Inspect `pad` for the resulting digital level. These samples cannot show an analog rise or a glitch between clocks.
