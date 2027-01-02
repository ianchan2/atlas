# How to keep a burst while the host is busy

The [original stress case](../../examples/extensions/recovery/README.md#when-the-host-cannot-drain-results) sends twenty edges while the host replaces F. During that 32,928-clock window A can publish only eight results. Its other queue holds eight waiting jobs and one event can wait at the source. Three events are lost.

The [new test](case.py) gives A the same task. With one spare lane, send A’s result to C through a hardware route. C executes three words to pass the byte along. Its output can hold eight results and its input can hold eight waiting jobs. A can then finish eight more. No pin assignment changes. The only new firmware is in C.

| Connection | Event spacing | Events | Pulses on time | Bytes recovered |
|---|---:|---:|---:|---:|
| A alone | 1,601 | 20 | 8 | 17 |
| A to C | 1,601 | 20 | 20 | 20 |
| A to C | 1,301 | 24 | 24 | 24 |
| A to C | 1,301 | 25 | 24 | 25 |

The test reboots before each case and polls only after replacement. B sees the same events with a local sink. On-time means the falling edge of the response is exactly six clocks after the corresponding input falls. The last case illustrates why getting the right bytes back is insufficient. Job 25 must wait until a result leaves the chain. Its pulse starts five clocks after the first C drain ACK. The checker predicts all 23 nonserial bits on every clock. It must reject a missing pulse, a one-clock shift of the delayed pulse and a stray output enable. F returns 69 hex for input 96 after the swap.

Run from the project root. Use the [IHP library setup](../../examples/extensions/README.md#fresh-simulations) for the second command.

```sh
python3 -IB test/spill/case.py
python3 -IB test/spill/case.py --kit "$KIT" --out "$(mktemp -d)/spill"
```

These limits apply to an initially empty pipeline, single-byte jobs and this service schedule. It costs a lane. A linked fault can require a full reload. No general lossless rate is claimed.
