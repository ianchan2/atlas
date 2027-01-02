# Independent decoding of three neighboring buses

Three unmodified [libsigrokdecode decoders](https://github.com/sigrokproject/libsigrokdecode/tree/71f451443029322d57376214c330b518efd84f88/decoders) read the entire 714,400-sample `live` round at 60 MHz. All **384 request/reply pairs** matched the expected bytes, framing and packet start times. Each bus carried 64 exchanges during bank loads and 64 alongside F transactions.

| Bus | Decoder channels in order | Observations |
| --- | --- | --- |
| SPI mode 3 | UI4 clock, UO1 MISO, UIO0 MOSI, UI3 active-low select | 128 transfers of two bytes each. First byte carries the command on MOSI and FF on MISO. Second carries FF on MOSI and command XOR A5 on MISO. |
| UART 1 Mbaud 8N1 | UIO4 RX, UO4 TX | 256 valid frames with start and stop bits. Each reply increments the request modulo 256, including FF to 00. |
| I²C 400 kHz | UIO7 SCL, UIO6 SDA | 128 reads, alternating 7-bit addresses 48 and 49 hex. Each has START, address read, target ACK, data 58 or 5A hex respectively, controller NACK and STOP. |

The [Python host](decoder.py) checks the four source digests before executing any supplied code. It resolves bidirectional pins from stimulus, output enables and output latches as in [the testbench](../pins.sv). It supplies channel changes and timed samples to each decoder, without cutting out windows. A separate comparison uses the fixed [schedule](case.py) and [service contracts](services.py). It checks the complete sequence of decoded packets, excluding idle reports and bit annotations, and rejects decoder warnings, missing or extra packets and clock edge count mismatches.

[Results](results.json) include the input file digests, event counts and SHA-256 of each normalized packet stream. Each stream uses compact JSON arrays in emission order, beginning each event with its zero-based start tick and type. The checker also repeats each decode with two separate in-memory faults in exchange one. Flipping one reply cell changed SPI F6 to 76, UART 00 to 01 and I²C 58 to D8 hex. Removing a clock from SPI, forcing a low UART stop bit and suppressing the I²C address ACK were also detected. The receipt gives the first conflicting event for each fault.

## Reproduce offline

Use Python 3.10 or newer from the project root. Set `PD` to the `decoders` directory from commit `71f451443029322d57376214c330b518efd84f88` of the upstream project linked above, or a separate directory containing only these reviewed files with the same relative paths.

```text
common/srdhelper/mod.py
spi/pd.py
uart/pd.py
i2c/pd.py
```

Set `TRACE` to a directory with the matching `stim.txt` and `out.hex` from the live round. For a [fresh simulation](../../examples/extensions/README.md#fresh-simulations), use the following commands with the IHP kit. The host falls back to `rtl/out.hex` when there is no top-level `out.hex`.

```sh
OUT="$(mktemp -d)/round"
python3 -IB test/round/case.py --kit "$KIT" --out "$OUT"
TRACE="$OUT/live"
python3 -IB test/round/decoder.py "$PD" "$TRACE" | cmp - test/round/results.json
```

The decoder code stays external. The Python host implements only the callbacks used here. This is a passive digital replay of the three indicated buses. The project generated the stimulus and defined the expected responses. No external decoder drove a live peer, and the check makes no claim about the other lanes, electrical margins or general protocol compliance.
