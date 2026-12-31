# Which RTL faults do these checks catch?

A store on tick 8 is legal. Move it to tick 9 with the same deadline. Fault 5 must appear, and a later load must still return the first value. The second check can catch a write that leaked through even when the fault code was correct.

Run from the Atlas root with Python 3.10+ and Icarus Verilog on PATH.

```sh
python3 -IB test/mutation/run.py
```

Add `--bin DIR` for a directory containing both `iverilog` and `vvp`. Use `--check` for source hashes, edit sites and witness labels only. The [runner](run.py) checks the [design manifest](../../evidence/design.json) and the five RTL files it uses. Each compile gets a fresh temporary directory. The runner changes one operator there, runs only the affected bench, then removes the directory. No PDK, network or saved waveforms are needed.

## What counts

All four unmodified benches must pass before any edit runs. Each [check](checks.svh) names a contract, its expected value and the observed output. The benches use fixed stimuli and module ports. The lane bench supplies a one-cycle instruction memory and already synchronized pin samples. The queue bench samples the [queue snapshot](../../src/queue.v) on the completion edge. That is a module interface check, independent of serial frame timing.

An `assertion_kill` requires successful compilation, a clean simulator exit and a known unequal value at the specified check. Up to that point the assertion names and expected values must match the pristine sequence. Execution ends at the first mismatch. **No trace differences are scored.** The original run validates the bench and its list of checks. Expected behavior comes from the [ISA](../../docs/isa.md), [job timing](../../docs/lanes.md#job-timing) and [host interface](../../docs/host.md).

A `survivor` passes the complete bench. The runner reports compile failures, runtime failures, missing tools, timeouts (10 seconds per command), malformed runs including unknown bits, and failures at unexpected checks separately. None earns a kill. A normal experiment returns zero only if all 13 specified checks catch their respective edits.

## The 13 probes

| Bench | Check | Observable requirement |
|---|---|---|
| [Lane](lane.sv) | `late_store` | A terminal one tick late faults with code 5 and cannot finish successfully. |
| Lane | `store_atomic` | A subsequent PLOAD through RX reads 5A, never the rejected A7. |
| Lane | `stale_high` | CAP EDGE ignores a high that predates issue. |
| Lane | `poll_expired` | A rising edge on poll 64 succeeds. On poll 65 timeout wins. |
| Lane | `wrong_preset` | Driving low first after PP1 faults. Driving high then low succeeds. |
| Lane | `stray_data` | MASK with data outside its selection faults even if the stray bit cannot reach a pin. |
| [Queue](fifo.sv) | `publish_head` | On completion, the snapshot exposes the first staged byte before the final byte. |
| Queue | `exact_room` | Two free records suffice for a two-byte job. One is insufficient. |
| Queue | `retain_next_job` | After a mid-job fault, older results precede one error. Later pending input still prevents recovery until purge. |
| [Listener](bridge.sv) | `sticky_reject` | A local slot write leaves the full-bridge rejection flag set. |
| Listener | `both_pending` | Simultaneous launch and send on a full bridge preserve both pending bytes in order. |
| [Codec](coding.sv) | `crc_vector` | The published CRC16 check for ASCII digits 1 through 9 with seed FFFF gives 29B1. |
| Codec | `stuff_pair` | Five ones from a high line produce a high then a low on the fifth step. The next one holds low. |

These are selected module-level examples. Their detection count cannot estimate fault coverage across the chip, validate the wrapper or establish that an existing pin regression would catch the same edits.
