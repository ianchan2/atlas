# Read the pins

Open [Interactive](../Atlas.html#signals) in the local guide. Choose **Protocols** to step through a saved transaction. The plots come from the same sampled bytes used by the checkers. A transition shows the first sample at the new level.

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

From the repository root, write a small VCD. Open it in [GTKWave](https://gtkwave.github.io/gtkwave/). The exporter uses Python’s standard library. It refuses to overwrite a file.

```sh
python3 -IB wave.py peers peers.vcd --start 299408 --stop 299430
gtkwave peers.vcd
```

Add `ui7` and `uo6`. The first rises at 77,777 ps and the second falls at 111,111 ps. That is three 90 MHz clock intervals, rounded at the endpoints.

| Capture | First sample | Stop before | Look for |
|---|---:|---:|---|
| mixed | 213982 | 214703 | Six transitions 360 clocks into the window. |
| ibus | 1319136 | 1379900 | The first assertion of `oe0` at 463.2 µs. Decode `pad0` as 8N1 at 115,200 bit/s. |
| usb_ls | 197300 | 203640 | One assertion of the response enable on `uo3`. |
| spi_target | 197210 | 231840 | 57 selections on active-low `ui3`. |

```sh
python3 -IB wave.py mixed six.vcd --start 213982 --stop 214703
python3 -IB wave.py ibus sensor.vcd --start 1319136 --stop 1379900
```

Time starts at the first sample of each exported interval. The files record pin levels once per clock. A high `external` bit lets the ideal pulled-up line rise. The `drive` bit contributes only while `oe` is asserted. Inspect `pad` for the resulting digital level. These samples cannot show an analog rise or a glitch between clocks.
