# When can a stopped lane recover?

A single low sample on UI6 can stop a two-lane pipeline. Reading the error empties the result queue, but D stays stopped. The first six frames test whether the host can detach the route, clear the fault or discard queued work. A second cold boot tests the same controls under conditions that admit them.

The tables below give the expected pin observations. A successful `check` requires them all. The experiment uses the unchanged 6AD8 wrapper, [host protocol](../../../docs/host.md) and [lane firmware](boot.asm). All ticks are zero-based at the 90 MHz digital test setting.

## Run from the repository root

Generate the inputs with Python 3.10 or newer. Choose a new directory.

    python3 -IB examples/extensions/recovery/case.py make recovery-input

For fresh RTL and gate captures, use [the extension runner](../README.md) with the IHP libraries and Icarus tools. The runner generates its own inputs and checks both captures.

    python3 -IB examples/extensions/run.py recovery --model both \
        --kit "$PDK_ROOT/ihp-sg13cmos5l/libs.ref" --bin "$ICARUS_BIN" --out fresh-recovery

To check a single trace separately, supply its input directory and output file.

    python3 -IB examples/extensions/recovery/case.py check fresh-recovery/input fresh-recovery/gate/out.hex

With a saved capture bundle installed, `python3 -IB examples/extensions/run.py recovery` replays it using the standard library.

## One routed fault

C executes only `HALT`. Its successful zero flows into D, which executes `TEST UI6 HIGH 1` then `HALT` on success. UI6 is forced low on ticks 197285–197299, then returns high. The fault occurs before any backlog or independent work can affect route admission.

| Close tick | DIN | DOUT | ACK | Host action |
|---:|---:|---:|---:|---|
| 197193 | `19405` | `0000` | 1 | Route C to D |
| 197289 | `14201` | `4800` | 1 | Push zero to C, granted |
| 197385 | `1A001` | `2604` | 1 | Pop D, valid error byte 02 |
| 197481 | `1940F` | `4604` | 0 | Detach D refused |
| 197577 | `19C13` | `4604` | 0 | Clear D refused |
| 197673 | `19C15` | `4604` | 0 | Discard on D refused |

DIN and DOUT are hexadecimal wire words. DOUT includes phase and parity. The three `4604` replies repeat the cached value `0604` with unchanged phase. Only the first POP delivers an error. D's next POP has ACK high with no valid byte. Its diagnostic value remains `0803`, fault 2 on lane 3.

The [queue](../../../src/queue.v) excludes stopped lanes from “drained”. The [wrapper](../../../src/project.v) requires a drained path to change routes and an unlinked lane to admit service 9 or 10. Pausing and resuming are acknowledged, while stepping the stopped lane and switching either linked page fail. E still drives UO5 low twice and returns `5A` while D remains stopped.

**Stop ingress when a route stalls.** To expose the cost of continuing, the experiment deliberately submits disposable work. C grants 16 more writes, filling eight RX and eight TX slots. The 17th receives ACK with bit 11 clear at tick 200745. C's POP port is reserved and D returns no more data. In a live system, account for accepted work and external effects before resetting. The reset here intentionally abandons all 16 synthetic jobs and clears the whole device.

## Three controls

1. **Reset and reload.** The host verifies the same complete boot image again. D reports `0003`. C's empty POP is now admitted. With UI6 high, the reconnected path delivers zero and detaches successfully.
2. **Unlinked D.** Pause D, queue two jobs and step the first on low UI6. After the error POP, clear fails because one input remains. Service 10 discards that input, leaving fault 2 visible. Service 9 then clears it. Resume, verify an empty result queue and run a fresh successful job.
3. **Expected rejection.** D page 1 uses `TAKE` and a branch. A low sample returns ordinary byte `02` with queue value `0C04`. Compare the error value `0604` above. The next high sample returns `00` on the same route without any recovery command. This approach is appropriate when the caller can handle rejection as data.

## When the host cannot drain results

Ticks **401800–434727** form one 32,928-clock F replacement. The 8,226 bits take four clocks each, with six setup, four trailing and fourteen CS-high clocks. No queue POP fits inside the transfer. The checker requires the exact 512-byte echo, ACK, image and backup value `0035`, then `0015` after retirement. Sending `96` to F returns `96` before the update and `69` after [the new program](new-F.asm) runs.

A and B run identical instruction words. UI3 and UI5 fall together 20 times, starting at tick 402100 and repeating every 1,601 ticks. Each job drives a nine-clock low pulse, on UO1 or UO4. Only B has a local sink.

| Observation | A, host drains results | B, local sink |
|---|---:|---:|
| Pulses during replacement | 8 | 20 |
| Diagnostic after replacement | `0380` | `00C1` |
| Pending / overrun | yes / yes | no / no |
| Pulses after replacement | 9 | 0 |

A retains eight completed results, eight queued inputs and the oldest pending event. After stopping both sources, early release of A fails. Seventeen POPs must yield the first 17 capture times in order, modulo 256. The remaining three scheduled bytes are `69 AA EB`. An extra POP is empty. A's overrun stays set until service release. B discards successful results locally, so the independent evidence for B is the complete pulse train, the diagnostic and the empty queue after release.

## What the checker covers

[case.py](case.py) regenerates the exact image, replacement bank, schedule and stimulus. [observe.py](observe.py) checks all 438,868 records in UO, UIO enable, UIO data order. It predicts serial replies including bit holds, ACK, phase, cache and both boot echoes. It derives event bytes from the input edges and boot epoch. All other pins must match on every clock, including disabled UIO data. Sixteen altered traces challenge the comparison, including parity-preserving status changes, reversed control ACKs, an invalid echo, a missing pulse and an early restart.

This is a fixed synchronous digital workload. The 17 retained events depend on the job width, idle starting state, service policy and spacing here. No board timing or general lossless rate is inferred.
