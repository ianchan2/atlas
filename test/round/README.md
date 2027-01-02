# Eight new programs under load

A controller writes a byte with a good CRC, attempts a second write with a bad CRC and reads back the device. Which byte survived? And did the five neighboring devices keep their timing while this program was being installed?

The old byte survived both bad writes in the [first set](peer.py). All **19 neighboring pin and enable bits** matched an idle-F control across 714,400 clocks. The same eight programs then handled a second set with different traffic.

## How to try it

From the project root run `python3 -IB test/round/case.py`. This checks three saved pin streams, reassembles all programs and reconstructs all inputs. To make your own attempt, start with the [specification](spec.md). Write a single `.lane F` program in a separate copy. Keep the generators out of sight until you finish.

For fresh simulations use the [Icarus and IHP setup](../../examples/extensions/README.md#fresh-simulations).

```sh
out=$(mktemp -d)
python3 -IB test/round/case.py --kit "$KIT" --out "$out/test"
```

To score **your own program**, use the [editable trial](attempt.py) with Icarus and the lab SRAM. This runs both live sets against the peer specifications, without requiring your program to match the original image. For instance, split a 13-tick delay into two instructions.

```sh
out=$(mktemp -d)
awk '/^DELAY 13$/ {print "DELAY 6"; print "DELAY 7"; next} {print}' test/round/0.asm > "$out/mine.asm"
python3 -IB test/round/attempt.py 0 "$out/mine.asm" --out "$out/trial"
```

Now change that second delay from 7 to 8 and use another output directory. The split passed both sets. With the extra tick the first set failed at clock 231668, when UIO3 should have started driving low. For a fresh implementation, substitute any number from 0 to 7 and the path to your own lane source.

## What the programmers knew

The design, instruction set and assembler were already fixed. One AI context wrote the specifications and a hidden peer. Two fresh contexts each wrote four programs from the specification, manual and assembler. They could check assembly, work through the timing and test their own data. They saw no simulator results or hidden vectors before both sets of programs were saved. A fourth context wrote a [second peer](rematch.py) from the specification after that. All used the same model.

| Task and program | What F has to decide | Words |
|---|---|---:|
| [Pulse widths](0.asm) | Decode four pulses and turn the same wire around from the last rising edge | 22 |
| [Variable length](1.asm) | Follow the continuation flags and XOR one to four bytes | 31 |
| [Checked register](2.asm) | Check a CRC before committing a byte and retain the last good write | 46 |
| [Arbitration](3.asm) | Stop driving at the first lost bit, even when the other side keeps clocking | 68 |
| [Event train](4.asm) | Count triggers across jobs and generate that many overlapping pairs without a peer clock | 16 |
| [Two-edge sampling](5.asm) | Reject any invalid pair and suppress both output pulses | 30 |
| [Route selection](6.asm) | Send each token to the requested pin and count one destination | 16 |
| [Stuffed NRZI](7.asm) | Insert a transition after five ones, even at the end of the byte | 33 |

All eight first images met all eight cases apiece in each set. This tests 128 specified interactions in eight invented formats. They fit the two-pin interface by construction. These programmers were separate instances of a model, and the split was procedural. The generators and programs are public now. Two peers can still share the same misunderstanding.

## One boot at 60 MHz

After boot the host enables falling-edge input events and local result sinks on A–E. Each has its own [program](services.py). F is unlinked. The host pauses F, loads 512 bytes into its other bank and resumes it. It arms eight F jobs, polls for results and checks for duplicates. It pauses F and rolls back before the next change. All eight installations use the same boot. A slot for each program starts at zero. Rolling back code leaves private data intact.

The host supplies **AD hex** for every F job. All decisions about wire timing and responses have to come from the device. Each load occupies 32,928 clocks of the serial port. During that window each of the five neighbors handles eight requests. The neighbors handle another eight apiece alongside the F jobs. That makes 320 services during installation and 320 more between loads in each run.

| Lane | Input | Output |
|---|---|---|
| A | 2 MHz mode 3 SPI command with chip select | Second byte is the command XOR A5 hex |
| B | Enable strobe and 1 Mbaud 8N1 UART | Request plus one, wrapping at FF |
| C | Select strobe and 400 kHz I²C direct read | ACK and a different byte for each of two addresses |
| D | Strobe and 1.5 Mbit/s Manchester | Complement of the eight first half-cell samples, in Manchester |
| E | One low pulse on the trigger input | One to four pulses according to the measured width bin |

The stimuli are digital. B, C and D use explicit strobes. D assumes a valid second half-cell. The five programs depend on the event and local sink hardware. They do not need the host to refill a queue.

## What was checked

- The [receipts](receipt.json) identify the inputs, host traffic, clock origins and outputs of all three runs. The quiet control sends the same external traffic and spends the F command and replacement times idle. Each live run matches the quiet control on every neighbor clock.
- A [passive RTL probe](deadlines.py) checks [terminal ticks](finishes.json) independently of host polling. The last F terminals were 2,298 and 2,684 clocks after their job origins, both inside the 3,200-clock window. The uninstrumented gate comparison covers the wrapper pins. Each run compares all 23 nonserial bits per tick, host receipts, result bytes and empty polls.
- Three [unmodified external decoders](decoder.md) checked the SPI, UART and I²C neighbors in the first set. These decoders saw only the simulated wires. Removing a driven clock and delaying a release in each F program's saved output must also be detected.

The experiment covers a pause between jobs. It cannot replace code during an active frame or while F belongs to a route.
