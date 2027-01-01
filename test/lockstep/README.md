# Does each instruction take effect on the right clock?

An extra refill clock can shift every following pin transition and still leave
the right result in the queue. This test compares a Python instruction model
with one RTL engine and its actual queue on every edge from START through the
last result POP.

From the Atlas root, use Python 3.10+ with `iverilog` and `vvp` on PATH.

```sh
python3 -IB test/lockstep/run.py --control
```

The [runner](run.py) uses the standard library. It builds the simulation and
stores vectors and traces in a temporary directory. No PDK or saved trace is
needed. Supply `--seed 123 --jobs 256` for another sample or `--jobs 0` for
the directed cases alone. Failures identify a job and tick relative to START.

## Where the expected values come from

The model executes assembly tuples using [ISA semantics](../../docs/isa.md)
and [job timing](../../docs/lanes.md#job-timing). It schedules the next issue
by absolute tick, tracks a poll's first forbidden sample, and keeps staged
and published results in separate lists. It never reads the RTL trace to
decide what to execute. A small encoder supplies words to the simulated
memory and the issue-word comparison. No production assembler is imported.

Two published examples check the model itself before simulation. The
[capture program](../../docs/lanes.md#capture-a-bit-and-its-arrival-time)
samples a rising edge on tick 258 and publishes `01 02 01` on tick 266.
The [CRC16 example](../../docs/isa.md#custom-polynomials) maps ASCII
`123456789` with seed `FFFF` to `29B1`.

The [bench](lane.sv) supplies lane A with synchronized samples, a paused queue
preload and a one-cycle instruction memory. The RTL chooses every fetch address.
An idle read cycle produces unknown data to expose stale fetches.

* **Before each edge**, compare START, stage, done, fault and the attempted
  instruction. The attempt flag distinguishes HALT from a refill or hold.
* **After each edge**, compare PC, busy, TX, RX, X, payload, remaining count,
  stamp, output data and enables, codec state, all eight private bytes, queued,
  staged and published counts, stopped status and the visible result head.
  Drain every published record in order. The bench separately checks idle
  pins and occupancy during reset and preload.
* **With `--control`**, first require the unmodified run to pass. In a
  temporary copy of [engine.v](../../src/engine.v), change the hold register
  to save the current issue word in place of the SRAM return. Repeat the
  first job. Tick 6 must now repeat `LDX 90` in place of `RX_X`, leaving RX
  at `00` instead of `5A`. A different first mismatch, unknown trace value,
  missing sample, compile failure or simulator error fails the test.

## What the default run exercises

Seed `0x6AD8` selects 192 generated programs alongside 34 directed jobs.
The generator varies a 14-word body, conditional paths, loop count, pin
samples, drive modes, holds, payloads, entry page, CFG and deadlines within
a common program structure. A subroutine runs inside a loop. JLAST decides
whether to publish or stage and repeat.

| Observation | Default run |
|---|---:|
| START through terminal or fault, inclusive | 142,691 edges |
| Of those, generated programs | 74,404 edges |
| Of those, the directed watchdog job | 65,537 edges |
| Additional POP edges | 731 |
| Total edges compared against Python | 143,422 |
| Retired words, counting a successful poll once | 39,613 |
| Distinct ordinary mnemonics retired | 52 |
| Successful jobs | 163 |
| Faults by code 1, 2, 3, 4, 5 | 2, 2, 1, 16, 42 |

Directed cases include a store on the deadline and one tick late, a deadline
coinciding with poll expiry, a fault after seven staged bytes, a hold across
word 255 and a watchdog coinciding with HALT. Per-mnemonic counts and branch
outcomes follow the summary. Suffixes `_0` and `_1` indicate fall-through and
taken paths.

This is a sampled module test with internal RTL probes. It checks one queued
job at a time. It skips the five listener commands, host link, synchronizers,
wrapper, competing queue transfers, physical SRAM and routed delays.
Exercising an instruction leaves many operands, illegal encodings and
interactions untested. The edited copy demonstrates one detectable failure.
