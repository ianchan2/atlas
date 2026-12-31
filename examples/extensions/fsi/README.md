# A blind FSI programming trial

Can a new programmer relay a tag on both clock edges using only the published
interface? After the 8a028519 freeze, a separate AI selector sealed the
[task](SPEC.md) and [ordered vectors](vectors.json) at 18:39:26 UTC on
31 December 2026. A fresh AI session received just those files, programmer
docs, assembler, host tools and fixture. See [the input hashes](KIT.sha256).
It had no RTL, gate trace, other examples or checker. The implementer used
89 seconds from first read to handoff, with first assembly and predictions
passing. This measures one constrained AI task, excluding integration,
test development and simulation. It does not estimate human effort.

The [47-word program](answer/A.asm) and [predictions](answer/expected.json)
were fixed before wrapper simulation. From the project root, run

```sh
python3 -IB examples/extensions/fsi/case.py model
python3 -IB examples/extensions/fsi/test_observer.py
python3 -IB examples/extensions/run.py fsi
```

One boot, 60 MHz, 235,088 clocks. A starts one tick after the host accepts
a zero byte. Each 1,200-clock window is externally driven, with no host
traffic. A separately authored observer decodes both directions and checks
all output transitions, idle periods and margins. The second pass repeats
the same 12 requests alongside two B UART frames per request at 1.2 Mbaud.
A's data, clocks and enables match the isolated pass tick for tick.

Both RTL and functional gates passed on first replay. Per pass, seven tags
were relayed with exactly 18 clocks of response latency, four malformed
inputs returned FF locally and one truncated input timed out. None of the
five rejections drove a reply. The 576 additional cases exercise only the
instruction model. See [limits and pin assignments](SPEC.md) and the
[original pre-simulation record](answer/effort.md).
