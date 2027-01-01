# A contact bank that reports only changes

Load [29 new words](F.asm) into F while A–E send fifteen UART frames. A contact sends a strobe followed by an eight-bit snapshot. Only a 256-clock strobe counts. If a valid snapshot changes, F sends the station label and a mask of the changed bits on an open-drain wire. Silence can mean either a repeated byte or an invalid strobe. The host reads the retained value after **every** job.

## Replay

From the root use Python 3.10 or later. The first command regenerates both program images, all peer inputs and the expected results, then checks three saved wrapper traces. The second command repeats each run on RTL and functional gates. It needs [Icarus and the matching models](../../examples/extensions/README.md#fresh-simulations) and a fresh output path.

```sh
python3 -IB test/delta/case.py
work=$(mktemp -d "${TMPDIR:-/tmp}/atlas-delta.XXXXXX")
python3 -IB test/delta/case.py --kit "$KIT" --bin "$(dirname "$(command -v iverilog)")" --out "$work/run"
```

## An observable difference

Each run starts with the same cold load and three jobs per UART. The live run replaces the idle F program. The control leaves the host quiet for the same 32,928 clocks. Both then see the same 20 requests. For example, a 255-clock strobe carrying FA leaves the value at zero. The next FA, now qualified, produces label 97 and mask FA. After a rejected 4D, a valid 4D returns label 00 and mask B7. The control always returns 00 and never drives.

- The [peer decoder](extract.py) measured nine replies, four suppressed repeats and seven rejected widths. All 1,120 low clocks matched. It rejects six altered recordings, including a forbidden second sink that leaves the wire level unchanged.
- The [UART decoder](uart.py) checks start, data, stop, gaps and driver enables. All 19 other-lane output and enable bits matched at every tick. Dropping one enable during the update fails the test.
- The original host poll is too late to establish the 700-clock completion bound. A separate run adds an earlier POP after each possible reply. It obtains all 20 correct results with ACK at rise + 693, and the original polls now find the queue empty. All 23 nonserial bits agree with the live trace. This measures availability under the probe schedule. Exact internal retirement ticks in the [prediction](prediction.md) are inferred.

Each [capture](receipt.json) matched between RTL and gates over 311,491 clocks at nominal 60 MHz. These are digital, zero-delay tests of one map and one set of [inputs](vectors.csv), with seven distinct widths. Wider pulses can alias modulo 256. There is no noise or data integrity check.

## What the programmer knew

Separate AI sessions selected a [new exercise](spec.md) and programmed it after the hardware freeze. The specification, vectors and [expected results](predictions.csv) were recorded on 2027-01-01 at 09:23:49, 09:24:23 and 09:24:42 UTC. The programmer received the specification, programming references and assembler. The requests, checker and hardware sources were withheld. The first assembled bank ran unchanged. The integration driver initially counted the prelude phase incorrectly. Correcting the count to 18 accepted operations required no change to the firmware, captures or peer decoder.

The 74 seconds from 09:25:37 to 09:26:51 cover automated programming and prediction only. These are local timestamps. For the original programmer-side arithmetic checks, enter `test/delta`, set `export PYTHONPATH=../../tools` and run the two commands in the prediction. These model checks use no hardware.
