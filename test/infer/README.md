# Teach Atlas a wire format with two examples

Write `41` then `83` hex to a fresh example register. Record both wires during each write. [The learner](teach.py) takes those edges and the bytes you chose. It recovers all nine parameters of the [Draw family](../draw/spec.md) and uses [Draw's compiler](../draw/language.py) and the existing assembler to make a boot image. Learning happens on the host. Atlas runs the resulting firmware unchanged.

## Try it

From the repository root with Python 3.9+ and the standard library, compile the [example](example.json) for F and verify its 3,078-byte image.

```sh
work=$(mktemp -d)
python3 -IB test/infer/teach.py test/infer/example.json --lanes F --out "$work/one"
python3 -IB tools/atlas_asm.py "$work/one/boot.asm" --check "$work/one/boot.bin"
```

The example uses whole-cell data, MSB first in both directions. Its first low spans clocks 97 to 129, giving T = 32. The reply begins at 744, so the gap is 744 − 97 − 20 × 32 = 7. The inferred S is 56. The check constant is `20` hex and the reply constant is `07` hex. The 45-word F program should therefore send `46` then `C5` hex.

Supply one file per lane in order A through F or select distinct letters with `--lanes`. Other lanes halt. With no `--out` the program prints the profiles, word counts and image digest without creating files. For [boot and queue access](../../docs/host.md) use the default map, 60 MHz and a zero PUSH per job. Follow the [pin and timing contract](../draw/spec.md), including the pull-up on F.

Each file is a JSON list in transaction order, beginning with register state zero. Every row has exactly three fields.

| Field | Meaning |
|---|---|
| `x` | Integer 0 through 255 that the caller attempted to write |
| `request` | Edge times on the request wire |
| `reply` | Edge times on the response wire, or `[]` for observed silence |

Record both wires on one clock per row. Both start high. List every transition as an integer tick in increasing order, falling then rising. A pair `[97, 129]` means low on ticks 97 through 128. Use complete, **clean** frames, observing at least 2,560 ticks from the first fall to cover the longest legal reply. Time origins may vary between rows. Lost events, truncated windows and a missing observation reported as silence can mislead the learner.

## Why two examples help

The solver tests every legal quarter-cell pattern, including idle runs with no edge. The preamble fixes T. A valid check determines one XOR constant. A silent request excludes a value for that constant and leaves state intact. For each candidate reply width, coding and order, every answered row must give the same value of `y XOR x XOR last`. All edges must fit. Only a single complete solution reaches assembly.

With one answer the unknown constant can absorb a reversed bit order. For two accepted requests, XORing the reply bytes cancels both the first write and the constant, leaving the second stimulus. The byte `83` differs from its bit reversal and has both outer bits set. It distinguishes both orders and forces a first-bit change between replies. For whole-cell replies one start pulse then lasts exactly S. Pulse-width replies instead have eight distinct low runs with the second fall at 2S. The two formats cannot share that shape.

These commands intentionally fail. The [first file](ambiguous.json) leaves two possibilities. The [second](inconsistent.json) delays the final rising edge by one tick. No image is emitted for either.

```sh
python3 -IB test/infer/teach.py test/infer/ambiguous.json
python3 -IB test/infer/teach.py test/infer/inconsistent.json
```

## Check the evidence offline

```sh
python3 -IB test/infer/case.py
```

To save the six lessons and firmware from group 0, use the following instead. Rebuild directly from those files to check the handoff.

```sh
work=$(mktemp -d)
python3 -IB test/infer/case.py --out "$work/group"
python3 -IB test/infer/teach.py "$work/group"/*.json --out "$work/rebuilt"
cmp "$work/group/boot.asm" "$work/rebuilt/boot.asm"
cmp "$work/group/boot.bin" "$work/rebuilt/boot.bin"
```

- [Calibration](calibrate.py) synthesizes clean transitions independently of the Draw traffic code. Only `x` and the two edge lists reach inference. Afterwards the [driver](case.py) cross-checks the first lesson against Draw's zero-jitter waveforms for every profile. It checks the result against the original profile and requires identical assembly and image bytes for all 192 six-lane boots.
- Each of 1,152 profiles gets six separate two-write lessons from reset. Each lesson alone must recover the same profile. The first pair shares no byte with the eight test requests on 1,110 profiles. Every profile has at least one fully disjoint lesson. The six fixed pairs use distinct bytes outside `00` and `FF`. Draw has only five additional byte choices per lane. No test traffic guides probe selection.
- The [interpreter](predict.py) executes the emitted words on Draw's separate requests, including shifted internal edges. It predicts each host receipt, reply level and drive enable. All 9,216 terminal times agree with Draw's timing model. Predicted pin bytes match all 192 [saved two-state digests](../draw/traces.txt). Each profile rejects the single-example case, a missing second reply and a shifted reply edge.
- Group 0 also matches the [saved pin data](../draw/pins.bin.gz) tick for tick. Draw's original checker replays host reads and catches six deleted reply starts. Changing the first check instruction in lane A changes its reply wire even when boot readback differences are ignored.

This is an offline check of one known, synthetic grammar. Calibration assumes valid framing and exact integer clocks. The test profiles and seed are public. The interpreter covers only the emitted instruction subset and this host schedule. It assumes successful boot, timely polling and isolated queues. It skips expanding the boot input bits, models their echo and checks the full schedule separately for group 0. Only that group has [paired RTL and functional gate evidence](../draw/README.md). This replay makes no new simulator or silicon measurement.
