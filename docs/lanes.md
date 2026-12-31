# Programming a lane · 6AD8

[Pin map](#pin-map) · [Assembly](#assembly) · [Job timing](#job-timing) · [Deadlines](#deadlines) · [Events](#events) · [Instructions](isa.md) · [Host interface](host.md)

Each lane runs a private 256-word program. A second 256-word bank holds a replacement or backup. The host selects an entry page, then supplies bytes or connects a source. All six lanes can execute on the same clock.

## Capture a bit and its arrival time

Save this complete image source as `capture.asm`. A waits for a rising UI3 edge and samples UI4 on that same synchronized tick. The other lanes simply finish when given work.

```asm
.pinmap 0
.lane A 3
.pin CLOCK UI3
.pin DATA UI4
CAP CLOCK HIGH DATA EDGE 16
STAMP
NEXT       # Stage the sampled bit
X_TLO
RX_X
NEXT       # Stage the low time byte
X_THI
RX_X
HALT       # Publish all three bytes

.lane B
HALT
.lane C
HALT
.lane D
HALT
.lane E
HALT
.lane F
HALT
```

From the repository root, use Python 3.9 or later.

```sh
python3 tools/atlas_asm.py capture.asm --image capture.bin
python3 tools/atlas_asm.py capture.asm --check capture.bin --json
```

[Boot the image](host.md#cold-boot) and push three placeholder bytes to A. Leave the hardware deadline disabled and hold UI3 low until A is polling. If A sees the edge at tick 258 with UI4 high, the three results are `01 02 01` in hex. The last two encode 0x0102, or 258. All three become available together at tick 266. With no edge in ticks 2–1025, A reports one timeout at tick 1026.

## Pin map

This table uses the default map 0 and unflipped C. Read and write selectors have separate meanings. Each list runs in selector order from the index in its heading. A dash means the lane has no such pins. UI0, UI1, UI2 and UO0 belong to the [host](host.md).

| Lane | Read from 0 | Write from 0 | Read/write from 3 | Edge input |
|---|---|---|---|---|
| A | UI3, UI4 | UO1, UO2, UO3 | UIO0 | UI3 |
| B | UI5 | UO4 | UIO4 | UI5 |
| C | UI7 | UO6 | UIO6, UIO7 | UI7 |
| D | UI6 | UO7 | UIO2 | UI6 |
| E | — | UO5 | UIO1 | UIO1 |
| F | — | — | UIO3, UIO5 | UIO3 |

Set `.pinmap` once before the lanes for a different board layout. Add the values for the swaps you need. The map applies to input samples and history, output data and output enables. The dedicated pins stay fixed.

| Value | Swap | Effect |
|---|---|---|
| 1 | UIO0 ↔ UIO4 | Exchange the A and B bidirectional pins. |
| 2 | UIO1 ↔ UIO2 | Exchange E and D. E's trigger follows E. |
| 4 | UIO3 ↔ UIO5 | Exchange F's two pins. Its trigger follows selector 3. |

With `.pinmap 6`, E listens on UIO2 and F on UIO5. Use physical names in assembly or local selectors for map-independent code. Changing the map requires a new cold load.

- At idle, UO1 and UO4–7 are high, UO2–3 are low and all UIO drivers are off. Launch selects open drain on each owned UIO. Provide an external pull-up for a released high. See [drive modes](isa.md#pins-and-polling).
- C starts with both UIOs available. Selecting the connector restricts output enable to selector 3 in the default profile or 4 in UART mode. UART forces UO6 high and seeds X with 1. Flipping swaps selectors 3 and 4 at the pads for reads and writes. The assembler uses the unflipped names. Choose orientation before the first selection or input admission.
- E and F edge service disables the physical driver of the trigger pin until ownership ends. These masks and C's connector can suppress a write without raising a fault. In listener mode reserve A's mapped UIO for input. The assembler enforces this with `--armed`. The wrapper has no such mask.

A level sampled at the package on clock *k* reaches an instruction on *k* + 2 for UI or *k* + 3 for UIO in the digital model. History runs across jobs. Brief pulses can be missed. Check the peer's setup, hold and turnaround margins separately.

## Assembly

The [assembler](../tools/atlas_asm.py) accepts one instruction or directive per line, space-separated operands, decimal, `0x` hex or `0b` binary, and `#` comments. Case is ignored. Use lane-local labels such as `again:` on their own lines.

| Directive | Effect |
|---|---|
| `.pinmap 6` | Select one of eight cold maps, 0–7. Default 0. |
| `.lane A 3` | Define each of A–F once. The optional count sets bytes per queued job, 1–8, default 1. |
| `.page 2` | Declare entry 2 and move to word 128. Entries 0–3 start at 0, 64, 128 and 192. Code at 0 declares entry 0 implicitly. Code can cross page boundaries. |
| `.org 150` | Move to absolute word 150 without declaring a new entry. |
| `.pin CLK UI3` | Give an owned pad a lane-local name. Numeric selectors also work. |
| `.cfg 19` | Assume CFG = 19 for DLYREG timing. Set and verify it separately on the host. |
| `.deadline 200` | Require the assembler to prove a finish by tick 200 for this entry. No hardware setting changes. |

The binary is **3,078 bytes**. The six header bytes are `6A D8 AB CD EF mm`. Bytes 2–4 pack lane counts A–F in four-bit fields, high nibble first. Byte 5 holds the pin map in bits 2–0, with bits 7–3 zero. Then come A through F, each 256 big-endian 16-bit words. Word *p* of zero-based lane *i* begins at byte `6 + 512*i + 2*p`. Gaps contain `FFFF`, which faults on execution. Page, CFG, deadline and listener settings are separate host state. The file excludes the [wire complement and CRC-based tag](host.md#cold-boot).

`--image` creates a new file. `--check` compares exact bytes. `--list` prints numeric source after a reassembly check. `--json` includes offsets, timing and warnings. Use `--armed` for the [listener](isa.md#listener). Check every page you intend to start. Only `exact_ticks` proves an assembly deadline under the stated configuration and uninterrupted execution. The assembler ignores the hardware deadline. Path bounds exclude faults and the watchdog. Analysis stops beyond 32,768 states per entry.

## Job timing

The [queue](../src/queue.v) holds eight input bytes and eight output records. A job needs its entire count of input bytes and free result slots. Pause blocks automatic launch. A step starts one eligible job on a paused, unowned lane.

| Edge | [Engine](../src/engine.v) action |
|---|---|
| START + 0 | Fetch the entry word and latch the first payload. Clear TX, RX, codec, stamp and control state. X starts at zero except for C in UART mode. |
| +1, +2 | Fill the pipeline, then issue the first word at +2. |
| Issue at *t* | Act once, then issue the next word at *t* + 1 unless held, redirected or polling. Timed words with count *n* issue their successor at *t* + *n*. A redirect adds one refill tick. |
| NEXT | Stage RX privately, clear RX and advance the payload. TX and X survive. |
| Successful terminal | Publish the staged results and final RX together. Return outputs to idle. |

A count of *N* requires *N* − 1 NEXTs and one terminal. A queue fault discards the rest of that job and its staged bytes, publishes one error, idles the pins and stops the lane. Previously published bytes remain ahead of the error. External effects cannot be undone. See [fault priority](isa.md#faults) and [host recovery](host.md#services-and-faults).

Eight private bytes per lane survive launches, page changes, local abort, program replacement and rollback. Reset or deselection clears them and requires a cold load. Rollback changes code only.

## Deadlines

The [host limit](host.md#setting-a-deadline) applies per lane, including across page changes and program replacement. It starts disabled. Set the last legal tick *D* from 8 through 1016 in steps of eight before arming or enabling service. The lane must be drained and unowned. If linked, drain all linked lanes.

A terminal on *D* succeeds. A job still busy at *D* + 1 faults with code 5, even during a poll or delay. No pending private write or staged result takes effect. For the capture above, a limit of 264 lets an edge at tick 256 finish. An edge at 257 leaves HALT one tick late. The lane reports fault 5 at tick 265. Queuing and external signal delays lie outside the bound.

## Events

An edge or periodic source owns the input of a count-one lane. A periodic event occurs every CFG + 1 clocks, starting that many clocks after enable. The payload is the **event time** in a shared eight-bit counter, zero on the first clock after boot acceptance and wrapping every 256 clocks. [STAMP](isa.md#private-bytes-and-time) instead measures time since this job's START.

For an idle, unpaused lane with room, an event at *t* enters the pending slot, reaches the FIFO at *t* + 1, launches at *t* + 2 and issues at *t* + 4. Under backpressure the oldest pending item survives. Another event while the slot cannot drain is lost and sets overrun. Stopping the source preserves queued and pending work.

A route moves successful bytes in order to one consumer as space permits. The local sink consumes successful results, leaving faults for the host. Routes carry no packet markers between different job widths. Use [equal-width open chains](../tools/atlas_plan.py) unless firmware handles regrouping. Configure routes before enabling sources or sinks. See [ownership and service commands](host.md#services-and-faults) and the [wrapper](../src/project.v).
