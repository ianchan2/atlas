# BBC Micro cassette block receiver

Lane A accepts a complete one-byte file called `A` on UI3. It checks framing, the header, and **both CRCs** before clocking the byte out. One zero-valued host push starts each attempt. No data, bit timing, or decoded symbols arrive over the host interface.

## Replay

From the repository root, review the saved trace with

```sh
python3 -IB examples/extensions/run.py fsk_rx
```

To rebuild and simulate both models, use a new output directory and the [pinned kit](../README.md#fresh-simulations).

```sh
python3 -IB examples/extensions/run.py fsk_rx --model both --out "/tmp/atlas-fsk_rx" --kit "$KIT"
```

[Assembly](A.asm) uses 132 of 256 words. [The fixture and checker](case.py) schedule 545,312 clocks including cold boot. The checker reconstructs cells by accumulating full cycles and counting transitions, verifies codewords by polynomial division, reads the serial host receipt, and samples the emitted byte independently. It checks idle pins and enables throughout and requires an injected output bit flip to fail.

## Signals and time scale

- UI3 idles high. Each bit starts on a falling edge. A zero occupies one 1200 Hz cycle and a one occupies two 2400 Hz cycles. The firmware polls for each new cell and samples at offsets 16, 48, 80 and 112 ticks. The observed patterns should be `0011` or `0101`. A slicer or equivalent digital source is required.
- At **153,600 core ticks/s**, 128 ticks per cell means 1200 baud. The functional harness runs at 60 MHz with the input compressed by 390.625×. This tests cycle ratios only. It does not demonstrate real-time audio reception at 60 MHz or electrical operation at the lower clock.
- The fixture supplies the last 36 carrier cycles, equivalent to 15 ms of a longer leader. Arm near the end of the leader. Sixteen short cycles qualify the input and the first long cycle starts sync. A full multi-second leader would exceed the 65,535-tick job limit.
- UO3 high qualifies eight rising UO1 clock edges carrying UO2 data, MSB first, ten ticks apart. The byte stays private until both CRCs pass. All UIO drivers remain released. POP returns 0 for success, 1 for unsupported format, 2 for header CRC and 3 for data CRC. A framing TEST failure sets the separate error flag with fault 2. The host drains it and clears the stopped lane with service 9.

## Wire format and checks

The [BBC Micro User Guide](https://manualzz.com/doc/4167776/acorn-microcomputer-system-user-guide) describes the cassette block fields. See also [PlayUEF's cassette encoding](https://www.dompajak.com/blog/playuef/index.html) for the 8N1 waveform. Each octet has a zero start, eight data bits LSB first, and a one stop. The nominal example is

```text
2a  41 00  00 19 ff ff  00 19 ff ff  00 00  01 00  80  00 00 00 00  aa 30  96  e3 7f
```

After sync, the header contains the NUL-terminated name, little-endian load and execution addresses, block zero, length one, last-block flag and four reserved zeros. Addresses are covered by the check and have no effect on execution. The header from the name through the reserved bytes and the payload each have a separate CRC-16, polynomial 0x1021, initial zero, MSB first, high check byte first. The lane requires a zero residue over each protected region including its check bytes.

| Input | Required behavior |
|---|---|
| Nominal | Emit 96 hex |
| 132 and 124 ticks per cell, each with ±2 ticks of deterministic crossing displacement | Emit 00 and FF respectively |
| Flip one load-address or payload bit while retaining the original checks | Suppress output and report the corresponding CRC error |
| File B with both checks correct | Suppress output and report format error |
| Delay the first rising crossing of the first payload bit of 37 hex by 16 or 17 ticks, keeping subsequent crossings fixed | Emit 37 at +16, fault at +17 |
| Force the last stop bit to zero, then clear the fault and offer a fresh block | Fault with no output, then emit 81 |

The +16 result lands exactly on a digital sample. It gives no physical setup margin. These tests bound one particular perturbation and exercise two clock offsets. They do not characterize arbitrary jitter, polarity, analog filtering, false lock, metastability or tape-speed variation. This profile handles a single short block without implementing a tape filesystem or loading executable code.

## Optional byte sweep

Run `python3 -IB examples/extensions/fsk_rx/review.py` for a separate software-only check. The [instruction model](review.py) reads the assembled A bank and uses its own crossing generator. It covers all 256 payloads at 128 ticks per cell, then again at 124 and 132 ticks with a repeating +2, −2, 0 displacement on successive crossings. A final 256 blocks each have one altered payload bit with unchanged CRC. Only the ten cases in [the decision log](capture/decision.txt) run through the paired RTL and gate harness.
