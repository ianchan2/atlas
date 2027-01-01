# Which bytes survive a stall?

Run from the repository root with Python 3.10+ and OSS CAD Suite
`yosys` on PATH. No PDK is needed.

```sh
python3 -IB test/formal/run.py
python3 -IB test/formal/run.py --only bridge --verbose
```

The full run requires eight proofs, fourteen witness models and one
counterexample on a modified copy. Each task gets 15 seconds of SAT time
and a 40-second process limit. A failed process, timeout, missing result
or unexpected verdict fails the run. Use `--verbose` for the SAT tables.
`--check` only verifies the input digests and prepares tasks in memory.

## Try losing one byte

On the A/B bridge, send hex 11 and 22 with B blocked. Refuse 33 while
full. Now let B take 11 on the same edge as A sends 44. After that edge,
the pending bytes must be 22 and 44, slot zero must contain 44, and the
earlier rejection must still be visible.

The runner changes one assignment in a temporary copy of `state_port.v`.
On refill it retains the old tail instead of saving X. With exactly the
same input edges, SAT must refute the FIFO check. In row 6 look for
`tail` = 22 hex, `f_second` = 44 hex, `f_lost` = 1 and `f_ok` = 0.
The mutation has no constraints on the final state. The original must
pass induction and reach the correct refill state.

## How two SAT steps check arbitrarily long runs

The runner pins the digest of the [design manifest](../../evidence/design.json)
and checks every listed RTL digest. It inserts read-only monitors just
before each module's final `endmodule` in temporary copies. Only the
negative control changes a design assignment. Ordinary SystemVerilog
mode leaves existing conditional FORMAL blocks disabled. Each SAT step
models one rising edge with two-state signals and arbitrary initial bits.
No internal reset values are supplied to the solver.

Each proof asks whether **any** state and input with `f_pre` at sample 1
can have `f_ok` false at sample 2. The first sample permits either clear
from an arbitrary state, or the inductive invariant and the stated input
contract. The second sample must satisfy the invariant again, together
with the predicted effects of the edge. This proves reset establishment
and preservation in one query. For the bridge the whole check is the
invariant. Other monitors keep one-edge predictions out of the premise.
A successful proof therefore covers every finite prefix after a sampled
clear under its contract. Witnesses use separate SAT queries.

## Scope and assumptions

* **Bridge** compares against a two-entry reference FIFO, four slots and
  both sticky flags. It checks atomic store and dispatch, rejection,
  launch ordering and status, including simultaneous clear-status and
  fault. Inputs are arbitrary. No eventual permission from B is required.
* **Queue** checks eight TX and eight RX locations, head and tail distances,
  reservation, snapshot bypass, launch gates and the stop state. It
  predicts every cell from the logical fronts and lengths. A fault must
  discard only this job's remaining inputs, replace its staged results
  with one fault record and preserve earlier published records.
  The two reset witnesses force a fault after two stages with a concurrent
  push, and two complete four-byte publications with another job blocked
  by full RX.
* **Queue contract** uses counts 1–8, stable within a job. Busy follows
  launch until success, fault or clear. NEXT consumes only a nonfinal
  byte, success requires the final byte and a fault may end any busy
  tick. These events are exclusive. A pop needs a previously published
  entry. A push needs space or same-edge consumption by launch or NEXT.
  Push cannot coincide with an effective purge. In the wrapper, purge is
  a service write, and stream and event pushes require room, which a
  stopped queue denies. The link checks service exclusion separately.
  The unit proof assumes this composition. Stalls have no time bound.
* **Link** uses six lanes and arbitrary serial inputs, permissions, SRAM
  responses and snapshots. It tracks frame address, final tag acceptance,
  the returned verification bit and sticky mismatch. It checks protected
  write targeting, image and backup transitions, refusal ACK, cache
  retention without commit, phase, stable live configuration and queue
  grants against frozen status and close-time ownership. The tag check
  uses the RTL CRC register. This does not establish CRC arithmetic,
  SRAM contents, host timing or complete successful boot reachability.
* **Engine** covers all five distinct wrapper parameter sets. B and D
  share a set. Only a new launch needs a count of 1–8. Instructions,
  configuration and samples are unconstrained. Checks include byte
  accounting, mutually exclusive completion events, watchdog and deadline
  priority, ownership masks, open-drain data and release after stop.
  Except on engine clear (including listener abort), an enable transition must preserve that bit's data.
  Each reset witness drives a low, issues an illegal word and releases.
  These are engine outputs before wrapper routing and pad delays.

## Where witnesses start

Bridge, queue, engine and both cold profiles start with clear. Immediately
after bit 16, 6AD9 returns to IDLE and 6AD8 stays in LOAD. Neither can
boot when deselected without a payload. The four short live link examples **assume a boundary state** that
satisfies the invariant. Three begin at the final correct GO bit for A,
with no backup, image zero, phase zero and a chosen mismatch flag. They
exercise a successful install, a prelatched mismatch and a permission revoked
at close. The fourth begins at the final bit of PUSH 04155 with a frozen
TX grant. These examples show local transitions. They do not demonstrate
reachability from power-up. No such boundary is forced in induction.

The checks are unit safety properties. They leave progress, top-level
wiring, analog behavior and end-to-end boot to other evidence. See the
[host contract](../../docs/host.md) and [pin regressions](../../docs/verification.md).

[Execution and queue bounds](limits.md) cover the watchdog, recovery steps and mandatory cold writes.
