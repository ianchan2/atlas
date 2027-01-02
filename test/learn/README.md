# Turn an I²C recording into a target

Two different expanders answered at **0x20** in the recordings. In one, command `01` returned `00`. In the other, command `12` returned `00 ff`. One 243-word program on lane F handles both, along with nine more requests. It listens to the controller, matches the address and command, acknowledges each matching byte and clocks out the selected answer. A new host payload can change every reply byte without changing the program.

## Try it

Run from the repository root with Python 3.10 or newer. The [replay](case.py) and [compiler](compiler.py) use the standard library.

```sh
python3 -IB test/learn/case.py
work=$(mktemp -d)
python3 -IB test/learn/compiler.py --reply 20 12 cafe --image "$work/boot.bin" > "$work/read.asm"
python3 -IB tools/atlas_asm.py "$work/read.asm" --check "$work/boot.bin"
```

The compiler prints its request table and queue bytes to stderr. Without file arguments it reads the [saved analyzer excerpts](windows.json). Give it one or more local sigrok sessions to build a new table. Use hex throughout, with `-` for a direct read.

```sh
python3 -IB test/learn/compiler.py "$DUMPS/i2c/rohm_bh1750/bh1750_h2resolutionmode.sr" \
    --reply 23 - 0029 > "$work/light.asm"
```

[Boot](../../docs/host.md#cold-boot) the image. Use pull-ups on **UIO3 (SCL)** and **UIO5 (SDA)** and the default pin map. Arm one transaction by pushing eight bytes on F before START. Eight zeros request the learned defaults. The first example above queues `00 00 00 00 00 00 ca 01` so that `00 ff` becomes `ca fe`. Each byte is XORed with the corresponding mask. Masks line up with the **right edge of the full template**, even when the controller ends a read early. The same pending mask applies whichever request arrives.

After STOP, pop all eight results. They contain the bytes sent in those same slots, with zeros in unused slots. A refused request yields eight `ff` bytes. This marker can coincide with a full-length all-ones answer, so check ACK on the bus. A fault yields one error record and stops the lane. See [recovery](../../docs/host.md#services-and-faults). Re-arm before the next START.

## What the compiler learned

The [extractor](capture.py) selects the first direct read and the first combined read per file. A combined transaction consists of a write address, one or two command bytes, repeated START and the matching read address. Both forms end with one to eight returned bytes and STOP. Commands and addresses must be acknowledged. Data must be acknowledged except for the last byte, which must be NACKed. The extractor discards ambiguous SDA changes at SCL rises, reserved addresses and incomplete frames. It skips transfers exceeding 512 runs. It uses the first 16 million samples at most, with labeled SCL/SDA or CLK/DATA probes in the low byte of one- or two-byte samples. The Melexis files use the probe numbers in their README.

The compiler shares common request prefixes and emits a comparison for each choice. A shorter command that is a prefix of another is ambiguous and fails compilation. Each request uses its longest observed answer, breaking ties by input order. Other observed answers are reproduced with a queued mask and, if shorter, an early controller NACK. A program larger than 256 words fails assembly.

| Source | 7-bit address | Command | Default reply | Other captured reply |
|---|---|---|---|---|
| TCA6408A | 20 | 01 | 00 | |
| MCP23017 | 20 | 12 | 00ff | |
| BH1750 | 23 | direct | 00e2 | 0029 |
| SHT2x | 40 | direct | 3a | 54 |
| SHT2x | 40 | e7 | 3a | |
| SHT2x | 40 | f5 | 55 | |
| SHT3x | 45 | direct | 67a2e4487fe9 | |
| SHT3x | 45 | 2400 | 67adca485485 | |
| DS1307 | 68 | 00 | 4139680602021903 | 30352301100313 |
| DS3231 | 68 | 0e | 1f | |
| DS3231 | 68 | 0f | 0a | |

The nine selected directories cover sensors, expanders and clocks with shared addresses, write-only examples and different capture formats. **11 of 20 files** contributed 14 reads across seven families. The three Melexis excerpts lacked an eligible read frame. Two MCP23017 files contained writes. The three PCA9571 files contained writes or coincident edges, including ambiguous rises in the warning file's read. One DS1307 file lacked a sample rate. These counts apply only to the selected files and scan limit.

The [public-domain recordings](https://github.com/sigrokproject/sigrok-dumps/blob/0ad13477abc959d37fc9a5acbd23901c371c9c76/README) came from [sigrok-dumps at 0ad13477](https://github.com/sigrokproject/sigrok-dumps/tree/0ad13477abc959d37fc9a5acbd23901c371c9c76/i2c). Set DUMPS to a local checkout at that revision to compare every filename, file hash, outcome and excerpt. Each excerpt stores the zero-based START sample and runs of `[SCL + 2*SDA, sample_count]` including one idle sample before START and one after STOP.

```sh
python3 -IB test/learn/capture.py "$DUMPS" | cmp - test/learn/windows.json
```

## Verify the pins

For fresh RTL and functional gate simulation use Icarus Verilog and the [pinned IHP models](../../examples/extensions/README.md#fresh-simulations). Choose a new output directory. This saves the generated assembly, image, serial calls, controller inputs, both pin traces, checked transactions and receipt.

```sh
python3 -IB test/learn/case.py --kit "$KIT" --out "$(mktemp -d)/learn"
```

The [receipt](receipt.json) binds the generated inputs and output digests. The default replay regenerates the stimuli and checks one saved pin stream against both digests. The controller releases SDA for every target ACK and data bit. Only the requested length enters its read loop. The [observer](observe.py) uses the sampled setup and data-valid thresholds from the [single-register target](../../examples/extensions/i2c_target/i2c_monitor.py). It decodes resolved levels and checks ownership, setup, glitches, clock periods and boundaries. The host link stays idle from START through STOP. The host checks the boot echo, queue grants, results, fault and a final empty POP after each exchange.

- **37 successful reads** cover 14 recorded answers at 600 ticks per clock, 11 defaults and 11 changed replies at 150–160 ticks, and one recovery read. Each changed reply flips bits in every byte.
- **27 refusals** cover 11 changed initial addresses, eight changed commands and eight changed read addresses after repeated START. The target releases SDA for the first mismatched byte's ACK.
- **One overrun** occurs when the controller ACKs byte eight. F reports TEST fault 2. After the host drains and clears it, the same request succeeds.
- The checker rejects 14 altered source ACKs and 103 altered pin traces. The latter invert one target ACK decision per transaction and one data bit in each of the 38 read phases, leaving host replies intact.

These 65 exchanges take 1,062,360 ticks at 60 MHz per model. Observed target SDA transitions occur 4–25 ticks after SCL falls. The smallest measured setup is 66 ticks. The digital bench uses one controller, ideal pull-ups and new timing. The recordings supply request and response bytes. Conversion delays, stretching, prior setup writes, checksums, device state and sensor physics are outside the model. The compiler cannot infer a device's behavior for new commands. Poll timeouts and the 65,536-tick watchdog still apply. The tested schedule starts 480 ticks after the final host frame and allows 480 idle ticks after STOP. These tests establish neither arbitrary timing bounds nor electrical compliance.

A custom request can fit in program memory and still run past the watchdog. Two command bytes plus an eight-byte reply need 108 clock cells with address and ACK bits. At 600 ticks per cell that already costs 64,800 ticks before bus setup, repeated START, STOP and idle time. Use the faster tested schedule for such a request and check the complete job against the [65,536-clock watchdog](../../docs/isa.md#faults).
