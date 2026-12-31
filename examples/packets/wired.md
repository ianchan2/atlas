# Five interactive instrument links

These are digital fixtures. Each example has at least one pair with identical queued bytes and different external inputs that change both the output trace and host result. A scripted peer only delivers its scheduled input. The decoder receives just the output pins.

| Fixture and primary source | Trials | Lane A words | What changes on the wire |
|---|---:|---:|---|
| [Infineon SPC, §§6.1–6.4 and Fig. 12](https://www.infineon.com/assets/row/public/documents/30/49/infineon-tle4998c8d-datasheet-en.pdf#page=14) | 4 | 105 | Master pulse width selects ID 0–3. The status and three Hall nibbles feed a lane-generated CRC, including status. An independent B program counts the five fields from OUT after sync. |
| [MAX6575L, Fig. 1 and Table 1](https://www.analog.com/media/en/technical-documentation/data-sheets/MAX6575-MAX6575L.pdf#page=4) | 3 | 53 | Four different timeout multipliers share a trigger. The host gets four little-endian falling timestamps. The decoder independently checks each interval against pulse width on the inverted CLK monitor. |
| [AD7780, Tables 3 and 9](https://www.analog.com/media/en/technical-documentation/data-sheets/ad7780.pdf#page=13) | 4 | 51 | Conversion ready starts the clock. The lane mirrors all 32 bits on CLK. A range error or bad status pattern suppresses the AUX valid pulse while preserving the raw word. |
| [CC1101, §§10–10.3 and p. 92](https://www.ti.com/lit/ds/symlink/cc1101.pdf#page=29) | 4 | 62 | SO gates each CSn access. A 150 µs wake delay shifts the first clock. A foreign part number prevents the VERSION read. This is the wired, read-only identity interface. No radio packet generation or modulation occurs here. |
| [SCA3300-D01, §§5.1–5.2](https://www.murata.com/-/media/webrenewal/products/sensor/pdf/datasheet/datasheet_sca3300-d01.ashx?la=en#page=21) | 5 | 246 | X or Y is returned during the Z request. A bad CRC, error status or mismatched echo suppresses WHOAMI, which would drain Z. The host must validate the final Z response. |

SPC models one selectable responder, 12 clocks per unit and 6 µs of input delay. The B listener assumes the nominal unit. The pin decoder checks the CRC by polynomial division. MAX6575L inputs are integer kelvin values from 253 to 360, with four ticks of fixed timestamp latency. Skipped reads in the two SPI examples leave FF placeholders. These are host conventions, with no extra bus traffic.

## Replay

From the repository root, set `CARD=examples/packets/wired.py` and choose a fresh scratch directory for `$OUTPUT`.

```sh
python3 -B breadth/firmware.py "$CARD"
python3 -B breadth/wires.py build "$OUTPUT" "$CARD"
```

The model rejected all 20 declared sample flips. Packing built five images spanning 1,142,261 clocks including host traffic. Separate model checks rejected 20 whole-symbol changes, covering a moved SPC end pulse, shifted temperature reply, changed ADC flag and complete altered command bits. All eight SPC width endpoints passed and the eight adjacent out-of-range widths faulted. The listener recovered all four responses at three launch offsets and timed out on missing peers. These checks exclude RTL, gate simulation and physical interfaces.
