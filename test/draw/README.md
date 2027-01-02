# Teach six registers different wire formats

A remote switch writes the value 41 hex. On the next request it writes 44. What must the client read to tell whether the first write was remembered? In this [exercise](spec.md) the reply contains the change mask, 05, XOR a constant. A damaged write between the two requests must have no effect. The on-chip host supplies only zeros.

## What was withheld

A separate Codex session received the [rules](spec.md), [instruction manual](../../docs/isa.md), [lane reference](../../docs/lanes.md) and [host reference](../../docs/host.md). It had no simulations, test vectors or access to the scoring program. It submitted [a compiler](language.py) and [timing predictions](predictions.md) before assembly. The first compiler passed unchanged. Its SHA-256 is `756e909007c3ffc787eeb7e74f9cb899ebc1dd224b5a0bb2c44540e69056a412`. The chip and assembler predate the exercise. The programmer knew the format family. This was a local separation of roles without an independent timestamp.

The [scorer](case.py) generates profiles and requests from separate SHA-256 labels under the public seed ATLAS-DRAW-01. I chose the grammar and seed. These are **1,152 distinct profiles of one synthetic family**. The compiler receives the timing, coding, bit order and check rules for a lane, but no transactions. It emits either 45 or 61 words. One boot loads six lanes. The 192 boots use different combinations of cell widths, polarity transitions, pulse coding, turnaround, bit order and constants.

## Results

- The Verilator wrapper ran 9,216 requests. All 6,912 valid replies matched the required levels and drive enables on every tick. The other 2,304 supplied a one-bit check error. Each returned the previous byte and stayed quiet. Each host read was followed by an empty read.
- The [RTL monitor](observe.sv) samples each engine's terminal signal before the rising edge. All terminal clocks matched the [programmer’s predictions](predictions.md), including the difference between a wire release and a terminal. Monitoring was added after the pin test. All 192 [output digests](traces.txt) matched the original two-state experiment. Moving one observed terminal a clock early or late must trip the same comparison.
- Only the first group was repeated with IHP memories and functional gates. The pin test rejects removing any one of the first six reply starts. Internal terminals are checked in the separate two-state simulation only.

## Run it

From the repository root use the standard library to replay the first group. The second command uses the [IHP setup](../../examples/extensions/README.md#fresh-simulations). The batch commands use Verilator 5, Make, a C++ compiler and [synchronous lab memories](../../examples/lab_memory.sv). The last one picks new cases.

```sh
python3 -IB test/draw/case.py
python3 -IB test/draw/case.py --kit "$KIT" --out "$(mktemp -d)/draw"
python3 -IB test/draw/case.py --batch
python3 -IB test/draw/case.py --batch --seed different --groups 4
```

Reading every pin and matching these samples is a finite test. In particular, the trials assume valid framing, ideal pull-ups and a quiet line between jobs. A peer with a bad check byte is different from an electrical collision.
